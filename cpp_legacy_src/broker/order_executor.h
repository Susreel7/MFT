// =============================================================================
// MFT Trading System - Order Executor
// =============================================================================
// High-level order execution with:
// - Rate limiting
// - API error handling
// - Retry logic
// - Order validation
// =============================================================================

#pragma once

#include "broker_adapter.h"
#include "kite_types.h"
#include "../utils/logger.h"

#include <memory>
#include <mutex>
#include <atomic>
#include <chrono>
#include <queue>
#include <functional>
#include <condition_variable>

namespace mft::broker {

// =============================================================================
// Order Executor Configuration (from config files)
// =============================================================================

struct OrderExecutorConfig {
    // Rate limiting
    int max_orders_per_second{10};
    int max_orders_per_minute{180};
    
    // Retry configuration
    int max_retries{3};
    int base_retry_delay_ms{500};
    double retry_backoff_multiplier{2.0};
    int max_retry_delay_ms{5000};
    
    // Validation
    bool validate_before_submit{true};
    bool check_market_hours{true};
    int max_order_value{500000};         // Max order value in INR
    
    // Timeout
    int order_timeout_ms{30000};         // 30 seconds
    
    // Circuit breaker
    int circuit_breaker_threshold{5};    // Errors to trip
    int circuit_breaker_timeout_ms{60000}; // 1 minute cooldown
};

// =============================================================================
// Order Result
// =============================================================================

struct OrderResult {
    bool success{false};
    std::string order_id;
    std::string error_code;
    std::string error_message;
    int retry_count{0};
    std::chrono::microseconds latency{0};
    std::chrono::system_clock::time_point timestamp;
    
    explicit operator bool() const { return success; }
};

// =============================================================================
// Order Validation Result
// =============================================================================

struct ValidationResult {
    bool valid{true};
    std::vector<std::string> errors;
    std::vector<std::string> warnings;
    
    explicit operator bool() const { return valid; }
};

// =============================================================================
// Order Executor Statistics
// =============================================================================

struct OrderExecutorStats {
    std::atomic<uint64_t> orders_placed{0};
    std::atomic<uint64_t> orders_modified{0};
    std::atomic<uint64_t> orders_cancelled{0};
    std::atomic<uint64_t> orders_succeeded{0};
    std::atomic<uint64_t> orders_failed{0};
    std::atomic<uint64_t> orders_retried{0};
    std::atomic<uint64_t> rate_limited{0};
    std::atomic<uint64_t> validation_failures{0};
    std::atomic<uint64_t> circuit_breaker_trips{0};
    
    // Latency tracking (microseconds)
    std::atomic<uint64_t> total_latency_us{0};
    std::atomic<uint64_t> min_latency_us{UINT64_MAX};
    std::atomic<uint64_t> max_latency_us{0};
    
    double avg_latency_ms() const {
        auto total = orders_placed.load();
        return total > 0 
            ? static_cast<double>(total_latency_us) / total / 1000.0 
            : 0.0;
    }
    
    double success_rate() const {
        auto total = orders_placed.load();
        return total > 0
            ? static_cast<double>(orders_succeeded) / total * 100.0
            : 0.0;
    }
    
    void reset() {
        orders_placed = 0;
        orders_modified = 0;
        orders_cancelled = 0;
        orders_succeeded = 0;
        orders_failed = 0;
        orders_retried = 0;
        rate_limited = 0;
        validation_failures = 0;
        circuit_breaker_trips = 0;
        total_latency_us = 0;
        min_latency_us = UINT64_MAX;
        max_latency_us = 0;
    }
};

// =============================================================================
// Order Executor
// =============================================================================

class OrderExecutor {
public:
    explicit OrderExecutor(std::shared_ptr<BrokerAdapter> broker,
                          const OrderExecutorConfig& config = OrderExecutorConfig{});
    ~OrderExecutor();
    
    // Non-copyable
    OrderExecutor(const OrderExecutor&) = delete;
    OrderExecutor& operator=(const OrderExecutor&) = delete;
    
    // =========================================================================
    // ORDER OPERATIONS
    // =========================================================================
    
    // Place order with retry and rate limiting
    OrderResult place_order(const OrderParams& params);
    
    // Modify order
    OrderResult modify_order(const std::string& order_id,
                            const ModifyOrderParams& params);
    
    // Cancel order
    OrderResult cancel_order(const std::string& order_id,
                            const std::string& variety = "regular");
    
    // =========================================================================
    // VALIDATION
    // =========================================================================
    
    // Validate order before submission
    ValidationResult validate_order(const OrderParams& params) const;
    
    // =========================================================================
    // RATE LIMITING
    // =========================================================================
    
    // Check if can place order (rate limit check)
    bool can_place_order() const;
    
    // Get time until next allowed order
    std::chrono::milliseconds time_until_next_order() const;
    
    // =========================================================================
    // CIRCUIT BREAKER
    // =========================================================================
    
    // Check circuit breaker state
    bool is_circuit_open() const;
    
    // Reset circuit breaker manually
    void reset_circuit_breaker();
    
    // =========================================================================
    // STATISTICS
    // =========================================================================
    
    const OrderExecutorStats& get_stats() const { return stats_; }
    void reset_stats() { stats_.reset(); }
    
    // =========================================================================
    // CONFIGURATION
    // =========================================================================
    
    void update_config(const OrderExecutorConfig& config);
    const OrderExecutorConfig& get_config() const { return config_; }
    
private:
    std::shared_ptr<BrokerAdapter> broker_;
    OrderExecutorConfig config_;
    OrderExecutorStats stats_;
    
    // Rate limiting
    mutable std::mutex rate_mutex_;
    std::chrono::steady_clock::time_point last_order_time_;
    std::atomic<uint32_t> orders_this_second_{0};
    std::atomic<uint32_t> orders_this_minute_{0};
    
    // Circuit breaker
    mutable std::mutex circuit_mutex_;
    std::atomic<uint32_t> consecutive_errors_{0};
    std::atomic<bool> circuit_open_{false};
    std::chrono::steady_clock::time_point circuit_open_time_;
    
    // Internal methods
    bool wait_for_rate_limit();
    void record_success();
    void record_failure(const std::string& error);
    void update_latency(std::chrono::microseconds latency);
    
    // Retry logic
    template<typename Func>
    OrderResult execute_with_retry(const std::string& operation, Func&& func);
    
    // Error classification
    bool is_retryable_error(const std::string& error_type) const;
    bool is_rate_limit_error(const std::string& error_type) const;
};

// =============================================================================
// Factory
// =============================================================================

std::unique_ptr<OrderExecutor> create_order_executor(
    std::shared_ptr<BrokerAdapter> broker,
    const std::string& config_path = "");

} // namespace mft::broker

