// =============================================================================
// MFT Trading System - Market Data Publisher
// =============================================================================
// Publishes tick and bar data to Redis Streams for consumption by other services
// =============================================================================

#pragma once

#include "tick_types.h"
#include "bar_aggregator.h"

#include <string>
#include <vector>
#include <memory>
#include <functional>
#include <atomic>
#include <queue>
#include <mutex>
#include <condition_variable>
#include <thread>

// Forward declaration for hiredis
struct redisContext;

namespace mft::market_data {

// =============================================================================
// PUBLISHER CONFIGURATION
// =============================================================================

struct DataPublisherConfig {
    // Redis connection
    std::string redis_host = "localhost";
    int redis_port = 6379;
    std::string redis_password;
    int redis_db = 0;
    
    // Stream names
    std::string tick_stream = "market_data:ticks";
    std::string bar_stream = "market_data:bars";
    std::string index_stream = "market_data:indices";
    
    // Stream settings
    size_t max_stream_length = 100000;  // Max entries per stream (MAXLEN)
    bool approximate_maxlen = true;      // Use ~ for better performance
    
    // Batching
    size_t batch_size = 100;             // Publish in batches
    uint32_t batch_timeout_ms = 100;     // Max time to wait for batch
    
    // Threading
    bool use_async_publish = true;       // Background thread for publishing
    size_t publish_queue_size = 10000;   // Max queued items before blocking
    
    // Reconnection
    bool auto_reconnect = true;
    uint32_t reconnect_delay_ms = 1000;
    uint32_t max_reconnect_attempts = 10;
};

// =============================================================================
// PUBLISHER STATISTICS
// =============================================================================

struct PublisherStats {
    std::atomic<uint64_t> ticks_published{0};
    std::atomic<uint64_t> bars_published{0};
    std::atomic<uint64_t> publish_errors{0};
    std::atomic<uint64_t> queue_drops{0};
    std::atomic<uint64_t> reconnects{0};
    std::atomic<uint64_t> bytes_published{0};
    
    void reset() {
        ticks_published = 0;
        bars_published = 0;
        publish_errors = 0;
        queue_drops = 0;
        reconnects = 0;
        bytes_published = 0;
    }
};

// =============================================================================
// DATA PUBLISHER
// =============================================================================

class DataPublisher {
public:
    explicit DataPublisher(const DataPublisherConfig& config);
    ~DataPublisher();
    
    // Non-copyable
    DataPublisher(const DataPublisher&) = delete;
    DataPublisher& operator=(const DataPublisher&) = delete;
    
    // =========================================================================
    // CONNECTION
    // =========================================================================
    
    // Connect to Redis
    bool connect();
    
    // Disconnect
    void disconnect();
    
    // Check connection
    bool is_connected() const;
    
    // =========================================================================
    // PUBLISHING
    // =========================================================================
    
    // Publish a single tick
    bool publish_tick(const Tick& tick);
    
    // Publish multiple ticks (batch)
    bool publish_ticks(const std::vector<Tick>& ticks);
    
    // Publish a completed bar
    bool publish_bar(const OHLCVBar& bar);
    
    // Publish index tick (to separate stream)
    bool publish_index(const Tick& tick);
    
    // =========================================================================
    // ASYNC INTERFACE (for high throughput)
    // =========================================================================
    
    // Queue tick for async publishing
    void queue_tick(const Tick& tick);
    
    // Queue bar for async publishing
    void queue_bar(const OHLCVBar& bar);
    
    // Flush pending items
    void flush();
    
    // =========================================================================
    // STATISTICS
    // =========================================================================
    
    const PublisherStats& get_stats() const { return stats_; }
    void reset_stats() { stats_.reset(); }
    
    // Get queue size
    size_t get_queue_size() const;
    
private:
    // =========================================================================
    // INTERNAL TYPES
    // =========================================================================
    
    enum class ItemType { TICK, BAR, INDEX };
    
    struct QueueItem {
        ItemType type;
        Tick tick;
        OHLCVBar bar;
    };
    
    // =========================================================================
    // REDIS OPERATIONS
    // =========================================================================
    
    // Execute Redis command
    bool execute_command(const std::string& cmd);
    
    // Publish to stream using XADD
    bool xadd(const std::string& stream, 
              const std::vector<std::pair<std::string, std::string>>& fields);
    
    // Pipeline multiple XADD commands
    bool xadd_pipeline(const std::string& stream,
                       const std::vector<std::vector<std::pair<std::string, std::string>>>& items);
    
    // Serialize tick to Redis fields
    std::vector<std::pair<std::string, std::string>> tick_to_fields(const Tick& tick);
    
    // Serialize bar to Redis fields
    std::vector<std::pair<std::string, std::string>> bar_to_fields(const OHLCVBar& bar);
    
    // =========================================================================
    // ASYNC WORKER
    // =========================================================================
    
    // Start async worker thread
    void start_worker();
    
    // Stop async worker
    void stop_worker();
    
    // Worker thread function
    void worker_loop();
    
    // Process queued items
    void process_queue();
    
    // =========================================================================
    // RECONNECTION
    // =========================================================================
    
    bool ensure_connected();
    void handle_disconnect();
    
private:
    DataPublisherConfig config_;
    
    // Redis connection
    redisContext* redis_ctx_{nullptr};
    std::mutex redis_mutex_;
    std::atomic<bool> connected_{false};
    
    // Async queue
    std::queue<QueueItem> publish_queue_;
    mutable std::mutex queue_mutex_;
    std::condition_variable queue_cv_;
    
    // Worker thread
    std::thread worker_thread_;
    std::atomic<bool> worker_running_{false};
    
    // Statistics
    PublisherStats stats_;
    
    // Reconnection state
    uint32_t reconnect_attempts_{0};
};

// =============================================================================
// FACTORY
// =============================================================================

std::unique_ptr<DataPublisher> create_data_publisher(const DataPublisherConfig& config);

// Create from credentials file
std::unique_ptr<DataPublisher> create_data_publisher_from_config(
    const std::string& config_path);

} // namespace mft::market_data


