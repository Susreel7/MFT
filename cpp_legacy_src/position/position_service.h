// =============================================================================
// MFT Trading System - Position Sizing Service
// =============================================================================
// HTTP REST API for position sizing calculations
// Port: 8009
// =============================================================================

#pragma once

#include "position_sizer.h"

#include <memory>
#include <atomic>
#include <thread>
#include <string>
#include <mutex>

// Forward declare httplib types
namespace httplib {
    class Server;
    class Request;
    class Response;
}

namespace mft::position {

// =============================================================================
// Service Configuration (from config/services_config.yaml)
// =============================================================================

struct PositionServiceConfig {
    // HTTP Server
    std::string host{"0.0.0.0"};
    int port{8009};
    int worker_threads{2};
    
    // Service identity
    std::string service_name{"mft-position-sizing"};
    std::string service_version{"1.0.0"};
    
    // Request settings
    int request_timeout_ms{5000};
    
    // Logging
    bool log_requests{true};
};

// =============================================================================
// Position Tracking State
// =============================================================================

struct PositionState {
    int open_positions{0};
    int trades_today{0};
    int consecutive_losses{0};
    double realized_pnl_today{0.0};
    double available_margin{0.0};
    double used_margin{0.0};
    
    std::chrono::system_clock::time_point last_updated;
};

// =============================================================================
// Position Sizing Service
// =============================================================================

class PositionService {
public:
    explicit PositionService(const PositionServiceConfig& config,
                            std::shared_ptr<PositionSizer> sizer);
    ~PositionService();
    
    // Non-copyable
    PositionService(const PositionService&) = delete;
    PositionService& operator=(const PositionService&) = delete;
    
    // Start/stop service
    void start();
    void stop();
    bool is_running() const { return running_.load(); }
    
    // Update state (called by other services)
    void update_position_state(const PositionState& state);
    void record_trade_result(bool win, double pnl);
    void reset_daily_state();
    
private:
    PositionServiceConfig config_;
    std::shared_ptr<PositionSizer> sizer_;
    
    std::unique_ptr<httplib::Server> server_;
    std::thread server_thread_;
    std::atomic<bool> running_{false};
    
    // Position state
    mutable std::mutex state_mutex_;
    PositionState state_;
    
    // Route setup
    void setup_routes();
    
    // Endpoint handlers
    void handle_health(const httplib::Request& req, httplib::Response& res);
    void handle_status(const httplib::Request& req, httplib::Response& res);
    void handle_metrics(const httplib::Request& req, httplib::Response& res);
    
    void handle_calculate(const httplib::Request& req, httplib::Response& res);
    void handle_margin(const httplib::Request& req, httplib::Response& res);
    void handle_constraints(const httplib::Request& req, httplib::Response& res);
    
    // State endpoints
    void handle_update_state(const httplib::Request& req, httplib::Response& res);
    void handle_record_trade(const httplib::Request& req, httplib::Response& res);
    void handle_reset_daily(const httplib::Request& req, httplib::Response& res);
    
    // Helper
    std::string json_error(const std::string& message);
    MarketContext build_market_context(const httplib::Request& req);
};

// =============================================================================
// Factory
// =============================================================================

std::unique_ptr<PositionService> create_position_service(const std::string& config_path = "");

// Main entry point
int position_service_main(int argc, char* argv[]);

} // namespace mft::position

