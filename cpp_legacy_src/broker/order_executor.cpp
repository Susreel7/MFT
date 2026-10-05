// =============================================================================
// MFT Trading System - Order Executor Implementation
// =============================================================================

#include "order_executor.h"
#include "../utils/logger.h"

#include <yaml-cpp/yaml.h>
#include <thread>
#include <filesystem>

namespace mft::broker {

// =============================================================================
// Constructor / Destructor
// =============================================================================

OrderExecutor::OrderExecutor(std::shared_ptr<BrokerAdapter> broker,
                             const OrderExecutorConfig& config)
    : broker_(std::move(broker))
    , config_(config)
    , last_order_time_(std::chrono::steady_clock::now())
{
    LOG_INFO("OrderExecutor initialized with max_retries={}, rate_limit={}/sec",
             config_.max_retries, config_.max_orders_per_second);
}

OrderExecutor::~OrderExecutor() = default;

// =============================================================================
// Order Operations
// =============================================================================

OrderResult OrderExecutor::place_order(const OrderParams& params) {
    // Validate first
    if (config_.validate_before_submit) {
        auto validation = validate_order(params);
        if (!validation) {
            OrderResult result;
            result.success = false;
            result.error_code = "VALIDATION_FAILED";
            result.error_message = validation.errors.empty() ? 
                "Validation failed" : validation.errors[0];
            result.timestamp = std::chrono::system_clock::now();
            
            stats_.validation_failures++;
            LOG_WARN("Order validation failed: {}", result.error_message);
            return result;
        }
    }
    
    // Check circuit breaker
    if (is_circuit_open()) {
        OrderResult result;
        result.success = false;
        result.error_code = "CIRCUIT_OPEN";
        result.error_message = "Circuit breaker is open - too many recent errors";
        result.timestamp = std::chrono::system_clock::now();
        
        LOG_WARN("Order blocked by circuit breaker");
        return result;
    }
    
    // Execute with retry
    return execute_with_retry("place_order", [this, &params]() {
        return broker_->place_order(params);
    });
}

OrderResult OrderExecutor::modify_order(const std::string& order_id,
                                        const ModifyOrderParams& params) {
    if (is_circuit_open()) {
        OrderResult result;
        result.success = false;
        result.error_code = "CIRCUIT_OPEN";
        result.error_message = "Circuit breaker is open";
        result.timestamp = std::chrono::system_clock::now();
        return result;
    }
    
    return execute_with_retry("modify_order", [this, &order_id, &params]() {
        return broker_->modify_order(order_id, params);
    });
}

OrderResult OrderExecutor::cancel_order(const std::string& order_id,
                                        const std::string& variety) {
    // Don't apply circuit breaker to cancellations - always try to cancel
    return execute_with_retry("cancel_order", [this, &order_id, &variety]() {
        return broker_->cancel_order(order_id, variety);
    });
}

// =============================================================================
// Validation
// =============================================================================

ValidationResult OrderExecutor::validate_order(const OrderParams& params) const {
    ValidationResult result;
    
    // Check quantity
    if (params.quantity == 0) {
        result.valid = false;
        result.errors.push_back("Quantity cannot be zero");
    }
    
    // Check symbol
    if (params.tradingsymbol.empty()) {
        result.valid = false;
        result.errors.push_back("Trading symbol is required");
    }
    
    // Check limit price for limit orders
    if (params.order_type == OrderType::LIMIT && params.price <= 0) {
        result.valid = false;
        result.errors.push_back("Limit price must be positive for limit orders");
    }
    
    // Check trigger price for SL orders
    if ((params.order_type == OrderType::SL || params.order_type == OrderType::SL_M) 
        && params.trigger_price <= 0) {
        result.valid = false;
        result.errors.push_back("Trigger price required for stop-loss orders");
    }
    
    // Check order value (approximate)
    double order_value = params.price * params.quantity;
    if (order_value > config_.max_order_value) {
        result.valid = false;
        result.errors.push_back(fmt::format(
            "Order value {} exceeds maximum allowed {}", 
            order_value, config_.max_order_value));
    }
    
    // Check market hours
    if (config_.check_market_hours) {
        auto now = std::chrono::system_clock::now();
        auto time = std::chrono::system_clock::to_time_t(now);
        std::tm local_tm;
#ifdef _WIN32
        localtime_s(&local_tm, &time);
#else
        localtime_r(&time, &local_tm);
#endif
        
        int hour = local_tm.tm_hour;
        int min = local_tm.tm_min;
        int minutes_of_day = hour * 60 + min;
        
        // NSE: 9:15 - 15:30 IST
        const int market_open = 9 * 60 + 15;   // 9:15
        const int market_close = 15 * 60 + 30; // 15:30
        
        if (minutes_of_day < market_open || minutes_of_day > market_close) {
            // Allow AMO orders outside market hours
            if (!params.is_amo) {
                result.warnings.push_back("Order placed outside market hours");
            }
        }
    }
    
    return result;
}

// =============================================================================
// Rate Limiting
// =============================================================================

bool OrderExecutor::can_place_order() const {
    std::lock_guard lock(rate_mutex_);
    
    auto now = std::chrono::steady_clock::now();
    auto since_last = std::chrono::duration_cast<std::chrono::milliseconds>(
        now - last_order_time_);
    
    // Check per-second limit
    if (since_last < std::chrono::seconds(1)) {
        if (orders_this_second_ >= config_.max_orders_per_second) {
            return false;
        }
    }
    
    // Check per-minute limit
    if (orders_this_minute_ >= config_.max_orders_per_minute) {
        return false;
    }
    
    return true;
}

std::chrono::milliseconds OrderExecutor::time_until_next_order() const {
    std::lock_guard lock(rate_mutex_);
    
    if (can_place_order()) {
        return std::chrono::milliseconds(0);
    }
    
    auto now = std::chrono::steady_clock::now();
    auto since_last = std::chrono::duration_cast<std::chrono::milliseconds>(
        now - last_order_time_);
    
    // Wait until next second if per-second limit hit
    if (orders_this_second_ >= config_.max_orders_per_second) {
        return std::chrono::milliseconds(1000) - since_last;
    }
    
    return std::chrono::milliseconds(0);
}

bool OrderExecutor::wait_for_rate_limit() {
    int wait_attempts = 0;
    const int max_wait_attempts = 100;  // Max 10 seconds total
    
    while (!can_place_order() && wait_attempts < max_wait_attempts) {
        auto wait_time = time_until_next_order();
        if (wait_time.count() > 0) {
            std::this_thread::sleep_for(std::min(wait_time, 
                std::chrono::milliseconds(100)));
        }
        wait_attempts++;
    }
    
    if (wait_attempts >= max_wait_attempts) {
        stats_.rate_limited++;
        LOG_WARN("Rate limit wait timeout");
        return false;
    }
    
    // Update counters
    {
        std::lock_guard lock(rate_mutex_);
        auto now = std::chrono::steady_clock::now();
        auto since_last = std::chrono::duration_cast<std::chrono::seconds>(
            now - last_order_time_);
        
        if (since_last >= std::chrono::seconds(1)) {
            orders_this_second_ = 0;
        }
        
        if (since_last >= std::chrono::seconds(60)) {
            orders_this_minute_ = 0;
        }
        
        orders_this_second_++;
        orders_this_minute_++;
        last_order_time_ = now;
    }
    
    return true;
}

// =============================================================================
// Circuit Breaker
// =============================================================================

bool OrderExecutor::is_circuit_open() const {
    if (!circuit_open_.load()) {
        return false;
    }
    
    // Check if timeout has passed
    auto now = std::chrono::steady_clock::now();
    auto since_open = std::chrono::duration_cast<std::chrono::milliseconds>(
        now - circuit_open_time_);
    
    if (since_open >= std::chrono::milliseconds(config_.circuit_breaker_timeout_ms)) {
        // Try to close the circuit
        std::lock_guard lock(circuit_mutex_);
        if (circuit_open_.load()) {
            circuit_open_ = false;
            consecutive_errors_ = 0;
            LOG_INFO("Circuit breaker closed after timeout");
        }
        return false;
    }
    
    return true;
}

void OrderExecutor::reset_circuit_breaker() {
    std::lock_guard lock(circuit_mutex_);
    circuit_open_ = false;
    consecutive_errors_ = 0;
    LOG_INFO("Circuit breaker manually reset");
}

void OrderExecutor::record_success() {
    consecutive_errors_ = 0;
    stats_.orders_succeeded++;
}

void OrderExecutor::record_failure(const std::string& error) {
    stats_.orders_failed++;
    
    // Update circuit breaker
    uint32_t errors = ++consecutive_errors_;
    if (errors >= config_.circuit_breaker_threshold && !circuit_open_.load()) {
        std::lock_guard lock(circuit_mutex_);
        if (!circuit_open_.load()) {
            circuit_open_ = true;
            circuit_open_time_ = std::chrono::steady_clock::now();
            stats_.circuit_breaker_trips++;
            LOG_ERROR("Circuit breaker OPEN after {} consecutive errors: {}", 
                     errors, error);
        }
    }
}

void OrderExecutor::update_latency(std::chrono::microseconds latency) {
    stats_.total_latency_us += latency.count();
    
    uint64_t lat = latency.count();
    uint64_t current_min = stats_.min_latency_us.load();
    while (lat < current_min && 
           !stats_.min_latency_us.compare_exchange_weak(current_min, lat));
    
    uint64_t current_max = stats_.max_latency_us.load();
    while (lat > current_max && 
           !stats_.max_latency_us.compare_exchange_weak(current_max, lat));
}

// =============================================================================
// Retry Logic
// =============================================================================

template<typename Func>
OrderResult OrderExecutor::execute_with_retry(const std::string& operation, Func&& func) {
    OrderResult result;
    result.timestamp = std::chrono::system_clock::now();
    
    int retry = 0;
    int delay_ms = config_.base_retry_delay_ms;
    
    while (retry <= config_.max_retries) {
        // Wait for rate limit
        if (!wait_for_rate_limit()) {
            result.success = false;
            result.error_code = "RATE_LIMITED";
            result.error_message = "Rate limit exceeded";
            return result;
        }
        
        // Execute the operation
        auto start = std::chrono::steady_clock::now();
        auto response = func();
        auto latency = std::chrono::duration_cast<std::chrono::microseconds>(
            std::chrono::steady_clock::now() - start);
        
        result.latency = latency;
        result.retry_count = retry;
        
        if (response.success) {
            result.success = true;
            result.order_id = response.data;
            record_success();
            update_latency(latency);
            
            if (operation == "place_order") stats_.orders_placed++;
            else if (operation == "modify_order") stats_.orders_modified++;
            else if (operation == "cancel_order") stats_.orders_cancelled++;
            
            if (retry > 0) {
                LOG_INFO("{} succeeded after {} retries", operation, retry);
            }
            return result;
        }
        
        // Check if error is retryable
        if (!is_retryable_error(response.error_type)) {
            result.success = false;
            result.error_code = response.error_type;
            result.error_message = response.message;
            record_failure(response.message);
            
            LOG_ERROR("{} failed (non-retryable): {}", operation, response.message);
            return result;
        }
        
        // Retry
        retry++;
        if (retry <= config_.max_retries) {
            stats_.orders_retried++;
            
            // Handle rate limit errors specially
            if (is_rate_limit_error(response.error_type)) {
                delay_ms = std::max(delay_ms, 1000);  // Wait at least 1 second
            }
            
            LOG_WARN("{} failed (attempt {}/{}): {} - retrying in {}ms",
                    operation, retry, config_.max_retries + 1, 
                    response.message, delay_ms);
            
            std::this_thread::sleep_for(std::chrono::milliseconds(delay_ms));
            
            // Exponential backoff
            delay_ms = std::min(
                static_cast<int>(delay_ms * config_.retry_backoff_multiplier),
                config_.max_retry_delay_ms);
        } else {
            result.success = false;
            result.error_code = response.error_type;
            result.error_message = response.message;
            record_failure(response.message);
            
            LOG_ERROR("{} failed after {} retries: {}", 
                     operation, config_.max_retries, response.message);
        }
    }
    
    return result;
}

bool OrderExecutor::is_retryable_error(const std::string& error_type) const {
    // Retryable errors
    static const std::vector<std::string> retryable = {
        "NetworkException",
        "DataException",
        "GeneralException",
        "TokenException",  // May be temporary
        "OrderException",  // Some order errors are retryable
    };
    
    for (const auto& e : retryable) {
        if (error_type.find(e) != std::string::npos) {
            return true;
        }
    }
    
    return false;
}

bool OrderExecutor::is_rate_limit_error(const std::string& error_type) const {
    return error_type.find("TooManyRequests") != std::string::npos ||
           error_type.find("RateLimit") != std::string::npos;
}

// =============================================================================
// Configuration
// =============================================================================

void OrderExecutor::update_config(const OrderExecutorConfig& config) {
    config_ = config;
    LOG_INFO("OrderExecutor config updated: max_retries={}, rate_limit={}/sec",
             config_.max_retries, config_.max_orders_per_second);
}

// =============================================================================
// Factory
// =============================================================================

std::unique_ptr<OrderExecutor> create_order_executor(
    std::shared_ptr<BrokerAdapter> broker,
    const std::string& config_path) {
    
    OrderExecutorConfig config;
    
    // Load from trading_config.yaml
    std::string path = config_path.empty() ? "config/trading_config.yaml" : config_path;
    if (std::filesystem::exists(path)) {
        try {
            YAML::Node yaml = YAML::LoadFile(path);
            
            if (yaml["order_settings"]) {
                auto os = yaml["order_settings"];
                if (os["max_order_retries"]) 
                    config.max_retries = os["max_order_retries"].as<int>();
                if (os["retry_delay_ms"]) 
                    config.base_retry_delay_ms = os["retry_delay_ms"].as<int>();
                if (os["order_timeout_seconds"]) 
                    config.order_timeout_ms = os["order_timeout_seconds"].as<int>() * 1000;
            }
            
        } catch (const std::exception& e) {
            LOG_WARN("Failed to load order executor config: {}", e.what());
        }
    }
    
    // Load rate limits from services_config.yaml
    if (std::filesystem::exists("config/services_config.yaml")) {
        try {
            YAML::Node yaml = YAML::LoadFile("config/services_config.yaml");
            
            if (yaml["rate_limits"] && yaml["rate_limits"]["broker"]) {
                auto rl = yaml["rate_limits"]["broker"];
                if (rl["order_requests_per_second"]) 
                    config.max_orders_per_second = rl["order_requests_per_second"].as<int>();
                if (rl["requests_per_minute"]) 
                    config.max_orders_per_minute = rl["requests_per_minute"].as<int>();
            }
            
        } catch (const std::exception& e) {
            LOG_WARN("Failed to load rate limit config: {}", e.what());
        }
    }
    
    return std::make_unique<OrderExecutor>(std::move(broker), config);
}

} // namespace mft::broker

