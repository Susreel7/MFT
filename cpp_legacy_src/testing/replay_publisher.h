// =============================================================================
// MFT Trading System - Data Replay Publisher
// =============================================================================
// High-performance C++ data replay for testing
// Publishes historical data from TimescaleDB to Redis Streams
// =============================================================================

#pragma once

#include <string>
#include <vector>
#include <memory>
#include <atomic>
#include <chrono>
#include <thread>
#include <mutex>
#include <condition_variable>
#include <functional>
#include <queue>

namespace mft::testing {

// =============================================================================
// Configuration
// =============================================================================

struct ReplayConfig {
    // Data source
    std::string source{"timescaledb"};  // timescaledb, csv, parquet
    
    // Date range
    std::string start_date;
    std::string end_date;
    
    // Speed control (0 = max speed, 1 = real-time, 10 = 10x faster)
    double speed{1.0};
    
    // Symbols
    std::vector<std::string> symbols{"NIFTY", "BANKNIFTY"};
    
    // Data interval
    std::string interval{"5minute"};
    
    // Redis streams
    std::string tick_stream{"mft:ticks"};
    std::string depth_stream{"mft:depth"};
    
    // File path (for csv/parquet)
    std::string data_file;
    
    // Database config
    std::string db_host{"localhost"};
    int db_port{5434};
    std::string db_name{"mft_timeseries"};
    std::string db_user{"mft_admin"};
    std::string db_password;
    
    // Redis config
    std::string redis_host{"localhost"};
    int redis_port{6379};
    std::string redis_password;
    
    // Performance
    size_t batch_size{100};
    size_t prefetch_size{10000};
};

// =============================================================================
// Tick Data
// =============================================================================

struct TickData {
    uint32_t instrument_token{0};
    std::chrono::system_clock::time_point timestamp;
    double last_price{0};
    double open{0};
    double high{0};
    double low{0};
    double close{0};
    int64_t volume{0};
    double change{0};
    double change_percent{0};
    double average_price{0};
    int64_t buy_quantity{0};
    int64_t sell_quantity{0};
    int64_t oi{0};
    
    // Convert to string map for Redis
    std::unordered_map<std::string, std::string> to_redis_map() const;
};

// =============================================================================
// Replay State
// =============================================================================

enum class ReplayState {
    STOPPED,
    RUNNING,
    PAUSED,
    SEEKING,
    COMPLETED,
    ERROR
};

inline const char* to_string(ReplayState state) {
    switch (state) {
        case ReplayState::STOPPED: return "STOPPED";
        case ReplayState::RUNNING: return "RUNNING";
        case ReplayState::PAUSED: return "PAUSED";
        case ReplayState::SEEKING: return "SEEKING";
        case ReplayState::COMPLETED: return "COMPLETED";
        case ReplayState::ERROR: return "ERROR";
        default: return "UNKNOWN";
    }
}

// =============================================================================
// Replay Statistics
// =============================================================================

struct ReplayStats {
    std::atomic<uint64_t> ticks_published{0};
    std::atomic<uint64_t> total_ticks{0};
    std::atomic<double> progress{0.0};
    std::chrono::system_clock::time_point current_timestamp;
    std::chrono::steady_clock::time_point start_time;
    std::atomic<double> ticks_per_second{0.0};
    
    // Error tracking
    std::atomic<uint64_t> publish_errors{0};
    std::atomic<uint64_t> db_errors{0};
};

// =============================================================================
// Data Source Interface
// =============================================================================

class DataSource {
public:
    virtual ~DataSource() = default;
    
    virtual bool open(const ReplayConfig& config) = 0;
    virtual void close() = 0;
    virtual bool next(TickData& tick) = 0;
    virtual size_t count(const ReplayConfig& config) = 0;
    virtual bool seek(std::chrono::system_clock::time_point target) = 0;
    virtual bool is_open() const = 0;
};

// =============================================================================
// TimescaleDB Data Source
// =============================================================================

class TimescaleDBSource : public DataSource {
public:
    TimescaleDBSource();
    ~TimescaleDBSource() override;
    
    bool open(const ReplayConfig& config) override;
    void close() override;
    bool next(TickData& tick) override;
    size_t count(const ReplayConfig& config) override;
    bool seek(std::chrono::system_clock::time_point target) override;
    bool is_open() const override;
    
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

// =============================================================================
// CSV Data Source
// =============================================================================

class CSVSource : public DataSource {
public:
    CSVSource();
    ~CSVSource() override;
    
    bool open(const ReplayConfig& config) override;
    void close() override;
    bool next(TickData& tick) override;
    size_t count(const ReplayConfig& config) override;
    bool seek(std::chrono::system_clock::time_point target) override;
    bool is_open() const override;
    
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

// =============================================================================
// Redis Publisher
// =============================================================================

class RedisPublisher {
public:
    RedisPublisher();
    ~RedisPublisher();
    
    bool connect(const std::string& host, int port, const std::string& password = "");
    void disconnect();
    bool is_connected() const;
    
    // Publish single tick
    bool publish(const std::string& stream, const TickData& tick);
    
    // Batch publish for performance
    bool publish_batch(const std::string& stream, const std::vector<TickData>& ticks);
    
    // Update status
    void set_status(const std::string& key, const std::string& value);
    void update_metadata(const std::unordered_map<std::string, std::string>& data);
    
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

// =============================================================================
// Replay Publisher
// =============================================================================

class ReplayPublisher {
public:
    using ProgressCallback = std::function<void(const ReplayStats&)>;
    using StateCallback = std::function<void(ReplayState)>;
    
    ReplayPublisher();
    ~ReplayPublisher();
    
    // Non-copyable
    ReplayPublisher(const ReplayPublisher&) = delete;
    ReplayPublisher& operator=(const ReplayPublisher&) = delete;
    
    // =========================================================================
    // Setup
    // =========================================================================
    
    bool initialize(const ReplayConfig& config);
    void shutdown();
    
    // =========================================================================
    // Control
    // =========================================================================
    
    bool start();
    void pause();
    void resume();
    void stop();
    
    // Seek to specific timestamp
    bool seek(std::chrono::system_clock::time_point target);
    
    // Change replay speed on the fly
    void set_speed(double speed);
    
    // =========================================================================
    // State & Stats
    // =========================================================================
    
    ReplayState state() const { return state_; }
    const ReplayStats& stats() const { return stats_; }
    double progress() const { return stats_.progress.load(); }
    
    // =========================================================================
    // Callbacks
    // =========================================================================
    
    void on_progress(ProgressCallback callback);
    void on_state_change(StateCallback callback);
    
private:
    void run_replay();
    void prefetch_data();
    void publish_tick(const TickData& tick);
    void update_stats();
    void notify_state_change(ReplayState new_state);
    
    ReplayConfig config_;
    ReplayStats stats_;
    
    std::atomic<ReplayState> state_{ReplayState::STOPPED};
    std::atomic<double> speed_{1.0};
    
    std::unique_ptr<DataSource> source_;
    std::unique_ptr<RedisPublisher> publisher_;
    
    // Threading
    std::thread replay_thread_;
    std::thread prefetch_thread_;
    std::atomic<bool> stop_flag_{false};
    std::mutex pause_mutex_;
    std::condition_variable pause_cv_;
    bool paused_{false};
    
    // Prefetch queue
    std::queue<TickData> prefetch_queue_;
    std::mutex queue_mutex_;
    std::condition_variable queue_cv_;
    
    // Seek target
    std::atomic<bool> seek_requested_{false};
    std::chrono::system_clock::time_point seek_target_;
    
    // Callbacks
    ProgressCallback progress_callback_;
    StateCallback state_callback_;
    std::mutex callback_mutex_;
};

// =============================================================================
// Factory Functions
// =============================================================================

std::unique_ptr<DataSource> create_data_source(const std::string& type);
ReplayConfig load_replay_config(const std::string& config_path);

} // namespace mft::testing

