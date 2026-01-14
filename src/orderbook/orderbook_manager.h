// =============================================================================
// MFT Trading System - Order Book Manager
// =============================================================================
// Manages multiple order books, subscribes to Redis Streams for updates,
// and provides centralized access to all order book data.
// =============================================================================

#pragma once

#include "orderbook.h"
#include "../database/redis_client.h"
#include "../utils/logger.h"
#include "../utils/thread_pool.h"

#include <unordered_map>
#include <shared_mutex>
#include <thread>
#include <atomic>
#include <vector>
#include <string>
#include <memory>
#include <functional>
#include <nlohmann/json.hpp>

namespace mft::orderbook {

// =============================================================================
// CONFIGURATION
// =============================================================================

struct OrderBookManagerConfig {
    // Redis configuration
    std::string redis_host = "redis-master";
    int redis_port = 6379;
    std::string redis_password;
    
    // Redis Sentinel (HA)
    bool use_sentinel = true;
    std::string sentinel_master_name = "mymaster";
    std::vector<std::pair<std::string, int>> sentinel_nodes;
    
    // Stream names
    std::string tick_stream = "mft:ticks";
    std::string depth_stream = "mft:depth";
    std::string oi_stream = "mft:oi";
    
    // Consumer configuration
    std::string consumer_group = "orderbook_service";
    std::string consumer_name = "consumer_1";
    
    // Processing configuration
    size_t batch_size = 100;            // Messages per batch
    int64_t block_timeout_ms = 100;     // Stream read timeout
    size_t worker_threads = 4;          // Update processing threads
    
    // VWAP window (nanoseconds)
    int64_t vwap_window_ns = 300'000'000'000LL;  // 5 minutes
    
    // Metrics
    bool enable_metrics = true;
    int64_t metrics_interval_ms = 5000; // Metrics logging interval
};

// =============================================================================
// ORDER BOOK MANAGER STATISTICS
// =============================================================================

struct alignas(CACHE_LINE_SIZE) ManagerStats {
    std::atomic<uint64_t> total_updates{0};
    std::atomic<uint64_t> tick_updates{0};
    std::atomic<uint64_t> depth_updates{0};
    std::atomic<uint64_t> oi_updates{0};
    std::atomic<uint64_t> parse_errors{0};
    std::atomic<uint64_t> process_errors{0};
    std::atomic<int64_t> last_update_ns{0};
    std::atomic<uint64_t> active_instruments{0};
    
    void reset() {
        total_updates.store(0, std::memory_order_relaxed);
        tick_updates.store(0, std::memory_order_relaxed);
        depth_updates.store(0, std::memory_order_relaxed);
        oi_updates.store(0, std::memory_order_relaxed);
        parse_errors.store(0, std::memory_order_relaxed);
        process_errors.store(0, std::memory_order_relaxed);
        last_update_ns.store(0, std::memory_order_relaxed);
    }
};

// =============================================================================
// ORDER BOOK MANAGER CLASS
// =============================================================================

class OrderBookManager {
public:
    // ==========================================================================
    // CONSTRUCTOR / DESTRUCTOR
    // ==========================================================================
    
    explicit OrderBookManager(const OrderBookManagerConfig& config = {})
        : config_(config)
    {
        LOG_INFO("OrderBookManager", "Initializing with {} worker threads", 
                 config_.worker_threads);
    }
    
    ~OrderBookManager() {
        stop();
    }
    
    // Non-copyable, non-movable
    OrderBookManager(const OrderBookManager&) = delete;
    OrderBookManager& operator=(const OrderBookManager&) = delete;
    
    // ==========================================================================
    // LIFECYCLE
    // ==========================================================================
    
    bool start() {
        if (running_.exchange(true)) {
            LOG_WARN("OrderBookManager", "Already running");
            return false;
        }
        
        LOG_INFO("OrderBookManager", "Starting Order Book Manager");
        
        // Initialize Redis connection
        if (!init_redis()) {
            running_.store(false);
            return false;
        }
        
        // Create consumer groups
        create_consumer_groups();
        
        // Start stream consumer threads
        for (size_t i = 0; i < config_.worker_threads; ++i) {
            consumer_threads_.emplace_back(&OrderBookManager::consumer_loop, this, i);
        }
        
        // Start metrics thread
        if (config_.enable_metrics) {
            metrics_thread_ = std::thread(&OrderBookManager::metrics_loop, this);
        }
        
        LOG_INFO("OrderBookManager", "Started successfully");
        return true;
    }
    
    void stop() {
        if (!running_.exchange(false)) {
            return;
        }
        
        LOG_INFO("OrderBookManager", "Stopping Order Book Manager");
        
        // Wake up blocked threads
        shutdown_cv_.notify_all();
        
        // Join consumer threads
        for (auto& thread : consumer_threads_) {
            if (thread.joinable()) {
                thread.join();
            }
        }
        consumer_threads_.clear();
        
        // Join metrics thread
        if (metrics_thread_.joinable()) {
            metrics_thread_.join();
        }
        
        LOG_INFO("OrderBookManager", "Stopped");
    }
    
    [[nodiscard]] bool is_running() const noexcept {
        return running_.load(std::memory_order_acquire);
    }
    
    // ==========================================================================
    // ORDER BOOK MANAGEMENT
    // ==========================================================================
    
    // Register an instrument for tracking
    bool register_instrument(uint32_t instrument_token, 
                            const std::string& symbol = "") {
        std::unique_lock lock(books_mutex_);
        
        if (books_.count(instrument_token)) {
            LOG_DEBUG("OrderBookManager", "Instrument {} already registered", 
                     instrument_token);
            return false;
        }
        
        auto book = std::make_unique<OrderBook>(
            instrument_token, symbol, config_.vwap_window_ns);
        
        books_[instrument_token] = std::move(book);
        stats_.active_instruments.fetch_add(1, std::memory_order_relaxed);
        
        LOG_INFO("OrderBookManager", "Registered instrument {} ({})", 
                instrument_token, symbol);
        return true;
    }
    
    // Register multiple instruments
    void register_instruments(const std::vector<std::pair<uint32_t, std::string>>& instruments) {
        std::unique_lock lock(books_mutex_);
        
        for (const auto& [token, symbol] : instruments) {
            if (!books_.count(token)) {
                auto book = std::make_unique<OrderBook>(
                    token, symbol, config_.vwap_window_ns);
                books_[token] = std::move(book);
                stats_.active_instruments.fetch_add(1, std::memory_order_relaxed);
            }
        }
        
        LOG_INFO("OrderBookManager", "Registered {} instruments", instruments.size());
    }
    
    // Unregister an instrument
    bool unregister_instrument(uint32_t instrument_token) {
        std::unique_lock lock(books_mutex_);
        
        auto it = books_.find(instrument_token);
        if (it == books_.end()) {
            return false;
        }
        
        books_.erase(it);
        stats_.active_instruments.fetch_sub(1, std::memory_order_relaxed);
        
        LOG_INFO("OrderBookManager", "Unregistered instrument {}", instrument_token);
        return true;
    }
    
    // Get order book for an instrument
    [[nodiscard]] OrderBook* get_book(uint32_t instrument_token) {
        std::shared_lock lock(books_mutex_);
        
        auto it = books_.find(instrument_token);
        if (it == books_.end()) {
            return nullptr;
        }
        return it->second.get();
    }
    
    [[nodiscard]] const OrderBook* get_book(uint32_t instrument_token) const {
        std::shared_lock lock(books_mutex_);
        
        auto it = books_.find(instrument_token);
        if (it == books_.end()) {
            return nullptr;
        }
        return it->second.get();
    }
    
    // Get all registered instrument tokens
    [[nodiscard]] std::vector<uint32_t> get_instruments() const {
        std::shared_lock lock(books_mutex_);
        
        std::vector<uint32_t> tokens;
        tokens.reserve(books_.size());
        for (const auto& [token, _] : books_) {
            tokens.push_back(token);
        }
        return tokens;
    }
    
    // ==========================================================================
    // SNAPSHOT ACCESS
    // ==========================================================================
    
    [[nodiscard]] std::optional<L2Snapshot> get_snapshot(uint32_t instrument_token) const {
        const auto* book = get_book(instrument_token);
        if (!book) return std::nullopt;
        return book->get_snapshot();
    }
    
    [[nodiscard]] std::optional<double> get_vwap(uint32_t instrument_token) const {
        const auto* book = get_book(instrument_token);
        if (!book) return std::nullopt;
        return book->get_vwap();
    }
    
    [[nodiscard]] std::optional<int64_t> get_open_interest(uint32_t instrument_token) const {
        const auto* book = get_book(instrument_token);
        if (!book) return std::nullopt;
        return book->get_open_interest();
    }
    
    [[nodiscard]] std::optional<double> get_spread(uint32_t instrument_token) const {
        const auto* book = get_book(instrument_token);
        if (!book) return std::nullopt;
        return book->get_spread();
    }
    
    [[nodiscard]] std::optional<double> get_imbalance(uint32_t instrument_token) const {
        const auto* book = get_book(instrument_token);
        if (!book) return std::nullopt;
        return book->get_imbalance();
    }
    
    // ==========================================================================
    // MANUAL UPDATE (For testing or external feeds)
    // ==========================================================================
    
    bool apply_update(const OrderBookUpdate& update) {
        auto* book = get_book(update.instrument_token);
        if (!book) {
            // Auto-register if not exists
            if (!register_instrument(update.instrument_token)) {
                book = get_book(update.instrument_token);
            }
        }
        
        if (book) {
            stats_.total_updates.fetch_add(1, std::memory_order_relaxed);
            stats_.last_update_ns.store(update.timestamp_ns, std::memory_order_relaxed);
            return book->apply_update(update);
        }
        return false;
    }
    
    // ==========================================================================
    // STATISTICS
    // ==========================================================================
    
    [[nodiscard]] const ManagerStats& get_stats() const noexcept {
        return stats_;
    }
    
    [[nodiscard]] nlohmann::json get_stats_json() const {
        nlohmann::json j;
        j["total_updates"] = stats_.total_updates.load(std::memory_order_relaxed);
        j["tick_updates"] = stats_.tick_updates.load(std::memory_order_relaxed);
        j["depth_updates"] = stats_.depth_updates.load(std::memory_order_relaxed);
        j["oi_updates"] = stats_.oi_updates.load(std::memory_order_relaxed);
        j["parse_errors"] = stats_.parse_errors.load(std::memory_order_relaxed);
        j["process_errors"] = stats_.process_errors.load(std::memory_order_relaxed);
        j["active_instruments"] = stats_.active_instruments.load(std::memory_order_relaxed);
        j["last_update_ns"] = stats_.last_update_ns.load(std::memory_order_relaxed);
        j["is_running"] = running_.load(std::memory_order_relaxed);
        return j;
    }
    
private:
    // ==========================================================================
    // REDIS INITIALIZATION
    // ==========================================================================
    
    bool init_redis() {
        try {
            database::RedisConfig redis_config;
            redis_config.host = config_.redis_host;
            redis_config.port = config_.redis_port;
            redis_config.password = config_.redis_password;
            redis_config.use_sentinel = config_.use_sentinel;
            redis_config.sentinel_master = config_.sentinel_master_name;
            
            for (const auto& [host, port] : config_.sentinel_nodes) {
                redis_config.sentinel_nodes.push_back({host, port});
            }
            
            redis_client_ = std::make_unique<database::RedisClient>(redis_config);
            
            if (!redis_client_->connect()) {
                LOG_ERROR("OrderBookManager", "Failed to connect to Redis");
                return false;
            }
            
            LOG_INFO("OrderBookManager", "Connected to Redis");
            return true;
            
        } catch (const std::exception& e) {
            LOG_ERROR("OrderBookManager", "Redis initialization error: {}", e.what());
            return false;
        }
    }
    
    void create_consumer_groups() {
        // Create consumer groups for each stream
        std::vector<std::string> streams = {
            config_.tick_stream,
            config_.depth_stream,
            config_.oi_stream
        };
        
        for (const auto& stream : streams) {
            try {
                // XGROUP CREATE stream group $ MKSTREAM
                redis_client_->execute("XGROUP", "CREATE", stream, 
                                       config_.consumer_group, "$", "MKSTREAM");
                LOG_DEBUG("OrderBookManager", "Created consumer group for {}", stream);
            } catch (const std::exception& e) {
                // Group may already exist, ignore
                LOG_DEBUG("OrderBookManager", "Consumer group for {} may already exist", 
                         stream);
            }
        }
    }
    
    // ==========================================================================
    // CONSUMER LOOP
    // ==========================================================================
    
    void consumer_loop(size_t worker_id) {
        LOG_INFO("OrderBookManager", "Consumer worker {} started", worker_id);
        
        const std::string consumer_name = config_.consumer_name + "_" + 
                                          std::to_string(worker_id);
        
        while (running_.load(std::memory_order_acquire)) {
            try {
                process_stream_batch(consumer_name);
            } catch (const std::exception& e) {
                LOG_ERROR("OrderBookManager", "Worker {} error: {}", worker_id, e.what());
                stats_.process_errors.fetch_add(1, std::memory_order_relaxed);
                
                // Brief sleep on error to avoid tight loop
                std::this_thread::sleep_for(std::chrono::milliseconds(100));
            }
        }
        
        LOG_INFO("OrderBookManager", "Consumer worker {} stopped", worker_id);
    }
    
    void process_stream_batch(const std::string& consumer_name) {
        // Read from multiple streams
        auto result = redis_client_->xread_group(
            config_.consumer_group,
            consumer_name,
            {{config_.tick_stream, ">"}, 
             {config_.depth_stream, ">"},
             {config_.oi_stream, ">"}},
            config_.batch_size,
            config_.block_timeout_ms
        );
        
        if (!result.has_value() || result->empty()) {
            return;
        }
        
        // Process each stream's messages
        for (const auto& [stream_name, messages] : *result) {
            for (const auto& [msg_id, fields] : messages) {
                process_message(stream_name, msg_id, fields);
                
                // ACK the message
                redis_client_->xack(stream_name, config_.consumer_group, msg_id);
            }
        }
    }
    
    void process_message(const std::string& stream_name,
                        const std::string& msg_id,
                        const std::unordered_map<std::string, std::string>& fields) {
        try {
            if (stream_name == config_.tick_stream) {
                process_tick_message(fields);
                stats_.tick_updates.fetch_add(1, std::memory_order_relaxed);
            } else if (stream_name == config_.depth_stream) {
                process_depth_message(fields);
                stats_.depth_updates.fetch_add(1, std::memory_order_relaxed);
            } else if (stream_name == config_.oi_stream) {
                process_oi_message(fields);
                stats_.oi_updates.fetch_add(1, std::memory_order_relaxed);
            }
            
            stats_.total_updates.fetch_add(1, std::memory_order_relaxed);
            
        } catch (const std::exception& e) {
            LOG_WARN("OrderBookManager", "Failed to parse message from {}: {}", 
                    stream_name, e.what());
            stats_.parse_errors.fetch_add(1, std::memory_order_relaxed);
        }
    }
    
    void process_tick_message(const std::unordered_map<std::string, std::string>& fields) {
        // Parse tick message
        OrderBookUpdate update;
        update.type = UpdateType::TRADE;
        
        if (auto it = fields.find("instrument_token"); it != fields.end()) {
            update.instrument_token = static_cast<uint32_t>(std::stoul(it->second));
        }
        if (auto it = fields.find("last_price"); it != fields.end()) {
            update.trade_price = std::stod(it->second);
        }
        if (auto it = fields.find("last_quantity"); it != fields.end()) {
            update.trade_quantity = std::stoll(it->second);
        }
        if (auto it = fields.find("timestamp"); it != fields.end()) {
            update.timestamp_ns = std::stoll(it->second);
        }
        if (auto it = fields.find("is_buy"); it != fields.end()) {
            update.is_buy = (it->second == "true" || it->second == "1");
        }
        
        stats_.last_update_ns.store(update.timestamp_ns, std::memory_order_relaxed);
        
        // Apply update
        apply_update_internal(update);
    }
    
    void process_depth_message(const std::unordered_map<std::string, std::string>& fields) {
        OrderBookUpdate update;
        update.type = UpdateType::SNAPSHOT;
        
        if (auto it = fields.find("instrument_token"); it != fields.end()) {
            update.instrument_token = static_cast<uint32_t>(std::stoul(it->second));
        }
        if (auto it = fields.find("timestamp"); it != fields.end()) {
            update.timestamp_ns = std::stoll(it->second);
        }
        if (auto it = fields.find("sequence"); it != fields.end()) {
            update.sequence_number = std::stoull(it->second);
        }
        
        // Parse bid levels
        for (size_t i = 0; i < L2_DEPTH; ++i) {
            std::string prefix = "bid" + std::to_string(i) + "_";
            if (auto it = fields.find(prefix + "price"); it != fields.end()) {
                update.bids[i].price = std::stod(it->second);
            }
            if (auto it = fields.find(prefix + "qty"); it != fields.end()) {
                update.bids[i].quantity = std::stoll(it->second);
            }
            if (auto it = fields.find(prefix + "orders"); it != fields.end()) {
                update.bids[i].order_count = std::stoi(it->second);
            }
        }
        
        // Parse ask levels
        for (size_t i = 0; i < L2_DEPTH; ++i) {
            std::string prefix = "ask" + std::to_string(i) + "_";
            if (auto it = fields.find(prefix + "price"); it != fields.end()) {
                update.asks[i].price = std::stod(it->second);
            }
            if (auto it = fields.find(prefix + "qty"); it != fields.end()) {
                update.asks[i].quantity = std::stoll(it->second);
            }
            if (auto it = fields.find(prefix + "orders"); it != fields.end()) {
                update.asks[i].order_count = std::stoi(it->second);
            }
        }
        
        stats_.last_update_ns.store(update.timestamp_ns, std::memory_order_relaxed);
        
        // Apply update
        apply_update_internal(update);
    }
    
    void process_oi_message(const std::unordered_map<std::string, std::string>& fields) {
        OrderBookUpdate update;
        update.type = UpdateType::OI_UPDATE;
        
        if (auto it = fields.find("instrument_token"); it != fields.end()) {
            update.instrument_token = static_cast<uint32_t>(std::stoul(it->second));
        }
        if (auto it = fields.find("oi"); it != fields.end()) {
            update.open_interest = std::stoll(it->second);
        }
        if (auto it = fields.find("timestamp"); it != fields.end()) {
            update.timestamp_ns = std::stoll(it->second);
        }
        
        stats_.last_update_ns.store(update.timestamp_ns, std::memory_order_relaxed);
        
        // Apply update
        apply_update_internal(update);
    }
    
    void apply_update_internal(const OrderBookUpdate& update) {
        std::shared_lock lock(books_mutex_);
        
        auto it = books_.find(update.instrument_token);
        if (it != books_.end()) {
            it->second->apply_update(update);
        }
        // Silently ignore updates for unregistered instruments
    }
    
    // ==========================================================================
    // METRICS LOOP
    // ==========================================================================
    
    void metrics_loop() {
        LOG_INFO("OrderBookManager", "Metrics thread started");
        
        while (running_.load(std::memory_order_acquire)) {
            std::unique_lock lock(shutdown_mutex_);
            shutdown_cv_.wait_for(lock, 
                std::chrono::milliseconds(config_.metrics_interval_ms),
                [this] { return !running_.load(std::memory_order_acquire); });
            
            if (!running_.load(std::memory_order_acquire)) break;
            
            // Log statistics
            LOG_INFO("OrderBookManager", 
                "Stats: updates={}, ticks={}, depth={}, oi={}, errors={}, instruments={}",
                stats_.total_updates.load(std::memory_order_relaxed),
                stats_.tick_updates.load(std::memory_order_relaxed),
                stats_.depth_updates.load(std::memory_order_relaxed),
                stats_.oi_updates.load(std::memory_order_relaxed),
                stats_.parse_errors.load(std::memory_order_relaxed),
                stats_.active_instruments.load(std::memory_order_relaxed));
        }
        
        LOG_INFO("OrderBookManager", "Metrics thread stopped");
    }
    
    // ==========================================================================
    // MEMBER VARIABLES
    // ==========================================================================
    
    // Configuration
    OrderBookManagerConfig config_;
    
    // State
    std::atomic<bool> running_{false};
    
    // Order books
    mutable std::shared_mutex books_mutex_;
    std::unordered_map<uint32_t, std::unique_ptr<OrderBook>> books_;
    
    // Redis client
    std::unique_ptr<database::RedisClient> redis_client_;
    
    // Threads
    std::vector<std::thread> consumer_threads_;
    std::thread metrics_thread_;
    
    // Shutdown coordination
    std::mutex shutdown_mutex_;
    std::condition_variable shutdown_cv_;
    
    // Statistics
    ManagerStats stats_;
};

} // namespace mft::orderbook

