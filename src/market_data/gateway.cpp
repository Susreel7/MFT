// =============================================================================
// MFT Trading System - Market Data Gateway Implementation
// =============================================================================

#include "gateway.h"

#include <httplib.h>
#include <nlohmann/json.hpp>
#include <spdlog/spdlog.h>

#include <csignal>
#include <fstream>

namespace mft::market_data {

using json = nlohmann::json;

// =============================================================================
// REST API SERVER
// =============================================================================

class MarketDataGateway::ApiServer {
public:
    explicit ApiServer(MarketDataGateway& gateway, const GatewayConfig& config)
        : gateway_(gateway)
        , config_(config)
        , server_(std::make_unique<httplib::Server>())
    {
        setup_routes();
    }
    
    ~ApiServer() {
        stop();
    }
    
    void start() {
        if (running_) return;
        
        running_ = true;
        
        spdlog::info("[API] Starting REST server on {}:{}", 
                    config_.api_host, config_.api_port);
        
        server_thread_ = std::thread([this]() {
            server_->listen(config_.api_host.c_str(), config_.api_port);
        });
    }
    
    void stop() {
        if (!running_) return;
        
        running_ = false;
        server_->stop();
        
        if (server_thread_.joinable()) {
            server_thread_.join();
        }
        
        spdlog::info("[API] REST server stopped");
    }
    
    bool is_running() const { return running_; }
    
private:
    void setup_routes() {
        // =====================================================================
        // Health & Status Endpoints
        // =====================================================================
        
        // GET /health - Health check
        server_->Get("/health", [this](const httplib::Request&, httplib::Response& res) {
            json response;
            response["status"] = gateway_.is_healthy() ? "healthy" : "unhealthy";
            response["service"] = config_.service_name;
            response["version"] = config_.service_version;
            
            res.set_content(response.dump(), "application/json");
            res.status = gateway_.is_healthy() ? 200 : 503;
        });
        
        // GET /status - Detailed status
        server_->Get("/status", [this](const httplib::Request&, httplib::Response& res) {
            auto status = gateway_.get_status();
            
            json response;
            response["running"] = status.is_running;
            response["ticker_connected"] = status.ticker_connected;
            response["redis_connected"] = status.redis_connected;
            response["uptime_seconds"] = status.uptime_seconds;
            response["ticks_received"] = status.ticks_received;
            response["bars_completed"] = status.bars_completed;
            response["publish_errors"] = status.publish_errors;
            response["active_subscriptions"] = status.active_subscriptions;
            response["queue_size"] = status.queue_size;
            
            if (!status.last_error.empty()) {
                response["last_error"] = status.last_error;
            }
            
            res.set_content(response.dump(2), "application/json");
        });
        
        // GET /metrics - Prometheus-style metrics
        server_->Get("/metrics", [this](const httplib::Request&, httplib::Response& res) {
            auto status = gateway_.get_status();
            
            std::ostringstream metrics;
            metrics << "# HELP mft_gateway_uptime_seconds Service uptime\n";
            metrics << "# TYPE mft_gateway_uptime_seconds counter\n";
            metrics << "mft_gateway_uptime_seconds " << status.uptime_seconds << "\n\n";
            
            metrics << "# HELP mft_gateway_ticks_received Total ticks received\n";
            metrics << "# TYPE mft_gateway_ticks_received counter\n";
            metrics << "mft_gateway_ticks_received " << status.ticks_received << "\n\n";
            
            metrics << "# HELP mft_gateway_bars_completed Total bars completed\n";
            metrics << "# TYPE mft_gateway_bars_completed counter\n";
            metrics << "mft_gateway_bars_completed " << status.bars_completed << "\n\n";
            
            metrics << "# HELP mft_gateway_subscriptions Active subscriptions\n";
            metrics << "# TYPE mft_gateway_subscriptions gauge\n";
            metrics << "mft_gateway_subscriptions " << status.active_subscriptions << "\n\n";
            
            metrics << "# HELP mft_gateway_ticker_connected Ticker connection status\n";
            metrics << "# TYPE mft_gateway_ticker_connected gauge\n";
            metrics << "mft_gateway_ticker_connected " << (status.ticker_connected ? 1 : 0) << "\n\n";
            
            metrics << "# HELP mft_gateway_redis_connected Redis connection status\n";
            metrics << "# TYPE mft_gateway_redis_connected gauge\n";
            metrics << "mft_gateway_redis_connected " << (status.redis_connected ? 1 : 0) << "\n";
            
            res.set_content(metrics.str(), "text/plain");
        });
        
        // =====================================================================
        // Subscription Endpoints
        // =====================================================================
        
        // GET /subscriptions - List current subscriptions
        server_->Get("/subscriptions", [this](const httplib::Request&, httplib::Response& res) {
            auto subs = gateway_.get_subscriptions();
            
            json response;
            response["count"] = subs.size();
            response["instruments"] = subs;
            
            res.set_content(response.dump(2), "application/json");
        });
        
        // POST /subscribe - Subscribe to instruments
        server_->Post("/subscribe", [this](const httplib::Request& req, httplib::Response& res) {
            try {
                auto body = json::parse(req.body);
                
                std::vector<uint32_t> tokens;
                if (body.contains("instruments") && body["instruments"].is_array()) {
                    for (const auto& t : body["instruments"]) {
                        tokens.push_back(t.get<uint32_t>());
                    }
                }
                
                TickMode mode = TickMode::QUOTE;
                if (body.contains("mode")) {
                    std::string mode_str = body["mode"].get<std::string>();
                    if (mode_str == "ltp") mode = TickMode::LTP;
                    else if (mode_str == "full") mode = TickMode::FULL;
                }
                
                bool success = gateway_.subscribe(tokens, mode);
                
                json response;
                response["success"] = success;
                response["subscribed"] = tokens.size();
                response["total_subscriptions"] = gateway_.get_subscriptions().size();
                
                res.set_content(response.dump(), "application/json");
                res.status = success ? 200 : 500;
                
            } catch (const json::exception& e) {
                json error;
                error["error"] = "Invalid JSON";
                error["message"] = e.what();
                res.set_content(error.dump(), "application/json");
                res.status = 400;
            }
        });
        
        // POST /unsubscribe - Unsubscribe from instruments
        server_->Post("/unsubscribe", [this](const httplib::Request& req, httplib::Response& res) {
            try {
                auto body = json::parse(req.body);
                
                std::vector<uint32_t> tokens;
                if (body.contains("instruments") && body["instruments"].is_array()) {
                    for (const auto& t : body["instruments"]) {
                        tokens.push_back(t.get<uint32_t>());
                    }
                }
                
                bool success = gateway_.unsubscribe(tokens);
                
                json response;
                response["success"] = success;
                response["unsubscribed"] = tokens.size();
                response["total_subscriptions"] = gateway_.get_subscriptions().size();
                
                res.set_content(response.dump(), "application/json");
                res.status = success ? 200 : 500;
                
            } catch (const json::exception& e) {
                json error;
                error["error"] = "Invalid JSON";
                error["message"] = e.what();
                res.set_content(error.dump(), "application/json");
                res.status = 400;
            }
        });
        
        // =====================================================================
        // Data Endpoints
        // =====================================================================
        
        // GET /tick/:token - Get last tick for instrument
        server_->Get(R"(/tick/(\d+))", [this](const httplib::Request& req, httplib::Response& res) {
            uint32_t token = std::stoul(req.matches[1]);
            auto tick = gateway_.get_last_tick(token);
            
            if (tick) {
                json response;
                response["instrument_token"] = tick->instrument_token;
                response["last_price"] = tick->last_price;
                response["open"] = tick->open;
                response["high"] = tick->high;
                response["low"] = tick->low;
                response["close"] = tick->close;
                response["volume"] = tick->volume;
                response["oi"] = tick->oi;
                response["bid_price"] = tick->bid_price;
                response["ask_price"] = tick->ask_price;
                response["timestamp"] = tick->exchange_timestamp;
                
                res.set_content(response.dump(2), "application/json");
            } else {
                json error;
                error["error"] = "Tick not found";
                error["instrument_token"] = token;
                res.set_content(error.dump(), "application/json");
                res.status = 404;
            }
        });
        
        // GET /bar/:token - Get current bar for instrument
        server_->Get(R"(/bar/(\d+))", [this](const httplib::Request& req, httplib::Response& res) {
            uint32_t token = std::stoul(req.matches[1]);
            
            // Get timeframe from query param (default 30s)
            Timeframe tf = Timeframe::SECONDS_30;
            if (req.has_param("tf")) {
                int tf_seconds = std::stoi(req.get_param_value("tf"));
                tf = static_cast<Timeframe>(tf_seconds);
            }
            
            auto bar = gateway_.get_current_bar(token, tf);
            
            if (bar) {
                json response;
                response["instrument_token"] = bar->instrument_token;
                response["timeframe"] = bar->timeframe_seconds;
                response["open"] = bar->open;
                response["high"] = bar->high;
                response["low"] = bar->low;
                response["close"] = bar->close;
                response["volume"] = bar->volume;
                response["oi"] = bar->oi;
                response["vwap"] = bar->vwap;
                response["trade_count"] = bar->trade_count;
                response["bar_start"] = bar->bar_start_time;
                response["bar_end"] = bar->bar_end_time;
                response["is_complete"] = bar->is_complete;
                
                res.set_content(response.dump(2), "application/json");
            } else {
                json error;
                error["error"] = "Bar not found";
                error["instrument_token"] = token;
                res.set_content(error.dump(), "application/json");
                res.status = 404;
            }
        });
        
        // =====================================================================
        // Error Handler
        // =====================================================================
        
        server_->set_error_handler([](const httplib::Request&, httplib::Response& res) {
            json error;
            error["error"] = "Server error";
            error["status"] = res.status;
            res.set_content(error.dump(), "application/json");
        });
        
        spdlog::info("[API] Routes configured");
    }
    
private:
    MarketDataGateway& gateway_;
    GatewayConfig config_;
    std::unique_ptr<httplib::Server> server_;
    std::thread server_thread_;
    std::atomic<bool> running_{false};
};

// =============================================================================
// GATEWAY IMPLEMENTATION
// =============================================================================

MarketDataGateway::MarketDataGateway(const GatewayConfig& config)
    : config_(config)
{
    spdlog::info("[Gateway] Creating Market Data Gateway '{}'", config_.service_name);
}

MarketDataGateway::~MarketDataGateway() {
    stop();
}

bool MarketDataGateway::initialize() {
    if (initialized_) return true;
    
    spdlog::info("[Gateway] Initializing components...");
    
    try {
        // Create Kite Ticker
        ticker_ = std::make_unique<KiteTicker>(config_.ticker_config);
        
        // Create Bar Aggregator
        aggregator_ = std::make_unique<BarAggregator>(config_.aggregator_config);
        
        // Create Data Publisher
        publisher_ = std::make_unique<DataPublisher>(config_.publisher_config);
        
        // Create API Server
        api_server_ = std::make_unique<ApiServer>(*this, config_);
        
        // Set up callbacks
        setup_callbacks();
        
        initialized_ = true;
        spdlog::info("[Gateway] Initialization complete");
        return true;
        
    } catch (const std::exception& e) {
        spdlog::error("[Gateway] Initialization failed: {}", e.what());
        last_error_ = e.what();
        return false;
    }
}

void MarketDataGateway::setup_callbacks() {
    // Ticker callbacks
    ticker_->on_ticks([this](const std::vector<Tick>& ticks) {
        handle_ticks(ticks);
    });
    
    ticker_->on_connect([this]() {
        handle_connect();
    });
    
    ticker_->on_disconnect([this](int code, const std::string& reason) {
        handle_disconnect(code, reason);
    });
    
    ticker_->on_error([this](int code, const std::string& message) {
        handle_error(code, message);
    });
    
    // Aggregator callbacks
    aggregator_->on_bar_complete([this](const OHLCVBar& bar) {
        handle_bar_complete(bar);
    });
    
    spdlog::debug("[Gateway] Callbacks configured");
}

void MarketDataGateway::run() {
    start();
    
    // Block until stop is called
    while (running_) {
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }
}

void MarketDataGateway::start() {
    if (running_) return;
    
    if (!initialized_ && !initialize()) {
        spdlog::error("[Gateway] Cannot start - initialization failed");
        return;
    }
    
    spdlog::info("[Gateway] Starting service...");
    
    running_ = true;
    start_time_ = std::chrono::system_clock::now();
    
    // Connect to Redis
    if (!publisher_->connect()) {
        spdlog::warn("[Gateway] Redis connection failed, continuing without publishing");
    }
    
    // Connect to Kite Ticker
    if (!ticker_->connect()) {
        spdlog::error("[Gateway] Kite Ticker connection failed");
        // Continue anyway - will retry via auto-reconnect
    }
    
    // Subscribe to default instruments
    if (!config_.default_instruments.empty()) {
        subscribe(config_.default_instruments, config_.default_mode);
    }
    
    // Start REST API
    api_server_->start();
    
    // Start health check thread
    health_thread_ = std::thread([this]() {
        health_check_loop();
    });
    
    spdlog::info("[Gateway] Service started on port {}", config_.api_port);
}

void MarketDataGateway::stop() {
    if (!running_) return;
    
    spdlog::info("[Gateway] Stopping service...");
    
    running_ = false;
    
    // Stop health check
    if (health_thread_.joinable()) {
        health_thread_.join();
    }
    
    // Stop API server
    if (api_server_) {
        api_server_->stop();
    }
    
    // Close all bars
    if (aggregator_) {
        aggregator_->close_all_bars();
    }
    
    // Flush publisher
    if (publisher_) {
        publisher_->flush();
        publisher_->disconnect();
    }
    
    // Disconnect ticker
    if (ticker_) {
        ticker_->disconnect();
    }
    
    // Call shutdown callback
    if (on_shutdown_) {
        on_shutdown_();
    }
    
    spdlog::info("[Gateway] Service stopped");
}

// =============================================================================
// SUBSCRIPTION MANAGEMENT
// =============================================================================

bool MarketDataGateway::subscribe(const std::vector<uint32_t>& tokens, TickMode mode) {
    if (!ticker_) return false;
    
    // Add instruments to aggregator
    for (uint32_t token : tokens) {
        aggregator_->add_instrument(token);
    }
    
    return ticker_->subscribe(tokens, mode);
}

bool MarketDataGateway::unsubscribe(const std::vector<uint32_t>& tokens) {
    if (!ticker_) return false;
    
    // Remove from aggregator
    for (uint32_t token : tokens) {
        aggregator_->remove_instrument(token);
    }
    
    return ticker_->unsubscribe(tokens);
}

std::vector<uint32_t> MarketDataGateway::get_subscriptions() const {
    if (!ticker_) return {};
    return ticker_->get_subscriptions();
}

// =============================================================================
// STATUS & HEALTH
// =============================================================================

GatewayStatus MarketDataGateway::get_status() const {
    GatewayStatus status;
    
    status.is_running = running_;
    status.ticker_connected = ticker_ ? ticker_->is_connected() : false;
    status.redis_connected = publisher_ ? publisher_->is_connected() : false;
    status.start_time = start_time_;
    
    if (running_) {
        auto now = std::chrono::system_clock::now();
        status.uptime_seconds = std::chrono::duration_cast<std::chrono::seconds>(
            now - start_time_).count();
    }
    
    if (ticker_) {
        const auto& stats = ticker_->get_stats();
        status.ticks_received = stats.ticks_received;
        status.active_subscriptions = ticker_->get_subscriptions().size();
    }
    
    if (aggregator_) {
        const auto& stats = aggregator_->get_stats();
        status.bars_completed = stats.bars_completed;
    }
    
    if (publisher_) {
        const auto& stats = publisher_->get_stats();
        status.publish_errors = stats.publish_errors;
        status.queue_size = publisher_->get_queue_size();
    }
    
    {
        std::lock_guard<std::mutex> lock(error_mutex_);
        status.last_error = last_error_;
    }
    
    return status;
}

bool MarketDataGateway::is_healthy() const {
    if (!running_) return false;
    
    // Check ticker connection
    if (ticker_ && !ticker_->is_connected()) {
        return false;
    }
    
    return true;
}

std::optional<Tick> MarketDataGateway::get_last_tick(uint32_t token) const {
    if (!ticker_) return std::nullopt;
    return ticker_->get_last_tick(token);
}

std::optional<OHLCVBar> MarketDataGateway::get_current_bar(uint32_t token, 
                                                          Timeframe tf) const {
    if (!aggregator_) return std::nullopt;
    return aggregator_->get_current_bar(token, tf);
}

void MarketDataGateway::on_shutdown(OnShutdownCallback callback) {
    on_shutdown_ = std::move(callback);
}

// =============================================================================
// INTERNAL HANDLERS
// =============================================================================

void MarketDataGateway::handle_ticks(const std::vector<Tick>& ticks) {
    // Process through aggregator
    aggregator_->process_ticks(ticks);
    
    // Publish to Redis
    if (publisher_ && publisher_->is_connected()) {
        for (const auto& tick : ticks) {
            publisher_->queue_tick(tick);
        }
    }
}

void MarketDataGateway::handle_bar_complete(const OHLCVBar& bar) {
    spdlog::debug("[Gateway] Bar complete: {} {} O={} H={} L={} C={} V={}", 
                 bar.instrument_token, bar.timeframe_seconds,
                 bar.open, bar.high, bar.low, bar.close, bar.volume);
    
    // Publish to Redis
    if (publisher_ && publisher_->is_connected()) {
        publisher_->queue_bar(bar);
    }
}

void MarketDataGateway::handle_connect() {
    spdlog::info("[Gateway] Ticker connected");
    
    // Resubscribe if we had previous subscriptions
    // (handled internally by KiteTicker)
}

void MarketDataGateway::handle_disconnect(int code, const std::string& reason) {
    spdlog::warn("[Gateway] Ticker disconnected: {} - {}", code, reason);
    
    std::lock_guard<std::mutex> lock(error_mutex_);
    last_error_ = "Ticker disconnected: " + reason;
}

void MarketDataGateway::handle_error(int code, const std::string& message) {
    spdlog::error("[Gateway] Ticker error: {} - {}", code, message);
    
    std::lock_guard<std::mutex> lock(error_mutex_);
    last_error_ = message;
}

void MarketDataGateway::health_check_loop() {
    while (running_) {
        std::this_thread::sleep_for(
            std::chrono::milliseconds(config_.health_check_interval_ms));
        
        if (!running_) break;
        
        // Log health status periodically
        auto status = get_status();
        spdlog::debug("[Gateway] Health: ticker={}, redis={}, ticks={}, bars={}", 
                     status.ticker_connected, status.redis_connected,
                     status.ticks_received, status.bars_completed);
    }
}

// =============================================================================
// FACTORY
// =============================================================================

std::unique_ptr<MarketDataGateway> create_gateway(const GatewayConfig& config) {
    return std::make_unique<MarketDataGateway>(config);
}

std::unique_ptr<MarketDataGateway> create_gateway_from_config(
    const std::string& config_path) {
    
    GatewayConfig config;
    
    // Parse config file (simplified)
    std::ifstream file(config_path);
    if (!file.is_open()) {
        throw std::runtime_error("Failed to open config: " + config_path);
    }
    
    std::string line;
    while (std::getline(file, line)) {
        if (line.empty() || line[0] == '#') continue;
        
        auto pos = line.find(':');
        if (pos == std::string::npos) continue;
        
        std::string key = line.substr(0, pos);
        std::string value = line.substr(pos + 1);
        
        // Trim
        auto trim = [](std::string& s) {
            s.erase(0, s.find_first_not_of(" \t\"'"));
            s.erase(s.find_last_not_of(" \t\"'") + 1);
        };
        
        trim(key);
        trim(value);
        
        if (key == "api_key") config.ticker_config.api_key = value;
        else if (key == "access_token") config.ticker_config.access_token = value;
        else if (key == "api_port") config.api_port = std::stoi(value);
        else if (key == "redis_host") config.publisher_config.redis_host = value;
        else if (key == "redis_port") config.publisher_config.redis_port = std::stoi(value);
        else if (key == "redis_password") config.publisher_config.redis_password = value;
    }
    
    return std::make_unique<MarketDataGateway>(config);
}

} // namespace mft::market_data


