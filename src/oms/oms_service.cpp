// =============================================================================
// MFT Trading System - Order Management Service Implementation
// =============================================================================

#include "oms_service.h"

#define CPPHTTPLIB_OPENSSL_SUPPORT
#include "../../third_party/cpp-httplib/httplib.h"

#include <nlohmann/json.hpp>
#include <random>
#include <sstream>
#include <iomanip>

using json = nlohmann::json;

namespace mft {
namespace oms {

// =============================================================================
// OMSService Implementation
// =============================================================================

OMSService::OMSService(const OMSServiceConfig& config)
    : config_(config) {
    
    // Create order manager
    order_manager_ = std::make_unique<OrderManager>(config_.order_config);
    
    // Create execution engine
    execution_engine_ = std::make_unique<ExecutionEngine>(config_.execution_config);
    
    LOG_INFO("OMSService created: {} v{} on port {}",
             config_.service_name, config_.service_version, config_.port);
}

OMSService::~OMSService() {
    stop();
}

void OMSService::start() {
    if (running_.exchange(true)) {
        LOG_WARN("OMSService already running");
        return;
    }
    
    start_time_ = utils::nowNanos();
    
    LOG_INFO("Starting OMSService...");
    
    // Setup dependencies
    if (instrument_lookup_) {
        order_manager_->set_instrument_lookup(instrument_lookup_);
    }
    if (order_executor_) {
        order_manager_->set_order_executor(order_executor_);
    }
    if (db_client_) {
        order_manager_->set_database_client(db_client_);
    }
    if (market_data_) {
        execution_engine_->set_market_data_provider(market_data_);
    }
    
    // Link execution engine to order manager
    execution_engine_->set_order_manager(
        std::shared_ptr<OrderManager>(order_manager_.get(), [](OrderManager*){}));
    
    // Setup callbacks
    order_manager_->set_order_created_callback(
        [this](const ManagedOrder& o) { on_order_created(o); });
    order_manager_->set_order_submitted_callback(
        [this](const ManagedOrder& o) { on_order_submitted(o); });
    order_manager_->set_order_completed_callback(
        [this](const ManagedOrder& o) { on_order_filled(o); });
    order_manager_->set_order_rejected_callback(
        [this](const ManagedOrder& o) { on_order_rejected(o); });
    order_manager_->set_order_cancelled_callback(
        [this](const ManagedOrder& o) { on_order_cancelled(o); });
    order_manager_->set_order_timeout_callback(
        [this](const ManagedOrder& o) { on_order_timeout(o); });
    
    order_manager_->set_spread_completed_callback(
        [this](const SpreadOrder& s) { on_spread_filled(s); });
    order_manager_->set_spread_failed_callback(
        [this](const SpreadOrder& s) { on_spread_failed(s); });
    
    // Start order manager
    order_manager_->start();
    
    // Start execution engine
    execution_engine_->start();
    
    // Start audit thread
    if (config_.enable_audit) {
        audit_thread_ = std::thread(&OMSService::audit_flush_loop, this);
    }
    
    // Create HTTP server
    server_ = std::make_unique<httplib::Server>();
    setup_routes();
    
    // Start HTTP server in background thread
    server_thread_ = std::thread([this]() {
        LOG_INFO("HTTP server starting on {}:{}", config_.host, config_.port);
        server_->listen(config_.host.c_str(), config_.port);
    });
    
    // Log service start
    AuditEvent event;
    event.event_id = generate_event_id();
    event.event_type = AuditEventType::SERVICE_START;
    event.resource_type = "SERVICE";
    event.resource_id = config_.service_name;
    event.action = "START";
    event.actor = "SYSTEM";
    event.timestamp = utils::nowNanos();
    log_audit_event(event);
    
    LOG_INFO("OMSService started successfully");
}

void OMSService::stop() {
    if (!running_.exchange(false)) {
        return;
    }
    
    LOG_INFO("Stopping OMSService...");
    
    // Log service stop
    AuditEvent event;
    event.event_id = generate_event_id();
    event.event_type = AuditEventType::SERVICE_STOP;
    event.resource_type = "SERVICE";
    event.resource_id = config_.service_name;
    event.action = "STOP";
    event.actor = "SYSTEM";
    event.timestamp = utils::nowNanos();
    log_audit_event(event);
    
    // Stop HTTP server
    if (server_) {
        server_->stop();
    }
    if (server_thread_.joinable()) {
        server_thread_.join();
    }
    
    // Stop audit thread
    audit_cv_.notify_all();
    if (audit_thread_.joinable()) {
        audit_thread_.join();
    }
    
    // Stop execution engine
    if (execution_engine_) {
        execution_engine_->stop();
    }
    
    // Stop order manager
    if (order_manager_) {
        order_manager_->stop();
    }
    
    LOG_INFO("OMSService stopped");
}

// =============================================================================
// Dependencies
// =============================================================================

void OMSService::set_instrument_lookup(std::shared_ptr<IInstrumentLookup> lookup) {
    instrument_lookup_ = std::move(lookup);
}

void OMSService::set_order_executor(std::shared_ptr<IOrderExecutor> executor) {
    order_executor_ = std::move(executor);
}

void OMSService::set_market_data_provider(std::shared_ptr<IMarketDataProvider> provider) {
    market_data_ = std::move(provider);
}

void OMSService::set_database_client(std::shared_ptr<database::IDatabaseClient> db) {
    db_client_ = std::move(db);
}

// =============================================================================
// Signal Processing
// =============================================================================

OrderResponse OMSService::process_signal(const TradingSignal& signal) {
    LOG_ORDER("Processing signal {} from strategy {}",
              signal.signal_id, signal.strategy_name);
    
    // Log signal received
    AuditEvent event;
    event.event_id = generate_event_id();
    event.event_type = AuditEventType::SIGNAL_RECEIVED;
    event.resource_type = "SIGNAL";
    event.resource_id = signal.signal_id;
    event.action = "RECEIVED";
    event.actor = "RISK_ENGINE";
    event.timestamp = utils::nowNanos();
    event.details = "{\"strategy\":\"" + signal.strategy_name + 
                    "\",\"type\":\"" + signal.signal_type + "\"}";
    log_audit_event(event);
    
    // Check if signal is risk approved
    if (!signal.risk_approved) {
        LOG_WARN("Signal {} not risk approved", signal.signal_id);
        
        event.event_type = AuditEventType::SIGNAL_REJECTED;
        event.action = "REJECTED";
        event.details = "{\"reason\":\"Not risk approved\"}";
        event.success = false;
        log_audit_event(event);
        
        OrderResponse response;
        response.success = false;
        response.message = "Signal not risk approved";
        return response;
    }
    
    // Check signal expiry
    if (signal.expiry_at > 0 && utils::nowNanos() > signal.expiry_at) {
        LOG_WARN("Signal {} expired", signal.signal_id);
        
        event.event_type = AuditEventType::SIGNAL_REJECTED;
        event.action = "REJECTED";
        event.details = "{\"reason\":\"Signal expired\"}";
        event.success = false;
        log_audit_event(event);
        
        OrderResponse response;
        response.success = false;
        response.message = "Signal expired";
        return response;
    }
    
    // Execute based on signal type
    if (signal.is_spread) {
        // Create spread order
        SpreadOrder spread;
        spread.strategy_name = signal.strategy_name;
        spread.underlying = signal.underlying;
        spread.legs = signal.legs;
        spread.timeout_seconds = order_manager_->get_config().order_timeout_seconds;
        spread.max_slippage_pct = signal.max_slippage_pct;
        
        auto result = place_spread_order(spread);
        
        OrderResponse response;
        response.success = result.success;
        response.order_id = result.spread_id;
        response.message = result.message;
        return response;
    } else {
        // Single order
        broker::OrderParams params;
        params.tradingsymbol = signal.tradingsymbol;
        params.exchange = signal.exchange;
        params.transaction_type = signal.side;
        params.order_type = broker::OrderType::LIMIT;
        params.product = broker::ProductType::NRML;
        params.quantity = signal.quantity;
        params.price = signal.suggested_price;
        params.tag = signal.strategy_name;
        
        return place_order(params, signal.strategy_name, signal.execution_algo);
    }
}

// =============================================================================
// Direct Order API
// =============================================================================

OrderResponse OMSService::place_order(const broker::OrderParams& params,
                                       const std::string& strategy_tag,
                                       ExecutionAlgoType algo) {
    OrderResponse response;
    
    std::string order_id = order_manager_->create_order(params, strategy_tag);
    if (order_id.empty()) {
        response.success = false;
        response.message = "Failed to create order";
        return response;
    }
    
    // Create execution request
    ExecutionRequest exec_req;
    exec_req.tradingsymbol = params.tradingsymbol;
    exec_req.exchange = params.exchange;
    exec_req.side = params.transaction_type;
    exec_req.quantity = params.quantity;
    exec_req.target_price = params.price;
    exec_req.algo = algo;
    exec_req.strategy_tag = strategy_tag;
    
    // Execute through execution engine
    execution_engine_->execute(exec_req);
    
    response.success = true;
    response.order_id = order_id;
    response.message = "Order placed";
    
    auto order_opt = order_manager_->get_order(order_id);
    if (order_opt) {
        response.order = *order_opt;
    }
    
    return response;
}

SpreadResponse OMSService::place_spread_order(SpreadOrder spread) {
    SpreadResponse response;
    
    std::string spread_id = order_manager_->create_spread_order(spread);
    if (spread_id.empty()) {
        response.success = false;
        response.message = "Failed to create spread order";
        return response;
    }
    
    if (!order_manager_->submit_spread_order(spread_id)) {
        response.success = false;
        response.spread_id = spread_id;
        response.message = "Failed to submit spread order";
        return response;
    }
    
    response.success = true;
    response.spread_id = spread_id;
    response.message = "Spread order placed";
    
    auto spread_opt = order_manager_->get_spread_order(spread_id);
    if (spread_opt) {
        response.spread = *spread_opt;
    }
    
    return response;
}

OrderResponse OMSService::modify_order(const std::string& order_id,
                                        const broker::ModifyOrderParams& params) {
    OrderResponse response;
    
    bool modified = false;
    if (params.price.has_value()) {
        modified = order_manager_->modify_order_price(order_id, *params.price);
    }
    if (params.quantity.has_value()) {
        modified = order_manager_->modify_order_quantity(order_id, *params.quantity);
    }
    
    if (!modified) {
        response.success = false;
        response.message = "Failed to modify order";
        return response;
    }
    
    response.success = true;
    response.order_id = order_id;
    response.message = "Order modified";
    
    auto order_opt = order_manager_->get_order(order_id);
    if (order_opt) {
        response.order = *order_opt;
    }
    
    return response;
}

OrderResponse OMSService::cancel_order(const std::string& order_id,
                                        const std::string& reason) {
    OrderResponse response;
    
    if (!order_manager_->cancel_order(order_id, reason)) {
        response.success = false;
        response.message = "Failed to cancel order";
        return response;
    }
    
    response.success = true;
    response.order_id = order_id;
    response.message = "Order cancelled";
    
    return response;
}

// =============================================================================
// Query API
// =============================================================================

std::optional<ManagedOrder> OMSService::get_order(const std::string& order_id) const {
    return order_manager_->get_order(order_id);
}

std::optional<SpreadOrder> OMSService::get_spread_order(const std::string& spread_id) const {
    return order_manager_->get_spread_order(spread_id);
}

std::vector<ManagedOrder> OMSService::get_active_orders() const {
    return order_manager_->get_active_orders();
}

std::vector<ManagedOrder> OMSService::get_order_history(int limit) const {
    auto all_orders = order_manager_->get_all_orders();
    
    // Sort by created_at descending
    std::sort(all_orders.begin(), all_orders.end(),
              [](const ManagedOrder& a, const ManagedOrder& b) {
                  return a.created_at > b.created_at;
              });
    
    if (static_cast<int>(all_orders.size()) > limit) {
        all_orders.resize(limit);
    }
    
    return all_orders;
}

// =============================================================================
// Health & Stats
// =============================================================================

HealthResponse OMSService::get_health() const {
    HealthResponse health;
    health.healthy = running_.load();
    health.status = health.healthy ? "UP" : "DOWN";
    health.version = config_.service_version;
    health.uptime_seconds = (utils::nowNanos() - start_time_) / 1'000'000'000LL;
    
    // Component health
    health.components.order_manager = order_manager_ && order_manager_->is_running();
    health.components.execution_engine = execution_engine_ && execution_engine_->is_running();
    health.components.database = db_client_ != nullptr;
    health.components.broker_connection = order_executor_ != nullptr;
    
    // Stats
    health.order_stats = order_manager_->get_stats();
    health.execution_stats = execution_engine_->get_stats();
    
    return health;
}

OrderManagerStats OMSService::get_order_stats() const {
    return order_manager_->get_stats();
}

ExecutionStats OMSService::get_execution_stats() const {
    return execution_engine_->get_stats();
}

// =============================================================================
// Audit Trail
// =============================================================================

void OMSService::log_audit_event(const AuditEvent& event) {
    // Add to queue for persistence
    {
        std::lock_guard lock(audit_mutex_);
        audit_queue_.push(event);
    }
    audit_cv_.notify_one();
    
    // Add to in-memory cache
    {
        std::lock_guard lock(audit_cache_mutex_);
        audit_cache_.push_back(event);
        
        // Trim cache if too large
        if (audit_cache_.size() > MAX_AUDIT_CACHE) {
            audit_cache_.erase(audit_cache_.begin(),
                               audit_cache_.begin() + (audit_cache_.size() - MAX_AUDIT_CACHE));
        }
    }
    
    LOG_AUDIT("{} {} {} ({})",
              to_string(event.event_type),
              event.resource_type,
              event.resource_id,
              event.action);
}

std::vector<AuditEvent> OMSService::get_audit_events(const std::string& resource_type,
                                                      const std::string& resource_id,
                                                      int limit) const {
    std::vector<AuditEvent> result;
    
    std::lock_guard lock(audit_cache_mutex_);
    
    for (auto it = audit_cache_.rbegin(); it != audit_cache_.rend(); ++it) {
        bool match = true;
        if (!resource_type.empty() && it->resource_type != resource_type) {
            match = false;
        }
        if (!resource_id.empty() && it->resource_id != resource_id) {
            match = false;
        }
        
        if (match) {
            result.push_back(*it);
            if (static_cast<int>(result.size()) >= limit) {
                break;
            }
        }
    }
    
    return result;
}

// =============================================================================
// HTTP API Setup
// =============================================================================

void OMSService::setup_routes() {
    // Health endpoints
    server_->Get("/health", [this](const httplib::Request& req, httplib::Response& res) {
        handle_health(req, res);
    });
    server_->Get("/ready", [this](const httplib::Request& req, httplib::Response& res) {
        handle_ready(req, res);
    });
    
    // Order endpoints
    server_->Post("/orders", [this](const httplib::Request& req, httplib::Response& res) {
        handle_place_order(req, res);
    });
    server_->Get(R"(/orders/(\w+-[\w-]+))", [this](const httplib::Request& req, httplib::Response& res) {
        handle_get_order(req, res);
    });
    server_->Put(R"(/orders/(\w+-[\w-]+))", [this](const httplib::Request& req, httplib::Response& res) {
        handle_modify_order(req, res);
    });
    server_->Delete(R"(/orders/(\w+-[\w-]+))", [this](const httplib::Request& req, httplib::Response& res) {
        handle_cancel_order(req, res);
    });
    server_->Get("/orders/active", [this](const httplib::Request& req, httplib::Response& res) {
        handle_get_active_orders(req, res);
    });
    server_->Get("/orders/history", [this](const httplib::Request& req, httplib::Response& res) {
        handle_get_order_history(req, res);
    });
    
    // Spread endpoints
    server_->Post("/spreads", [this](const httplib::Request& req, httplib::Response& res) {
        handle_place_spread(req, res);
    });
    server_->Get(R"(/spreads/(\w+-[\w-]+))", [this](const httplib::Request& req, httplib::Response& res) {
        handle_get_spread(req, res);
    });
    server_->Delete(R"(/spreads/(\w+-[\w-]+))", [this](const httplib::Request& req, httplib::Response& res) {
        handle_cancel_spread(req, res);
    });
    
    // Signal endpoint (from Risk Engine)
    server_->Post("/signals", [this](const httplib::Request& req, httplib::Response& res) {
        handle_signal(req, res);
    });
    
    // Stats endpoints
    server_->Get("/stats", [this](const httplib::Request& req, httplib::Response& res) {
        handle_stats(req, res);
    });
    server_->Post("/stats/reset", [this](const httplib::Request& req, httplib::Response& res) {
        handle_reset_stats(req, res);
    });
    
    // Audit endpoint
    server_->Get("/audit", [this](const httplib::Request& req, httplib::Response& res) {
        handle_audit_events(req, res);
    });
    
    LOG_INFO("HTTP routes configured");
}

// =============================================================================
// HTTP Handlers
// =============================================================================

void OMSService::handle_health(const httplib::Request& /*req*/, httplib::Response& res) {
    auto health = get_health();
    send_json(res, health_to_json(health));
    res.status = health.healthy ? 200 : 503;
}

void OMSService::handle_ready(const httplib::Request& /*req*/, httplib::Response& res) {
    auto health = get_health();
    if (health.healthy && health.components.order_manager) {
        res.status = 200;
        send_json(res, R"({"ready": true})");
    } else {
        res.status = 503;
        send_json(res, R"({"ready": false})");
    }
}

void OMSService::handle_place_order(const httplib::Request& req, httplib::Response& res) {
    try {
        auto params = parse_order_params(req.body);
        auto algo = ExecutionAlgoType::SMART;
        
        // Parse execution algo from request if provided
        try {
            auto j = json::parse(req.body);
            if (j.contains("execution_algo")) {
                std::string algo_str = j["execution_algo"];
                if (algo_str == "AGGRESSIVE") algo = ExecutionAlgoType::AGGRESSIVE;
                else if (algo_str == "PASSIVE") algo = ExecutionAlgoType::PASSIVE;
            }
        } catch (...) {}
        
        auto response = place_order(params, "", algo);
        
        json j;
        j["success"] = response.success;
        j["order_id"] = response.order_id;
        j["message"] = response.message;
        if (response.success) {
            j["order"] = json::parse(order_to_json(response.order));
        }
        
        res.status = response.success ? 201 : 400;
        send_json(res, j.dump());
        
    } catch (const std::exception& e) {
        send_error(res, 400, e.what());
    }
}

void OMSService::handle_get_order(const httplib::Request& req, httplib::Response& res) {
    std::string order_id = req.matches[1];
    
    auto order = get_order(order_id);
    if (!order) {
        send_error(res, 404, "Order not found");
        return;
    }
    
    json j;
    j["success"] = true;
    j["order"] = json::parse(order_to_json(*order));
    
    send_json(res, j.dump());
}

void OMSService::handle_modify_order(const httplib::Request& req, httplib::Response& res) {
    std::string order_id = req.matches[1];
    
    try {
        auto j = json::parse(req.body);
        
        broker::ModifyOrderParams params;
        params.order_id = order_id;
        if (j.contains("price")) {
            params.price = j["price"].get<double>();
        }
        if (j.contains("quantity")) {
            params.quantity = j["quantity"].get<uint32_t>();
        }
        
        auto response = modify_order(order_id, params);
        
        json resp;
        resp["success"] = response.success;
        resp["message"] = response.message;
        if (response.success) {
            resp["order"] = json::parse(order_to_json(response.order));
        }
        
        res.status = response.success ? 200 : 400;
        send_json(res, resp.dump());
        
    } catch (const std::exception& e) {
        send_error(res, 400, e.what());
    }
}

void OMSService::handle_cancel_order(const httplib::Request& req, httplib::Response& res) {
    std::string order_id = req.matches[1];
    std::string reason = req.get_param_value("reason");
    
    auto response = cancel_order(order_id, reason);
    
    json j;
    j["success"] = response.success;
    j["message"] = response.message;
    
    res.status = response.success ? 200 : 400;
    send_json(res, j.dump());
}

void OMSService::handle_get_active_orders(const httplib::Request& /*req*/, httplib::Response& res) {
    auto orders = get_active_orders();
    
    json j;
    j["success"] = true;
    j["count"] = orders.size();
    j["orders"] = json::array();
    
    for (const auto& order : orders) {
        j["orders"].push_back(json::parse(order_to_json(order)));
    }
    
    send_json(res, j.dump());
}

void OMSService::handle_get_order_history(const httplib::Request& req, httplib::Response& res) {
    int limit = 100;
    if (req.has_param("limit")) {
        limit = std::stoi(req.get_param_value("limit"));
    }
    
    auto orders = get_order_history(limit);
    
    json j;
    j["success"] = true;
    j["count"] = orders.size();
    j["orders"] = json::array();
    
    for (const auto& order : orders) {
        j["orders"].push_back(json::parse(order_to_json(order)));
    }
    
    send_json(res, j.dump());
}

void OMSService::handle_place_spread(const httplib::Request& req, httplib::Response& res) {
    try {
        auto spread = parse_spread_order(req.body);
        auto response = place_spread_order(spread);
        
        json j;
        j["success"] = response.success;
        j["spread_id"] = response.spread_id;
        j["message"] = response.message;
        if (response.success) {
            j["spread"] = json::parse(spread_to_json(response.spread));
        }
        
        res.status = response.success ? 201 : 400;
        send_json(res, j.dump());
        
    } catch (const std::exception& e) {
        send_error(res, 400, e.what());
    }
}

void OMSService::handle_get_spread(const httplib::Request& req, httplib::Response& res) {
    std::string spread_id = req.matches[1];
    
    auto spread = get_spread_order(spread_id);
    if (!spread) {
        send_error(res, 404, "Spread order not found");
        return;
    }
    
    json j;
    j["success"] = true;
    j["spread"] = json::parse(spread_to_json(*spread));
    
    send_json(res, j.dump());
}

void OMSService::handle_cancel_spread(const httplib::Request& req, httplib::Response& res) {
    std::string spread_id = req.matches[1];
    std::string reason = req.get_param_value("reason");
    
    bool cancelled = order_manager_->cancel_spread_order(spread_id, reason);
    
    json j;
    j["success"] = cancelled;
    j["message"] = cancelled ? "Spread cancelled" : "Failed to cancel spread";
    
    res.status = cancelled ? 200 : 400;
    send_json(res, j.dump());
}

void OMSService::handle_signal(const httplib::Request& req, httplib::Response& res) {
    try {
        auto signal = parse_signal(req.body);
        signal.received_at = utils::nowNanos();
        
        auto response = process_signal(signal);
        
        json j;
        j["success"] = response.success;
        j["order_id"] = response.order_id;
        j["message"] = response.message;
        
        res.status = response.success ? 202 : 400;
        send_json(res, j.dump());
        
    } catch (const std::exception& e) {
        send_error(res, 400, e.what());
    }
}

void OMSService::handle_stats(const httplib::Request& /*req*/, httplib::Response& res) {
    auto order_stats = get_order_stats();
    auto exec_stats = get_execution_stats();
    
    json j;
    j["order_stats"] = {
        {"orders_created", order_stats.orders_created.load()},
        {"orders_submitted", order_stats.orders_submitted.load()},
        {"orders_filled", order_stats.orders_filled.load()},
        {"orders_cancelled", order_stats.orders_cancelled.load()},
        {"orders_rejected", order_stats.orders_rejected.load()},
        {"orders_timed_out", order_stats.orders_timed_out.load()},
        {"spreads_created", order_stats.spreads_created.load()},
        {"spreads_filled", order_stats.spreads_filled.load()},
        {"spreads_failed", order_stats.spreads_failed.load()}
    };
    j["execution_stats"] = {
        {"total_executions", exec_stats.total_executions.load()},
        {"successful_executions", exec_stats.successful_executions.load()},
        {"failed_executions", exec_stats.failed_executions.load()},
        {"fill_rate_pct", exec_stats.fill_rate()},
        {"avg_slippage_bps", exec_stats.avg_slippage_bps()},
        {"avg_execution_time_ms", exec_stats.avg_execution_time_ms()},
        {"aggressive_count", exec_stats.aggressive_count.load()},
        {"passive_count", exec_stats.passive_count.load()},
        {"smart_count", exec_stats.smart_count.load()}
    };
    
    send_json(res, j.dump());
}

void OMSService::handle_reset_stats(const httplib::Request& /*req*/, httplib::Response& res) {
    order_manager_->reset_stats();
    execution_engine_->reset_stats();
    
    json j;
    j["success"] = true;
    j["message"] = "Stats reset";
    
    send_json(res, j.dump());
}

void OMSService::handle_audit_events(const httplib::Request& req, httplib::Response& res) {
    std::string resource_type = req.get_param_value("resource_type");
    std::string resource_id = req.get_param_value("resource_id");
    int limit = 100;
    if (req.has_param("limit")) {
        limit = std::stoi(req.get_param_value("limit"));
    }
    
    auto events = get_audit_events(resource_type, resource_id, limit);
    
    json j;
    j["success"] = true;
    j["count"] = events.size();
    j["events"] = json::array();
    
    for (const auto& event : events) {
        json e;
        e["event_id"] = event.event_id;
        e["event_type"] = to_string(event.event_type);
        e["resource_type"] = event.resource_type;
        e["resource_id"] = event.resource_id;
        e["action"] = event.action;
        e["actor"] = event.actor;
        e["timestamp"] = event.timestamp;
        e["success"] = event.success;
        if (!event.details.empty()) {
            try {
                e["details"] = json::parse(event.details);
            } catch (...) {
                e["details"] = event.details;
            }
        }
        j["events"].push_back(e);
    }
    
    send_json(res, j.dump());
}

// =============================================================================
// Callbacks
// =============================================================================

void OMSService::on_order_created(const ManagedOrder& order) {
    AuditEvent event;
    event.event_id = generate_event_id();
    event.event_type = AuditEventType::ORDER_PLACED;
    event.resource_type = "ORDER";
    event.resource_id = order.client_order_id;
    event.action = "CREATED";
    event.actor = "SYSTEM";
    event.timestamp = utils::nowNanos();
    event.details = "{\"tradingsymbol\":\"" + order.tradingsymbol + 
                    "\",\"side\":\"" + broker::to_string(order.side) +
                    "\",\"quantity\":" + std::to_string(order.quantity) +
                    ",\"price\":" + std::to_string(order.price) + "}";
    log_audit_event(event);
}

void OMSService::on_order_submitted(const ManagedOrder& order) {
    AuditEvent event;
    event.event_id = generate_event_id();
    event.event_type = AuditEventType::ORDER_PLACED;
    event.resource_type = "ORDER";
    event.resource_id = order.client_order_id;
    event.action = "SUBMITTED";
    event.actor = "SYSTEM";
    event.timestamp = utils::nowNanos();
    event.details = "{\"broker_order_id\":\"" + order.broker_order_id + "\"}";
    log_audit_event(event);
}

void OMSService::on_order_filled(const ManagedOrder& order) {
    AuditEvent event;
    event.event_id = generate_event_id();
    event.event_type = AuditEventType::ORDER_FILLED;
    event.resource_type = "ORDER";
    event.resource_id = order.client_order_id;
    event.action = "FILLED";
    event.actor = "BROKER";
    event.timestamp = utils::nowNanos();
    event.details = "{\"filled_quantity\":" + std::to_string(order.filled_quantity) +
                    ",\"average_price\":" + std::to_string(order.average_price) +
                    ",\"slippage\":" + std::to_string(order.actual_slippage) + "}";
    log_audit_event(event);
}

void OMSService::on_order_rejected(const ManagedOrder& order) {
    AuditEvent event;
    event.event_id = generate_event_id();
    event.event_type = AuditEventType::ORDER_REJECTED;
    event.resource_type = "ORDER";
    event.resource_id = order.client_order_id;
    event.action = "REJECTED";
    event.actor = "BROKER";
    event.timestamp = utils::nowNanos();
    event.success = false;
    event.error_message = order.rejection_reason;
    event.details = "{\"reason\":\"" + order.rejection_reason + "\"}";
    log_audit_event(event);
}

void OMSService::on_order_cancelled(const ManagedOrder& order) {
    AuditEvent event;
    event.event_id = generate_event_id();
    event.event_type = AuditEventType::ORDER_CANCELLED;
    event.resource_type = "ORDER";
    event.resource_id = order.client_order_id;
    event.action = "CANCELLED";
    event.actor = "SYSTEM";
    event.timestamp = utils::nowNanos();
    event.details = "{\"filled_quantity\":" + std::to_string(order.filled_quantity) +
                    ",\"cancelled_quantity\":" + std::to_string(order.cancelled_quantity) + "}";
    log_audit_event(event);
}

void OMSService::on_order_timeout(const ManagedOrder& order) {
    AuditEvent event;
    event.event_id = generate_event_id();
    event.event_type = AuditEventType::ORDER_TIMEOUT;
    event.resource_type = "ORDER";
    event.resource_id = order.client_order_id;
    event.action = "TIMEOUT";
    event.actor = "SYSTEM";
    event.timestamp = utils::nowNanos();
    event.details = "{\"fill_rate\":" + std::to_string(order.fill_rate()) + "}";
    log_audit_event(event);
}

void OMSService::on_spread_filled(const SpreadOrder& spread) {
    AuditEvent event;
    event.event_id = generate_event_id();
    event.event_type = AuditEventType::SPREAD_FILLED;
    event.resource_type = "SPREAD";
    event.resource_id = spread.spread_id;
    event.action = "FILLED";
    event.actor = "SYSTEM";
    event.timestamp = utils::nowNanos();
    event.details = "{\"net_premium\":" + std::to_string(spread.net_premium) +
                    ",\"legs\":" + std::to_string(spread.legs.size()) + "}";
    log_audit_event(event);
}

void OMSService::on_spread_failed(const SpreadOrder& spread) {
    AuditEvent event;
    event.event_id = generate_event_id();
    event.event_type = AuditEventType::SPREAD_FAILED;
    event.resource_type = "SPREAD";
    event.resource_id = spread.spread_id;
    event.action = "FAILED";
    event.actor = "SYSTEM";
    event.timestamp = utils::nowNanos();
    event.success = false;
    event.error_message = spread.status_message;
    event.details = "{\"status\":\"" + to_string(spread.status) +
                    "\",\"message\":\"" + spread.status_message + "\"}";
    log_audit_event(event);
}

// =============================================================================
// Internal Methods
// =============================================================================

std::string OMSService::generate_event_id() const {
    static std::random_device rd;
    static std::mt19937_64 gen(rd());
    static std::uniform_int_distribution<uint64_t> dis;
    
    uint64_t id = dis(gen);
    std::ostringstream oss;
    oss << "EVT-" << std::hex << std::setfill('0') << std::setw(16) << id;
    return oss.str();
}

void OMSService::audit_flush_loop() {
    LOG_INFO("Audit flush thread started");
    
    while (running_.load()) {
        std::vector<AuditEvent> events_to_persist;
        
        {
            std::unique_lock lock(audit_mutex_);
            audit_cv_.wait_for(lock, 
                std::chrono::milliseconds(config_.audit_flush_interval_ms));
            
            while (!audit_queue_.empty()) {
                events_to_persist.push_back(std::move(audit_queue_.front()));
                audit_queue_.pop();
            }
        }
        
        if (!running_.load()) break;
        
        for (const auto& event : events_to_persist) {
            persist_audit_event(event);
        }
    }
    
    LOG_INFO("Audit flush thread stopped");
}

void OMSService::persist_audit_event(const AuditEvent& event) {
    if (!db_client_) return;
    
    try {
        std::string sql = R"(
            INSERT INTO mft.audit_log (
                event_id, event_type, resource_type, resource_id,
                action, actor_type, actor_ip, success, error_message,
                event_data, created_at
            ) VALUES (
                $1, $2, $3, $4, $5, $6, $7, $8, $9, $10::jsonb,
                to_timestamp($11::bigint / 1000000000.0)
            )
        )";
        
        std::vector<std::string> params = {
            event.event_id,
            to_string(event.event_type),
            event.resource_type,
            event.resource_id,
            event.action,
            event.actor,
            event.actor_ip,
            event.success ? "true" : "false",
            event.error_message,
            event.details.empty() ? "{}" : event.details,
            std::to_string(event.timestamp)
        };
        
        db_client_->execute(sql, params);
        
    } catch (const std::exception& e) {
        LOG_ERROR("Failed to persist audit event {}: {}", event.event_id, e.what());
    }
}

// =============================================================================
// JSON Helpers
// =============================================================================

std::string OMSService::order_to_json(const ManagedOrder& order) const {
    json j;
    j["client_order_id"] = order.client_order_id;
    j["broker_order_id"] = order.broker_order_id;
    j["tradingsymbol"] = order.tradingsymbol;
    j["exchange"] = broker::to_string(order.exchange);
    j["side"] = broker::to_string(order.side);
    j["order_type"] = broker::to_string(order.order_type);
    j["quantity"] = order.quantity;
    j["price"] = order.price;
    j["filled_quantity"] = order.filled_quantity;
    j["pending_quantity"] = order.pending_quantity;
    j["average_price"] = order.average_price;
    j["status"] = to_string(order.status);
    j["status_message"] = order.status_message;
    j["leg_type"] = to_string(order.leg_type);
    j["created_at"] = order.created_at;
    j["submitted_at"] = order.submitted_at;
    j["completed_at"] = order.completed_at;
    j["actual_slippage"] = order.actual_slippage;
    return j.dump();
}

std::string OMSService::spread_to_json(const SpreadOrder& spread) const {
    json j;
    j["spread_id"] = spread.spread_id;
    j["strategy_name"] = spread.strategy_name;
    j["underlying"] = spread.underlying;
    j["status"] = to_string(spread.status);
    j["status_message"] = spread.status_message;
    j["net_premium"] = spread.net_premium;
    j["created_at"] = spread.created_at;
    j["completed_at"] = spread.completed_at;
    
    j["legs"] = json::array();
    for (const auto& leg : spread.legs) {
        json l;
        l["leg_id"] = leg.leg_id;
        l["leg_type"] = to_string(leg.leg_type);
        l["tradingsymbol"] = leg.tradingsymbol;
        l["side"] = broker::to_string(leg.side);
        l["quantity"] = leg.quantity;
        l["target_price"] = leg.target_price;
        l["is_filled"] = leg.is_filled;
        l["fill_price"] = leg.fill_price;
        j["legs"].push_back(l);
    }
    
    return j.dump();
}

std::string OMSService::health_to_json(const HealthResponse& health) const {
    json j;
    j["healthy"] = health.healthy;
    j["status"] = health.status;
    j["version"] = health.version;
    j["uptime_seconds"] = health.uptime_seconds;
    j["components"] = {
        {"order_manager", health.components.order_manager},
        {"execution_engine", health.components.execution_engine},
        {"database", health.components.database},
        {"broker_connection", health.components.broker_connection}
    };
    return j.dump();
}

broker::OrderParams OMSService::parse_order_params(const std::string& json_str) const {
    auto j = json::parse(json_str);
    
    broker::OrderParams params;
    params.tradingsymbol = j["tradingsymbol"].get<std::string>();
    
    if (j.contains("exchange")) {
        params.exchange = broker::parse_exchange(j["exchange"].get<std::string>());
    }
    if (j.contains("side") || j.contains("transaction_type")) {
        std::string side = j.contains("side") 
            ? j["side"].get<std::string>() 
            : j["transaction_type"].get<std::string>();
        params.transaction_type = (side == "BUY") 
            ? broker::TransactionType::BUY 
            : broker::TransactionType::SELL;
    }
    if (j.contains("quantity")) {
        params.quantity = j["quantity"].get<uint32_t>();
    }
    if (j.contains("price")) {
        params.price = j["price"].get<double>();
    }
    if (j.contains("order_type")) {
        std::string ot = j["order_type"].get<std::string>();
        if (ot == "MARKET") params.order_type = broker::OrderType::MARKET;
        else params.order_type = broker::OrderType::LIMIT;
    }
    if (j.contains("tag")) {
        params.tag = j["tag"].get<std::string>();
    }
    
    return params;
}

SpreadOrder OMSService::parse_spread_order(const std::string& json_str) const {
    auto j = json::parse(json_str);
    
    SpreadOrder spread;
    spread.strategy_name = j["strategy_name"].get<std::string>();
    spread.underlying = j["underlying"].get<std::string>();
    
    if (j.contains("timeout_seconds")) {
        spread.timeout_seconds = j["timeout_seconds"].get<int>();
    }
    if (j.contains("max_slippage_pct")) {
        spread.max_slippage_pct = j["max_slippage_pct"].get<double>();
    }
    
    for (const auto& leg_json : j["legs"]) {
        SpreadLeg leg;
        leg.tradingsymbol = leg_json["tradingsymbol"].get<std::string>();
        
        if (leg_json.contains("leg_type")) {
            std::string lt = leg_json["leg_type"].get<std::string>();
            if (lt == "HEDGE") leg.leg_type = LegType::HEDGE;
            else if (lt == "PRIMARY") leg.leg_type = LegType::PRIMARY;
        }
        if (leg_json.contains("side")) {
            leg.side = (leg_json["side"].get<std::string>() == "BUY")
                ? broker::TransactionType::BUY
                : broker::TransactionType::SELL;
        }
        if (leg_json.contains("quantity")) {
            leg.quantity = leg_json["quantity"].get<uint32_t>();
        }
        if (leg_json.contains("target_price")) {
            leg.target_price = leg_json["target_price"].get<double>();
        }
        if (leg_json.contains("strike")) {
            leg.strike = leg_json["strike"].get<double>();
        }
        if (leg_json.contains("exchange")) {
            leg.exchange = broker::parse_exchange(leg_json["exchange"].get<std::string>());
        }
        
        spread.legs.push_back(leg);
    }
    
    return spread;
}

TradingSignal OMSService::parse_signal(const std::string& json_str) const {
    auto j = json::parse(json_str);
    
    TradingSignal signal;
    signal.signal_id = j["signal_id"].get<std::string>();
    signal.strategy_name = j["strategy_name"].get<std::string>();
    
    if (j.contains("underlying")) {
        signal.underlying = j["underlying"].get<std::string>();
    }
    if (j.contains("signal_type")) {
        signal.signal_type = j["signal_type"].get<std::string>();
    }
    if (j.contains("tradingsymbol")) {
        signal.tradingsymbol = j["tradingsymbol"].get<std::string>();
    }
    if (j.contains("side")) {
        signal.side = (j["side"].get<std::string>() == "BUY")
            ? broker::TransactionType::BUY
            : broker::TransactionType::SELL;
    }
    if (j.contains("quantity")) {
        signal.quantity = j["quantity"].get<uint32_t>();
    }
    if (j.contains("suggested_price")) {
        signal.suggested_price = j["suggested_price"].get<double>();
    }
    if (j.contains("risk_approved")) {
        signal.risk_approved = j["risk_approved"].get<bool>();
    }
    if (j.contains("risk_approval_id")) {
        signal.risk_approval_id = j["risk_approval_id"].get<std::string>();
    }
    if (j.contains("execution_algo")) {
        std::string algo = j["execution_algo"].get<std::string>();
        if (algo == "AGGRESSIVE") signal.execution_algo = ExecutionAlgoType::AGGRESSIVE;
        else if (algo == "PASSIVE") signal.execution_algo = ExecutionAlgoType::PASSIVE;
        else signal.execution_algo = ExecutionAlgoType::SMART;
    }
    if (j.contains("max_slippage_pct")) {
        signal.max_slippage_pct = j["max_slippage_pct"].get<double>();
    }
    if (j.contains("generated_at")) {
        signal.generated_at = j["generated_at"].get<int64_t>();
    }
    if (j.contains("expiry_at")) {
        signal.expiry_at = j["expiry_at"].get<int64_t>();
    }
    
    // Parse spread legs if present
    if (j.contains("is_spread") && j["is_spread"].get<bool>()) {
        signal.is_spread = true;
        if (j.contains("legs")) {
            for (const auto& leg_json : j["legs"]) {
                SpreadLeg leg;
                leg.tradingsymbol = leg_json["tradingsymbol"].get<std::string>();
                if (leg_json.contains("leg_type")) {
                    std::string lt = leg_json["leg_type"].get<std::string>();
                    if (lt == "HEDGE") leg.leg_type = LegType::HEDGE;
                    else leg.leg_type = LegType::PRIMARY;
                }
                if (leg_json.contains("side")) {
                    leg.side = (leg_json["side"].get<std::string>() == "BUY")
                        ? broker::TransactionType::BUY
                        : broker::TransactionType::SELL;
                }
                if (leg_json.contains("quantity")) {
                    leg.quantity = leg_json["quantity"].get<uint32_t>();
                }
                if (leg_json.contains("target_price")) {
                    leg.target_price = leg_json["target_price"].get<double>();
                }
                signal.legs.push_back(leg);
            }
        }
    }
    
    return signal;
}

void OMSService::send_error(httplib::Response& res, int status, const std::string& message) {
    res.status = status;
    json j;
    j["success"] = false;
    j["error"] = message;
    res.set_content(j.dump(), "application/json");
}

void OMSService::send_json(httplib::Response& res, const std::string& json_str) {
    res.set_content(json_str, "application/json");
}

void OMSService::update_config(const OMSServiceConfig& config) {
    config_ = config;
    
    if (order_manager_) {
        order_manager_->update_config(config_.order_config);
    }
    if (execution_engine_) {
        execution_engine_->update_config(config_.execution_config);
    }
    
    // Log config change
    AuditEvent event;
    event.event_id = generate_event_id();
    event.event_type = AuditEventType::CONFIG_CHANGED;
    event.resource_type = "SERVICE";
    event.resource_id = config_.service_name;
    event.action = "CONFIG_UPDATE";
    event.actor = "API";
    event.timestamp = utils::nowNanos();
    log_audit_event(event);
    
    LOG_INFO("OMSService config updated");
}

} // namespace oms
} // namespace mft

