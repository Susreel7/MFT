// =============================================================================
// MFT Trading System - Data Replay Publisher Implementation
// =============================================================================

#include "replay_publisher.h"

#include <spdlog/spdlog.h>
#include <yaml-cpp/yaml.h>
#include <hiredis/hiredis.h>
#include <pqxx/pqxx>

#include <fstream>
#include <sstream>
#include <iomanip>
#include <ctime>

namespace mft::testing {

// =============================================================================
// Tick Data Implementation
// =============================================================================

std::unordered_map<std::string, std::string> TickData::to_redis_map() const {
    auto time_t = std::chrono::system_clock::to_time_t(timestamp);
    std::stringstream ts_ss;
    ts_ss << std::put_time(std::localtime(&time_t), "%Y-%m-%dT%H:%M:%S");
    
    return {
        {"instrument_token", std::to_string(instrument_token)},
        {"timestamp", ts_ss.str()},
        {"last_price", std::to_string(last_price)},
        {"open", std::to_string(open)},
        {"high", std::to_string(high)},
        {"low", std::to_string(low)},
        {"close", std::to_string(close)},
        {"volume", std::to_string(volume)},
        {"change", std::to_string(change)},
        {"change_percent", std::to_string(change_percent)},
        {"average_price", std::to_string(average_price)},
        {"buy_quantity", std::to_string(buy_quantity)},
        {"sell_quantity", std::to_string(sell_quantity)},
        {"oi", std::to_string(oi)}
    };
}

// =============================================================================
// TimescaleDB Source Implementation
// =============================================================================

struct TimescaleDBSource::Impl {
    std::unique_ptr<pqxx::connection> conn;
    std::unique_ptr<pqxx::work> txn;
    std::unique_ptr<pqxx::result> result;
    pqxx::result::const_iterator current;
    bool is_open{false};
    
    std::unordered_map<uint32_t, double> prev_close;
};

TimescaleDBSource::TimescaleDBSource() : impl_(std::make_unique<Impl>()) {}

TimescaleDBSource::~TimescaleDBSource() {
    close();
}

bool TimescaleDBSource::open(const ReplayConfig& config) {
    try {
        std::stringstream conn_str;
        conn_str << "host=" << config.db_host
                 << " port=" << config.db_port
                 << " dbname=" << config.db_name
                 << " user=" << config.db_user
                 << " password=" << config.db_password;
        
        impl_->conn = std::make_unique<pqxx::connection>(conn_str.str());
        
        if (!impl_->conn->is_open()) {
            spdlog::error("[Replay] Failed to connect to TimescaleDB");
            return false;
        }
        
        // Build token list for query
        std::stringstream tokens_ss;
        tokens_ss << "ARRAY[";
        bool first = true;
        for (const auto& symbol : config.symbols) {
            if (!first) tokens_ss << ",";
            
            if (symbol == "NIFTY") tokens_ss << "256265";
            else if (symbol == "BANKNIFTY") tokens_ss << "260105";
            else if (symbol == "VIX") tokens_ss << "264969";
            else if (symbol == "FINNIFTY") tokens_ss << "257801";
            
            first = false;
        }
        tokens_ss << "]";
        
        // Execute query
        impl_->txn = std::make_unique<pqxx::work>(*impl_->conn);
        
        std::stringstream query;
        query << "SELECT timestamp, instrument_token, symbol, "
              << "open, high, low, close, volume "
              << "FROM spot_ohlcv "
              << "WHERE instrument_token = ANY(" << tokens_ss.str() << ") "
              << "AND timestamp >= '" << config.start_date << "' "
              << "AND timestamp <= '" << config.end_date << "' "
              << "ORDER BY timestamp, instrument_token";
        
        impl_->result = std::make_unique<pqxx::result>(
            impl_->txn->exec(query.str())
        );
        impl_->current = impl_->result->begin();
        impl_->is_open = true;
        
        spdlog::info("[Replay] TimescaleDB source opened: {} rows", 
                     impl_->result->size());
        
        return true;
        
    } catch (const std::exception& e) {
        spdlog::error("[Replay] TimescaleDB error: {}", e.what());
        return false;
    }
}

void TimescaleDBSource::close() {
    impl_->result.reset();
    impl_->txn.reset();
    impl_->conn.reset();
    impl_->is_open = false;
}

bool TimescaleDBSource::next(TickData& tick) {
    if (!impl_->is_open || impl_->current == impl_->result->end()) {
        return false;
    }
    
    try {
        const auto& row = *impl_->current;
        
        // Parse timestamp
        std::string ts_str = row["timestamp"].as<std::string>();
        std::tm tm = {};
        std::istringstream ss(ts_str);
        ss >> std::get_time(&tm, "%Y-%m-%d %H:%M:%S");
        auto time_t = std::mktime(&tm);
        tick.timestamp = std::chrono::system_clock::from_time_t(time_t);
        
        // Parse data
        tick.instrument_token = row["instrument_token"].as<uint32_t>();
        tick.open = row["open"].as<double>();
        tick.high = row["high"].as<double>();
        tick.low = row["low"].as<double>();
        tick.close = row["close"].as<double>();
        tick.last_price = tick.close;
        tick.volume = row["volume"].as<int64_t>();
        
        // Calculate change
        auto& prev = impl_->prev_close[tick.instrument_token];
        if (prev > 0) {
            tick.change = tick.close - prev;
            tick.change_percent = (tick.change / prev) * 100.0;
        }
        prev = tick.close;
        
        tick.average_price = (tick.open + tick.high + tick.low + tick.close) / 4.0;
        
        ++impl_->current;
        return true;
        
    } catch (const std::exception& e) {
        spdlog::error("[Replay] Error reading row: {}", e.what());
        return false;
    }
}

size_t TimescaleDBSource::count(const ReplayConfig& config) {
    try {
        std::stringstream conn_str;
        conn_str << "host=" << config.db_host
                 << " port=" << config.db_port
                 << " dbname=" << config.db_name
                 << " user=" << config.db_user
                 << " password=" << config.db_password;
        
        pqxx::connection conn(conn_str.str());
        pqxx::work txn(conn);
        
        std::stringstream tokens_ss;
        tokens_ss << "ARRAY[";
        bool first = true;
        for (const auto& symbol : config.symbols) {
            if (!first) tokens_ss << ",";
            
            if (symbol == "NIFTY") tokens_ss << "256265";
            else if (symbol == "BANKNIFTY") tokens_ss << "260105";
            else if (symbol == "VIX") tokens_ss << "264969";
            else if (symbol == "FINNIFTY") tokens_ss << "257801";
            
            first = false;
        }
        tokens_ss << "]";
        
        std::stringstream query;
        query << "SELECT COUNT(*) FROM spot_ohlcv "
              << "WHERE instrument_token = ANY(" << tokens_ss.str() << ") "
              << "AND timestamp >= '" << config.start_date << "' "
              << "AND timestamp <= '" << config.end_date << "'";
        
        auto result = txn.exec(query.str());
        return result[0][0].as<size_t>();
        
    } catch (const std::exception& e) {
        spdlog::error("[Replay] Count error: {}", e.what());
        return 0;
    }
}

bool TimescaleDBSource::seek(std::chrono::system_clock::time_point target) {
    // For simplicity, just skip through results
    while (impl_->current != impl_->result->end()) {
        std::string ts_str = (*impl_->current)["timestamp"].as<std::string>();
        std::tm tm = {};
        std::istringstream ss(ts_str);
        ss >> std::get_time(&tm, "%Y-%m-%d %H:%M:%S");
        auto time_t = std::mktime(&tm);
        auto row_time = std::chrono::system_clock::from_time_t(time_t);
        
        if (row_time >= target) {
            return true;
        }
        
        ++impl_->current;
    }
    return false;
}

bool TimescaleDBSource::is_open() const {
    return impl_->is_open;
}

// =============================================================================
// CSV Source Implementation
// =============================================================================

struct CSVSource::Impl {
    std::ifstream file;
    bool is_open{false};
    bool header_read{false};
    std::unordered_map<uint32_t, double> prev_close;
};

CSVSource::CSVSource() : impl_(std::make_unique<Impl>()) {}

CSVSource::~CSVSource() {
    close();
}

bool CSVSource::open(const ReplayConfig& config) {
    impl_->file.open(config.data_file);
    if (!impl_->file.is_open()) {
        spdlog::error("[Replay] Cannot open CSV file: {}", config.data_file);
        return false;
    }
    
    // Skip header line
    std::string header;
    std::getline(impl_->file, header);
    impl_->header_read = true;
    impl_->is_open = true;
    
    spdlog::info("[Replay] CSV source opened: {}", config.data_file);
    return true;
}

void CSVSource::close() {
    if (impl_->file.is_open()) {
        impl_->file.close();
    }
    impl_->is_open = false;
}

bool CSVSource::next(TickData& tick) {
    if (!impl_->is_open) return false;
    
    std::string line;
    if (!std::getline(impl_->file, line)) {
        return false;
    }
    
    // Simple CSV parsing (timestamp,instrument_token,open,high,low,close,volume)
    std::stringstream ss(line);
    std::string token;
    
    std::vector<std::string> fields;
    while (std::getline(ss, token, ',')) {
        fields.push_back(token);
    }
    
    if (fields.size() < 7) {
        return next(tick);  // Skip invalid line
    }
    
    // Parse timestamp
    std::tm tm = {};
    std::istringstream ts_ss(fields[0]);
    ts_ss >> std::get_time(&tm, "%Y-%m-%d %H:%M:%S");
    tick.timestamp = std::chrono::system_clock::from_time_t(std::mktime(&tm));
    
    tick.instrument_token = std::stoul(fields[1]);
    tick.open = std::stod(fields[2]);
    tick.high = std::stod(fields[3]);
    tick.low = std::stod(fields[4]);
    tick.close = std::stod(fields[5]);
    tick.last_price = tick.close;
    tick.volume = std::stoll(fields[6]);
    
    // Calculate change
    auto& prev = impl_->prev_close[tick.instrument_token];
    if (prev > 0) {
        tick.change = tick.close - prev;
        tick.change_percent = (tick.change / prev) * 100.0;
    }
    prev = tick.close;
    
    return true;
}

size_t CSVSource::count(const ReplayConfig& config) {
    std::ifstream file(config.data_file);
    size_t count = 0;
    std::string line;
    
    // Skip header
    std::getline(file, line);
    
    while (std::getline(file, line)) {
        if (!line.empty()) count++;
    }
    
    return count;
}

bool CSVSource::seek(std::chrono::system_clock::time_point target) {
    // CSV seek is inefficient - just skip rows
    TickData tick;
    while (next(tick)) {
        if (tick.timestamp >= target) {
            return true;
        }
    }
    return false;
}

bool CSVSource::is_open() const {
    return impl_->is_open;
}

// =============================================================================
// Redis Publisher Implementation
// =============================================================================

struct RedisPublisher::Impl {
    redisContext* ctx{nullptr};
    bool connected{false};
};

RedisPublisher::RedisPublisher() : impl_(std::make_unique<Impl>()) {}

RedisPublisher::~RedisPublisher() {
    disconnect();
}

bool RedisPublisher::connect(const std::string& host, int port, const std::string& password) {
    impl_->ctx = redisConnect(host.c_str(), port);
    
    if (impl_->ctx == nullptr || impl_->ctx->err) {
        if (impl_->ctx) {
            spdlog::error("[Replay] Redis connect error: {}", impl_->ctx->errstr);
            redisFree(impl_->ctx);
            impl_->ctx = nullptr;
        }
        return false;
    }
    
    // Authenticate if password provided
    if (!password.empty()) {
        auto reply = static_cast<redisReply*>(
            redisCommand(impl_->ctx, "AUTH %s", password.c_str())
        );
        
        if (!reply || reply->type == REDIS_REPLY_ERROR) {
            spdlog::error("[Replay] Redis auth failed");
            if (reply) freeReplyObject(reply);
            return false;
        }
        freeReplyObject(reply);
    }
    
    impl_->connected = true;
    spdlog::info("[Replay] Connected to Redis at {}:{}", host, port);
    return true;
}

void RedisPublisher::disconnect() {
    if (impl_->ctx) {
        redisFree(impl_->ctx);
        impl_->ctx = nullptr;
    }
    impl_->connected = false;
}

bool RedisPublisher::is_connected() const {
    return impl_->connected;
}

bool RedisPublisher::publish(const std::string& stream, const TickData& tick) {
    if (!impl_->connected) return false;
    
    auto data = tick.to_redis_map();
    
    // Build XADD command
    std::stringstream cmd;
    cmd << "XADD " << stream << " MAXLEN ~ 100000 * ";
    
    for (const auto& [key, value] : data) {
        cmd << key << " " << value << " ";
    }
    
    auto reply = static_cast<redisReply*>(
        redisCommand(impl_->ctx, cmd.str().c_str())
    );
    
    bool success = reply && reply->type != REDIS_REPLY_ERROR;
    if (reply) freeReplyObject(reply);
    
    return success;
}

bool RedisPublisher::publish_batch(const std::string& stream, const std::vector<TickData>& ticks) {
    if (!impl_->connected || ticks.empty()) return false;
    
    // Use pipelining for batch
    for (const auto& tick : ticks) {
        auto data = tick.to_redis_map();
        
        std::stringstream cmd;
        cmd << "XADD " << stream << " MAXLEN ~ 100000 * ";
        
        for (const auto& [key, value] : data) {
            cmd << key << " " << value << " ";
        }
        
        redisAppendCommand(impl_->ctx, cmd.str().c_str());
    }
    
    // Get all replies
    for (size_t i = 0; i < ticks.size(); ++i) {
        redisReply* reply;
        redisGetReply(impl_->ctx, reinterpret_cast<void**>(&reply));
        if (reply) freeReplyObject(reply);
    }
    
    return true;
}

void RedisPublisher::set_status(const std::string& key, const std::string& value) {
    if (!impl_->connected) return;
    
    auto reply = static_cast<redisReply*>(
        redisCommand(impl_->ctx, "SET %s %s", key.c_str(), value.c_str())
    );
    if (reply) freeReplyObject(reply);
}

void RedisPublisher::update_metadata(const std::unordered_map<std::string, std::string>& data) {
    if (!impl_->connected) return;
    
    for (const auto& [key, value] : data) {
        auto reply = static_cast<redisReply*>(
            redisCommand(impl_->ctx, "HSET mft:replay:metadata %s %s", 
                        key.c_str(), value.c_str())
        );
        if (reply) freeReplyObject(reply);
    }
}

// =============================================================================
// Replay Publisher Implementation
// =============================================================================

ReplayPublisher::ReplayPublisher()
    : source_(nullptr)
    , publisher_(std::make_unique<RedisPublisher>()) {}

ReplayPublisher::~ReplayPublisher() {
    shutdown();
}

bool ReplayPublisher::initialize(const ReplayConfig& config) {
    config_ = config;
    speed_ = config.speed;
    
    // Create data source
    source_ = create_data_source(config.source);
    if (!source_) {
        spdlog::error("[Replay] Failed to create data source");
        return false;
    }
    
    // Connect to Redis
    if (!publisher_->connect(config.redis_host, config.redis_port, config.redis_password)) {
        spdlog::error("[Replay] Failed to connect to Redis");
        return false;
    }
    
    // Count total ticks
    stats_.total_ticks = source_->count(config);
    spdlog::info("[Replay] Total ticks to replay: {}", stats_.total_ticks.load());
    
    // Update Redis metadata
    publisher_->update_metadata({
        {"status", "ready"},
        {"source", config.source},
        {"start_date", config.start_date},
        {"end_date", config.end_date},
        {"speed", std::to_string(config.speed)},
        {"total_ticks", std::to_string(stats_.total_ticks.load())}
    });
    
    return true;
}

void ReplayPublisher::shutdown() {
    stop();
    
    if (replay_thread_.joinable()) {
        replay_thread_.join();
    }
    if (prefetch_thread_.joinable()) {
        prefetch_thread_.join();
    }
    
    if (source_) {
        source_->close();
    }
    
    publisher_->disconnect();
}

bool ReplayPublisher::start() {
    if (state_ == ReplayState::RUNNING) {
        return true;
    }
    
    // Open data source
    if (!source_->open(config_)) {
        spdlog::error("[Replay] Failed to open data source");
        notify_state_change(ReplayState::ERROR);
        return false;
    }
    
    // Reset state
    stop_flag_ = false;
    paused_ = false;
    stats_.ticks_published = 0;
    stats_.progress = 0.0;
    stats_.start_time = std::chrono::steady_clock::now();
    
    // Start replay thread
    replay_thread_ = std::thread(&ReplayPublisher::run_replay, this);
    
    notify_state_change(ReplayState::RUNNING);
    return true;
}

void ReplayPublisher::pause() {
    if (state_ != ReplayState::RUNNING) return;
    
    {
        std::lock_guard lock(pause_mutex_);
        paused_ = true;
    }
    
    notify_state_change(ReplayState::PAUSED);
}

void ReplayPublisher::resume() {
    if (state_ != ReplayState::PAUSED) return;
    
    {
        std::lock_guard lock(pause_mutex_);
        paused_ = false;
    }
    pause_cv_.notify_one();
    
    notify_state_change(ReplayState::RUNNING);
}

void ReplayPublisher::stop() {
    stop_flag_ = true;
    
    {
        std::lock_guard lock(pause_mutex_);
        paused_ = false;
    }
    pause_cv_.notify_one();
    
    notify_state_change(ReplayState::STOPPED);
}

bool ReplayPublisher::seek(std::chrono::system_clock::time_point target) {
    seek_target_ = target;
    seek_requested_ = true;
    notify_state_change(ReplayState::SEEKING);
    return true;
}

void ReplayPublisher::set_speed(double speed) {
    speed_ = speed;
}

void ReplayPublisher::on_progress(ProgressCallback callback) {
    std::lock_guard lock(callback_mutex_);
    progress_callback_ = std::move(callback);
}

void ReplayPublisher::on_state_change(StateCallback callback) {
    std::lock_guard lock(callback_mutex_);
    state_callback_ = std::move(callback);
}

void ReplayPublisher::run_replay() {
    spdlog::info("[Replay] Starting replay...");
    
    TickData tick;
    std::chrono::system_clock::time_point prev_timestamp;
    bool first_tick = true;
    
    while (!stop_flag_ && source_->next(tick)) {
        // Handle pause
        {
            std::unique_lock lock(pause_mutex_);
            pause_cv_.wait(lock, [this] { return !paused_ || stop_flag_; });
        }
        
        if (stop_flag_) break;
        
        // Handle seek
        if (seek_requested_) {
            if (source_->seek(seek_target_)) {
                seek_requested_ = false;
                notify_state_change(ReplayState::RUNNING);
                continue;
            }
        }
        
        // Speed control
        if (!first_tick && speed_ > 0) {
            auto time_diff = std::chrono::duration_cast<std::chrono::milliseconds>(
                tick.timestamp - prev_timestamp);
            
            if (time_diff.count() > 0) {
                auto sleep_time = std::chrono::milliseconds(
                    static_cast<int64_t>(time_diff.count() / speed_));
                
                // Cap sleep time
                if (sleep_time > std::chrono::milliseconds(1000)) {
                    sleep_time = std::chrono::milliseconds(1000);
                }
                
                if (sleep_time > std::chrono::milliseconds(1)) {
                    std::this_thread::sleep_for(sleep_time);
                }
            }
        }
        
        prev_timestamp = tick.timestamp;
        first_tick = false;
        
        // Publish
        publish_tick(tick);
        
        // Update stats
        stats_.ticks_published++;
        stats_.current_timestamp = tick.timestamp;
        
        if (stats_.total_ticks > 0) {
            stats_.progress = (static_cast<double>(stats_.ticks_published) / 
                              stats_.total_ticks) * 100.0;
        }
        
        // Progress callback every 1000 ticks
        if (stats_.ticks_published % 1000 == 0) {
            update_stats();
            
            std::lock_guard lock(callback_mutex_);
            if (progress_callback_) {
                progress_callback_(stats_);
            }
        }
    }
    
    // Completed
    if (!stop_flag_) {
        notify_state_change(ReplayState::COMPLETED);
    }
    
    // Final stats
    update_stats();
    spdlog::info("[Replay] Completed: {} ticks published", stats_.ticks_published.load());
}

void ReplayPublisher::publish_tick(const TickData& tick) {
    if (!publisher_->publish(config_.tick_stream, tick)) {
        stats_.publish_errors++;
    }
}

void ReplayPublisher::update_stats() {
    auto elapsed = std::chrono::duration_cast<std::chrono::seconds>(
        std::chrono::steady_clock::now() - stats_.start_time);
    
    if (elapsed.count() > 0) {
        stats_.ticks_per_second = static_cast<double>(stats_.ticks_published) / elapsed.count();
    }
    
    // Update Redis
    publisher_->update_metadata({
        {"progress", std::to_string(stats_.progress.load())},
        {"ticks_published", std::to_string(stats_.ticks_published.load())},
        {"ticks_per_second", std::to_string(stats_.ticks_per_second.load())}
    });
}

void ReplayPublisher::notify_state_change(ReplayState new_state) {
    state_ = new_state;
    publisher_->set_status("mft:replay:status", to_string(new_state));
    
    std::lock_guard lock(callback_mutex_);
    if (state_callback_) {
        state_callback_(new_state);
    }
}

// =============================================================================
// Factory Functions
// =============================================================================

std::unique_ptr<DataSource> create_data_source(const std::string& type) {
    if (type == "timescaledb") {
        return std::make_unique<TimescaleDBSource>();
    } else if (type == "csv") {
        return std::make_unique<CSVSource>();
    }
    
    spdlog::error("[Replay] Unknown data source type: {}", type);
    return nullptr;
}

ReplayConfig load_replay_config(const std::string& config_path) {
    ReplayConfig config;
    
    try {
        YAML::Node yaml = YAML::LoadFile(config_path);
        
        if (yaml["replay"]) {
            auto replay = yaml["replay"];
            
            config.source = replay["source"].as<std::string>(config.source);
            config.start_date = replay["start_date"].as<std::string>("");
            config.end_date = replay["end_date"].as<std::string>("");
            config.speed = replay["speed"].as<double>(config.speed);
            config.interval = replay["interval"].as<std::string>(config.interval);
            
            if (replay["symbols"]) {
                config.symbols.clear();
                for (const auto& sym : replay["symbols"]) {
                    config.symbols.push_back(sym.as<std::string>());
                }
            }
        }
        
    } catch (const std::exception& e) {
        spdlog::warn("[Replay] Error loading config: {}", e.what());
    }
    
    return config;
}

} // namespace mft::testing

