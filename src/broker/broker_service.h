// =============================================================================
// MFT Trading System - Broker Adapter REST Service
// =============================================================================
// HTTP REST API for broker operations
// Port: 8010
// =============================================================================

#pragma once

#include "broker_adapter.h"
#include "order_executor.h"

#include <memory>
#include <atomic>
#include <thread>
#include <string>

// Forward declare httplib types
namespace httplib {
    class Server;
    class Request;
    class Response;
}

namespace mft::broker {

// =============================================================================
// Service Configuration
// =============================================================================

struct BrokerServiceConfig {
    // HTTP Server
    std::string host{"0.0.0.0"};
    int port{8010};
    int worker_threads{2};
    
    // Service identity
    std::string service_name{"mft-broker-adapter"};
    std::string service_version{"1.0.0"};
    
    // Request settings
    int request_timeout_ms{30000};
    int max_request_body_size{1048576};  // 1MB
    
    // Logging
    bool log_requests{true};
    bool log_responses{true};
};

// =============================================================================
// Broker Service
// =============================================================================

class BrokerService {
public:
    explicit BrokerService(const BrokerServiceConfig& config,
                          std::shared_ptr<BrokerAdapter> broker,
                          std::shared_ptr<OrderExecutor> executor);
    ~BrokerService();
    
    // Non-copyable
    BrokerService(const BrokerService&) = delete;
    BrokerService& operator=(const BrokerService&) = delete;
    
    // Start/stop service
    void start();
    void stop();
    bool is_running() const { return running_.load(); }
    
private:
    BrokerServiceConfig config_;
    std::shared_ptr<BrokerAdapter> broker_;
    std::shared_ptr<OrderExecutor> executor_;
    
    std::unique_ptr<httplib::Server> server_;
    std::thread server_thread_;
    std::atomic<bool> running_{false};
    
    // Route setup
    void setup_routes();
    
    // Health & Status endpoints
    void handle_health(const httplib::Request& req, httplib::Response& res);
    void handle_status(const httplib::Request& req, httplib::Response& res);
    void handle_metrics(const httplib::Request& req, httplib::Response& res);
    
    // Order endpoints
    void handle_place_order(const httplib::Request& req, httplib::Response& res);
    void handle_modify_order(const httplib::Request& req, httplib::Response& res);
    void handle_cancel_order(const httplib::Request& req, httplib::Response& res);
    void handle_get_orders(const httplib::Request& req, httplib::Response& res);
    void handle_get_order(const httplib::Request& req, httplib::Response& res);
    
    // Position endpoints
    void handle_get_positions(const httplib::Request& req, httplib::Response& res);
    
    // Margin endpoints
    void handle_get_margins(const httplib::Request& req, httplib::Response& res);
    
    // Profile endpoints  
    void handle_get_profile(const httplib::Request& req, httplib::Response& res);
    
    // Authentication endpoints
    void handle_login_url(const httplib::Request& req, httplib::Response& res);
    void handle_set_token(const httplib::Request& req, httplib::Response& res);
    
    // Helper methods
    std::string json_error(const std::string& message, const std::string& code = "error");
    std::string json_success(const std::string& data);
};

// =============================================================================
// Factory
// =============================================================================

std::unique_ptr<BrokerService> create_broker_service(const std::string& config_path = "");

// Main entry point
int broker_service_main(int argc, char* argv[]);

} // namespace mft::broker

