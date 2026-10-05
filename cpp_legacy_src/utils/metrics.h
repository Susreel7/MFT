#pragma once

/**
 * @file metrics.h
 * @brief High-Performance Prometheus-compatible Metrics for MFT Trading System
 * 
 * Optimized for ultra-low latency with:
 * - Lock-free counters and gauges
 * - Atomic histogram updates (no mutex)
 * - Pre-allocated memory for metrics
 * - Minimal allocation during hot paths
 */

#include <string>
#include <memory>
#include <atomic>
#include <unordered_map>
#include <vector>
#include <array>
#include <chrono>
#include <sstream>
#include <cmath>
#include <shared_mutex>

namespace mft {
namespace utils {

// =============================================================================
// MFT Metrics Performance Constants
// =============================================================================

struct MFTMetricsDefaults {
    // Pre-allocated histogram buckets
    static constexpr size_t MAX_HISTOGRAM_BUCKETS = 32;
    
    // Metrics export buffer size
    static constexpr size_t EXPORT_BUFFER_SIZE = 1 << 20;  // 1MB
};

// =============================================================================
// Labels (kept simple for performance)
// =============================================================================

using Labels = std::unordered_map<std::string, std::string>;

inline std::string formatLabels(const Labels& labels) {
    if (labels.empty()) return "";
    
    std::string result = "{";
    bool first = true;
    for (const auto& [key, value] : labels) {
        if (!first) result += ",";
        result += key + "=\"" + value + "\"";
        first = false;
    }
    result += "}";
    return result;
}

// =============================================================================
// Lock-Free Counter
// =============================================================================

/**
 * @brief Lock-free counter for high-frequency increments
 * Uses relaxed memory ordering for maximum performance
 */
class Counter {
public:
    Counter(const std::string& name, const std::string& help, const Labels& labels = {})
        : name_(name), help_(help), labels_(labels), value_(0) {}
    
    // Ultra-fast increment (most common operation)
    void inc() noexcept {
        value_.fetch_add(1, std::memory_order_relaxed);
    }
    
    void inc(int64_t n) noexcept {
        if (n > 0) value_.fetch_add(n, std::memory_order_relaxed);
    }
    
    void inc(double n) noexcept {
        if (n > 0) {
            // For double, we need CAS loop (less common)
            double current = double_value_.load(std::memory_order_relaxed);
            while (!double_value_.compare_exchange_weak(current, current + n,
                   std::memory_order_relaxed, std::memory_order_relaxed)) {}
        }
    }
    
    int64_t value() const noexcept {
        return value_.load(std::memory_order_relaxed);
    }
    
    double doubleValue() const noexcept {
        return double_value_.load(std::memory_order_relaxed) + 
               static_cast<double>(value_.load(std::memory_order_relaxed));
    }
    
    void reset() noexcept {
        value_.store(0, std::memory_order_relaxed);
        double_value_.store(0.0, std::memory_order_relaxed);
    }
    
    const std::string& name() const { return name_; }
    const std::string& help() const { return help_; }
    const Labels& labels() const { return labels_; }
    
    std::string toPrometheus() const {
        std::ostringstream oss;
        oss << "# HELP " << name_ << " " << help_ << "\n";
        oss << "# TYPE " << name_ << " counter\n";
        oss << name_ << formatLabels(labels_) << " " << doubleValue() << "\n";
        return oss.str();
    }
    
private:
    std::string name_;
    std::string help_;
    Labels labels_;
    std::atomic<int64_t> value_;
    std::atomic<double> double_value_{0.0};
};

// =============================================================================
// Lock-Free Gauge
// =============================================================================

/**
 * @brief Lock-free gauge for value that can go up or down
 */
class Gauge {
public:
    Gauge(const std::string& name, const std::string& help, const Labels& labels = {})
        : name_(name), help_(help), labels_(labels), value_(0) {}
    
    void set(double value) noexcept {
        value_.store(value, std::memory_order_relaxed);
    }
    
    void set(int64_t value) noexcept {
        value_.store(static_cast<double>(value), std::memory_order_relaxed);
    }
    
    void inc() noexcept {
        double current = value_.load(std::memory_order_relaxed);
        while (!value_.compare_exchange_weak(current, current + 1.0,
               std::memory_order_relaxed, std::memory_order_relaxed)) {}
    }
    
    void inc(double n) noexcept {
        double current = value_.load(std::memory_order_relaxed);
        while (!value_.compare_exchange_weak(current, current + n,
               std::memory_order_relaxed, std::memory_order_relaxed)) {}
    }
    
    void dec() noexcept {
        double current = value_.load(std::memory_order_relaxed);
        while (!value_.compare_exchange_weak(current, current - 1.0,
               std::memory_order_relaxed, std::memory_order_relaxed)) {}
    }
    
    void dec(double n) noexcept {
        double current = value_.load(std::memory_order_relaxed);
        while (!value_.compare_exchange_weak(current, current - n,
               std::memory_order_relaxed, std::memory_order_relaxed)) {}
    }
    
    double value() const noexcept {
        return value_.load(std::memory_order_relaxed);
    }
    
    void setToCurrentTime() noexcept {
        auto now = std::chrono::system_clock::now();
        auto epoch = now.time_since_epoch();
        auto seconds = std::chrono::duration_cast<std::chrono::seconds>(epoch);
        set(static_cast<double>(seconds.count()));
    }
    
    const std::string& name() const { return name_; }
    const std::string& help() const { return help_; }
    const Labels& labels() const { return labels_; }
    
    std::string toPrometheus() const {
        std::ostringstream oss;
        oss << "# HELP " << name_ << " " << help_ << "\n";
        oss << "# TYPE " << name_ << " gauge\n";
        oss << name_ << formatLabels(labels_) << " " << value() << "\n";
        return oss.str();
    }
    
private:
    std::string name_;
    std::string help_;
    Labels labels_;
    std::atomic<double> value_;
};

// =============================================================================
// Lock-Free Histogram (Fixed Buckets)
// =============================================================================

/**
 * @brief Lock-free histogram with pre-defined buckets
 * Uses atomic increments for each bucket - no locks on hot path
 */
class Histogram {
public:
    static constexpr size_t MAX_BUCKETS = MFTMetricsDefaults::MAX_HISTOGRAM_BUCKETS;
    
    // Default latency buckets (in seconds) - optimized for MFT
    static std::vector<double> defaultBuckets() {
        return {
            0.000001, 0.000005, 0.00001, 0.00005,  // 1us, 5us, 10us, 50us
            0.0001, 0.0005, 0.001, 0.005,          // 100us, 500us, 1ms, 5ms
            0.01, 0.05, 0.1, 0.5, 1.0, 5.0         // 10ms, 50ms, 100ms, 500ms, 1s, 5s
        };
    }
    
    // Microsecond buckets for ultra-low latency
    static std::vector<double> microBuckets() {
        return {
            0.0000001, 0.0000005, 0.000001, 0.000005,  // 100ns, 500ns, 1us, 5us
            0.00001, 0.00005, 0.0001, 0.0005,          // 10us, 50us, 100us, 500us
            0.001, 0.005, 0.01                          // 1ms, 5ms, 10ms
        };
    }
    
    Histogram(const std::string& name,
              const std::string& help,
              const std::vector<double>& buckets = defaultBuckets(),
              const Labels& labels = {})
        : name_(name), help_(help), labels_(labels), count_(0), sum_(0) 
    {
        // Copy and sort buckets
        bucket_bounds_.fill(std::numeric_limits<double>::infinity());
        num_buckets_ = std::min(buckets.size(), MAX_BUCKETS);
        
        for (size_t i = 0; i < num_buckets_; ++i) {
            bucket_bounds_[i] = buckets[i];
            bucket_counts_[i].store(0, std::memory_order_relaxed);
        }
        bucket_counts_[num_buckets_].store(0, std::memory_order_relaxed);  // +Inf bucket
    }
    
    /**
     * @brief Observe a value - lock-free, O(buckets) time
     */
    void observe(double value) noexcept {
        // Increment count and sum atomically
        count_.fetch_add(1, std::memory_order_relaxed);
        
        // Atomic sum update
        double current = sum_.load(std::memory_order_relaxed);
        while (!sum_.compare_exchange_weak(current, current + value,
               std::memory_order_relaxed, std::memory_order_relaxed)) {}
        
        // Find bucket and increment (all buckets <= value get incremented for cumulative)
        // For Prometheus format, we need cumulative counts
        for (size_t i = 0; i <= num_buckets_; ++i) {
            if (i == num_buckets_ || value <= bucket_bounds_[i]) {
                // Increment this and all subsequent buckets
                for (size_t j = i; j <= num_buckets_; ++j) {
                    bucket_counts_[j].fetch_add(1, std::memory_order_relaxed);
                }
                break;
            }
        }
    }
    
    /**
     * @brief Observe time since start (for latency measurements)
     */
    void observeSince(std::chrono::steady_clock::time_point start) noexcept {
        auto end = std::chrono::steady_clock::now();
        auto duration = std::chrono::duration<double>(end - start);
        observe(duration.count());
    }
    
    uint64_t count() const noexcept {
        return count_.load(std::memory_order_relaxed);
    }
    
    double sum() const noexcept {
        return sum_.load(std::memory_order_relaxed);
    }
    
    const std::string& name() const { return name_; }
    const std::string& help() const { return help_; }
    const Labels& labels() const { return labels_; }
    
    std::string toPrometheus() const {
        std::ostringstream oss;
        oss << "# HELP " << name_ << " " << help_ << "\n";
        oss << "# TYPE " << name_ << " histogram\n";
        
        std::string label_str = formatLabels(labels_);
        std::string base_labels = labels_.empty() ? "" : label_str.substr(0, label_str.size() - 1) + ",";
        
        // Output bucket counts
        for (size_t i = 0; i < num_buckets_; ++i) {
            if (labels_.empty()) {
                oss << name_ << "_bucket{le=\"" << bucket_bounds_[i] << "\"} " 
                    << bucket_counts_[i].load(std::memory_order_relaxed) << "\n";
            } else {
                oss << name_ << "_bucket" << base_labels << "le=\"" << bucket_bounds_[i] << "\"} "
                    << bucket_counts_[i].load(std::memory_order_relaxed) << "\n";
            }
        }
        
        // +Inf bucket
        if (labels_.empty()) {
            oss << name_ << "_bucket{le=\"+Inf\"} " 
                << bucket_counts_[num_buckets_].load(std::memory_order_relaxed) << "\n";
        } else {
            oss << name_ << "_bucket" << base_labels << "le=\"+Inf\"} "
                << bucket_counts_[num_buckets_].load(std::memory_order_relaxed) << "\n";
        }
        
        oss << name_ << "_sum" << formatLabels(labels_) << " " << sum() << "\n";
        oss << name_ << "_count" << formatLabels(labels_) << " " << count() << "\n";
        
        return oss.str();
    }
    
private:
    std::string name_;
    std::string help_;
    Labels labels_;
    
    size_t num_buckets_;
    std::array<double, MAX_BUCKETS> bucket_bounds_;
    std::array<std::atomic<uint64_t>, MAX_BUCKETS + 1> bucket_counts_;
    
    std::atomic<uint64_t> count_;
    std::atomic<double> sum_;
};

// =============================================================================
// RAII Timer for Histogram
// =============================================================================

/**
 * @brief RAII timer that records duration to histogram on destruction
 */
class ScopedTimer {
public:
    explicit ScopedTimer(Histogram& histogram) noexcept
        : histogram_(histogram), start_(std::chrono::steady_clock::now()) {}
    
    ~ScopedTimer() {
        histogram_.observeSince(start_);
    }
    
    // Get elapsed time so far
    double elapsedSeconds() const noexcept {
        auto end = std::chrono::steady_clock::now();
        return std::chrono::duration<double>(end - start_).count();
    }
    
    int64_t elapsedMicros() const noexcept {
        auto end = std::chrono::steady_clock::now();
        return std::chrono::duration_cast<std::chrono::microseconds>(end - start_).count();
    }
    
    int64_t elapsedNanos() const noexcept {
        auto end = std::chrono::steady_clock::now();
        return std::chrono::duration_cast<std::chrono::nanoseconds>(end - start_).count();
    }
    
private:
    Histogram& histogram_;
    std::chrono::steady_clock::time_point start_;
};

// =============================================================================
// Metric Registry (Thread-Safe)
// =============================================================================

/**
 * @brief Central registry for all metrics
 * Registration uses locks, but metric updates are lock-free
 */
class MetricRegistry {
public:
    static MetricRegistry& instance() {
        static MetricRegistry registry;
        return registry;
    }
    
    std::shared_ptr<Counter> registerCounter(
        const std::string& name,
        const std::string& help,
        const Labels& labels = {}) 
    {
        std::unique_lock<std::shared_mutex> lock(mutex_);
        
        auto key = makeKey(name, labels);
        auto it = counters_.find(key);
        if (it != counters_.end()) {
            return it->second;
        }
        
        auto counter = std::make_shared<Counter>(name, help, labels);
        counters_[key] = counter;
        return counter;
    }
    
    std::shared_ptr<Gauge> registerGauge(
        const std::string& name,
        const std::string& help,
        const Labels& labels = {}) 
    {
        std::unique_lock<std::shared_mutex> lock(mutex_);
        
        auto key = makeKey(name, labels);
        auto it = gauges_.find(key);
        if (it != gauges_.end()) {
            return it->second;
        }
        
        auto gauge = std::make_shared<Gauge>(name, help, labels);
        gauges_[key] = gauge;
        return gauge;
    }
    
    std::shared_ptr<Histogram> registerHistogram(
        const std::string& name,
        const std::string& help,
        const std::vector<double>& buckets = Histogram::defaultBuckets(),
        const Labels& labels = {}) 
    {
        std::unique_lock<std::shared_mutex> lock(mutex_);
        
        auto key = makeKey(name, labels);
        auto it = histograms_.find(key);
        if (it != histograms_.end()) {
            return it->second;
        }
        
        auto histogram = std::make_shared<Histogram>(name, help, buckets, labels);
        histograms_[key] = histogram;
        return histogram;
    }
    
    std::shared_ptr<Counter> getCounter(const std::string& name, const Labels& labels = {}) {
        std::shared_lock<std::shared_mutex> lock(mutex_);
        auto it = counters_.find(makeKey(name, labels));
        return (it != counters_.end()) ? it->second : nullptr;
    }
    
    std::shared_ptr<Gauge> getGauge(const std::string& name, const Labels& labels = {}) {
        std::shared_lock<std::shared_mutex> lock(mutex_);
        auto it = gauges_.find(makeKey(name, labels));
        return (it != gauges_.end()) ? it->second : nullptr;
    }
    
    std::shared_ptr<Histogram> getHistogram(const std::string& name, const Labels& labels = {}) {
        std::shared_lock<std::shared_mutex> lock(mutex_);
        auto it = histograms_.find(makeKey(name, labels));
        return (it != histograms_.end()) ? it->second : nullptr;
    }
    
    std::string toPrometheus() const {
        std::shared_lock<std::shared_mutex> lock(mutex_);
        
        std::string result;
        result.reserve(MFTMetricsDefaults::EXPORT_BUFFER_SIZE);
        
        for (const auto& [key, counter] : counters_) {
            result += counter->toPrometheus();
        }
        
        for (const auto& [key, gauge] : gauges_) {
            result += gauge->toPrometheus();
        }
        
        for (const auto& [key, histogram] : histograms_) {
            result += histogram->toPrometheus();
        }
        
        return result;
    }
    
    void clear() {
        std::unique_lock<std::shared_mutex> lock(mutex_);
        counters_.clear();
        gauges_.clear();
        histograms_.clear();
    }
    
private:
    MetricRegistry() = default;
    
    std::string makeKey(const std::string& name, const Labels& labels) const {
        return name + formatLabels(labels);
    }
    
    mutable std::shared_mutex mutex_;
    std::unordered_map<std::string, std::shared_ptr<Counter>> counters_;
    std::unordered_map<std::string, std::shared_ptr<Gauge>> gauges_;
    std::unordered_map<std::string, std::shared_ptr<Histogram>> histograms_;
};

// =============================================================================
// Pre-Defined MFT Metrics (Singleton Accessors)
// =============================================================================

namespace metrics {

// Trading metrics
inline Counter& tradesTotal() {
    static auto metric = MetricRegistry::instance().registerCounter(
        "mft_trades_total", "Total number of trades executed");
    return *metric;
}

inline Counter& tradesWon() {
    static auto metric = MetricRegistry::instance().registerCounter(
        "mft_trades_won_total", "Total number of winning trades");
    return *metric;
}

inline Counter& tradesLost() {
    static auto metric = MetricRegistry::instance().registerCounter(
        "mft_trades_lost_total", "Total number of losing trades");
    return *metric;
}

inline Gauge& pnlTotal() {
    static auto metric = MetricRegistry::instance().registerGauge(
        "mft_pnl_total", "Total P&L in INR");
    return *metric;
}

inline Gauge& pnlDaily() {
    static auto metric = MetricRegistry::instance().registerGauge(
        "mft_pnl_daily", "Daily P&L in INR");
    return *metric;
}

inline Gauge& openPositions() {
    static auto metric = MetricRegistry::instance().registerGauge(
        "mft_open_positions", "Number of open positions");
    return *metric;
}

// Order metrics
inline Counter& ordersPlaced() {
    static auto metric = MetricRegistry::instance().registerCounter(
        "mft_orders_placed_total", "Total orders placed");
    return *metric;
}

inline Counter& ordersFilled() {
    static auto metric = MetricRegistry::instance().registerCounter(
        "mft_orders_filled_total", "Total orders filled");
    return *metric;
}

inline Counter& ordersRejected() {
    static auto metric = MetricRegistry::instance().registerCounter(
        "mft_orders_rejected_total", "Total orders rejected");
    return *metric;
}

inline Histogram& orderLatency() {
    static auto metric = MetricRegistry::instance().registerHistogram(
        "mft_order_latency_seconds", "Order execution latency",
        Histogram::microBuckets());
    return *metric;
}

// Market data metrics
inline Counter& ticksReceived() {
    static auto metric = MetricRegistry::instance().registerCounter(
        "mft_ticks_received_total", "Total market data ticks received");
    return *metric;
}

inline Histogram& tickProcessingLatency() {
    static auto metric = MetricRegistry::instance().registerHistogram(
        "mft_tick_processing_latency_seconds", "Tick processing latency",
        Histogram::microBuckets());
    return *metric;
}

inline Histogram& featureCalculationLatency() {
    static auto metric = MetricRegistry::instance().registerHistogram(
        "mft_feature_calc_latency_seconds", "Feature calculation latency",
        Histogram::microBuckets());
    return *metric;
}

// Risk metrics
inline Counter& killSwitchActivations() {
    static auto metric = MetricRegistry::instance().registerCounter(
        "mft_killswitch_activations_total", "Total kill switch activations");
    return *metric;
}

inline Gauge& marginUtilization() {
    static auto metric = MetricRegistry::instance().registerGauge(
        "mft_margin_utilization_ratio", "Current margin utilization ratio");
    return *metric;
}

inline Gauge& portfolioDelta() {
    static auto metric = MetricRegistry::instance().registerGauge(
        "mft_portfolio_delta", "Portfolio net delta");
    return *metric;
}

inline Gauge& portfolioGamma() {
    static auto metric = MetricRegistry::instance().registerGauge(
        "mft_portfolio_gamma", "Portfolio net gamma");
    return *metric;
}

inline Gauge& portfolioVega() {
    static auto metric = MetricRegistry::instance().registerGauge(
        "mft_portfolio_vega", "Portfolio net vega");
    return *metric;
}

// System metrics
inline Gauge& serviceUptime() {
    static auto metric = MetricRegistry::instance().registerGauge(
        "mft_service_uptime_seconds", "Service uptime in seconds");
    return *metric;
}

inline Histogram& apiLatency() {
    static auto metric = MetricRegistry::instance().registerHistogram(
        "mft_api_latency_seconds", "Broker API latency",
        Histogram::defaultBuckets());
    return *metric;
}

inline Counter& apiErrors() {
    static auto metric = MetricRegistry::instance().registerCounter(
        "mft_api_errors_total", "Total API errors");
    return *metric;
}

inline Counter& websocketReconnects() {
    static auto metric = MetricRegistry::instance().registerCounter(
        "mft_websocket_reconnects_total", "WebSocket reconnection count");
    return *metric;
}

// Throughput metrics
inline Counter& messagesProcessed() {
    static auto metric = MetricRegistry::instance().registerCounter(
        "mft_messages_processed_total", "Total messages processed");
    return *metric;
}

inline Gauge& messagesPerSecond() {
    static auto metric = MetricRegistry::instance().registerGauge(
        "mft_messages_per_second", "Current message throughput");
    return *metric;
}

inline Gauge& queueDepth() {
    static auto metric = MetricRegistry::instance().registerGauge(
        "mft_queue_depth", "Current message queue depth");
    return *metric;
}

} // namespace metrics

// =============================================================================
// Convenience Macros
// =============================================================================

#define METRICS mft::utils::MetricRegistry::instance()

#define MFT_TIMER(histogram) mft::utils::ScopedTimer _mft_timer_##__LINE__(histogram)

#define MFT_TIME_BLOCK(histogram, code) \
    do { \
        auto _start = std::chrono::steady_clock::now(); \
        code; \
        (histogram).observeSince(_start); \
    } while(0)

} // namespace utils
} // namespace mft
