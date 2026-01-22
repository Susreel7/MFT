// =============================================================================
// MFT Trading System - Prometheus Metrics Exporter
// =============================================================================
// Centralized metrics collection using Prometheus format
// All services expose /metrics endpoint scraped by Prometheus
// =============================================================================

#pragma once

#include <string>
#include <memory>
#include <mutex>
#include <unordered_map>
#include <atomic>
#include <chrono>
#include <vector>
#include <sstream>
#include <cmath>

namespace mft::monitoring {

// =============================================================================
// Metric Types
// =============================================================================

// Counter - monotonically increasing value
class Counter {
public:
    explicit Counter(const std::string& name, const std::string& help = "")
        : name_(name), help_(help), value_(0) {}
    
    void inc(double amount = 1.0) {
        value_ += amount;
    }
    
    double value() const { return value_.load(); }
    const std::string& name() const { return name_; }
    const std::string& help() const { return help_; }
    
    std::string to_prometheus() const {
        std::stringstream ss;
        if (!help_.empty()) {
            ss << "# HELP " << name_ << " " << help_ << "\n";
        }
        ss << "# TYPE " << name_ << " counter\n";
        ss << name_ << " " << value_.load() << "\n";
        return ss.str();
    }
    
private:
    std::string name_;
    std::string help_;
    std::atomic<double> value_;
};

// Gauge - value that can go up and down
class Gauge {
public:
    explicit Gauge(const std::string& name, const std::string& help = "")
        : name_(name), help_(help), value_(0) {}
    
    void set(double value) { value_ = value; }
    void inc(double amount = 1.0) { value_ += amount; }
    void dec(double amount = 1.0) { value_ -= amount; }
    
    double value() const { return value_.load(); }
    const std::string& name() const { return name_; }
    const std::string& help() const { return help_; }
    
    std::string to_prometheus() const {
        std::stringstream ss;
        if (!help_.empty()) {
            ss << "# HELP " << name_ << " " << help_ << "\n";
        }
        ss << "# TYPE " << name_ << " gauge\n";
        ss << name_ << " " << value_.load() << "\n";
        return ss.str();
    }
    
private:
    std::string name_;
    std::string help_;
    std::atomic<double> value_;
};

// Histogram - distribution of values
class Histogram {
public:
    Histogram(const std::string& name, const std::string& help,
              const std::vector<double>& buckets)
        : name_(name), help_(help), buckets_(buckets)
        , bucket_counts_(buckets.size() + 1, 0)  // +1 for +Inf
        , sum_(0), count_(0) {}
    
    void observe(double value) {
        std::lock_guard lock(mutex_);
        
        // Find bucket and increment
        for (size_t i = 0; i < buckets_.size(); ++i) {
            if (value <= buckets_[i]) {
                bucket_counts_[i]++;
            }
        }
        // Always increment +Inf bucket
        bucket_counts_.back()++;
        
        sum_ += value;
        count_++;
    }
    
    double sum() const { return sum_; }
    uint64_t count() const { return count_; }
    const std::string& name() const { return name_; }
    
    std::string to_prometheus() const {
        std::lock_guard lock(mutex_);
        std::stringstream ss;
        
        if (!help_.empty()) {
            ss << "# HELP " << name_ << " " << help_ << "\n";
        }
        ss << "# TYPE " << name_ << " histogram\n";
        
        // Output bucket counts
        uint64_t cumulative = 0;
        for (size_t i = 0; i < buckets_.size(); ++i) {
            cumulative += bucket_counts_[i];
            ss << name_ << "_bucket{le=\"" << buckets_[i] << "\"} " << cumulative << "\n";
        }
        ss << name_ << "_bucket{le=\"+Inf\"} " << bucket_counts_.back() << "\n";
        
        ss << name_ << "_sum " << sum_ << "\n";
        ss << name_ << "_count " << count_ << "\n";
        
        return ss.str();
    }
    
private:
    std::string name_;
    std::string help_;
    std::vector<double> buckets_;
    mutable std::mutex mutex_;
    std::vector<uint64_t> bucket_counts_;
    double sum_;
    uint64_t count_;
};

// =============================================================================
// Labeled Metrics
// =============================================================================

class LabeledCounter {
public:
    LabeledCounter(const std::string& name, const std::string& help,
                   const std::vector<std::string>& label_names)
        : name_(name), help_(help), label_names_(label_names) {}
    
    void inc(const std::vector<std::string>& label_values, double amount = 1.0) {
        std::string key = make_key(label_values);
        std::lock_guard lock(mutex_);
        counters_[key] += amount;
    }
    
    std::string to_prometheus() const {
        std::lock_guard lock(mutex_);
        std::stringstream ss;
        
        if (!help_.empty()) {
            ss << "# HELP " << name_ << " " << help_ << "\n";
        }
        ss << "# TYPE " << name_ << " counter\n";
        
        for (const auto& [key, value] : counters_) {
            ss << name_ << "{" << key << "} " << value << "\n";
        }
        
        return ss.str();
    }
    
private:
    std::string make_key(const std::vector<std::string>& values) const {
        std::stringstream ss;
        for (size_t i = 0; i < label_names_.size() && i < values.size(); ++i) {
            if (i > 0) ss << ",";
            ss << label_names_[i] << "=\"" << values[i] << "\"";
        }
        return ss.str();
    }
    
    std::string name_;
    std::string help_;
    std::vector<std::string> label_names_;
    mutable std::mutex mutex_;
    std::unordered_map<std::string, double> counters_;
};

// =============================================================================
// Metrics Registry
// =============================================================================

class MetricsRegistry {
public:
    static MetricsRegistry& instance() {
        static MetricsRegistry registry;
        return registry;
    }
    
    // Register metrics
    Counter& counter(const std::string& name, const std::string& help = "") {
        std::lock_guard lock(mutex_);
        auto it = counters_.find(name);
        if (it != counters_.end()) {
            return *it->second;
        }
        counters_[name] = std::make_unique<Counter>(name, help);
        return *counters_[name];
    }
    
    Gauge& gauge(const std::string& name, const std::string& help = "") {
        std::lock_guard lock(mutex_);
        auto it = gauges_.find(name);
        if (it != gauges_.end()) {
            return *it->second;
        }
        gauges_[name] = std::make_unique<Gauge>(name, help);
        return *gauges_[name];
    }
    
    Histogram& histogram(const std::string& name, const std::string& help,
                         const std::vector<double>& buckets) {
        std::lock_guard lock(mutex_);
        auto it = histograms_.find(name);
        if (it != histograms_.end()) {
            return *it->second;
        }
        histograms_[name] = std::make_unique<Histogram>(name, help, buckets);
        return *histograms_[name];
    }
    
    LabeledCounter& labeled_counter(const std::string& name, const std::string& help,
                                    const std::vector<std::string>& labels) {
        std::lock_guard lock(mutex_);
        auto it = labeled_counters_.find(name);
        if (it != labeled_counters_.end()) {
            return *it->second;
        }
        labeled_counters_[name] = std::make_unique<LabeledCounter>(name, help, labels);
        return *labeled_counters_[name];
    }
    
    // Export all metrics in Prometheus format
    std::string collect() const {
        std::lock_guard lock(mutex_);
        std::stringstream ss;
        
        for (const auto& [name, counter] : counters_) {
            ss << counter->to_prometheus();
        }
        for (const auto& [name, gauge] : gauges_) {
            ss << gauge->to_prometheus();
        }
        for (const auto& [name, histogram] : histograms_) {
            ss << histogram->to_prometheus();
        }
        for (const auto& [name, counter] : labeled_counters_) {
            ss << counter->to_prometheus();
        }
        
        return ss.str();
    }
    
    void reset() {
        std::lock_guard lock(mutex_);
        counters_.clear();
        gauges_.clear();
        histograms_.clear();
        labeled_counters_.clear();
    }
    
private:
    MetricsRegistry() = default;
    
    mutable std::mutex mutex_;
    std::unordered_map<std::string, std::unique_ptr<Counter>> counters_;
    std::unordered_map<std::string, std::unique_ptr<Gauge>> gauges_;
    std::unordered_map<std::string, std::unique_ptr<Histogram>> histograms_;
    std::unordered_map<std::string, std::unique_ptr<LabeledCounter>> labeled_counters_;
};

// =============================================================================
// Trading-Specific Metrics
// =============================================================================

class TradingMetrics {
public:
    static TradingMetrics& instance() {
        static TradingMetrics metrics;
        return metrics;
    }
    
    // Counters
    Counter& orders_total;
    Counter& trades_total;
    Counter& signals_total;
    Counter& orders_rejected;
    Counter& api_errors;
    
    // Gauges
    Gauge& open_positions;
    Gauge& unrealized_pnl;
    Gauge& realized_pnl_today;
    Gauge& margin_used;
    Gauge& margin_available;
    Gauge& consecutive_losses;
    
    // Histograms (latencies in milliseconds)
    Histogram& order_latency_ms;
    Histogram& fill_latency_ms;
    Histogram& slippage_percent;
    Histogram& signal_latency_ms;
    
    // Labeled counters
    LabeledCounter& orders_by_status;
    LabeledCounter& trades_by_strategy;
    LabeledCounter& errors_by_type;
    
    // Helper methods
    void record_order_placed() { orders_total.inc(); }
    void record_order_rejected() { orders_rejected.inc(); }
    void record_trade(const std::string& strategy) {
        trades_total.inc();
        trades_by_strategy.inc({strategy});
    }
    void record_signal() { signals_total.inc(); }
    
    void set_position_count(int count) { open_positions.set(count); }
    void set_unrealized_pnl(double pnl) { unrealized_pnl.set(pnl); }
    void set_realized_pnl(double pnl) { realized_pnl_today.set(pnl); }
    void set_margin(double used, double available) {
        margin_used.set(used);
        margin_available.set(available);
    }
    
    void record_order_latency(double ms) { order_latency_ms.observe(ms); }
    void record_fill_latency(double ms) { fill_latency_ms.observe(ms); }
    void record_slippage(double percent) { slippage_percent.observe(percent); }
    
private:
    TradingMetrics()
        : orders_total(MetricsRegistry::instance().counter(
              "mft_orders_total", "Total orders placed"))
        , trades_total(MetricsRegistry::instance().counter(
              "mft_trades_total", "Total trades executed"))
        , signals_total(MetricsRegistry::instance().counter(
              "mft_signals_total", "Total signals generated"))
        , orders_rejected(MetricsRegistry::instance().counter(
              "mft_orders_rejected_total", "Total orders rejected"))
        , api_errors(MetricsRegistry::instance().counter(
              "mft_api_errors_total", "Total API errors"))
        , open_positions(MetricsRegistry::instance().gauge(
              "mft_open_positions", "Current open positions"))
        , unrealized_pnl(MetricsRegistry::instance().gauge(
              "mft_unrealized_pnl", "Unrealized P&L"))
        , realized_pnl_today(MetricsRegistry::instance().gauge(
              "mft_realized_pnl_today", "Realized P&L today"))
        , margin_used(MetricsRegistry::instance().gauge(
              "mft_margin_used", "Margin used"))
        , margin_available(MetricsRegistry::instance().gauge(
              "mft_margin_available", "Margin available"))
        , consecutive_losses(MetricsRegistry::instance().gauge(
              "mft_consecutive_losses", "Consecutive losing trades"))
        , order_latency_ms(MetricsRegistry::instance().histogram(
              "mft_order_latency_ms", "Order placement latency",
              {1, 5, 10, 25, 50, 100, 250, 500, 1000, 5000}))
        , fill_latency_ms(MetricsRegistry::instance().histogram(
              "mft_fill_latency_ms", "Order fill latency",
              {10, 50, 100, 250, 500, 1000, 2500, 5000, 10000}))
        , slippage_percent(MetricsRegistry::instance().histogram(
              "mft_slippage_percent", "Slippage percentage",
              {0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0}))
        , signal_latency_ms(MetricsRegistry::instance().histogram(
              "mft_signal_latency_ms", "Signal generation latency",
              {0.1, 0.5, 1, 5, 10, 25, 50, 100}))
        , orders_by_status(MetricsRegistry::instance().labeled_counter(
              "mft_orders_by_status", "Orders by status", {"status"}))
        , trades_by_strategy(MetricsRegistry::instance().labeled_counter(
              "mft_trades_by_strategy", "Trades by strategy", {"strategy"}))
        , errors_by_type(MetricsRegistry::instance().labeled_counter(
              "mft_errors_by_type", "Errors by type", {"type"}))
    {}
};

// =============================================================================
// Service Metrics (per-service)
// =============================================================================

class ServiceMetrics {
public:
    ServiceMetrics(const std::string& service_name)
        : service_name_(service_name)
        , requests_total_(MetricsRegistry::instance().labeled_counter(
              "mft_http_requests_total", "HTTP requests", {"service", "method", "path"}))
        , request_latency_(MetricsRegistry::instance().histogram(
              "mft_http_request_duration_ms_" + service_name, "Request duration",
              {1, 5, 10, 25, 50, 100, 250, 500, 1000}))
        , errors_total_(MetricsRegistry::instance().labeled_counter(
              "mft_http_errors_total", "HTTP errors", {"service", "code"}))
        , uptime_(MetricsRegistry::instance().gauge(
              "mft_service_uptime_seconds_" + service_name, "Service uptime"))
        , start_time_(std::chrono::steady_clock::now())
    {}
    
    void record_request(const std::string& method, const std::string& path, double latency_ms) {
        requests_total_.inc({service_name_, method, path});
        request_latency_.observe(latency_ms);
    }
    
    void record_error(int status_code) {
        errors_total_.inc({service_name_, std::to_string(status_code)});
    }
    
    void update_uptime() {
        auto now = std::chrono::steady_clock::now();
        auto uptime = std::chrono::duration_cast<std::chrono::seconds>(now - start_time_);
        uptime_.set(static_cast<double>(uptime.count()));
    }
    
private:
    std::string service_name_;
    LabeledCounter& requests_total_;
    Histogram& request_latency_;
    LabeledCounter& errors_total_;
    Gauge& uptime_;
    std::chrono::steady_clock::time_point start_time_;
};

// =============================================================================
// Convenience Macros
// =============================================================================

#define MFT_COUNTER(name, help) \
    mft::monitoring::MetricsRegistry::instance().counter(name, help)

#define MFT_GAUGE(name, help) \
    mft::monitoring::MetricsRegistry::instance().gauge(name, help)

#define MFT_HISTOGRAM(name, help, buckets) \
    mft::monitoring::MetricsRegistry::instance().histogram(name, help, buckets)

#define MFT_METRICS() \
    mft::monitoring::MetricsRegistry::instance().collect()

#define MFT_TRADING_METRICS() \
    mft::monitoring::TradingMetrics::instance()

} // namespace mft::monitoring

