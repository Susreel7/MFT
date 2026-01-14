// =============================================================================
// MFT Trading System - Data Publisher Implementation
// =============================================================================

#include "data_publisher.h"

#include <hiredis/hiredis.h>
#include <spdlog/spdlog.h>
#include <sstream>
#include <iomanip>
#include <chrono>

namespace mft::market_data {

DataPublisher::DataPublisher(const DataPublisherConfig& config)
    : config_(config)
{
    spdlog::info("[DataPublisher] Initialized for {}:{}", 
                config_.redis_host, config_.redis_port);
}

DataPublisher::~DataPublisher() {
    stop_worker();
    disconnect();
}

// =============================================================================
// CONNECTION
// =============================================================================

bool DataPublisher::connect() {
    std::lock_guard<std::mutex> lock(redis_mutex_);
    
    if (redis_ctx_ != nullptr) {
        redisFree(redis_ctx_);
        redis_ctx_ = nullptr;
    }
    
    spdlog::info("[DataPublisher] Connecting to Redis {}:{}", 
                config_.redis_host, config_.redis_port);
    
    // Create connection with timeout
    struct timeval timeout = {5, 0};  // 5 seconds
    redis_ctx_ = redisConnectWithTimeout(
        config_.redis_host.c_str(), 
        config_.redis_port, 
        timeout);
    
    if (redis_ctx_ == nullptr || redis_ctx_->err) {
        if (redis_ctx_) {
            spdlog::error("[DataPublisher] Connection error: {}", redis_ctx_->errstr);
            redisFree(redis_ctx_);
            redis_ctx_ = nullptr;
        } else {
            spdlog::error("[DataPublisher] Connection error: can't allocate context");
        }
        connected_ = false;
        return false;
    }
    
    // Authenticate if password provided
    if (!config_.redis_password.empty()) {
        redisReply* reply = static_cast<redisReply*>(
            redisCommand(redis_ctx_, "AUTH %s", config_.redis_password.c_str()));
        
        if (reply == nullptr || reply->type == REDIS_REPLY_ERROR) {
            spdlog::error("[DataPublisher] Authentication failed");
            if (reply) freeReplyObject(reply);
            redisFree(redis_ctx_);
            redis_ctx_ = nullptr;
            connected_ = false;
            return false;
        }
        freeReplyObject(reply);
    }
    
    // Select database
    if (config_.redis_db != 0) {
        redisReply* reply = static_cast<redisReply*>(
            redisCommand(redis_ctx_, "SELECT %d", config_.redis_db));
        
        if (reply == nullptr || reply->type == REDIS_REPLY_ERROR) {
            spdlog::error("[DataPublisher] SELECT database failed");
            if (reply) freeReplyObject(reply);
            redisFree(redis_ctx_);
            redis_ctx_ = nullptr;
            connected_ = false;
            return false;
        }
        freeReplyObject(reply);
    }
    
    connected_ = true;
    reconnect_attempts_ = 0;
    
    spdlog::info("[DataPublisher] Connected successfully");
    
    // Start async worker if configured
    if (config_.use_async_publish) {
        start_worker();
    }
    
    return true;
}

void DataPublisher::disconnect() {
    stop_worker();
    
    std::lock_guard<std::mutex> lock(redis_mutex_);
    
    if (redis_ctx_ != nullptr) {
        redisFree(redis_ctx_);
        redis_ctx_ = nullptr;
    }
    
    connected_ = false;
    spdlog::info("[DataPublisher] Disconnected");
}

bool DataPublisher::is_connected() const {
    return connected_;
}

bool DataPublisher::ensure_connected() {
    if (connected_ && redis_ctx_ != nullptr) {
        // Ping to check connection
        std::lock_guard<std::mutex> lock(redis_mutex_);
        redisReply* reply = static_cast<redisReply*>(
            redisCommand(redis_ctx_, "PING"));
        
        if (reply != nullptr && reply->type == REDIS_REPLY_STATUS) {
            freeReplyObject(reply);
            return true;
        }
        
        if (reply) freeReplyObject(reply);
        connected_ = false;
    }
    
    // Attempt reconnection
    if (config_.auto_reconnect && 
        (config_.max_reconnect_attempts == 0 || 
         reconnect_attempts_ < config_.max_reconnect_attempts)) {
        
        reconnect_attempts_++;
        stats_.reconnects++;
        
        spdlog::warn("[DataPublisher] Attempting reconnection ({}/{})", 
                    reconnect_attempts_, config_.max_reconnect_attempts);
        
        std::this_thread::sleep_for(
            std::chrono::milliseconds(config_.reconnect_delay_ms));
        
        return connect();
    }
    
    return false;
}

void DataPublisher::handle_disconnect() {
    connected_ = false;
    stats_.publish_errors++;
    
    if (config_.auto_reconnect) {
        ensure_connected();
    }
}

// =============================================================================
// PUBLISHING
// =============================================================================

bool DataPublisher::publish_tick(const Tick& tick) {
    if (!ensure_connected()) {
        stats_.publish_errors++;
        return false;
    }
    
    auto fields = tick_to_fields(tick);
    const std::string& stream = protocol::is_index(tick.instrument_token) 
        ? config_.index_stream 
        : config_.tick_stream;
    
    if (xadd(stream, fields)) {
        stats_.ticks_published++;
        return true;
    }
    
    return false;
}

bool DataPublisher::publish_ticks(const std::vector<Tick>& ticks) {
    if (ticks.empty()) return true;
    
    if (!ensure_connected()) {
        stats_.publish_errors++;
        return false;
    }
    
    // Group by stream
    std::vector<std::vector<std::pair<std::string, std::string>>> tick_items;
    std::vector<std::vector<std::pair<std::string, std::string>>> index_items;
    
    for (const auto& tick : ticks) {
        auto fields = tick_to_fields(tick);
        if (protocol::is_index(tick.instrument_token)) {
            index_items.push_back(fields);
        } else {
            tick_items.push_back(fields);
        }
    }
    
    bool success = true;
    
    if (!tick_items.empty()) {
        success &= xadd_pipeline(config_.tick_stream, tick_items);
        if (success) stats_.ticks_published += tick_items.size();
    }
    
    if (!index_items.empty()) {
        success &= xadd_pipeline(config_.index_stream, index_items);
        if (success) stats_.ticks_published += index_items.size();
    }
    
    return success;
}

bool DataPublisher::publish_bar(const OHLCVBar& bar) {
    if (!ensure_connected()) {
        stats_.publish_errors++;
        return false;
    }
    
    auto fields = bar_to_fields(bar);
    
    if (xadd(config_.bar_stream, fields)) {
        stats_.bars_published++;
        return true;
    }
    
    return false;
}

bool DataPublisher::publish_index(const Tick& tick) {
    if (!ensure_connected()) {
        stats_.publish_errors++;
        return false;
    }
    
    auto fields = tick_to_fields(tick);
    return xadd(config_.index_stream, fields);
}

// =============================================================================
// ASYNC INTERFACE
// =============================================================================

void DataPublisher::queue_tick(const Tick& tick) {
    if (!config_.use_async_publish) {
        publish_tick(tick);
        return;
    }
    
    std::lock_guard<std::mutex> lock(queue_mutex_);
    
    if (publish_queue_.size() >= config_.publish_queue_size) {
        stats_.queue_drops++;
        return;  // Drop oldest or newest based on strategy
    }
    
    QueueItem item;
    item.type = protocol::is_index(tick.instrument_token) ? ItemType::INDEX : ItemType::TICK;
    item.tick = tick;
    
    publish_queue_.push(std::move(item));
    queue_cv_.notify_one();
}

void DataPublisher::queue_bar(const OHLCVBar& bar) {
    if (!config_.use_async_publish) {
        publish_bar(bar);
        return;
    }
    
    std::lock_guard<std::mutex> lock(queue_mutex_);
    
    if (publish_queue_.size() >= config_.publish_queue_size) {
        stats_.queue_drops++;
        return;
    }
    
    QueueItem item;
    item.type = ItemType::BAR;
    item.bar = bar;
    
    publish_queue_.push(std::move(item));
    queue_cv_.notify_one();
}

void DataPublisher::flush() {
    if (!config_.use_async_publish) return;
    
    // Wait for queue to empty
    std::unique_lock<std::mutex> lock(queue_mutex_);
    queue_cv_.wait(lock, [this]() { return publish_queue_.empty(); });
}

size_t DataPublisher::get_queue_size() const {
    std::lock_guard<std::mutex> lock(queue_mutex_);
    return publish_queue_.size();
}

// =============================================================================
// REDIS OPERATIONS
// =============================================================================

bool DataPublisher::xadd(const std::string& stream,
                        const std::vector<std::pair<std::string, std::string>>& fields) {
    if (fields.empty()) return true;
    
    std::lock_guard<std::mutex> lock(redis_mutex_);
    
    if (redis_ctx_ == nullptr) {
        return false;
    }
    
    // Build XADD command
    std::vector<const char*> argv;
    std::vector<size_t> argvlen;
    
    // XADD stream MAXLEN ~ max_length * field value ...
    std::string xadd_cmd = "XADD";
    std::string maxlen_cmd = "MAXLEN";
    std::string approx = "~";
    std::string max_len = std::to_string(config_.max_stream_length);
    std::string entry_id = "*";
    
    argv.push_back(xadd_cmd.c_str());
    argvlen.push_back(xadd_cmd.size());
    
    argv.push_back(stream.c_str());
    argvlen.push_back(stream.size());
    
    argv.push_back(maxlen_cmd.c_str());
    argvlen.push_back(maxlen_cmd.size());
    
    if (config_.approximate_maxlen) {
        argv.push_back(approx.c_str());
        argvlen.push_back(approx.size());
    }
    
    argv.push_back(max_len.c_str());
    argvlen.push_back(max_len.size());
    
    argv.push_back(entry_id.c_str());
    argvlen.push_back(entry_id.size());
    
    for (const auto& [key, value] : fields) {
        argv.push_back(key.c_str());
        argvlen.push_back(key.size());
        argv.push_back(value.c_str());
        argvlen.push_back(value.size());
    }
    
    redisReply* reply = static_cast<redisReply*>(
        redisCommandArgv(redis_ctx_, argv.size(), argv.data(), argvlen.data()));
    
    if (reply == nullptr) {
        handle_disconnect();
        return false;
    }
    
    bool success = (reply->type != REDIS_REPLY_ERROR);
    
    if (!success) {
        spdlog::error("[DataPublisher] XADD error: {}", reply->str);
        stats_.publish_errors++;
    }
    
    freeReplyObject(reply);
    return success;
}

bool DataPublisher::xadd_pipeline(const std::string& stream,
                                  const std::vector<std::vector<std::pair<std::string, std::string>>>& items) {
    if (items.empty()) return true;
    
    std::lock_guard<std::mutex> lock(redis_mutex_);
    
    if (redis_ctx_ == nullptr) {
        return false;
    }
    
    // Pipeline all XADD commands
    for (const auto& fields : items) {
        std::vector<const char*> argv;
        std::vector<size_t> argvlen;
        
        std::string xadd_cmd = "XADD";
        std::string maxlen_cmd = "MAXLEN";
        std::string approx = "~";
        std::string max_len = std::to_string(config_.max_stream_length);
        std::string entry_id = "*";
        
        argv.push_back(xadd_cmd.c_str());
        argvlen.push_back(xadd_cmd.size());
        argv.push_back(stream.c_str());
        argvlen.push_back(stream.size());
        argv.push_back(maxlen_cmd.c_str());
        argvlen.push_back(maxlen_cmd.size());
        
        if (config_.approximate_maxlen) {
            argv.push_back(approx.c_str());
            argvlen.push_back(approx.size());
        }
        
        argv.push_back(max_len.c_str());
        argvlen.push_back(max_len.size());
        argv.push_back(entry_id.c_str());
        argvlen.push_back(entry_id.size());
        
        for (const auto& [key, value] : fields) {
            argv.push_back(key.c_str());
            argvlen.push_back(key.size());
            argv.push_back(value.c_str());
            argvlen.push_back(value.size());
        }
        
        redisAppendCommandArgv(redis_ctx_, argv.size(), argv.data(), argvlen.data());
    }
    
    // Read all replies
    bool success = true;
    for (size_t i = 0; i < items.size(); ++i) {
        redisReply* reply = nullptr;
        if (redisGetReply(redis_ctx_, reinterpret_cast<void**>(&reply)) != REDIS_OK) {
            success = false;
            stats_.publish_errors++;
            break;
        }
        
        if (reply->type == REDIS_REPLY_ERROR) {
            success = false;
            stats_.publish_errors++;
        }
        
        freeReplyObject(reply);
    }
    
    return success;
}

std::vector<std::pair<std::string, std::string>> DataPublisher::tick_to_fields(const Tick& tick) {
    std::vector<std::pair<std::string, std::string>> fields;
    fields.reserve(15);
    
    fields.emplace_back("token", std::to_string(tick.instrument_token));
    fields.emplace_back("ltp", std::to_string(tick.last_price));
    fields.emplace_back("ts", std::to_string(tick.exchange_timestamp));
    
    if (tick.mode != TickMode::LTP) {
        fields.emplace_back("open", std::to_string(tick.open));
        fields.emplace_back("high", std::to_string(tick.high));
        fields.emplace_back("low", std::to_string(tick.low));
        fields.emplace_back("close", std::to_string(tick.close));
        fields.emplace_back("volume", std::to_string(tick.volume));
        fields.emplace_back("oi", std::to_string(tick.oi));
    }
    
    if (tick.mode == TickMode::FULL) {
        fields.emplace_back("bid", std::to_string(tick.bid_price));
        fields.emplace_back("ask", std::to_string(tick.ask_price));
        fields.emplace_back("bid_qty", std::to_string(tick.bid_quantity));
        fields.emplace_back("ask_qty", std::to_string(tick.ask_quantity));
    }
    
    return fields;
}

std::vector<std::pair<std::string, std::string>> DataPublisher::bar_to_fields(const OHLCVBar& bar) {
    std::vector<std::pair<std::string, std::string>> fields;
    fields.reserve(15);
    
    fields.emplace_back("token", std::to_string(bar.instrument_token));
    fields.emplace_back("tf", std::to_string(bar.timeframe_seconds));
    fields.emplace_back("open", std::to_string(bar.open));
    fields.emplace_back("high", std::to_string(bar.high));
    fields.emplace_back("low", std::to_string(bar.low));
    fields.emplace_back("close", std::to_string(bar.close));
    fields.emplace_back("volume", std::to_string(bar.volume));
    fields.emplace_back("oi", std::to_string(bar.oi));
    fields.emplace_back("vwap", std::to_string(bar.vwap));
    fields.emplace_back("trades", std::to_string(bar.trade_count));
    fields.emplace_back("start", std::to_string(bar.bar_start_time));
    fields.emplace_back("end", std::to_string(bar.bar_end_time));
    fields.emplace_back("complete", bar.is_complete ? "1" : "0");
    
    return fields;
}

// =============================================================================
// ASYNC WORKER
// =============================================================================

void DataPublisher::start_worker() {
    if (worker_running_) return;
    
    worker_running_ = true;
    worker_thread_ = std::thread([this]() {
        worker_loop();
    });
    
    spdlog::info("[DataPublisher] Async worker started");
}

void DataPublisher::stop_worker() {
    if (!worker_running_) return;
    
    worker_running_ = false;
    queue_cv_.notify_all();
    
    if (worker_thread_.joinable()) {
        worker_thread_.join();
    }
    
    spdlog::info("[DataPublisher] Async worker stopped");
}

void DataPublisher::worker_loop() {
    while (worker_running_) {
        std::vector<QueueItem> batch;
        
        {
            std::unique_lock<std::mutex> lock(queue_mutex_);
            
            // Wait for items or timeout
            queue_cv_.wait_for(lock, 
                std::chrono::milliseconds(config_.batch_timeout_ms),
                [this]() { 
                    return !publish_queue_.empty() || !worker_running_; 
                });
            
            if (!worker_running_ && publish_queue_.empty()) {
                break;
            }
            
            // Collect batch
            while (!publish_queue_.empty() && batch.size() < config_.batch_size) {
                batch.push_back(std::move(publish_queue_.front()));
                publish_queue_.pop();
            }
        }
        
        // Process batch
        if (!batch.empty()) {
            process_batch(batch);
        }
    }
    
    // Drain remaining items
    std::vector<QueueItem> remaining;
    {
        std::lock_guard<std::mutex> lock(queue_mutex_);
        while (!publish_queue_.empty()) {
            remaining.push_back(std::move(publish_queue_.front()));
            publish_queue_.pop();
        }
    }
    
    if (!remaining.empty()) {
        process_batch(remaining);
    }
}

void DataPublisher::process_batch(const std::vector<QueueItem>& batch) {
    // Group by type
    std::vector<Tick> ticks;
    std::vector<Tick> indices;
    std::vector<OHLCVBar> bars;
    
    for (const auto& item : batch) {
        switch (item.type) {
            case ItemType::TICK:
                ticks.push_back(item.tick);
                break;
            case ItemType::INDEX:
                indices.push_back(item.tick);
                break;
            case ItemType::BAR:
                bars.push_back(item.bar);
                break;
        }
    }
    
    // Publish each group
    if (!ticks.empty()) {
        publish_ticks(ticks);
    }
    
    for (const auto& index : indices) {
        publish_index(index);
    }
    
    for (const auto& bar : bars) {
        publish_bar(bar);
    }
}

// =============================================================================
// FACTORY
// =============================================================================

std::unique_ptr<DataPublisher> create_data_publisher(const DataPublisherConfig& config) {
    return std::make_unique<DataPublisher>(config);
}

std::unique_ptr<DataPublisher> create_data_publisher_from_config(
    const std::string& config_path) {
    
    DataPublisherConfig config;
    
    // Simple config parsing (would use yaml-cpp in production)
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
        
        if (key == "redis_host" || key == "host") config.redis_host = value;
        else if (key == "redis_port" || key == "port") config.redis_port = std::stoi(value);
        else if (key == "redis_password" || key == "password") config.redis_password = value;
    }
    
    return std::make_unique<DataPublisher>(config);
}

} // namespace mft::market_data


