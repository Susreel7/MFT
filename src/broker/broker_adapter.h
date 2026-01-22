// =============================================================================
// MFT Trading System - Broker Adapter Service
// =============================================================================
// Thin wrapper around Kite API providing:
// - Authentication handling
// - Order routing with validation
// - Position and margin queries
// - Request/response logging
// =============================================================================

#pragma once

#include "kite_api.h"
#include "kite_types.h"
#include "../utils/logger.h"

#include <memory>
#include <mutex>
#include <shared_mutex>
#include <atomic>
#include <functional>
#include <optional>
#include <chrono>

namespace mft::broker {

// =============================================================================
// Broker Adapter Configuration (from config/services_config.yaml)
// =============================================================================

struct BrokerAdapterConfig {
    // Service settings
    std::string host{"0.0.0.0"};
    int port{8010};
    int worker_threads{2};
    
    // Authentication
    std::string api_key;
    std::string api_secret;
    std::string access_token;
    std::string user_id;
    
    // Rate limiting (from config)
    int requests_per_second{3};
    int requests_per_minute{180};
    int order_requests_per_second{10};
    
    // Retry settings
    int max_retries{3};
    int retry_delay_ms{500};
    double retry_backoff{2.0};
    
    // Timeouts
    int connection_timeout_ms{5000};
    int request_timeout_ms{30000};
    
    // Logging
    bool log_requests{true};
    bool log_responses{true};
    bool log_sensitive_data{false};  // Never log tokens/passwords
    
    // Health check
    int health_check_interval_ms{10000};
};

// =============================================================================
// Authentication State
// =============================================================================

struct AuthState {
    std::string user_id;
    std::string access_token;
    std::chrono::system_clock::time_point token_expiry;
    std::chrono::system_clock::time_point last_login;
    bool is_authenticated{false};
    
    bool is_valid() const {
        return is_authenticated && 
               !access_token.empty() &&
               std::chrono::system_clock::now() < token_expiry;
    }
};

// =============================================================================
// Request/Response Logging
// =============================================================================

struct RequestLog {
    std::string request_id;
    std::string endpoint;
    std::string method;
    std::string request_body;
    std::chrono::system_clock::time_point timestamp;
};

struct ResponseLog {
    std::string request_id;
    int status_code;
    std::string response_body;
    bool success;
    std::string error_message;
    std::chrono::microseconds latency;
    std::chrono::system_clock::time_point timestamp;
};

// Callback for request/response logging
using RequestLogCallback = std::function<void(const RequestLog&)>;
using ResponseLogCallback = std::function<void(const ResponseLog&)>;

// =============================================================================
// Broker Adapter - Main Class
// =============================================================================

class BrokerAdapter {
public:
    explicit BrokerAdapter(const BrokerAdapterConfig& config);
    ~BrokerAdapter();
    
    // Non-copyable
    BrokerAdapter(const BrokerAdapter&) = delete;
    BrokerAdapter& operator=(const BrokerAdapter&) = delete;
    
    // =========================================================================
    // AUTHENTICATION
    // =========================================================================
    
    // Get login URL for Zerodha authentication
    std::string get_login_url() const;
    
    // Generate session from request token (after user login)
    bool authenticate(const std::string& request_token);
    
    // Set access token directly (if already have one)
    bool set_access_token(const std::string& access_token);
    
    // Check if authenticated
    bool is_authenticated() const;
    
    // Get current auth state
    AuthState get_auth_state() const;
    
    // Logout/invalidate session
    bool logout();
    
    // =========================================================================
    // ORDERS - Core Operations
    // =========================================================================
    
    // Place a new order
    ApiResponse<std::string> place_order(const OrderParams& params);
    
    // Modify existing order
    ApiResponse<std::string> modify_order(const std::string& order_id,
                                          const ModifyOrderParams& params);
    
    // Cancel order
    ApiResponse<std::string> cancel_order(const std::string& order_id,
                                          const std::string& variety = "regular");
    
    // =========================================================================
    // ORDERS - Queries
    // =========================================================================
    
    // Get all orders for today
    ApiResponse<std::vector<Order>> get_orders();
    
    // Get specific order by ID
    ApiResponse<Order> get_order(const std::string& order_id);
    
    // Get order history (all state changes)
    ApiResponse<std::vector<Order>> get_order_history(const std::string& order_id);
    
    // Get all trades for today
    ApiResponse<std::vector<Trade>> get_trades();
    
    // Get trades for specific order
    ApiResponse<std::vector<Trade>> get_order_trades(const std::string& order_id);
    
    // =========================================================================
    // POSITIONS
    // =========================================================================
    
    // Get all positions
    ApiResponse<std::vector<Position>> get_positions();
    
    // Get net positions only
    ApiResponse<std::vector<Position>> get_net_positions();
    
    // Get day positions only
    ApiResponse<std::vector<Position>> get_day_positions();
    
    // Convert position (MIS <-> NRML)
    ApiResponse<bool> convert_position(const std::string& tradingsymbol,
                                       Exchange exchange,
                                       TransactionType side,
                                       ProductType from_product,
                                       ProductType to_product,
                                       uint32_t quantity);
    
    // =========================================================================
    // MARGINS
    // =========================================================================
    
    // Get full margin details (equity + commodity)
    ApiResponse<Margins> get_margins();
    
    // Get margin for specific segment
    ApiResponse<Margin> get_segment_margin(const std::string& segment);
    
    // =========================================================================
    // HOLDINGS
    // =========================================================================
    
    // Get all holdings
    ApiResponse<std::vector<Holding>> get_holdings();
    
    // =========================================================================
    // PROFILE
    // =========================================================================
    
    // Get user profile
    ApiResponse<UserProfile> get_profile();
    
    // =========================================================================
    // MARKET DATA
    // =========================================================================
    
    // Get quote for instruments
    ApiResponse<std::vector<Quote>> get_quote(const std::vector<std::string>& instruments);
    
    // Get LTP for instruments
    ApiResponse<std::unordered_map<std::string, LTP>> get_ltp(
        const std::vector<std::string>& instruments);
    
    // =========================================================================
    // INSTRUMENTS
    // =========================================================================
    
    // Get instrument by token
    std::optional<Instrument> get_instrument(uint32_t token) const;
    
    // Get instrument by symbol
    std::optional<Instrument> get_instrument(const std::string& symbol) const;
    
    // Refresh instrument cache
    void refresh_instruments();
    
    // =========================================================================
    // LOGGING & MONITORING
    // =========================================================================
    
    // Set logging callbacks
    void set_request_log_callback(RequestLogCallback callback);
    void set_response_log_callback(ResponseLogCallback callback);
    
    // Get statistics
    const KiteApi::Stats& get_stats() const;
    void reset_stats();
    
    // Get rate limit info
    RateLimitInfo get_rate_limit_info() const;
    
    // Health check
    bool is_healthy() const;
    
private:
    BrokerAdapterConfig config_;
    std::unique_ptr<KiteApi> kite_api_;
    
    // Auth state
    mutable std::shared_mutex auth_mutex_;
    AuthState auth_state_;
    
    // Logging
    RequestLogCallback request_log_callback_;
    ResponseLogCallback response_log_callback_;
    std::mutex log_mutex_;
    
    // Internal helpers
    void log_request(const std::string& endpoint, const std::string& method,
                     const std::string& body);
    void log_response(const std::string& request_id, int status_code,
                      const std::string& body, bool success,
                      const std::string& error, std::chrono::microseconds latency);
    
    std::string generate_request_id() const;
    
    // Ensure authenticated before API calls
    bool ensure_authenticated();
};

// =============================================================================
// Factory Functions
// =============================================================================

// Create from config file
std::unique_ptr<BrokerAdapter> create_broker_adapter(const std::string& config_path);

// Create from environment variables
std::unique_ptr<BrokerAdapter> create_broker_adapter_from_env();

} // namespace mft::broker

