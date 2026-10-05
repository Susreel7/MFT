// =============================================================================
// MFT Trading System - Position Sizing Engine
// =============================================================================
// Dynamic position sizing based on:
// - Fixed fractional risk (0.3% per trade)
// - Volatility adjustments
// - Consecutive loss adjustments
// - Liquidity constraints
// - Margin requirements
// =============================================================================

#pragma once

#include <cstdint>
#include <string>
#include <optional>
#include <chrono>
#include <atomic>
#include <mutex>
#include <unordered_map>

namespace mft::position {

// =============================================================================
// Configuration (from config/trading_config.yaml)
// =============================================================================

struct PositionSizerConfig {
    // Capital settings
    double total_capital{200000.0};         // Total capital (INR)
    double max_risk_per_trade{0.003};       // 0.3% per trade
    double max_daily_loss{0.015};           // 1.5% daily loss limit
    double max_margin_usage{0.40};          // 40% max margin
    
    // Position limits
    int max_open_positions{1};
    int max_trades_per_day{3};
    bool pyramiding_allowed{false};
    bool averaging_allowed{false};
    
    // Adjustments thresholds
    double high_iv_percentile_threshold{70.0};  // Reduce size if IV > 70th percentile
    double high_iv_size_multiplier{0.5};        // 50% size in high IV
    
    int consecutive_loss_threshold{2};          // Reduce after 2 consecutive losses
    double consecutive_loss_multiplier{0.5};    // 50% size after losses
    
    double liquidity_divisor{10.0};             // Max 10% of visible liquidity
    
    // Hard limits
    int min_lots{1};
    int max_lots{100};                          // Maximum lots per trade
    
    // Slippage estimation
    double expected_slippage_pct{0.05};         // 5% expected slippage
};

// =============================================================================
// Spread Types
// =============================================================================

enum class SpreadType : uint8_t {
    DEBIT_SPREAD,       // Buy expensive, sell cheap (pay premium)
    CREDIT_SPREAD,      // Sell expensive, buy cheap (receive premium)
    LONG_STRADDLE,      // Buy ATM call + ATM put
    SHORT_STRADDLE,     // Sell ATM call + ATM put (NOT recommended)
    IRON_CONDOR,        // Credit spread on both sides
    BUTTERFLY,          // Three strikes
    CUSTOM              // Custom structure
};

// =============================================================================
// Trade Structure Input
// =============================================================================

struct TradeStructure {
    SpreadType spread_type{SpreadType::DEBIT_SPREAD};
    std::string underlying;                     // NIFTY, BANKNIFTY, etc.
    uint32_t lot_size{25};                      // Lot size for underlying
    
    // Leg details
    struct Leg {
        std::string symbol;
        double price{0.0};                      // Premium/price
        int quantity{0};                        // Positive = buy, negative = sell
        double strike{0.0};
        std::string option_type;                // CE or PE
    };
    std::vector<Leg> legs;
    
    // Pre-calculated values (optional - will calculate if not provided)
    std::optional<double> max_profit;
    std::optional<double> max_loss;
    std::optional<double> net_premium;          // Positive = debit, negative = credit
    
    // Calculate net premium from legs
    double calculate_net_premium() const {
        double net = 0.0;
        for (const auto& leg : legs) {
            net += leg.price * leg.quantity;
        }
        return net * lot_size;
    }
    
    // Calculate max loss
    double calculate_max_loss_per_lot() const {
        if (max_loss.has_value()) {
            return max_loss.value();
        }
        
        switch (spread_type) {
            case SpreadType::DEBIT_SPREAD: {
                // Max loss = premium paid
                double premium = 0.0;
                for (const auto& leg : legs) {
                    premium += leg.price * leg.quantity;
                }
                return std::abs(premium);
            }
            case SpreadType::CREDIT_SPREAD: {
                // Max loss = width - credit received
                // Find the width between strikes
                double max_strike = 0.0, min_strike = 99999999.0;
                double credit = 0.0;
                for (const auto& leg : legs) {
                    if (leg.strike > 0) {
                        max_strike = std::max(max_strike, leg.strike);
                        min_strike = std::min(min_strike, leg.strike);
                    }
                    credit -= leg.price * leg.quantity;  // Negative qty = sell
                }
                double width = max_strike - min_strike;
                return std::max(0.0, width - credit);
            }
            case SpreadType::LONG_STRADDLE: {
                // Max loss = total premium paid
                double premium = 0.0;
                for (const auto& leg : legs) {
                    premium += leg.price * std::abs(leg.quantity);
                }
                return premium;
            }
            default:
                // Conservative: assume max loss is net premium
                return std::abs(calculate_net_premium() / lot_size);
        }
    }
};

// =============================================================================
// Market Context for Adjustments
// =============================================================================

struct MarketContext {
    // IV data
    double current_iv{0.0};                     // Current IV
    double iv_percentile{50.0};                 // IV percentile (0-100)
    double vix{15.0};                           // India VIX
    
    // Liquidity data
    double bid_ask_spread{0.0};                 // In price terms
    uint64_t bid_quantity{0};
    uint64_t ask_quantity{0};
    uint64_t volume{0};                         // Today's volume
    uint64_t open_interest{0};                  // OI at strike
    
    // Account state
    int consecutive_losses{0};
    double realized_pnl_today{0.0};
    int trades_today{0};
    int open_positions{0};
    
    // Available margin
    double available_margin{0.0};
    double used_margin{0.0};
};

// =============================================================================
// Position Size Result
// =============================================================================

struct PositionSizeResult {
    bool valid{false};
    int lots{0};
    int quantity{0};                            // lots * lot_size
    
    // Risk calculations
    double max_loss_per_lot{0.0};
    double total_max_loss{0.0};
    double risk_amount{0.0};                    // Allocated risk
    double risk_percent{0.0};                   // % of capital at risk
    
    // Margin requirements
    double estimated_margin{0.0};
    double margin_percent{0.0};                 // % of capital as margin
    
    // Adjustments applied
    struct Adjustments {
        bool iv_adjustment_applied{false};
        double iv_multiplier{1.0};
        
        bool loss_adjustment_applied{false};
        double loss_multiplier{1.0};
        
        bool liquidity_adjustment_applied{false};
        int liquidity_max_lots{0};
        
        bool margin_limited{false};
        int margin_max_lots{0};
    } adjustments;
    
    // Base calculation (before adjustments)
    int base_lots{0};
    
    // Rejection reasons (if any)
    std::vector<std::string> warnings;
    std::string rejection_reason;
    
    // Timestamp
    std::chrono::system_clock::time_point timestamp;
};

// =============================================================================
// Margin Estimate
// =============================================================================

struct MarginEstimate {
    double span_margin{0.0};                    // SPAN margin
    double exposure_margin{0.0};                // Exposure margin
    double premium_margin{0.0};                 // Option premium
    double total_margin{0.0};                   // Total required
    
    bool sufficient{false};
    double shortfall{0.0};                      // If insufficient
};

// =============================================================================
// Position Sizer Class
// =============================================================================

class PositionSizer {
public:
    explicit PositionSizer(const PositionSizerConfig& config = PositionSizerConfig{});
    ~PositionSizer() = default;
    
    // =========================================================================
    // Main API
    // =========================================================================
    
    // Calculate position size for a trade
    PositionSizeResult calculate_size(const TradeStructure& trade,
                                      const MarketContext& context);
    
    // Quick calculation without market adjustments
    PositionSizeResult calculate_base_size(const TradeStructure& trade);
    
    // =========================================================================
    // Margin Calculation
    // =========================================================================
    
    // Estimate margin requirement
    MarginEstimate estimate_margin(const TradeStructure& trade,
                                   double spot_price,
                                   int lots = 1);
    
    // Check if margin is sufficient
    bool check_margin_available(double required_margin,
                                double available_margin) const;
    
    // =========================================================================
    // Constraints Checking
    // =========================================================================
    
    // Check if trade is allowed (position limits, daily limits, etc.)
    bool can_open_position(const MarketContext& context) const;
    
    // Get current constraints
    struct Constraints {
        int max_lots{100};
        int remaining_trades_today{3};
        int remaining_positions{1};
        double remaining_risk_budget{0.0};
        double remaining_margin{0.0};
        bool trading_allowed{true};
        std::string block_reason;
    };
    Constraints get_current_constraints(const MarketContext& context) const;
    
    // =========================================================================
    // Configuration
    // =========================================================================
    
    void update_config(const PositionSizerConfig& config);
    const PositionSizerConfig& get_config() const { return config_; }
    
    // =========================================================================
    // Statistics
    // =========================================================================
    
    struct Stats {
        std::atomic<uint64_t> calculations{0};
        std::atomic<uint64_t> valid_results{0};
        std::atomic<uint64_t> rejected{0};
        std::atomic<uint64_t> iv_adjustments{0};
        std::atomic<uint64_t> loss_adjustments{0};
        std::atomic<uint64_t> liquidity_adjustments{0};
        std::atomic<uint64_t> margin_limited{0};
        
        void reset() {
            calculations = 0;
            valid_results = 0;
            rejected = 0;
            iv_adjustments = 0;
            loss_adjustments = 0;
            liquidity_adjustments = 0;
            margin_limited = 0;
        }
    };
    
    const Stats& get_stats() const { return stats_; }
    void reset_stats() { stats_.reset(); }
    
private:
    PositionSizerConfig config_;
    Stats stats_;
    mutable std::mutex mutex_;
    
    // Internal calculation methods
    int calculate_base_lots(double max_loss_per_lot);
    int apply_iv_adjustment(int lots, double iv_percentile,
                           PositionSizeResult::Adjustments& adj);
    int apply_loss_adjustment(int lots, int consecutive_losses,
                             PositionSizeResult::Adjustments& adj);
    int apply_liquidity_adjustment(int lots, const MarketContext& context,
                                  uint32_t lot_size,
                                  PositionSizeResult::Adjustments& adj);
    int apply_margin_constraint(int lots, double margin_per_lot,
                               double available_margin,
                               PositionSizeResult::Adjustments& adj);
};

// =============================================================================
// Factory Function
// =============================================================================

std::unique_ptr<PositionSizer> create_position_sizer(const std::string& config_path = "");

} // namespace mft::position

