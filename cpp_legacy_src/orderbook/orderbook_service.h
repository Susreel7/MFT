// =============================================================================
// MFT Trading System - Order Book Service
// =============================================================================
// REST API service for accessing order book data. Provides endpoints for
// retrieving order book snapshots, VWAP, OI, spread, and imbalance metrics.
// =============================================================================

#pragma once

#include "orderbook_manager.h"
#include "../utils/logger.h"
#include "../utils/time_utils.h"
#include "../core/config_manager.h"

#include <httplib.h>
#include <nlohmann/json.hpp>
#include <thread>
#include <atomic>
#include <memory>
#include <string>
#include <chrono>

namespace mft::orderbook {

// =============================================================================
// SERVICE CONFIGURATION
// =============================================================================

struct OrderBookServiceConfig {
    // HTTP Server
    std::string host = "0.0.0.0";
    int port = 8002;
    size_t thread_pool_size = 4;
    
    // Timeouts
    int read_timeout_sec = 5;
    int write_timeout_sec = 10;
    int idle_timeout_sec = 120;
    
    // Rate limiting
    bool enable_rate_limiting = true;
    int max_requests_per_second = 1000;
    
    // CORS
    bool enable_cors = true;
    std::string allowed_origins = "*";
    
    // Compression
    bool enable_compression = true;
    
    // Order Book Manager config
    OrderBookManagerConfig manager_config;
};

// =============================================================================
// ORDER BOOK SERVICE CLASS
// =============================================================================

class OrderBookService {
public:
    // ==========================================================================
    // CONSTRUCTOR / DESTRUCTOR
    // ==========================================================================
    
    explicit OrderBookService(const OrderBookServiceConfig& config = {})
        : config_(config)
        , manager_(config.manager_config)
    {
        LOG_INFO("OrderBookService", "Initializing on port {}", config_.port);
        setup_routes();
    }
    
    ~OrderBookService() {
        stop();
    }
    
    // Non-copyable, non-movable
    OrderBookService(const OrderBookService&) = delete;
    OrderBookService& operator=(const OrderBookService&) = delete;
    
    // ==========================================================================
    // LIFECYCLE
    // ==========================================================================
    
    bool start() {
        if (running_.exchange(true)) {
            LOG_WARN("OrderBookService", "Already running");
            return false;
        }
        
        LOG_INFO("OrderBookService", "Starting Order Book Service");
        
        // Start the order book manager
        if (!manager_.start()) {
            LOG_ERROR("OrderBookService", "Failed to start order book manager");
            running_.store(false);
            return false;
        }
        
        // Configure server
        configure_server();
        
        // Start HTTP server in background thread
        server_thread_ = std::thread([this] {
            LOG_INFO("OrderBookService", "HTTP server listening on {}:{}", 
                    config_.host, config_.port);
            server_.listen(config_.host, config_.port);
        });
        
        // Wait for server to start
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
        
        if (!server_.is_running()) {
            LOG_ERROR("OrderBookService", "Failed to start HTTP server");
            running_.store(false);
            return false;
        }
        
        LOG_INFO("OrderBookService", "Started successfully on port {}", config_.port);
        return true;
    }
    
    void stop() {
        if (!running_.exchange(false)) {
            return;
        }
        
        LOG_INFO("OrderBookService", "Stopping Order Book Service");
        
        // Stop HTTP server
        server_.stop();
        
        if (server_thread_.joinable()) {
            server_thread_.join();
        }
        
        // Stop order book manager
        manager_.stop();
        
        LOG_INFO("OrderBookService", "Stopped");
    }
    
    [[nodiscard]] bool is_running() const noexcept {
        return running_.load(std::memory_order_acquire);
    }
    
    // ==========================================================================
    // ORDER BOOK MANAGER ACCESS
    // ==========================================================================
    
    [[nodiscard]] OrderBookManager& manager() { return manager_; }
    [[nodiscard]] const OrderBookManager& manager() const { return manager_; }
    
private:
    // ==========================================================================
    // SERVER CONFIGURATION
    // ==========================================================================
    
    void configure_server() {
        // Thread pool
        server_.new_task_queue = [this] {
            return new httplib::ThreadPool(config_.thread_pool_size);
        };
        
        // Timeouts
        server_.set_read_timeout(config_.read_timeout_sec, 0);
        server_.set_write_timeout(config_.write_timeout_sec, 0);
        server_.set_idle_interval(config_.idle_timeout_sec, 0);
        
        // Error handlers
        server_.set_error_handler([](const httplib::Request&, httplib::Response& res) {
            nlohmann::json error;
            error["status"] = "error";
            error["code"] = res.status;
            error["message"] = "Request failed";
            res.set_content(error.dump(), "application/json");
        });
        
        server_.set_exception_handler([](const httplib::Request&, httplib::Response& res,
                                         std::exception_ptr ep) {
            nlohmann::json error;
            error["status"] = "error";
            error["code"] = 500;
            try {
                std::rethrow_exception(ep);
            } catch (const std::exception& e) {
                error["message"] = e.what();
            } catch (...) {
                error["message"] = "Unknown error";
            }
            res.status = 500;
            res.set_content(error.dump(), "application/json");
        });
        
        // Pre-routing handler for logging and rate limiting
        server_.set_pre_routing_handler([this](const httplib::Request& req,
                                               httplib::Response& res) {
            // Log request
            LOG_DEBUG("OrderBookService", "{} {} from {}", 
                     req.method, req.path, req.remote_addr);
            
            // Add CORS headers if enabled
            if (config_.enable_cors) {
                res.set_header("Access-Control-Allow-Origin", config_.allowed_origins);
                res.set_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
                res.set_header("Access-Control-Allow-Headers", "Content-Type, Authorization");
            }
            
            // Add common headers
            res.set_header("X-Service", "mft-orderbook");
            res.set_header("X-Timestamp", std::to_string(
                std::chrono::duration_cast<std::chrono::milliseconds>(
                    std::chrono::system_clock::now().time_since_epoch()).count()));
            
            return httplib::Server::HandlerResponse::Unhandled;
        });
    }
    
    // ==========================================================================
    // ROUTE SETUP
    // ==========================================================================
    
    void setup_routes() {
        // OPTIONS handler for CORS preflight
        server_.Options(".*", [](const httplib::Request&, httplib::Response& res) {
            res.status = 204;
        });
        
        // Health check
        server_.Get("/health", [this](const httplib::Request&, httplib::Response& res) {
            handle_health(res);
        });
        
        // Ready check
        server_.Get("/ready", [this](const httplib::Request&, httplib::Response& res) {
            handle_ready(res);
        });
        
        // Metrics
        server_.Get("/metrics", [this](const httplib::Request&, httplib::Response& res) {
            handle_metrics(res);
        });
        
        // Order book endpoints
        server_.Get(R"(/book/(\d+))", [this](const httplib::Request& req, 
                                              httplib::Response& res) {
            handle_get_book(req, res);
        });
        
        server_.Get(R"(/vwap/(\d+))", [this](const httplib::Request& req, 
                                              httplib::Response& res) {
            handle_get_vwap(req, res);
        });
        
        server_.Get(R"(/oi/(\d+))", [this](const httplib::Request& req, 
                                           httplib::Response& res) {
            handle_get_oi(req, res);
        });
        
        server_.Get(R"(/spread/(\d+))", [this](const httplib::Request& req, 
                                                httplib::Response& res) {
            handle_get_spread(req, res);
        });
        
        server_.Get(R"(/imbalance/(\d+))", [this](const httplib::Request& req, 
                                                   httplib::Response& res) {
            handle_get_imbalance(req, res);
        });
        
        // Bulk endpoints
        server_.Get("/books", [this](const httplib::Request& req, 
                                     httplib::Response& res) {
            handle_get_all_books(req, res);
        });
        
        server_.Get("/instruments", [this](const httplib::Request&, 
                                           httplib::Response& res) {
            handle_get_instruments(res);
        });
        
        // Management endpoints
        server_.Post("/instrument", [this](const httplib::Request& req, 
                                           httplib::Response& res) {
            handle_register_instrument(req, res);
        });
        
        server_.Delete(R"(/instrument/(\d+))", [this](const httplib::Request& req, 
                                                       httplib::Response& res) {
            handle_unregister_instrument(req, res);
        });
        
        // Statistics
        server_.Get("/stats", [this](const httplib::Request&, httplib::Response& res) {
            handle_stats(res);
        });
        
        // Latency statistics for specific instrument
        server_.Get(R"(/latency/(\d+))", [this](const httplib::Request& req, 
                                                 httplib::Response& res) {
            handle_get_latency(req, res);
        });
    }
    
    // ==========================================================================
    // HANDLER IMPLEMENTATIONS
    // ==========================================================================
    
    void handle_health(httplib::Response& res) {
        nlohmann::json j;
        j["status"] = "healthy";
        j["service"] = "orderbook";
        j["timestamp"] = utils::TimeUtils::now_ns();
        j["uptime_ms"] = get_uptime_ms();
        
        res.status = 200;
        res.set_content(j.dump(), "application/json");
    }
    
    void handle_ready(httplib::Response& res) {
        bool is_ready = running_.load() && manager_.is_running();
        
        nlohmann::json j;
        j["ready"] = is_ready;
        j["manager_running"] = manager_.is_running();
        j["active_instruments"] = manager_.get_stats().active_instruments.load();
        
        res.status = is_ready ? 200 : 503;
        res.set_content(j.dump(), "application/json");
    }
    
    void handle_metrics(httplib::Response& res) {
        // Prometheus-compatible metrics format
        std::ostringstream oss;
        const auto& stats = manager_.get_stats();
        
        oss << "# HELP orderbook_updates_total Total number of order book updates\n";
        oss << "# TYPE orderbook_updates_total counter\n";
        oss << "orderbook_updates_total " << stats.total_updates.load() << "\n";
        
        oss << "# HELP orderbook_tick_updates_total Total tick updates\n";
        oss << "# TYPE orderbook_tick_updates_total counter\n";
        oss << "orderbook_tick_updates_total " << stats.tick_updates.load() << "\n";
        
        oss << "# HELP orderbook_depth_updates_total Total depth updates\n";
        oss << "# TYPE orderbook_depth_updates_total counter\n";
        oss << "orderbook_depth_updates_total " << stats.depth_updates.load() << "\n";
        
        oss << "# HELP orderbook_oi_updates_total Total OI updates\n";
        oss << "# TYPE orderbook_oi_updates_total counter\n";
        oss << "orderbook_oi_updates_total " << stats.oi_updates.load() << "\n";
        
        oss << "# HELP orderbook_parse_errors_total Total parse errors\n";
        oss << "# TYPE orderbook_parse_errors_total counter\n";
        oss << "orderbook_parse_errors_total " << stats.parse_errors.load() << "\n";
        
        oss << "# HELP orderbook_active_instruments Number of active instruments\n";
        oss << "# TYPE orderbook_active_instruments gauge\n";
        oss << "orderbook_active_instruments " << stats.active_instruments.load() << "\n";
        
        res.status = 200;
        res.set_content(oss.str(), "text/plain; version=0.0.4");
    }
    
    void handle_get_book(const httplib::Request& req, httplib::Response& res) {
        uint32_t instrument_token = parse_instrument_token(req);
        if (instrument_token == 0) {
            send_error(res, 400, "Invalid instrument token");
            return;
        }
        
        auto snapshot = manager_.get_snapshot(instrument_token);
        if (!snapshot) {
            send_error(res, 404, "Instrument not found");
            return;
        }
        
        res.status = 200;
        res.set_content(snapshot_to_json(*snapshot).dump(), "application/json");
    }
    
    void handle_get_vwap(const httplib::Request& req, httplib::Response& res) {
        uint32_t instrument_token = parse_instrument_token(req);
        if (instrument_token == 0) {
            send_error(res, 400, "Invalid instrument token");
            return;
        }
        
        const auto* book = manager_.get_book(instrument_token);
        if (!book) {
            send_error(res, 404, "Instrument not found");
            return;
        }
        
        auto vwap_data = book->get_vwap_data();
        
        nlohmann::json j;
        j["instrument_token"] = instrument_token;
        j["vwap"] = vwap_data.vwap;
        j["volume"] = vwap_data.cumulative_volume;
        j["trade_count"] = vwap_data.trade_count;
        j["last_update_ns"] = vwap_data.last_update_ns;
        
        res.status = 200;
        res.set_content(j.dump(), "application/json");
    }
    
    void handle_get_oi(const httplib::Request& req, httplib::Response& res) {
        uint32_t instrument_token = parse_instrument_token(req);
        if (instrument_token == 0) {
            send_error(res, 400, "Invalid instrument token");
            return;
        }
        
        const auto* book = manager_.get_book(instrument_token);
        if (!book) {
            send_error(res, 404, "Instrument not found");
            return;
        }
        
        auto oi_data = book->get_oi_data();
        
        nlohmann::json j;
        j["instrument_token"] = instrument_token;
        j["open_interest"] = oi_data.current_oi;
        j["previous_oi"] = oi_data.previous_oi;
        j["change"] = oi_data.change();
        j["day_change"] = oi_data.day_change;
        j["day_change_pct"] = oi_data.day_change_pct;
        j["day_high_oi"] = oi_data.day_high_oi;
        j["day_low_oi"] = oi_data.day_low_oi;
        j["last_update_ns"] = oi_data.last_update_ns;
        
        res.status = 200;
        res.set_content(j.dump(), "application/json");
    }
    
    void handle_get_spread(const httplib::Request& req, httplib::Response& res) {
        uint32_t instrument_token = parse_instrument_token(req);
        if (instrument_token == 0) {
            send_error(res, 400, "Invalid instrument token");
            return;
        }
        
        auto snapshot = manager_.get_snapshot(instrument_token);
        if (!snapshot) {
            send_error(res, 404, "Instrument not found");
            return;
        }
        
        nlohmann::json j;
        j["instrument_token"] = instrument_token;
        j["best_bid"] = snapshot->best_bid;
        j["best_ask"] = snapshot->best_ask;
        j["spread"] = snapshot->spread;
        j["spread_bps"] = snapshot->spread_bps;
        j["mid_price"] = snapshot->mid_price;
        j["is_crossed"] = snapshot->is_crossed();
        j["is_locked"] = snapshot->is_locked();
        j["timestamp_ns"] = snapshot->timestamp_ns;
        
        res.status = 200;
        res.set_content(j.dump(), "application/json");
    }
    
    void handle_get_imbalance(const httplib::Request& req, httplib::Response& res) {
        uint32_t instrument_token = parse_instrument_token(req);
        if (instrument_token == 0) {
            send_error(res, 400, "Invalid instrument token");
            return;
        }
        
        const auto* book = manager_.get_book(instrument_token);
        if (!book) {
            send_error(res, 404, "Instrument not found");
            return;
        }
        
        auto snapshot = book->get_snapshot();
        auto order_flow = book->get_order_flow_data();
        
        nlohmann::json j;
        j["instrument_token"] = instrument_token;
        
        // Book imbalance
        j["book_imbalance"] = snapshot.imbalance();
        j["tob_imbalance"] = snapshot.tob_imbalance();
        j["total_bid_qty"] = snapshot.total_bid_qty;
        j["total_ask_qty"] = snapshot.total_ask_qty;
        
        // Order flow imbalance
        j["volume_delta"] = order_flow.volume_delta;
        j["trade_delta"] = order_flow.trade_delta;
        j["aggressor_ratio"] = order_flow.aggressor_ratio;
        j["ema_imbalance"] = order_flow.ema_imbalance;
        j["buy_volume"] = order_flow.buy_volume;
        j["sell_volume"] = order_flow.sell_volume;
        j["buy_trades"] = order_flow.buy_trades;
        j["sell_trades"] = order_flow.sell_trades;
        
        j["timestamp_ns"] = snapshot.timestamp_ns;
        
        res.status = 200;
        res.set_content(j.dump(), "application/json");
    }
    
    void handle_get_all_books(const httplib::Request& req, httplib::Response& res) {
        auto instruments = manager_.get_instruments();
        
        nlohmann::json j = nlohmann::json::array();
        
        for (uint32_t token : instruments) {
            auto snapshot = manager_.get_snapshot(token);
            if (snapshot) {
                j.push_back(snapshot_to_json(*snapshot));
            }
        }
        
        res.status = 200;
        res.set_content(j.dump(), "application/json");
    }
    
    void handle_get_instruments(httplib::Response& res) {
        auto instruments = manager_.get_instruments();
        
        nlohmann::json j;
        j["count"] = instruments.size();
        j["instruments"] = instruments;
        
        res.status = 200;
        res.set_content(j.dump(), "application/json");
    }
    
    void handle_register_instrument(const httplib::Request& req, httplib::Response& res) {
        try {
            auto body = nlohmann::json::parse(req.body);
            
            uint32_t instrument_token = body.value("instrument_token", 0u);
            std::string symbol = body.value("symbol", "");
            
            if (instrument_token == 0) {
                send_error(res, 400, "instrument_token is required");
                return;
            }
            
            bool success = manager_.register_instrument(instrument_token, symbol);
            
            nlohmann::json j;
            j["success"] = success;
            j["instrument_token"] = instrument_token;
            j["symbol"] = symbol;
            
            res.status = success ? 201 : 200;
            res.set_content(j.dump(), "application/json");
            
        } catch (const std::exception& e) {
            send_error(res, 400, std::string("Invalid request: ") + e.what());
        }
    }
    
    void handle_unregister_instrument(const httplib::Request& req, httplib::Response& res) {
        uint32_t instrument_token = parse_instrument_token(req);
        if (instrument_token == 0) {
            send_error(res, 400, "Invalid instrument token");
            return;
        }
        
        bool success = manager_.unregister_instrument(instrument_token);
        
        nlohmann::json j;
        j["success"] = success;
        j["instrument_token"] = instrument_token;
        
        res.status = success ? 200 : 404;
        res.set_content(j.dump(), "application/json");
    }
    
    void handle_stats(httplib::Response& res) {
        nlohmann::json j = manager_.get_stats_json();
        j["service"] = "orderbook";
        j["uptime_ms"] = get_uptime_ms();
        
        res.status = 200;
        res.set_content(j.dump(), "application/json");
    }
    
    void handle_get_latency(const httplib::Request& req, httplib::Response& res) {
        uint32_t instrument_token = parse_instrument_token(req);
        if (instrument_token == 0) {
            send_error(res, 400, "Invalid instrument token");
            return;
        }
        
        const auto* book = manager_.get_book(instrument_token);
        if (!book) {
            send_error(res, 404, "Instrument not found");
            return;
        }
        
        const auto& tracker = book->get_latency_tracker();
        
        nlohmann::json j;
        j["instrument_token"] = instrument_token;
        j["total_count"] = tracker.total_count.load();
        j["avg_latency_us"] = tracker.avg_latency_us();
        j["min_latency_ns"] = tracker.min_latency_ns.load();
        j["max_latency_ns"] = tracker.max_latency_ns.load();
        
        // Histogram
        j["histogram"]["0_1us"] = tracker.count_0_1us.load();
        j["histogram"]["1_10us"] = tracker.count_1_10us.load();
        j["histogram"]["10_100us"] = tracker.count_10_100us.load();
        j["histogram"]["100_1000us"] = tracker.count_100_1000us.load();
        j["histogram"]["above_1ms"] = tracker.count_above_1ms.load();
        
        res.status = 200;
        res.set_content(j.dump(), "application/json");
    }
    
    // ==========================================================================
    // HELPER METHODS
    // ==========================================================================
    
    uint32_t parse_instrument_token(const httplib::Request& req) {
        if (req.matches.size() < 2) return 0;
        try {
            return static_cast<uint32_t>(std::stoul(req.matches[1]));
        } catch (...) {
            return 0;
        }
    }
    
    void send_error(httplib::Response& res, int status, const std::string& message) {
        nlohmann::json j;
        j["status"] = "error";
        j["code"] = status;
        j["message"] = message;
        j["timestamp"] = utils::TimeUtils::now_ns();
        
        res.status = status;
        res.set_content(j.dump(), "application/json");
    }
    
    nlohmann::json snapshot_to_json(const L2Snapshot& snapshot) {
        nlohmann::json j;
        
        j["instrument_token"] = snapshot.instrument_token;
        j["sequence_number"] = snapshot.sequence_number;
        j["timestamp_ns"] = snapshot.timestamp_ns;
        j["exchange_timestamp_ns"] = snapshot.exchange_timestamp_ns;
        
        // Summary
        j["best_bid"] = snapshot.best_bid;
        j["best_ask"] = snapshot.best_ask;
        j["mid_price"] = snapshot.mid_price;
        j["spread"] = snapshot.spread;
        j["spread_bps"] = snapshot.spread_bps;
        j["imbalance"] = snapshot.imbalance();
        
        // Bid levels
        j["bids"] = nlohmann::json::array();
        for (const auto& level : snapshot.bids) {
            if (level.is_valid()) {
                j["bids"].push_back({
                    {"price", level.price},
                    {"quantity", level.quantity},
                    {"order_count", level.order_count}
                });
            }
        }
        
        // Ask levels
        j["asks"] = nlohmann::json::array();
        for (const auto& level : snapshot.asks) {
            if (level.is_valid()) {
                j["asks"].push_back({
                    {"price", level.price},
                    {"quantity", level.quantity},
                    {"order_count", level.order_count}
                });
            }
        }
        
        j["total_bid_qty"] = snapshot.total_bid_qty;
        j["total_ask_qty"] = snapshot.total_ask_qty;
        
        return j;
    }
    
    int64_t get_uptime_ms() const {
        return std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::steady_clock::now() - start_time_).count();
    }
    
    // ==========================================================================
    // MEMBER VARIABLES
    // ==========================================================================
    
    // Configuration
    OrderBookServiceConfig config_;
    
    // State
    std::atomic<bool> running_{false};
    std::chrono::steady_clock::time_point start_time_{std::chrono::steady_clock::now()};
    
    // Components
    OrderBookManager manager_;
    httplib::Server server_;
    std::thread server_thread_;
};

} // namespace mft::orderbook

