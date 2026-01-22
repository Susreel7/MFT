// =============================================================================
// MFT Trading System - Execution Algorithms
// =============================================================================
// Execution algorithms for order placement:
// - AGGRESSIVE: Hit best bid/ask immediately (for exits/emergencies)
// - PASSIVE: Post at mid-point, wait and improve (for entries)
// - SMART: Adaptive based on market conditions
//
// Features:
// - Pre-trade slippage estimation
// - Post-trade slippage recording
// - Execution statistics tracking
// - Abort on excessive slippage
// =============================================================================

#pragma once

#include "order_manager.h"
#include "../broker/kite_types.h"
#include "../utils/time_utils.h"
#include "../utils/logger.h"

#include <string>
#include <memory>
#include <mutex>
#include <atomic>
#include <functional>
#include <unordered_map>
#include <vector>
#include <optional>
#include <chrono>
#include <cmath>

namespace mft {
namespace oms {

// =============================================================================
// Execution Algorithm Types
// =============================================================================

enum class ExecutionAlgoType : uint8_t {
    AGGRESSIVE = 0,  // Hit best bid/ask immediately, priority: speed over price
    PASSIVE = 1,     // Post at mid-point, wait and improve
    SMART = 2        // Adaptive based on market conditions
};

constexpr const char* to_string(ExecutionAlgoType t) {
    switch (t) {
        case ExecutionAlgoType::AGGRESSIVE: return "AGGRESSIVE";
        case ExecutionAlgoType::PASSIVE: return "PASSIVE";
        case ExecutionAlgoType::SMART: return "SMART";
        default: return "UNKNOWN";
    }
}

// =============================================================================
// Execution Urgency
// =============================================================================

enum class ExecutionUrgency : uint8_t {
    LOW = 0,       // No rush, optimize for price
    NORMAL = 1,    // Standard execution
    HIGH = 2,      // Need to execute soon
    EMERGENCY = 3  // Must execute immediately (kill switch, stop loss)
};

constexpr const char* to_string(ExecutionUrgency u) {
    switch (u) {
        case ExecutionUrgency::LOW: return "LOW";
        case ExecutionUrgency::NORMAL: return "NORMAL";
        case ExecutionUrgency::HIGH: return "HIGH";
        case ExecutionUrgency::EMERGENCY: return "EMERGENCY";
        default: return "UNKNOWN";
    }
}

// =============================================================================
// Execution State
// =============================================================================

enum class ExecutionState : uint8_t {
    PENDING = 0,
    ESTIMATING_SLIPPAGE = 1,
    PLACING_ORDER = 2,
    WAITING_FOR_FILL = 3,
    IMPROVING_PRICE = 4,
    CROSSING_SPREAD = 5,
    FILLED = 6,
    PARTIALLY_FILLED = 7,
    ABORTED = 8,
    CANCELLED = 9,
    FAILED = 10
};

constexpr const char* to_string(ExecutionState s) {
    switch (s) {
        case ExecutionState::PENDING: return "PENDING";
        case ExecutionState::ESTIMATING_SLIPPAGE: return "ESTIMATING_SLIPPAGE";
        case ExecutionState::PLACING_ORDER: return "PLACING_ORDER";
        case ExecutionState::WAITING_FOR_FILL: return "WAITING_FOR_FILL";
        case ExecutionState::IMPROVING_PRICE: return "IMPROVING_PRICE";
        case ExecutionState::CROSSING_SPREAD: return "CROSSING_SPREAD";
        case ExecutionState::FILLED: return "FILLED";
        case ExecutionState::PARTIALLY_FILLED: return "PARTIALLY_FILLED";
        case ExecutionState::ABORTED: return "ABORTED";
        case ExecutionState::CANCELLED: return "CANCELLED";
        case ExecutionState::FAILED: return "FAILED";
        default: return "UNKNOWN";
    }
}

// =============================================================================
// Market Data for Execution
// =============================================================================

struct MarketSnapshot {
    uint32_t instrument_token{0};
    double bid_price{0.0};
    double ask_price{0.0};
    uint32_t bid_quantity{0};
    uint32_t ask_quantity{0};
    double last_price{0.0};
    uint64_t volume{0};
    double tick_size{0.05};
    int64_t timestamp{0};
    
    double spread() const { return ask_price - bid_price; }
    double mid_price() const { return (bid_price + ask_price) / 2.0; }
    double spread_bps() const { 
        double mid = mid_price();
        return mid > 0 ? (spread() / mid) * 10000.0 : 0.0;
    }
    bool is_valid() const {
        return bid_price > 0 && ask_price > 0 && ask_price >= bid_price;
    }
};

// =============================================================================
// Slippage Estimation
// =============================================================================

struct SlippageEstimate {
    double expected_slippage{0.0};       // In price terms
    double expected_slippage_pct{0.0};   // As percentage
    double max_acceptable_slippage{0.0}; // Abort threshold (2x expected)
    double market_impact{0.0};           // Estimated market impact
    double spread_cost{0.0};             // Cost of crossing spread
    double confidence{0.0};              // Confidence in estimate (0-1)
    std::string method;                  // How estimate was computed
};

// =============================================================================
// Execution Request
// =============================================================================

struct ExecutionRequest {
    // Order details
    std::string request_id;
    std::string tradingsymbol;
    broker::Exchange exchange{broker::Exchange::NFO};
    broker::TransactionType side{broker::TransactionType::BUY};
    uint32_t quantity{0};  // In lots
    uint32_t lot_size{1};
    double target_price{0.0};  // Desired price (0 = use market)
    
    // Execution parameters
    ExecutionAlgoType algo{ExecutionAlgoType::SMART};
    ExecutionUrgency urgency{ExecutionUrgency::NORMAL};
    
    // Constraints
    double max_slippage_pct{0.05};    // 5% max slippage
    int max_wait_seconds{30};          // Max time to wait for fill
    int price_improvement_ticks{2};    // Ticks to improve on retry
    
    // Spread order context
    std::string spread_id;
    LegType leg_type{LegType::SINGLE};
    
    // Strategy context
    std::string strategy_tag;
    
    // Timestamps
    int64_t created_at{0};
    int64_t deadline_at{0};  // Must complete by this time
};

// =============================================================================
// Execution Result
// =============================================================================

struct ExecutionResult {
    std::string request_id;
    std::string order_id;      // ManagedOrder client_order_id
    ExecutionState state{ExecutionState::PENDING};
    
    // Execution details
    bool success{false};
    uint32_t filled_quantity{0};
    uint32_t pending_quantity{0};
    double average_price{0.0};
    double target_price{0.0};
    
    // Slippage
    SlippageEstimate pre_trade_estimate;
    double actual_slippage{0.0};
    double actual_slippage_pct{0.0};
    bool slippage_exceeded{false};
    
    // Timing
    int64_t started_at{0};
    int64_t completed_at{0};
    int64_t execution_time_ms{0};
    
    // Algorithm used
    ExecutionAlgoType algo_used{ExecutionAlgoType::SMART};
    int price_improvements{0};
    int order_modifications{0};
    
    // Error info
    std::string error_message;
    
    bool is_complete() const {
        return state == ExecutionState::FILLED ||
               state == ExecutionState::ABORTED ||
               state == ExecutionState::CANCELLED ||
               state == ExecutionState::FAILED;
    }
};

// =============================================================================
// Execution Statistics
// =============================================================================

struct ExecutionStats {
    // Execution counts
    std::atomic<uint64_t> total_executions{0};
    std::atomic<uint64_t> successful_executions{0};
    std::atomic<uint64_t> failed_executions{0};
    std::atomic<uint64_t> aborted_slippage{0};
    std::atomic<uint64_t> aborted_timeout{0};
    
    // By algorithm type
    std::atomic<uint64_t> aggressive_count{0};
    std::atomic<uint64_t> passive_count{0};
    std::atomic<uint64_t> smart_count{0};
    
    // Fill rates
    std::atomic<uint64_t> full_fills{0};
    std::atomic<uint64_t> partial_fills{0};
    std::atomic<uint64_t> no_fills{0};
    
    // Slippage tracking (in basis points * 100 for atomic storage)
    std::atomic<int64_t> total_slippage_bps{0};
    std::atomic<int64_t> min_slippage_bps{INT64_MAX};
    std::atomic<int64_t> max_slippage_bps{INT64_MIN};
    
    // Timing (microseconds)
    std::atomic<uint64_t> total_execution_time_us{0};
    std::atomic<uint64_t> min_execution_time_us{UINT64_MAX};
    std::atomic<uint64_t> max_execution_time_us{0};
    
    // Price improvements
    std::atomic<uint64_t> total_improvements{0};
    std::atomic<uint64_t> total_modifications{0};
    
    void reset() {
        total_executions = 0;
        successful_executions = 0;
        failed_executions = 0;
        aborted_slippage = 0;
        aborted_timeout = 0;
        aggressive_count = 0;
        passive_count = 0;
        smart_count = 0;
        full_fills = 0;
        partial_fills = 0;
        no_fills = 0;
        total_slippage_bps = 0;
        min_slippage_bps = INT64_MAX;
        max_slippage_bps = INT64_MIN;
        total_execution_time_us = 0;
        min_execution_time_us = UINT64_MAX;
        max_execution_time_us = 0;
        total_improvements = 0;
        total_modifications = 0;
    }
    
    double fill_rate() const {
        return total_executions > 0
            ? static_cast<double>(successful_executions) / total_executions * 100.0
            : 0.0;
    }
    
    double avg_slippage_bps() const {
        return successful_executions > 0
            ? static_cast<double>(total_slippage_bps) / successful_executions / 100.0
            : 0.0;
    }
    
    double avg_execution_time_ms() const {
        return successful_executions > 0
            ? static_cast<double>(total_execution_time_us) / successful_executions / 1000.0
            : 0.0;
    }
};

// =============================================================================
// Algorithm Configuration
// =============================================================================

// Configuration for execution algorithms - loaded from config/oms_config.yaml
// Default values shown here are fallbacks if config file is unavailable
struct ExecutionAlgoConfig {
    // Aggressive algorithm - config: execution.aggressive.*
    struct Aggressive {
        bool cross_spread{true};         // Allow crossing the spread
        int max_spread_ticks{10};        // Max spread to cross (in ticks)
        bool use_market_orders{false};   // Use market orders (not recommended)
    } aggressive;
    
    // Passive algorithm - config: execution.passive.*
    struct Passive {
        bool post_at_mid{true};          // Post at mid-price
        int wait_seconds{5};             // Wait time before improving
        int improvement_ticks{1};        // Ticks to improve each round
        int max_improvements{5};         // Max price improvements
        double price_move_threshold{0.002}; // Cancel if price moves 0.2%
    } passive;
    
    // Smart algorithm - config: execution.smart.*
    struct Smart {
        double spread_threshold_bps{50}; // Spread above this -> aggressive
        double urgency_threshold_sec{10}; // Time left -> turn aggressive
        double volume_threshold{0.1};    // Order > 10% of volume -> aggressive
        bool adapt_to_fills{true};       // Speed up if partial fills
    } smart;
    
    // Slippage control - config: slippage.*
    struct SlippageControl {
        double abort_multiplier{2.0};    // Abort if slippage > 2x estimate
        double base_estimate_bps{5.0};   // Base slippage estimate (0.05%)
        double spread_factor{0.5};       // 50% of spread as slippage
        double volume_impact_factor{0.01}; // Impact per 1% of volume
    } slippage;
};

// =============================================================================
// Market Data Provider Interface
// =============================================================================

class IMarketDataProvider {
public:
    virtual ~IMarketDataProvider() = default;
    
    virtual std::optional<MarketSnapshot> get_snapshot(uint32_t instrument_token) = 0;
    virtual std::optional<MarketSnapshot> get_snapshot(const std::string& tradingsymbol) = 0;
    virtual double get_average_volume(uint32_t instrument_token, int minutes = 5) = 0;
};

// =============================================================================
// Execution Algorithm Base Class
// =============================================================================

class ExecutionAlgorithm {
public:
    virtual ~ExecutionAlgorithm() = default;
    
    // Get algorithm type
    virtual ExecutionAlgoType type() const = 0;
    
    // Calculate initial price for order
    virtual double calculate_initial_price(
        const ExecutionRequest& request,
        const MarketSnapshot& market) = 0;
    
    // Decide if price should be improved
    virtual bool should_improve_price(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market,
        int64_t elapsed_ms) = 0;
    
    // Calculate improved price
    virtual double calculate_improved_price(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market) = 0;
    
    // Decide if should cross spread (turn aggressive)
    virtual bool should_cross_spread(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market,
        int64_t elapsed_ms) = 0;
    
    // Decide if should abort
    virtual bool should_abort(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market,
        double current_slippage) = 0;
};

// =============================================================================
// Aggressive Execution Algorithm
// =============================================================================

class AggressiveAlgorithm : public ExecutionAlgorithm {
public:
    explicit AggressiveAlgorithm(const ExecutionAlgoConfig::Aggressive& config)
        : config_(config) {}
    
    ExecutionAlgoType type() const override { return ExecutionAlgoType::AGGRESSIVE; }
    
    double calculate_initial_price(
        const ExecutionRequest& request,
        const MarketSnapshot& market) override;
    
    bool should_improve_price(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market,
        int64_t elapsed_ms) override;
    
    double calculate_improved_price(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market) override;
    
    bool should_cross_spread(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market,
        int64_t elapsed_ms) override;
    
    bool should_abort(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market,
        double current_slippage) override;

private:
    ExecutionAlgoConfig::Aggressive config_;
};

// =============================================================================
// Passive Execution Algorithm
// =============================================================================

class PassiveAlgorithm : public ExecutionAlgorithm {
public:
    explicit PassiveAlgorithm(const ExecutionAlgoConfig::Passive& config)
        : config_(config) {}
    
    ExecutionAlgoType type() const override { return ExecutionAlgoType::PASSIVE; }
    
    double calculate_initial_price(
        const ExecutionRequest& request,
        const MarketSnapshot& market) override;
    
    bool should_improve_price(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market,
        int64_t elapsed_ms) override;
    
    double calculate_improved_price(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market) override;
    
    bool should_cross_spread(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market,
        int64_t elapsed_ms) override;
    
    bool should_abort(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market,
        double current_slippage) override;

private:
    ExecutionAlgoConfig::Passive config_;
    int improvement_count_{0};
};

// =============================================================================
// Smart (Adaptive) Execution Algorithm
// =============================================================================

class SmartAlgorithm : public ExecutionAlgorithm {
public:
    explicit SmartAlgorithm(const ExecutionAlgoConfig& config)
        : config_(config)
        , passive_algo_(config.passive)
        , aggressive_algo_(config.aggressive) {}
    
    ExecutionAlgoType type() const override { return ExecutionAlgoType::SMART; }
    
    double calculate_initial_price(
        const ExecutionRequest& request,
        const MarketSnapshot& market) override;
    
    bool should_improve_price(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market,
        int64_t elapsed_ms) override;
    
    double calculate_improved_price(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market) override;
    
    bool should_cross_spread(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market,
        int64_t elapsed_ms) override;
    
    bool should_abort(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market,
        double current_slippage) override;
    
    // Check if should switch to aggressive mode
    bool is_aggressive_mode() const { return aggressive_mode_; }

private:
    bool should_turn_aggressive(
        const ExecutionRequest& request,
        const ManagedOrder& order,
        const MarketSnapshot& market,
        int64_t elapsed_ms);

private:
    ExecutionAlgoConfig config_;
    PassiveAlgorithm passive_algo_;
    AggressiveAlgorithm aggressive_algo_;
    bool aggressive_mode_{false};
};

// =============================================================================
// Execution Engine
// =============================================================================

class ExecutionEngine {
public:
    // =========================================================================
    // Lifecycle
    // =========================================================================
    
    explicit ExecutionEngine(const ExecutionAlgoConfig& config = {});
    ~ExecutionEngine();
    
    // Non-copyable
    ExecutionEngine(const ExecutionEngine&) = delete;
    ExecutionEngine& operator=(const ExecutionEngine&) = delete;
    
    void start();
    void stop();
    bool is_running() const { return running_.load(); }
    
    // =========================================================================
    // Dependencies
    // =========================================================================
    
    void set_order_manager(std::shared_ptr<OrderManager> manager);
    void set_market_data_provider(std::shared_ptr<IMarketDataProvider> provider);
    
    // =========================================================================
    // Execution
    // =========================================================================
    
    // Execute a single order
    std::string execute(const ExecutionRequest& request);
    
    // Execute with callback when complete
    using ExecutionCallback = std::function<void(const ExecutionResult&)>;
    std::string execute_async(const ExecutionRequest& request, ExecutionCallback callback);
    
    // Get execution result
    std::optional<ExecutionResult> get_result(const std::string& request_id) const;
    
    // Cancel execution
    bool cancel_execution(const std::string& request_id, const std::string& reason = "");
    
    // =========================================================================
    // Slippage Estimation
    // =========================================================================
    
    // Estimate slippage before trade
    SlippageEstimate estimate_slippage(
        const std::string& tradingsymbol,
        broker::TransactionType side,
        uint32_t quantity,
        double target_price = 0.0);
    
    // Record actual slippage after trade
    void record_slippage(
        const std::string& request_id,
        double actual_slippage,
        double expected_slippage);
    
    // =========================================================================
    // Statistics
    // =========================================================================
    
    const ExecutionStats& get_stats() const { return stats_; }
    void reset_stats() { stats_.reset(); }
    
    // =========================================================================
    // Configuration
    // =========================================================================
    
    const ExecutionAlgoConfig& get_config() const { return config_; }
    void update_config(const ExecutionAlgoConfig& config);

private:
    // =========================================================================
    // Internal Methods
    // =========================================================================
    
    std::string generate_request_id() const;
    
    // Create algorithm instance based on type
    std::unique_ptr<ExecutionAlgorithm> create_algorithm(ExecutionAlgoType type);
    
    // Execute the algorithm
    void run_execution(ExecutionRequest request);
    
    // Update execution state
    void update_state(const std::string& request_id, ExecutionState state,
                      const std::string& message = "");
    
    // Handle order updates
    void on_order_update(const ManagedOrder& order);
    
    // Execution monitoring thread
    void execution_monitor_loop();
    
    // Calculate slippage
    double calculate_slippage(broker::TransactionType side,
                              double target_price, double fill_price);

private:
    ExecutionAlgoConfig config_;
    ExecutionStats stats_;
    std::atomic<bool> running_{false};
    
    // Dependencies
    std::shared_ptr<OrderManager> order_manager_;
    std::shared_ptr<IMarketDataProvider> market_data_;
    
    // Active executions
    mutable std::mutex executions_mutex_;
    std::unordered_map<std::string, ExecutionResult> executions_;  // request_id -> result
    std::unordered_map<std::string, std::string> order_to_request_;  // order_id -> request_id
    std::unordered_map<std::string, ExecutionCallback> callbacks_;
    std::unordered_map<std::string, ExecutionRequest> requests_;
    
    // Background thread
    std::thread monitor_thread_;
    std::condition_variable monitor_cv_;
    std::mutex monitor_mutex_;
};

// =============================================================================
// Utility Functions
// =============================================================================

// Round price to tick size
inline double round_to_tick(double price, double tick_size) {
    if (tick_size <= 0) return price;
    return std::round(price / tick_size) * tick_size;
}

// Calculate ticks between two prices
inline int ticks_between(double price1, double price2, double tick_size) {
    if (tick_size <= 0) return 0;
    return static_cast<int>(std::round(std::abs(price1 - price2) / tick_size));
}

} // namespace oms
} // namespace mft

