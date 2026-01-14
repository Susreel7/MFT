/**
 * @file price_features.h
 * @brief High-performance price and technical indicator features for MFT Trading System
 * 
 * Performance Requirements:
 * - All calculations must complete in <1ms
 * - Cache-aligned data structures for optimal memory access
 * - Lock-free for concurrent access where possible
 * 
 * Features:
 * - VWAP Calculator (Rolling intraday)
 * - ATR Calculator (14-period)
 * - Momentum Indicators (ROC)
 * - Range Analysis
 * - Gap Analysis
 */

#pragma once

#include <cmath>
#include <vector>
#include <deque>
#include <array>
#include <optional>
#include <chrono>
#include <algorithm>
#include <numeric>
#include <limits>

namespace mft {
namespace features {

// =============================================================================
// CONSTANTS
// =============================================================================

constexpr size_t CACHE_LINE_SIZE = 64;

// Default periods for technical indicators
constexpr size_t ATR_PERIOD = 14;
constexpr size_t ROC_PERIOD_SHORT = 5;
constexpr size_t ROC_PERIOD_MEDIUM = 10;
constexpr size_t ROC_PERIOD_LONG = 20;

// VWAP reset time (IST 9:15 AM = 03:45 UTC)
constexpr int VWAP_RESET_HOUR_UTC = 3;
constexpr int VWAP_RESET_MINUTE_UTC = 45;

// =============================================================================
// OHLCV BAR STRUCTURE
// =============================================================================

/**
 * @brief Cache-aligned OHLCV bar structure
 */
struct alignas(CACHE_LINE_SIZE) OHLCVBar {
    double open{0.0};
    double high{0.0};
    double low{0.0};
    double close{0.0};
    int64_t volume{0};
    int64_t timestamp_ns{0};
    
    // True Range calculation
    [[nodiscard]] double true_range(double prev_close) const noexcept {
        double hl = high - low;
        double hc = std::abs(high - prev_close);
        double lc = std::abs(low - prev_close);
        return std::max({hl, hc, lc});
    }
    
    // Range as percentage
    [[nodiscard]] double range_pct() const noexcept {
        if (close <= 0.0) return 0.0;
        return ((high - low) / close) * 100.0;
    }
    
    // Is valid bar
    [[nodiscard]] bool is_valid() const noexcept {
        return open > 0.0 && high > 0.0 && low > 0.0 && close > 0.0 &&
               high >= low && high >= open && high >= close &&
               low <= open && low <= close;
    }
};

// =============================================================================
// VWAP RESULT
// =============================================================================

/**
 * @brief VWAP calculation result
 */
struct alignas(CACHE_LINE_SIZE) VWAPResult {
    double vwap{0.0};           // Volume Weighted Average Price
    double deviation{0.0};       // Current price - VWAP
    double deviation_pct{0.0};   // Deviation as percentage
    double cumulative_volume{0.0};
    double cumulative_pv{0.0};   // Price * Volume sum
    bool is_valid{false};
};

// =============================================================================
// VWAP CALCULATOR
// =============================================================================

/**
 * @brief Rolling Intraday VWAP Calculator
 * Resets at market open (9:15 AM IST)
 */
class alignas(CACHE_LINE_SIZE) VWAPCalculator {
public:
    VWAPCalculator() = default;
    
    /**
     * @brief Update VWAP with new trade/bar
     * @param price Trade price or typical price (H+L+C)/3
     * @param volume Trade volume
     */
    void update(double price, int64_t volume) noexcept {
        if (price <= 0.0 || volume <= 0) return;
        
        cumulative_pv_ += price * volume;
        cumulative_volume_ += volume;
        
        if (cumulative_volume_ > 0) {
            vwap_ = cumulative_pv_ / cumulative_volume_;
        }
    }
    
    /**
     * @brief Update with OHLCV bar (uses typical price)
     */
    void update(const OHLCVBar& bar) noexcept {
        double typical_price = (bar.high + bar.low + bar.close) / 3.0;
        update(typical_price, bar.volume);
    }
    
    /**
     * @brief Get current VWAP result
     * @param current_price Current market price for deviation calculation
     */
    [[nodiscard]] VWAPResult get_result(double current_price) const noexcept {
        VWAPResult result;
        result.vwap = vwap_;
        result.cumulative_volume = static_cast<double>(cumulative_volume_);
        result.cumulative_pv = cumulative_pv_;
        
        if (vwap_ > 0.0 && current_price > 0.0) {
            result.deviation = current_price - vwap_;
            result.deviation_pct = (result.deviation / vwap_) * 100.0;
            result.is_valid = true;
        }
        
        return result;
    }
    
    /**
     * @brief Get current VWAP value
     */
    [[nodiscard]] double vwap() const noexcept { return vwap_; }
    
    /**
     * @brief Reset for new trading day
     */
    void reset() noexcept {
        cumulative_pv_ = 0.0;
        cumulative_volume_ = 0;
        vwap_ = 0.0;
    }
    
    /**
     * @brief Check if should reset based on timestamp
     * @param timestamp_ns Nanosecond timestamp
     */
    void check_reset(int64_t timestamp_ns) noexcept {
        // Convert to hours/minutes UTC
        int64_t seconds = timestamp_ns / 1000000000LL;
        int64_t hours = (seconds / 3600) % 24;
        int64_t minutes = (seconds / 60) % 60;
        
        // Reset at 03:45 UTC (9:15 IST)
        if (hours == VWAP_RESET_HOUR_UTC && minutes == VWAP_RESET_MINUTE_UTC) {
            if (!reset_done_today_) {
                reset();
                reset_done_today_ = true;
            }
        } else if (hours == VWAP_RESET_HOUR_UTC + 1) {
            reset_done_today_ = false;
        }
    }

private:
    double cumulative_pv_{0.0};
    int64_t cumulative_volume_{0};
    double vwap_{0.0};
    bool reset_done_today_{false};
};

// =============================================================================
// ATR RESULT
// =============================================================================

/**
 * @brief ATR calculation result
 */
struct ATRResult {
    double atr{0.0};              // Average True Range
    double atr_pct{0.0};          // ATR as % of price
    double compression_ratio{0.0}; // Current TR vs average ATR
    double current_tr{0.0};       // Current True Range
    bool is_valid{false};
};

// =============================================================================
// ATR CALCULATOR
// =============================================================================

/**
 * @brief Average True Range Calculator (14-period default)
 * Uses Wilder's smoothing method
 */
class alignas(CACHE_LINE_SIZE) ATRCalculator {
public:
    explicit ATRCalculator(size_t period = ATR_PERIOD) 
        : period_(period), multiplier_(1.0 / period) {}
    
    /**
     * @brief Update ATR with new bar
     */
    void update(const OHLCVBar& bar) noexcept {
        if (!bar.is_valid()) return;
        
        double tr = bar.true_range(prev_close_);
        current_tr_ = tr;
        
        if (tr_count_ < period_) {
            // Initial SMA calculation
            tr_sum_ += tr;
            tr_count_++;
            
            if (tr_count_ == period_) {
                atr_ = tr_sum_ / period_;
            }
        } else {
            // Wilder's smoothing: ATR = ((ATR_prev * (n-1)) + TR) / n
            atr_ = ((atr_ * (period_ - 1)) + tr) * multiplier_;
        }
        
        prev_close_ = bar.close;
    }
    
    /**
     * @brief Get ATR result
     * @param current_price Current price for percentage calculation
     */
    [[nodiscard]] ATRResult get_result(double current_price) const noexcept {
        ATRResult result;
        result.atr = atr_;
        result.current_tr = current_tr_;
        
        if (atr_ > 0.0 && current_price > 0.0) {
            result.atr_pct = (atr_ / current_price) * 100.0;
            result.compression_ratio = current_tr_ / atr_;
            result.is_valid = (tr_count_ >= period_);
        }
        
        return result;
    }
    
    /**
     * @brief Get current ATR value
     */
    [[nodiscard]] double atr() const noexcept { return atr_; }
    
    /**
     * @brief Get number of bars processed
     */
    [[nodiscard]] size_t count() const noexcept { return tr_count_; }
    
    /**
     * @brief Reset calculator
     */
    void reset() noexcept {
        atr_ = 0.0;
        tr_sum_ = 0.0;
        tr_count_ = 0;
        prev_close_ = 0.0;
        current_tr_ = 0.0;
    }

private:
    size_t period_;
    double multiplier_;
    double atr_{0.0};
    double tr_sum_{0.0};
    size_t tr_count_{0};
    double prev_close_{0.0};
    double current_tr_{0.0};
};

// =============================================================================
// ROC (RATE OF CHANGE) RESULT
// =============================================================================

/**
 * @brief Rate of Change result for multiple periods
 */
struct ROCResult {
    double roc_5{0.0};    // 5-period ROC
    double roc_10{0.0};   // 10-period ROC
    double roc_20{0.0};   // 20-period ROC
    int direction{0};      // -1=down, 0=neutral, 1=up
    bool is_valid{false};
};

// =============================================================================
// MOMENTUM/ROC CALCULATOR
// =============================================================================

/**
 * @brief Rate of Change (ROC) Calculator for multiple periods
 * ROC = ((Current - Previous) / Previous) * 100
 */
class alignas(CACHE_LINE_SIZE) ROCCalculator {
public:
    ROCCalculator() {
        prices_.reserve(ROC_PERIOD_LONG + 1);
    }
    
    /**
     * @brief Update with new price
     */
    void update(double price) noexcept {
        if (price <= 0.0) return;
        
        prices_.push_back(price);
        
        // Keep only needed history
        if (prices_.size() > ROC_PERIOD_LONG + 1) {
            prices_.erase(prices_.begin());
        }
    }
    
    /**
     * @brief Get ROC result
     */
    [[nodiscard]] ROCResult get_result() const noexcept {
        ROCResult result;
        size_t n = prices_.size();
        
        if (n < 2) return result;
        
        double current = prices_.back();
        
        // 5-period ROC
        if (n > ROC_PERIOD_SHORT) {
            double prev = prices_[n - 1 - ROC_PERIOD_SHORT];
            if (prev > 0.0) {
                result.roc_5 = ((current - prev) / prev) * 100.0;
            }
        }
        
        // 10-period ROC
        if (n > ROC_PERIOD_MEDIUM) {
            double prev = prices_[n - 1 - ROC_PERIOD_MEDIUM];
            if (prev > 0.0) {
                result.roc_10 = ((current - prev) / prev) * 100.0;
            }
        }
        
        // 20-period ROC
        if (n > ROC_PERIOD_LONG) {
            double prev = prices_[n - 1 - ROC_PERIOD_LONG];
            if (prev > 0.0) {
                result.roc_20 = ((current - prev) / prev) * 100.0;
                result.is_valid = true;
            }
        }
        
        // Direction based on short-term ROC
        if (result.roc_5 > 0.1) {
            result.direction = 1;
        } else if (result.roc_5 < -0.1) {
            result.direction = -1;
        }
        
        return result;
    }
    
    /**
     * @brief Reset calculator
     */
    void reset() noexcept {
        prices_.clear();
    }

private:
    std::vector<double> prices_;
};

// =============================================================================
// RANGE ANALYSIS RESULT
// =============================================================================

/**
 * @brief Intraday range analysis result
 */
struct RangeResult {
    double day_high{0.0};
    double day_low{0.0};
    double range{0.0};           // High - Low
    double range_pct{0.0};       // Range as % of day low
    double position_in_range{0.0}; // 0 = at low, 1 = at high
    bool is_valid{false};
};

// =============================================================================
// RANGE ANALYZER
// =============================================================================

/**
 * @brief Intraday Range Analyzer
 */
class alignas(CACHE_LINE_SIZE) RangeAnalyzer {
public:
    RangeAnalyzer() = default;
    
    /**
     * @brief Update with new price
     */
    void update(double price) noexcept {
        if (price <= 0.0) return;
        
        if (!initialized_) {
            day_high_ = price;
            day_low_ = price;
            initialized_ = true;
        } else {
            day_high_ = std::max(day_high_, price);
            day_low_ = std::min(day_low_, price);
        }
    }
    
    /**
     * @brief Update with OHLCV bar
     */
    void update(const OHLCVBar& bar) noexcept {
        if (!bar.is_valid()) return;
        
        if (!initialized_) {
            day_high_ = bar.high;
            day_low_ = bar.low;
            initialized_ = true;
        } else {
            day_high_ = std::max(day_high_, bar.high);
            day_low_ = std::min(day_low_, bar.low);
        }
    }
    
    /**
     * @brief Get range analysis result
     */
    [[nodiscard]] RangeResult get_result(double current_price) const noexcept {
        RangeResult result;
        
        if (!initialized_) return result;
        
        result.day_high = day_high_;
        result.day_low = day_low_;
        result.range = day_high_ - day_low_;
        
        if (day_low_ > 0.0) {
            result.range_pct = (result.range / day_low_) * 100.0;
        }
        
        if (result.range > 0.0 && current_price > 0.0) {
            result.position_in_range = (current_price - day_low_) / result.range;
            result.position_in_range = std::max(0.0, std::min(1.0, result.position_in_range));
        }
        
        result.is_valid = true;
        return result;
    }
    
    /**
     * @brief Reset for new day
     */
    void reset() noexcept {
        day_high_ = 0.0;
        day_low_ = std::numeric_limits<double>::max();
        initialized_ = false;
    }

private:
    double day_high_{0.0};
    double day_low_{std::numeric_limits<double>::max()};
    bool initialized_{false};
};

// =============================================================================
// GAP ANALYSIS RESULT
// =============================================================================

/**
 * @brief Gap analysis result
 */
struct GapResult {
    double gap{0.0};             // Gap amount (today open - prev close)
    double gap_pct{0.0};         // Gap as percentage
    double gap_fill_pct{0.0};    // How much of gap has been filled (0-1)
    bool is_gap_up{false};
    bool is_gap_down{false};
    bool gap_filled{false};      // Has gap been completely filled?
    double fill_probability{0.0}; // Estimated probability of gap fill
    bool is_valid{false};
};

// =============================================================================
// GAP ANALYZER
// =============================================================================

/**
 * @brief Gap Analysis Calculator
 */
class alignas(CACHE_LINE_SIZE) GapAnalyzer {
public:
    GapAnalyzer() = default;
    
    /**
     * @brief Set previous day's close
     */
    void set_prev_close(double prev_close) noexcept {
        prev_close_ = prev_close;
        gap_calculated_ = false;
    }
    
    /**
     * @brief Set today's open and calculate gap
     */
    void set_open(double open_price) noexcept {
        if (prev_close_ <= 0.0 || open_price <= 0.0) return;
        
        open_price_ = open_price;
        gap_ = open_price_ - prev_close_;
        gap_pct_ = (gap_ / prev_close_) * 100.0;
        gap_calculated_ = true;
    }
    
    /**
     * @brief Update with current price to check gap fill
     */
    [[nodiscard]] GapResult analyze(double current_price) const noexcept {
        GapResult result;
        
        if (!gap_calculated_ || current_price <= 0.0) return result;
        
        result.gap = gap_;
        result.gap_pct = gap_pct_;
        result.is_gap_up = gap_ > 0.0;
        result.is_gap_down = gap_ < 0.0;
        result.is_valid = true;
        
        // Calculate gap fill
        if (result.is_gap_up) {
            // Gap up: filled when price goes back to prev_close
            if (current_price <= prev_close_) {
                result.gap_filled = true;
                result.gap_fill_pct = 1.0;
            } else {
                double filled = open_price_ - current_price;
                result.gap_fill_pct = std::max(0.0, filled / gap_);
            }
        } else if (result.is_gap_down) {
            // Gap down: filled when price goes back to prev_close
            if (current_price >= prev_close_) {
                result.gap_filled = true;
                result.gap_fill_pct = 1.0;
            } else {
                double filled = current_price - open_price_;
                result.gap_fill_pct = std::max(0.0, filled / std::abs(gap_));
            }
        }
        
        // Estimate gap fill probability based on gap size and fill progress
        // Smaller gaps have higher fill probability
        double gap_size = std::abs(gap_pct_);
        double base_prob = 0.0;
        
        if (gap_size < 0.3) {
            base_prob = 0.85;  // Small gaps often fill
        } else if (gap_size < 0.5) {
            base_prob = 0.70;
        } else if (gap_size < 1.0) {
            base_prob = 0.55;
        } else {
            base_prob = 0.40;  // Large gaps less likely to fill
        }
        
        // Adjust based on current fill progress
        result.fill_probability = base_prob + (1.0 - base_prob) * result.gap_fill_pct;
        
        return result;
    }
    
    /**
     * @brief Reset for new day
     */
    void reset() noexcept {
        gap_calculated_ = false;
        gap_ = 0.0;
        gap_pct_ = 0.0;
    }

private:
    double prev_close_{0.0};
    double open_price_{0.0};
    double gap_{0.0};
    double gap_pct_{0.0};
    bool gap_calculated_{false};
};

// =============================================================================
// UNIFIED PRICE FEATURES
// =============================================================================

/**
 * @brief Complete price features for an instrument
 */
struct PriceFeatures {
    // VWAP
    double vwap{0.0};
    double vwap_deviation{0.0};
    double vwap_deviation_pct{0.0};
    
    // ATR
    double atr{0.0};
    double atr_pct{0.0};
    double atr_compression{0.0};
    
    // Momentum
    double roc_5{0.0};
    double roc_10{0.0};
    double roc_20{0.0};
    int momentum_direction{0};
    
    // Range
    double day_high{0.0};
    double day_low{0.0};
    double day_range_pct{0.0};
    double position_in_range{0.0};
    
    // Gap
    double gap_pct{0.0};
    double gap_fill_pct{0.0};
    double gap_fill_probability{0.0};
    
    // Metadata
    int64_t timestamp_ns{0};
    bool is_valid{false};
};

// =============================================================================
// PRICE FEATURE ENGINE
// =============================================================================

/**
 * @brief High-performance Price Feature Engine
 * Manages all price calculations for a single instrument
 */
class PriceFeatureEngine {
public:
    explicit PriceFeatureEngine(uint32_t instrument_token)
        : instrument_token_(instrument_token) {}
    
    /**
     * @brief Update with new OHLCV bar
     */
    void update_bar(const OHLCVBar& bar) {
        if (!bar.is_valid()) return;
        
        vwap_calc_.update(bar);
        atr_calc_.update(bar);
        roc_calc_.update(bar.close);
        range_analyzer_.update(bar);
        
        last_price_ = bar.close;
    }
    
    /**
     * @brief Update with tick price
     */
    void update_tick(double price, int64_t volume) {
        if (price <= 0.0) return;
        
        vwap_calc_.update(price, volume);
        roc_calc_.update(price);
        range_analyzer_.update(price);
        
        last_price_ = price;
    }
    
    /**
     * @brief Set previous day's close for gap analysis
     */
    void set_prev_close(double prev_close) {
        gap_analyzer_.set_prev_close(prev_close);
    }
    
    /**
     * @brief Set today's open for gap analysis
     */
    void set_open(double open_price) {
        gap_analyzer_.set_open(open_price);
    }
    
    /**
     * @brief Get all current price features
     */
    [[nodiscard]] PriceFeatures get_features() const {
        PriceFeatures features;
        
        // VWAP
        auto vwap_result = vwap_calc_.get_result(last_price_);
        features.vwap = vwap_result.vwap;
        features.vwap_deviation = vwap_result.deviation;
        features.vwap_deviation_pct = vwap_result.deviation_pct;
        
        // ATR
        auto atr_result = atr_calc_.get_result(last_price_);
        features.atr = atr_result.atr;
        features.atr_pct = atr_result.atr_pct;
        features.atr_compression = atr_result.compression_ratio;
        
        // Momentum
        auto roc_result = roc_calc_.get_result();
        features.roc_5 = roc_result.roc_5;
        features.roc_10 = roc_result.roc_10;
        features.roc_20 = roc_result.roc_20;
        features.momentum_direction = roc_result.direction;
        
        // Range
        auto range_result = range_analyzer_.get_result(last_price_);
        features.day_high = range_result.day_high;
        features.day_low = range_result.day_low;
        features.day_range_pct = range_result.range_pct;
        features.position_in_range = range_result.position_in_range;
        
        // Gap
        auto gap_result = gap_analyzer_.analyze(last_price_);
        features.gap_pct = gap_result.gap_pct;
        features.gap_fill_pct = gap_result.gap_fill_pct;
        features.gap_fill_probability = gap_result.fill_probability;
        
        features.timestamp_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::high_resolution_clock::now().time_since_epoch()).count();
        features.is_valid = (last_price_ > 0.0);
        
        return features;
    }
    
    /**
     * @brief Reset for new trading day
     */
    void reset_day() {
        vwap_calc_.reset();
        range_analyzer_.reset();
        gap_analyzer_.reset();
    }
    
    /**
     * @brief Get instrument token
     */
    [[nodiscard]] uint32_t instrument_token() const noexcept { return instrument_token_; }

private:
    uint32_t instrument_token_;
    
    VWAPCalculator vwap_calc_;
    ATRCalculator atr_calc_;
    ROCCalculator roc_calc_;
    RangeAnalyzer range_analyzer_;
    GapAnalyzer gap_analyzer_;
    
    double last_price_{0.0};
};

}  // namespace features
}  // namespace mft

