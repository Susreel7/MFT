// =============================================================================
// MFT Trading System - Paper Trading Executor
// =============================================================================
// Simulated order execution for paper trading
// =============================================================================

#pragma once

#include <string>
#include <vector>
#include <memory>
#include <atomic>
#include <chrono>
#include <queue>
#include <mutex>
#include <unordered_map>
#include <functional>
#include <random>

namespace mft::testing {

// =============================================================================
// Order Types
// =============================================================================

enum class PaperOrderType {
    MARKET,
    LIMIT,
    STOP_LOSS,
    STOP_LOSS_MARKET
};

enum class PaperOrderSide {
    BUY,
    SELL
};

enum class PaperOrderStatus {
    PENDING,
    OPEN,
    PARTIAL,
    FILLED,
    CANCELLED,
    REJECTED
};

inline const char* to_string(PaperOrderStatus s) {
    switch (s) {
        case PaperOrderStatus::PENDING: return "PENDING";
        case PaperOrderStatus::OPEN: return "OPEN";
        case PaperOrderStatus::PARTIAL: return "PARTIAL";
        case PaperOrderStatus::FILLED: return "FILLED";
        case PaperOrderStatus::CANCELLED: return "CANCELLED";
        case PaperOrderStatus::REJECTED: return "REJECTED";
        default: return "UNKNOWN";
    }
}

// =============================================================================
// Order Structure
// =============================================================================

struct PaperOrder {
    std::string order_id;
    uint32_t instrument_token{0};
    std::string symbol;
    PaperOrderType type{PaperOrderType::MARKET};
    PaperOrderSide side{PaperOrderSide::BUY};
    PaperOrderStatus status{PaperOrderStatus::PENDING};
    
    int quantity{0};
    int filled_quantity{0};
    double price{0};           // Limit price
    double trigger_price{0};   // Stop loss trigger
    double average_price{0};   // Avg fill price
    
    std::chrono::system_clock::time_point placed_at;
    std::chrono::system_clock::time_point filled_at;
    
    std::string rejection_reason;
    std::vector<std::pair<int, double>> fills;  // (qty, price) pairs
};

// =============================================================================
// Execution Configuration
// =============================================================================

struct ExecutionConfig {
    // Slippage model
    double slippage_mean_bps{2.0};       // Mean slippage in basis points
    double slippage_std_bps{1.0};        // Slippage std dev
    double max_slippage_bps{10.0};       // Maximum slippage
    
    // Fill probability
    double fill_rate{0.95};              // Probability of immediate fill
    double partial_fill_prob{0.1};       // Probability of partial fill
    
    // Timing
    int min_fill_delay_ms{50};           // Minimum fill delay
    int max_fill_delay_ms{500};          // Maximum fill delay
    
    // Market impact (for large orders)
    double market_impact_threshold{1000}; // Qty threshold
    double market_impact_factor{0.001};   // Impact per unit above threshold
    
    // Rejection settings
    double reject_probability{0.01};      // Random rejection prob
    bool reject_outside_hours{true};      // Reject orders outside trading hours
    
    // Trading hours (IST)
    int market_open_hour{9};
    int market_open_minute{15};
    int market_close_hour{15};
    int market_close_minute{30};
};

// =============================================================================
// Paper Executor
// =============================================================================

class PaperExecutor {
public:
    using FillCallback = std::function<void(const PaperOrder&)>;
    using PriceProvider = std::function<double(uint32_t instrument_token)>;
    
    explicit PaperExecutor(const ExecutionConfig& config = ExecutionConfig{});
    ~PaperExecutor();
    
    // Non-copyable
    PaperExecutor(const PaperExecutor&) = delete;
    PaperExecutor& operator=(const PaperExecutor&) = delete;
    
    // =========================================================================
    // Order Operations
    // =========================================================================
    
    // Place a new order
    std::string place_order(const PaperOrder& order);
    
    // Modify existing order (only price/quantity for open orders)
    bool modify_order(const std::string& order_id, double new_price, int new_quantity);
    
    // Cancel order
    bool cancel_order(const std::string& order_id);
    
    // =========================================================================
    // Price Updates
    // =========================================================================
    
    // Update market price (triggers pending order execution)
    void on_price_update(uint32_t instrument_token, double price, double bid, double ask);
    
    // Set price provider callback
    void set_price_provider(PriceProvider provider);
    
    // =========================================================================
    // Query
    // =========================================================================
    
    PaperOrder get_order(const std::string& order_id) const;
    std::vector<PaperOrder> get_orders() const;
    std::vector<PaperOrder> get_pending_orders() const;
    std::vector<PaperOrder> get_filled_orders() const;
    
    // =========================================================================
    // Callbacks
    // =========================================================================
    
    void on_fill(FillCallback callback);
    
    // =========================================================================
    // Statistics
    // =========================================================================
    
    struct Stats {
        std::atomic<uint64_t> orders_placed{0};
        std::atomic<uint64_t> orders_filled{0};
        std::atomic<uint64_t> orders_partial{0};
        std::atomic<uint64_t> orders_cancelled{0};
        std::atomic<uint64_t> orders_rejected{0};
        std::atomic<double> total_slippage{0};
        std::atomic<double> avg_fill_time_ms{0};
    };
    
    const Stats& stats() const { return stats_; }
    void reset_stats();
    
private:
    void process_order(PaperOrder& order);
    double calculate_fill_price(const PaperOrder& order, double market_price);
    bool is_trading_hours() const;
    std::string generate_order_id();
    
    ExecutionConfig config_;
    Stats stats_;
    
    // Orders
    std::unordered_map<std::string, PaperOrder> orders_;
    mutable std::mutex orders_mutex_;
    
    // Pending orders by instrument
    std::unordered_map<uint32_t, std::vector<std::string>> pending_by_instrument_;
    
    // Current prices
    std::unordered_map<uint32_t, std::tuple<double, double, double>> prices_;  // (last, bid, ask)
    mutable std::mutex prices_mutex_;
    
    // Price provider
    PriceProvider price_provider_;
    
    // Callbacks
    FillCallback fill_callback_;
    std::mutex callback_mutex_;
    
    // RNG
    std::mt19937 rng_;
    std::atomic<uint64_t> order_counter_{0};
};

// =============================================================================
// Fill Simulator
// =============================================================================

class FillSimulator {
public:
    struct FillResult {
        bool filled{false};
        int filled_qty{0};
        double fill_price{0};
        int remaining_qty{0};
    };
    
    explicit FillSimulator(const ExecutionConfig& config);
    
    // Simulate fill for market order
    FillResult simulate_market_fill(
        int quantity,
        double market_price,
        double bid,
        double ask,
        PaperOrderSide side
    );
    
    // Simulate fill for limit order
    FillResult simulate_limit_fill(
        int quantity,
        double limit_price,
        double market_price,
        double bid,
        double ask,
        PaperOrderSide side
    );
    
    // Calculate slippage
    double calculate_slippage(int quantity, PaperOrderSide side);
    
private:
    ExecutionConfig config_;
    std::mt19937 rng_;
};

} // namespace mft::testing

