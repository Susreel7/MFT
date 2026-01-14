// =============================================================================
// MFT Trading System - Market Data Gateway Service
// =============================================================================
// Main service class that orchestrates WebSocket client, bar aggregation,
// data publishing, and REST API endpoints
// =============================================================================

#pragma once

#include "kite_ticker.h"
#include "bar_aggregator.h"
#include "data_publisher.h"

#include <string>
#include <memory>
#include <atomic>
#include <thread>
#include <functional>

namespace mft::market_data {

// =============================================================================
// GATEWAY CONFIGURATION
// =============================================================================

struct GatewayConfig {
    // Service identification
    std::string service_name = "market-data-gateway";
    std::string service_version = "1.0.0";
    
    // REST API settings
    std::string api_host = "0.0.0.0";
    int api_port = 8001;
    
    // Kite Ticker settings
    KiteTickerConfig ticker_config;
    
    // Bar aggregator settings
    BarAggregator::Config aggregator_config;
    
    // Data publisher settings
    DataPublisherConfig publisher_config;
    
    // Graceful shutdown timeout
    uint32_t shutdown_timeout_ms = 5000;
    
    // Health check settings
    uint32_t health_check_interval_ms = 10000;
    
    // Default instruments to subscribe
    std::vector<uint32_t> default_instruments;
    TickMode default_mode = TickMode::QUOTE;
};

// =============================================================================
// SERVICE STATUS
// =============================================================================

struct GatewayStatus {
    bool is_running{false};
    bool ticker_connected{false};
    bool redis_connected{false};
    
    uint64_t uptime_seconds{0};
    uint64_t ticks_received{0};
    uint64_t bars_completed{0};
    uint64_t publish_errors{0};
    
    size_t active_subscriptions{0};
    size_t queue_size{0};
    
    std::string last_error;
    std::chrono::system_clock::time_point start_time;
};

// =============================================================================
// MARKET DATA GATEWAY
// =============================================================================

class MarketDataGateway {
public:
    explicit MarketDataGateway(const GatewayConfig& config);
    ~MarketDataGateway();
    
    // Non-copyable
    MarketDataGateway(const MarketDataGateway&) = delete;
    MarketDataGateway& operator=(const MarketDataGateway&) = delete;
    
    // =========================================================================
    // SERVICE LIFECYCLE
    // =========================================================================
    
    // Initialize all components
    bool initialize();
    
    // Start the service (blocking until shutdown)
    void run();
    
    // Start the service (non-blocking)
    void start();
    
    // Stop the service gracefully
    void stop();
    
    // Check if service is running
    bool is_running() const { return running_; }
    
    // =========================================================================
    // SUBSCRIPTION MANAGEMENT
    // =========================================================================
    
    // Subscribe to instruments
    bool subscribe(const std::vector<uint32_t>& tokens, TickMode mode = TickMode::QUOTE);
    
    // Unsubscribe from instruments
    bool unsubscribe(const std::vector<uint32_t>& tokens);
    
    // Get current subscriptions
    std::vector<uint32_t> get_subscriptions() const;
    
    // =========================================================================
    // STATUS & HEALTH
    // =========================================================================
    
    // Get service status
    GatewayStatus get_status() const;
    
    // Check if healthy
    bool is_healthy() const;
    
    // Get last tick for instrument
    std::optional<Tick> get_last_tick(uint32_t token) const;
    
    // Get current bar for instrument
    std::optional<OHLCVBar> get_current_bar(uint32_t token, 
                                            Timeframe tf = Timeframe::SECONDS_30) const;
    
    // =========================================================================
    // CALLBACKS
    // =========================================================================
    
    using OnShutdownCallback = std::function<void()>;
    void on_shutdown(OnShutdownCallback callback);
    
private:
    // =========================================================================
    // INTERNAL METHODS
    // =========================================================================
    
    // Set up component callbacks
    void setup_callbacks();
    
    // Start REST API server
    void start_api_server();
    
    // Stop REST API server
    void stop_api_server();
    
    // Tick handler
    void handle_ticks(const std::vector<Tick>& ticks);
    
    // Bar complete handler
    void handle_bar_complete(const OHLCVBar& bar);
    
    // Connection handlers
    void handle_connect();
    void handle_disconnect(int code, const std::string& reason);
    void handle_error(int code, const std::string& message);
    
    // Health check loop
    void health_check_loop();
    
private:
    GatewayConfig config_;
    
    // Components
    std::unique_ptr<KiteTicker> ticker_;
    std::unique_ptr<BarAggregator> aggregator_;
    std::unique_ptr<DataPublisher> publisher_;
    
    // REST API (forward declared)
    class ApiServer;
    std::unique_ptr<ApiServer> api_server_;
    
    // State
    std::atomic<bool> running_{false};
    std::atomic<bool> initialized_{false};
    std::chrono::system_clock::time_point start_time_;
    
    // Threads
    std::thread api_thread_;
    std::thread health_thread_;
    
    // Callbacks
    OnShutdownCallback on_shutdown_;
    
    // Error tracking
    std::string last_error_;
    mutable std::mutex error_mutex_;
};

// =============================================================================
// FACTORY
// =============================================================================

// Create gateway from config
std::unique_ptr<MarketDataGateway> create_gateway(const GatewayConfig& config);

// Create gateway from credentials file
std::unique_ptr<MarketDataGateway> create_gateway_from_config(
    const std::string& config_path);

} // namespace mft::market_data


