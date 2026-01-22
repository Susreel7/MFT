// =============================================================================
// MFT Trading System - Broker Adapter REST Service Implementation
// =============================================================================

#include "broker_service.h"
#include "../utils/logger.h"

#define CPPHTTPLIB_OPENSSL_SUPPORT
#include <httplib.h>
#include <nlohmann/json.hpp>
#include <yaml-cpp/yaml.h>

#include <filesystem>
#include <csignal>

using json = nlohmann::json;

namespace mft::broker {

// =============================================================================
// Constructor / Destructor
// =============================================================================

BrokerService::BrokerService(const BrokerServiceConfig& config,
                             std::shared_ptr<BrokerAdapter> broker,
                             std::shared_ptr<OrderExecutor> executor)
    : config_(config)
    , broker_(std::move(broker))
    , executor_(std::move(executor))
    , server_(std::make_unique<httplib::Server>())
{
    setup_routes();
    LOG_INFO("BrokerService initialized on port {}", config_.port);
}

BrokerService::~BrokerService() {
    stop();
}

// =============================================================================
// Start / Stop
// =============================================================================

void BrokerService::start() {
    if (running_.load()) {
        LOG_WARN("BrokerService already running");
        return;
    }
    
    running_ = true;
    
    server_thread_ = std::thread([this]() {
        LOG_INFO("Starting Broker Adapter Service on {}:{}", config_.host, config_.port);
        
        if (!server_->listen(config_.host.c_str(), config_.port)) {
            LOG_ERROR("Failed to start server on {}:{}", config_.host, config_.port);
            running_ = false;
        }
    });
    
    // Wait a bit for server to start
    std::this_thread::sleep_for(std::chrono::milliseconds(100));
}

void BrokerService::stop() {
    if (!running_.load()) {
        return;
    }
    
    LOG_INFO("Stopping BrokerService...");
    running_ = false;
    server_->stop();
    
    if (server_thread_.joinable()) {
        server_thread_.join();
    }
    
    LOG_INFO("BrokerService stopped");
}

// =============================================================================
// Route Setup
// =============================================================================

void BrokerService::setup_routes() {
    // Health & Status
    server_->Get("/health", [this](const httplib::Request& req, httplib::Response& res) {
        handle_health(req, res);
    });
    
    server_->Get("/status", [this](const httplib::Request& req, httplib::Response& res) {
        handle_status(req, res);
    });
    
    server_->Get("/metrics", [this](const httplib::Request& req, httplib::Response& res) {
        handle_metrics(req, res);
    });
    
    // Orders
    server_->Post("/orders/place", [this](const httplib::Request& req, httplib::Response& res) {
        handle_place_order(req, res);
    });
    
    server_->Post("/orders/modify", [this](const httplib::Request& req, httplib::Response& res) {
        handle_modify_order(req, res);
    });
    
    server_->Post("/orders/cancel", [this](const httplib::Request& req, httplib::Response& res) {
        handle_cancel_order(req, res);
    });
    
    server_->Get("/orders", [this](const httplib::Request& req, httplib::Response& res) {
        handle_get_orders(req, res);
    });
    
    server_->Get(R"(/orders/(\w+))", [this](const httplib::Request& req, httplib::Response& res) {
        handle_get_order(req, res);
    });
    
    // Positions
    server_->Get("/positions", [this](const httplib::Request& req, httplib::Response& res) {
        handle_get_positions(req, res);
    });
    
    // Margins
    server_->Get("/margins", [this](const httplib::Request& req, httplib::Response& res) {
        handle_get_margins(req, res);
    });
    
    // Profile
    server_->Get("/profile", [this](const httplib::Request& req, httplib::Response& res) {
        handle_get_profile(req, res);
    });
    
    // Authentication
    server_->Get("/auth/login-url", [this](const httplib::Request& req, httplib::Response& res) {
        handle_login_url(req, res);
    });
    
    server_->Post("/auth/token", [this](const httplib::Request& req, httplib::Response& res) {
        handle_set_token(req, res);
    });
    
    LOG_INFO("Routes configured for BrokerService");
}

// =============================================================================
// Health & Status Endpoints
// =============================================================================

void BrokerService::handle_health(const httplib::Request& /*req*/, httplib::Response& res) {
    json response;
    
    bool healthy = broker_->is_healthy();
    bool authenticated = broker_->is_authenticated();
    
    response["status"] = healthy ? "healthy" : "unhealthy";
    response["authenticated"] = authenticated;
    response["service"] = config_.service_name;
    response["version"] = config_.service_version;
    response["timestamp"] = std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::system_clock::now().time_since_epoch()).count();
    
    res.status = healthy ? 200 : 503;
    res.set_content(response.dump(), "application/json");
}

void BrokerService::handle_status(const httplib::Request& /*req*/, httplib::Response& res) {
    json response;
    
    auto auth_state = broker_->get_auth_state();
    auto rate_info = broker_->get_rate_limit_info();
    auto& executor_stats = executor_->get_stats();
    
    response["service"] = config_.service_name;
    response["version"] = config_.service_version;
    
    // Authentication status
    response["auth"]["authenticated"] = auth_state.is_authenticated;
    response["auth"]["user_id"] = auth_state.user_id;
    response["auth"]["valid"] = auth_state.is_valid();
    
    // Rate limit status
    response["rate_limit"]["per_second"] = rate_info.requests_per_second;
    response["rate_limit"]["per_minute"] = rate_info.requests_per_minute;
    response["rate_limit"]["used_this_second"] = rate_info.requests_this_second;
    response["rate_limit"]["used_this_minute"] = rate_info.requests_this_minute;
    
    // Circuit breaker
    response["circuit_breaker"]["open"] = executor_->is_circuit_open();
    
    // Order statistics
    response["stats"]["orders_placed"] = executor_stats.orders_placed.load();
    response["stats"]["orders_succeeded"] = executor_stats.orders_succeeded.load();
    response["stats"]["orders_failed"] = executor_stats.orders_failed.load();
    response["stats"]["success_rate"] = executor_stats.success_rate();
    response["stats"]["avg_latency_ms"] = executor_stats.avg_latency_ms();
    
    res.status = 200;
    res.set_content(response.dump(2), "application/json");
}

void BrokerService::handle_metrics(const httplib::Request& /*req*/, httplib::Response& res) {
    auto& stats = broker_->get_stats();
    auto& exec_stats = executor_->get_stats();
    
    // Prometheus format
    std::stringstream ss;
    
    ss << "# HELP broker_requests_total Total API requests\n";
    ss << "# TYPE broker_requests_total counter\n";
    ss << "broker_requests_total " << stats.total_requests.load() << "\n";
    
    ss << "# HELP broker_requests_success Successful requests\n";
    ss << "# TYPE broker_requests_success counter\n";
    ss << "broker_requests_success " << stats.successful_requests.load() << "\n";
    
    ss << "# HELP broker_orders_placed Orders placed\n";
    ss << "# TYPE broker_orders_placed counter\n";
    ss << "broker_orders_placed " << exec_stats.orders_placed.load() << "\n";
    
    ss << "# HELP broker_orders_succeeded Successful orders\n";
    ss << "# TYPE broker_orders_succeeded counter\n";
    ss << "broker_orders_succeeded " << exec_stats.orders_succeeded.load() << "\n";
    
    ss << "# HELP broker_orders_failed Failed orders\n";
    ss << "# TYPE broker_orders_failed counter\n";
    ss << "broker_orders_failed " << exec_stats.orders_failed.load() << "\n";
    
    ss << "# HELP broker_latency_avg_ms Average latency in milliseconds\n";
    ss << "# TYPE broker_latency_avg_ms gauge\n";
    ss << "broker_latency_avg_ms " << exec_stats.avg_latency_ms() << "\n";
    
    ss << "# HELP broker_circuit_breaker_open Circuit breaker state\n";
    ss << "# TYPE broker_circuit_breaker_open gauge\n";
    ss << "broker_circuit_breaker_open " << (executor_->is_circuit_open() ? 1 : 0) << "\n";
    
    res.status = 200;
    res.set_content(ss.str(), "text/plain");
}

// =============================================================================
// Order Endpoints
// =============================================================================

void BrokerService::handle_place_order(const httplib::Request& req, httplib::Response& res) {
    try {
        auto body = json::parse(req.body);
        
        OrderParams params;
        params.tradingsymbol = body.value("symbol", "");
        params.exchange = parse_exchange(body.value("exchange", "NFO"));
        params.transaction_type = body.value("side", "BUY") == "BUY" 
            ? TransactionType::BUY : TransactionType::SELL;
        params.quantity = body.value("quantity", 0u);
        params.price = body.value("price", 0.0);
        
        std::string order_type = body.value("order_type", "LIMIT");
        if (order_type == "MARKET") params.order_type = OrderType::MARKET;
        else if (order_type == "SL") params.order_type = OrderType::SL;
        else if (order_type == "SL-M") params.order_type = OrderType::SL_M;
        else params.order_type = OrderType::LIMIT;
        
        std::string product = body.value("product", "NRML");
        if (product == "MIS") params.product = ProductType::MIS;
        else if (product == "CNC") params.product = ProductType::CNC;
        else params.product = ProductType::NRML;
        
        params.trigger_price = body.value("trigger_price", 0.0);
        params.tag = body.value("tag", "");
        
        LOG_INFO("Place order request: {} {} {} @ {}", 
                 to_string(params.transaction_type),
                 params.quantity, params.tradingsymbol, params.price);
        
        auto result = executor_->place_order(params);
        
        json response;
        response["success"] = result.success;
        if (result.success) {
            response["order_id"] = result.order_id;
            response["latency_ms"] = result.latency.count() / 1000.0;
        } else {
            response["error"] = result.error_message;
            response["error_code"] = result.error_code;
        }
        
        res.status = result.success ? 200 : 400;
        res.set_content(response.dump(), "application/json");
        
    } catch (const std::exception& e) {
        LOG_ERROR("Place order error: {}", e.what());
        res.status = 400;
        res.set_content(json_error(e.what(), "parse_error"), "application/json");
    }
}

void BrokerService::handle_modify_order(const httplib::Request& req, httplib::Response& res) {
    try {
        auto body = json::parse(req.body);
        
        std::string order_id = body.value("order_id", "");
        if (order_id.empty()) {
            res.status = 400;
            res.set_content(json_error("order_id is required"), "application/json");
            return;
        }
        
        ModifyOrderParams params;
        params.order_id = order_id;
        
        if (body.contains("quantity")) {
            params.quantity = body["quantity"].get<uint32_t>();
        }
        if (body.contains("price")) {
            params.price = body["price"].get<double>();
        }
        if (body.contains("trigger_price")) {
            params.trigger_price = body["trigger_price"].get<double>();
        }
        
        LOG_INFO("Modify order request: {}", order_id);
        
        auto result = executor_->modify_order(order_id, params);
        
        json response;
        response["success"] = result.success;
        response["order_id"] = order_id;
        if (!result.success) {
            response["error"] = result.error_message;
        }
        
        res.status = result.success ? 200 : 400;
        res.set_content(response.dump(), "application/json");
        
    } catch (const std::exception& e) {
        LOG_ERROR("Modify order error: {}", e.what());
        res.status = 400;
        res.set_content(json_error(e.what()), "application/json");
    }
}

void BrokerService::handle_cancel_order(const httplib::Request& req, httplib::Response& res) {
    try {
        auto body = json::parse(req.body);
        
        std::string order_id = body.value("order_id", "");
        if (order_id.empty()) {
            res.status = 400;
            res.set_content(json_error("order_id is required"), "application/json");
            return;
        }
        
        std::string variety = body.value("variety", "regular");
        
        LOG_INFO("Cancel order request: {}", order_id);
        
        auto result = executor_->cancel_order(order_id, variety);
        
        json response;
        response["success"] = result.success;
        response["order_id"] = order_id;
        if (!result.success) {
            response["error"] = result.error_message;
        }
        
        res.status = result.success ? 200 : 400;
        res.set_content(response.dump(), "application/json");
        
    } catch (const std::exception& e) {
        LOG_ERROR("Cancel order error: {}", e.what());
        res.status = 400;
        res.set_content(json_error(e.what()), "application/json");
    }
}

void BrokerService::handle_get_orders(const httplib::Request& /*req*/, httplib::Response& res) {
    auto response_api = broker_->get_orders();
    
    if (!response_api.success) {
        res.status = 500;
        res.set_content(json_error(response_api.message), "application/json");
        return;
    }
    
    json orders = json::array();
    for (const auto& order : response_api.data) {
        json o;
        o["order_id"] = order.order_id;
        o["exchange_order_id"] = order.exchange_order_id;
        o["symbol"] = order.tradingsymbol;
        o["exchange"] = to_string(order.exchange);
        o["side"] = to_string(order.transaction_type);
        o["order_type"] = to_string(order.order_type);
        o["product"] = to_string(order.product);
        o["status"] = to_string(order.status);
        o["quantity"] = order.quantity;
        o["filled_quantity"] = order.filled_quantity;
        o["pending_quantity"] = order.pending_quantity;
        o["price"] = order.price;
        o["average_price"] = order.average_price;
        o["trigger_price"] = order.trigger_price;
        o["status_message"] = order.status_message;
        orders.push_back(o);
    }
    
    json response;
    response["success"] = true;
    response["orders"] = orders;
    response["count"] = orders.size();
    
    res.status = 200;
    res.set_content(response.dump(), "application/json");
}

void BrokerService::handle_get_order(const httplib::Request& req, httplib::Response& res) {
    std::string order_id = req.matches[1];
    
    auto response_api = broker_->get_order(order_id);
    
    if (!response_api.success) {
        res.status = 404;
        res.set_content(json_error(response_api.message, "not_found"), "application/json");
        return;
    }
    
    const auto& order = response_api.data;
    json o;
    o["order_id"] = order.order_id;
    o["exchange_order_id"] = order.exchange_order_id;
    o["symbol"] = order.tradingsymbol;
    o["exchange"] = to_string(order.exchange);
    o["side"] = to_string(order.transaction_type);
    o["status"] = to_string(order.status);
    o["quantity"] = order.quantity;
    o["filled_quantity"] = order.filled_quantity;
    o["price"] = order.price;
    o["average_price"] = order.average_price;
    
    json response;
    response["success"] = true;
    response["order"] = o;
    
    res.status = 200;
    res.set_content(response.dump(), "application/json");
}

// =============================================================================
// Position Endpoints
// =============================================================================

void BrokerService::handle_get_positions(const httplib::Request& /*req*/, httplib::Response& res) {
    auto response_api = broker_->get_positions();
    
    if (!response_api.success) {
        res.status = 500;
        res.set_content(json_error(response_api.message), "application/json");
        return;
    }
    
    json positions = json::array();
    for (const auto& pos : response_api.data) {
        json p;
        p["symbol"] = pos.tradingsymbol;
        p["exchange"] = to_string(pos.exchange);
        p["product"] = to_string(pos.product);
        p["quantity"] = pos.quantity;
        p["overnight_quantity"] = pos.overnight_quantity;
        p["day_buy_quantity"] = pos.day_buy_quantity;
        p["day_sell_quantity"] = pos.day_sell_quantity;
        p["buy_price"] = pos.buy_price;
        p["sell_price"] = pos.sell_price;
        p["average_price"] = pos.average_price;
        p["last_price"] = pos.last_price;
        p["pnl"] = pos.pnl;
        p["unrealized_pnl"] = pos.unrealized_pnl;
        p["m2m"] = pos.m2m;
        p["value"] = pos.value;
        positions.push_back(p);
    }
    
    json response;
    response["success"] = true;
    response["positions"] = positions;
    response["count"] = positions.size();
    
    res.status = 200;
    res.set_content(response.dump(), "application/json");
}

// =============================================================================
// Margin Endpoints
// =============================================================================

void BrokerService::handle_get_margins(const httplib::Request& /*req*/, httplib::Response& res) {
    auto response_api = broker_->get_margins();
    
    if (!response_api.success) {
        res.status = 500;
        res.set_content(json_error(response_api.message), "application/json");
        return;
    }
    
    const auto& margins = response_api.data;
    
    json response;
    response["success"] = true;
    
    // Equity margins
    response["equity"]["available_cash"] = margins.equity.available_cash;
    response["equity"]["available_collateral"] = margins.equity.available_collateral;
    response["equity"]["available_intraday"] = margins.equity.available_intraday;
    response["equity"]["total_available"] = margins.equity.total_available();
    response["equity"]["utilised_debits"] = margins.equity.utilised_debits;
    response["equity"]["utilised_exposure"] = margins.equity.utilised_exposure;
    response["equity"]["utilised_span"] = margins.equity.utilised_span;
    response["equity"]["utilised_option_premium"] = margins.equity.utilised_option_premium;
    response["equity"]["total_utilised"] = margins.equity.total_utilised();
    response["equity"]["net"] = margins.equity.net;
    
    // Commodity margins (if trading)
    response["commodity"]["available_cash"] = margins.commodity.available_cash;
    response["commodity"]["total_available"] = margins.commodity.total_available();
    response["commodity"]["net"] = margins.commodity.net;
    
    res.status = 200;
    res.set_content(response.dump(2), "application/json");
}

// =============================================================================
// Profile Endpoints
// =============================================================================

void BrokerService::handle_get_profile(const httplib::Request& /*req*/, httplib::Response& res) {
    auto response_api = broker_->get_profile();
    
    if (!response_api.success) {
        res.status = 500;
        res.set_content(json_error(response_api.message), "application/json");
        return;
    }
    
    const auto& profile = response_api.data;
    
    json response;
    response["success"] = true;
    response["profile"]["user_id"] = profile.user_id;
    response["profile"]["user_name"] = profile.user_name;
    response["profile"]["email"] = profile.email;
    response["profile"]["user_type"] = profile.user_type;
    response["profile"]["broker"] = profile.broker;
    response["profile"]["exchanges"] = profile.exchanges;
    response["profile"]["products"] = profile.products;
    
    res.status = 200;
    res.set_content(response.dump(2), "application/json");
}

// =============================================================================
// Authentication Endpoints
// =============================================================================

void BrokerService::handle_login_url(const httplib::Request& /*req*/, httplib::Response& res) {
    json response;
    response["success"] = true;
    response["login_url"] = broker_->get_login_url();
    
    res.status = 200;
    res.set_content(response.dump(), "application/json");
}

void BrokerService::handle_set_token(const httplib::Request& req, httplib::Response& res) {
    try {
        auto body = json::parse(req.body);
        
        std::string access_token = body.value("access_token", "");
        if (access_token.empty()) {
            res.status = 400;
            res.set_content(json_error("access_token is required"), "application/json");
            return;
        }
        
        bool success = broker_->set_access_token(access_token);
        
        json response;
        response["success"] = success;
        if (!success) {
            response["error"] = "Failed to set access token";
        }
        
        res.status = success ? 200 : 400;
        res.set_content(response.dump(), "application/json");
        
    } catch (const std::exception& e) {
        res.status = 400;
        res.set_content(json_error(e.what()), "application/json");
    }
}

// =============================================================================
// Helpers
// =============================================================================

std::string BrokerService::json_error(const std::string& message, const std::string& code) {
    json response;
    response["success"] = false;
    response["error"] = message;
    response["error_code"] = code;
    return response.dump();
}

std::string BrokerService::json_success(const std::string& data) {
    json response;
    response["success"] = true;
    response["data"] = data;
    return response.dump();
}

// =============================================================================
// Factory
// =============================================================================

std::unique_ptr<BrokerService> create_broker_service(const std::string& config_path) {
    BrokerServiceConfig config;
    
    // Load from services_config.yaml
    std::string path = config_path.empty() ? "config/services_config.yaml" : config_path;
    if (std::filesystem::exists(path)) {
        try {
            YAML::Node yaml = YAML::LoadFile(path);
            
            if (yaml["services"] && yaml["services"]["broker_adapter"]) {
                auto svc = yaml["services"]["broker_adapter"];
                if (svc["host"]) config.host = svc["host"].as<std::string>();
                if (svc["port"]) config.port = svc["port"].as<int>();
                if (svc["worker_threads"]) config.worker_threads = svc["worker_threads"].as<int>();
                if (svc["name"]) config.service_name = svc["name"].as<std::string>();
            }
            
        } catch (const std::exception& e) {
            LOG_WARN("Failed to load broker service config: {}", e.what());
        }
    }
    
    // Override with environment variables
    if (const char* val = std::getenv("BROKER_HOST")) config.host = val;
    if (const char* val = std::getenv("BROKER_PORT")) config.port = std::stoi(val);
    
    // Create broker adapter and executor
    auto broker = create_broker_adapter(path);
    auto executor = create_order_executor(broker, "config/trading_config.yaml");
    
    return std::make_unique<BrokerService>(config, std::move(broker), std::move(executor));
}

// =============================================================================
// Main Entry Point
// =============================================================================

static std::atomic<bool> g_running{true};
static BrokerService* g_service = nullptr;

void signal_handler(int signum) {
    LOG_INFO("Received signal {}, shutting down...", signum);
    g_running = false;
    if (g_service) {
        g_service->stop();
    }
}

int broker_service_main(int argc, char* argv[]) {
    // Initialize logger
    utils::Logger::initMFT("mft-broker-adapter");
    
    LOG_INFO("========================================");
    LOG_INFO("MFT Broker Adapter Service");
    LOG_INFO("========================================");
    
    // Parse config path
    std::string config_path = "config/services_config.yaml";
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if ((arg == "--config" || arg == "-c") && i + 1 < argc) {
            config_path = argv[++i];
        } else if (arg == "--help" || arg == "-h") {
            std::cout << "MFT Broker Adapter Service\n"
                      << "Usage: " << argv[0] << " [options]\n"
                      << "Options:\n"
                      << "  --config, -c PATH  Config file path\n"
                      << "  --help, -h         Show this help\n";
            return 0;
        }
    }
    
    // Setup signal handlers
    std::signal(SIGINT, signal_handler);
    std::signal(SIGTERM, signal_handler);
    
    try {
        auto service = create_broker_service(config_path);
        g_service = service.get();
        
        service->start();
        
        LOG_INFO("Broker Adapter Service is running. Press Ctrl+C to stop.");
        
        while (g_running.load() && service->is_running()) {
            std::this_thread::sleep_for(std::chrono::seconds(1));
        }
        
        service->stop();
        g_service = nullptr;
        
        LOG_INFO("Broker Adapter Service stopped.");
        
    } catch (const std::exception& e) {
        LOG_CRITICAL("Fatal error: {}", e.what());
        return 1;
    }
    
    return 0;
}

} // namespace mft::broker

