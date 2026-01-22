// =============================================================================
// MFT Trading System - Order Management Service (OMS)
// =============================================================================
// Main OMS microservice providing:
// - REST API for order operations
// - Signal processing from Risk Engine
// - Order lifecycle tracking
// - Audit trail logging
//
// Port: 8008
// =============================================================================

#pragma once

#include "order_manager.h"
#include "execution_algo.h"
#include "../broker/kite_types.h"
#include "../database/db_manager.h"
#include "../utils/time_utils.h"
#include "../utils/logger.h"

#include <string>
#include <memory>
#include <mutex>
#include <atomic>
#include <functional>
#include <unordered_map>
#include <vector>
#include <thread>
#include <queue>
#include <condition_variable>

// Forward declare httplib types
namespace httplib {
    class Server;
    class Request;
    class Response;
}

namespace mft {
namespace oms {

// =============================================================================
// Service Configuration - loaded from config/oms_config.yaml
// Use ConfigLoader::load() to load from config file
// =============================================================================

struct OMSServiceConfig {
    // HTTP Server - config: service.*
    std::string host{"0.0.0.0"};
    int port{8008};
    int worker_threads{4};
    
    // Service identity - config: service.name, service.version
    std::string service_name{"mft-oms"};
    std::string service_version{"1.0.0"};
    
    // Order Manager config - config: order_manager.*
    OrderManagerConfig order_config;
    
    // Execution config - config: execution.*, slippage.*
    ExecutionAlgoConfig execution_config;
    
    // Audit trail - config: audit.*
    bool enable_audit{true};
    int audit_flush_interval_ms{1000};
    
    // Health check - config: service.health_check_interval_ms
    int health_check_interval_ms{5000};
    
    // Rate limiting - config: rate_limits.api_requests_per_second
    int max_requests_per_second{100};
    
    // Database - config: database.persist_to_db
    bool persist_to_db{true};
};

// =============================================================================
// Audit Event Types
// =============================================================================

enum class AuditEventType : uint8_t {
    ORDER_PLACED = 0,
    ORDER_MODIFIED = 1,
    ORDER_CANCELLED = 2,
    ORDER_FILLED = 3,
    ORDER_REJECTED = 4,
    ORDER_TIMEOUT = 5,
    SPREAD_PLACED = 6,
    SPREAD_FILLED = 7,
    SPREAD_FAILED = 8,
    SPREAD_UNWOUND = 9,
    SIGNAL_RECEIVED = 10,
    SIGNAL_REJECTED = 11,
    CONFIG_CHANGED = 12,
    SERVICE_START = 13,
    SERVICE_STOP = 14,
    ERROR = 15
};

constexpr const char* to_string(AuditEventType t) {
    switch (t) {
        case AuditEventType::ORDER_PLACED: return "ORDER_PLACED";
        case AuditEventType::ORDER_MODIFIED: return "ORDER_MODIFIED";
        case AuditEventType::ORDER_CANCELLED: return "ORDER_CANCELLED";
        case AuditEventType::ORDER_FILLED: return "ORDER_FILLED";
        case AuditEventType::ORDER_REJECTED: return "ORDER_REJECTED";
        case AuditEventType::ORDER_TIMEOUT: return "ORDER_TIMEOUT";
        case AuditEventType::SPREAD_PLACED: return "SPREAD_PLACED";
        case AuditEventType::SPREAD_FILLED: return "SPREAD_FILLED";
        case AuditEventType::SPREAD_FAILED: return "SPREAD_FAILED";
        case AuditEventType::SPREAD_UNWOUND: return "SPREAD_UNWOUND";
        case AuditEventType::SIGNAL_RECEIVED: return "SIGNAL_RECEIVED";
        case AuditEventType::SIGNAL_REJECTED: return "SIGNAL_REJECTED";
        case AuditEventType::CONFIG_CHANGED: return "CONFIG_CHANGED";
        case AuditEventType::SERVICE_START: return "SERVICE_START";
        case AuditEventType::SERVICE_STOP: return "SERVICE_STOP";
        case AuditEventType::ERROR: return "ERROR";
        default: return "UNKNOWN";
    }
}

// =============================================================================
// Audit Event
// =============================================================================

struct AuditEvent {
    std::string event_id;
    AuditEventType event_type;
    std::string resource_type;  // "ORDER", "SPREAD", "SIGNAL"
    std::string resource_id;
    std::string action;
    std::string actor;          // "SYSTEM", "API", "USER"
    std::string actor_ip;
    std::string details;        // JSON string with event details
    int64_t timestamp{0};
    bool success{true};
    std::string error_message;
};

// =============================================================================
// Trading Signal (from Risk Engine)
// =============================================================================

struct TradingSignal {
    std::string signal_id;
    std::string strategy_name;
    std::string underlying;
    
    // Signal type
    std::string signal_type;  // "ENTRY", "EXIT", "ADJUST"
    
    // Instrument details
    std::string tradingsymbol;
    broker::Exchange exchange{broker::Exchange::NFO};
    broker::TransactionType side{broker::TransactionType::BUY};
    uint32_t quantity{0};
    double suggested_price{0.0};
    
    // Spread details (if applicable)
    bool is_spread{false};
    std::vector<SpreadLeg> legs;
    
    // Execution preferences
    ExecutionAlgoType execution_algo{ExecutionAlgoType::SMART};
    ExecutionUrgency urgency{ExecutionUrgency::NORMAL};
    double max_slippage_pct{0.05};
    
    // Validation (from Risk Engine)
    bool risk_approved{false};
    std::string risk_approval_id;
    
    // Timestamps
    int64_t generated_at{0};
    int64_t received_at{0};
    int64_t expiry_at{0};
};

// =============================================================================
// API Response Types
// =============================================================================

struct OrderResponse {
    bool success{false};
    std::string order_id;
    std::string message;
    ManagedOrder order;
};

struct SpreadResponse {
    bool success{false};
    std::string spread_id;
    std::string message;
    SpreadOrder spread;
};

struct HealthResponse {
    bool healthy{false};
    std::string status;
    std::string version;
    int64_t uptime_seconds{0};
    struct Components {
        bool order_manager{false};
        bool execution_engine{false};
        bool database{false};
        bool broker_connection{false};
    } components;
    OrderManagerStats order_stats;
    ExecutionStats execution_stats;
};

// =============================================================================
// OMS Service Class
// =============================================================================

class OMSService {
public:
    // =========================================================================
    // Lifecycle
    // =========================================================================
    
    explicit OMSService(const OMSServiceConfig& config = {});
    ~OMSService();
    
    // Non-copyable
    OMSService(const OMSService&) = delete;
    OMSService& operator=(const OMSService&) = delete;
    
    // Start/stop service
    void start();
    void stop();
    bool is_running() const { return running_.load(); }
    
    // =========================================================================
    // Dependencies
    // =========================================================================
    
    void set_instrument_lookup(std::shared_ptr<IInstrumentLookup> lookup);
    void set_order_executor(std::shared_ptr<IOrderExecutor> executor);
    void set_market_data_provider(std::shared_ptr<IMarketDataProvider> provider);
    void set_database_client(std::shared_ptr<database::IDatabaseClient> db);
    
    // =========================================================================
    // Signal Processing (from Risk Engine)
    // =========================================================================
    
    // Process a validated trading signal
    OrderResponse process_signal(const TradingSignal& signal);
    
    // =========================================================================
    // Direct Order API (internal use)
    // =========================================================================
    
    OrderResponse place_order(const broker::OrderParams& params,
                              const std::string& strategy_tag = "",
                              ExecutionAlgoType algo = ExecutionAlgoType::SMART);
    
    SpreadResponse place_spread_order(SpreadOrder spread);
    
    OrderResponse modify_order(const std::string& order_id,
                               const broker::ModifyOrderParams& params);
    
    OrderResponse cancel_order(const std::string& order_id,
                               const std::string& reason = "");
    
    // =========================================================================
    // Query API
    // =========================================================================
    
    std::optional<ManagedOrder> get_order(const std::string& order_id) const;
    std::optional<SpreadOrder> get_spread_order(const std::string& spread_id) const;
    std::vector<ManagedOrder> get_active_orders() const;
    std::vector<ManagedOrder> get_order_history(int limit = 100) const;
    
    // =========================================================================
    // Health & Stats
    // =========================================================================
    
    HealthResponse get_health() const;
    OrderManagerStats get_order_stats() const;
    ExecutionStats get_execution_stats() const;
    
    // =========================================================================
    // Audit Trail
    // =========================================================================
    
    void log_audit_event(const AuditEvent& event);
    std::vector<AuditEvent> get_audit_events(const std::string& resource_type,
                                              const std::string& resource_id,
                                              int limit = 100) const;
    
    // =========================================================================
    // Configuration
    // =========================================================================
    
    const OMSServiceConfig& get_config() const { return config_; }
    void update_config(const OMSServiceConfig& config);

private:
    // =========================================================================
    // HTTP API Handlers
    // =========================================================================
    
    void setup_routes();
    
    // Health endpoints
    void handle_health(const httplib::Request& req, httplib::Response& res);
    void handle_ready(const httplib::Request& req, httplib::Response& res);
    
    // Order endpoints
    void handle_place_order(const httplib::Request& req, httplib::Response& res);
    void handle_get_order(const httplib::Request& req, httplib::Response& res);
    void handle_modify_order(const httplib::Request& req, httplib::Response& res);
    void handle_cancel_order(const httplib::Request& req, httplib::Response& res);
    void handle_get_active_orders(const httplib::Request& req, httplib::Response& res);
    void handle_get_order_history(const httplib::Request& req, httplib::Response& res);
    
    // Spread endpoints
    void handle_place_spread(const httplib::Request& req, httplib::Response& res);
    void handle_get_spread(const httplib::Request& req, httplib::Response& res);
    void handle_cancel_spread(const httplib::Request& req, httplib::Response& res);
    
    // Signal endpoint
    void handle_signal(const httplib::Request& req, httplib::Response& res);
    
    // Stats endpoints
    void handle_stats(const httplib::Request& req, httplib::Response& res);
    void handle_reset_stats(const httplib::Request& req, httplib::Response& res);
    
    // Audit endpoints
    void handle_audit_events(const httplib::Request& req, httplib::Response& res);
    
    // =========================================================================
    // Internal Methods
    // =========================================================================
    
    std::string generate_event_id() const;
    
    // Order manager callbacks
    void on_order_created(const ManagedOrder& order);
    void on_order_submitted(const ManagedOrder& order);
    void on_order_filled(const ManagedOrder& order);
    void on_order_rejected(const ManagedOrder& order);
    void on_order_cancelled(const ManagedOrder& order);
    void on_order_timeout(const ManagedOrder& order);
    
    void on_spread_filled(const SpreadOrder& spread);
    void on_spread_failed(const SpreadOrder& spread);
    
    // Audit trail persistence
    void audit_flush_loop();
    void persist_audit_event(const AuditEvent& event);
    
    // JSON helpers
    std::string order_to_json(const ManagedOrder& order) const;
    std::string spread_to_json(const SpreadOrder& spread) const;
    std::string health_to_json(const HealthResponse& health) const;
    broker::OrderParams parse_order_params(const std::string& json) const;
    SpreadOrder parse_spread_order(const std::string& json) const;
    TradingSignal parse_signal(const std::string& json) const;
    
    // Error response
    void send_error(httplib::Response& res, int status, const std::string& message);
    void send_json(httplib::Response& res, const std::string& json);

private:
    OMSServiceConfig config_;
    std::atomic<bool> running_{false};
    int64_t start_time_{0};
    
    // HTTP Server
    std::unique_ptr<httplib::Server> server_;
    std::thread server_thread_;
    
    // Core components
    std::unique_ptr<OrderManager> order_manager_;
    std::unique_ptr<ExecutionEngine> execution_engine_;
    
    // Dependencies
    std::shared_ptr<IInstrumentLookup> instrument_lookup_;
    std::shared_ptr<IOrderExecutor> order_executor_;
    std::shared_ptr<IMarketDataProvider> market_data_;
    std::shared_ptr<database::IDatabaseClient> db_client_;
    
    // Audit trail
    mutable std::mutex audit_mutex_;
    std::queue<AuditEvent> audit_queue_;
    std::thread audit_thread_;
    std::condition_variable audit_cv_;
    
    // Recent audit events (in-memory cache)
    mutable std::mutex audit_cache_mutex_;
    std::vector<AuditEvent> audit_cache_;
    static constexpr size_t MAX_AUDIT_CACHE = 10000;
};

} // namespace oms
} // namespace mft

