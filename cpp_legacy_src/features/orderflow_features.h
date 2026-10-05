/**
 * @file orderflow_features.h
 * @brief High-performance order flow features for MFT Trading System
 * 
 * Performance Requirements:
 * - All calculations must complete in <1ms
 * - Cache-aligned data structures for optimal memory access
 * - Thread-safe operations where needed
 * 
 * Features:
 * - OI Build-up Analysis
 * - Put-Call Ratio (OI and Volume based)
 * - Cumulative Delta (Buy vs Sell pressure)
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
#include <atomic>
#include <mutex>

namespace mft {
namespace features {

// =============================================================================
// CONSTANTS
// =============================================================================

constexpr size_t CACHE_LINE_SIZE = 64;

// OI analysis periods
constexpr size_t OI_CHANGE_PERIODS = 20;  // Number of periods to track

// Delta EMA smoothing
constexpr double DELTA_EMA_ALPHA = 0.1;   // EMA smoothing factor

// =============================================================================
// OI BUILD-UP RESULT
// =============================================================================

/**
 * @brief OI Build-up analysis result
 */
struct alignas(CACHE_LINE_SIZE) OIBuildupResult {
    // Current values
    int64_t current_oi{0};
    int64_t prev_oi{0};
    int64_t oi_change{0};
    double oi_change_pct{0.0};
    
    // Direction analysis
    int direction{0};           // -1=unwinding, 0=stable, 1=buildup
    double change_rate{0.0};    // Rate of change per period
    
    // Price-OI relationship
    bool long_buildup{false};   // Price up + OI up
    bool short_buildup{false};  // Price down + OI up
    bool long_unwinding{false}; // Price down + OI down
    bool short_covering{false}; // Price up + OI down
    
    // Metadata
    bool is_valid{false};
};

// =============================================================================
// OI BUILD-UP CALCULATOR
// =============================================================================

/**
 * @brief OI Build-up Analysis Calculator
 */
class alignas(CACHE_LINE_SIZE) OIBuildupCalculator {
public:
    OIBuildupCalculator() = default;
    
    /**
     * @brief Update with new OI and price data
     */
    void update(int64_t oi, double price) noexcept {
        if (oi < 0 || price <= 0.0) return;
        
        // Store history
        oi_history_.push_back(oi);
        price_history_.push_back(price);
        
        // Keep limited history
        if (oi_history_.size() > OI_CHANGE_PERIODS) {
            oi_history_.pop_front();
            price_history_.pop_front();
        }
        
        current_oi_ = oi;
        current_price_ = price;
    }
    
    /**
     * @brief Get OI buildup analysis
     */
    [[nodiscard]] OIBuildupResult analyze() const noexcept {
        OIBuildupResult result;
        result.current_oi = current_oi_;
        
        if (oi_history_.size() < 2) return result;
        
        // Get previous OI
        result.prev_oi = oi_history_[oi_history_.size() - 2];
        result.oi_change = current_oi_ - result.prev_oi;
        
        if (result.prev_oi > 0) {
            result.oi_change_pct = (static_cast<double>(result.oi_change) / result.prev_oi) * 100.0;
        }
        
        // Direction
        if (result.oi_change > 0) {
            result.direction = 1;  // OI increasing
        } else if (result.oi_change < 0) {
            result.direction = -1; // OI decreasing
        }
        
        // Change rate (per period average)
        if (oi_history_.size() >= 5) {
            int64_t start_oi = oi_history_.front();
            if (start_oi > 0) {
                result.change_rate = static_cast<double>(current_oi_ - start_oi) / 
                                    (oi_history_.size() - 1);
            }
        }
        
        // Price-OI relationship analysis
        if (price_history_.size() >= 2) {
            double prev_price = price_history_[price_history_.size() - 2];
            double price_change = current_price_ - prev_price;
            
            if (result.oi_change > 0) {
                // OI increasing
                if (price_change > 0) {
                    result.long_buildup = true;   // Bulls adding positions
                } else {
                    result.short_buildup = true;  // Bears adding positions
                }
            } else if (result.oi_change < 0) {
                // OI decreasing
                if (price_change < 0) {
                    result.long_unwinding = true; // Bulls exiting
                } else {
                    result.short_covering = true; // Bears exiting
                }
            }
        }
        
        result.is_valid = true;
        return result;
    }
    
    /**
     * @brief Reset calculator
     */
    void reset() noexcept {
        oi_history_.clear();
        price_history_.clear();
        current_oi_ = 0;
        current_price_ = 0.0;
    }

private:
    std::deque<int64_t> oi_history_;
    std::deque<double> price_history_;
    int64_t current_oi_{0};
    double current_price_{0.0};
};

// =============================================================================
// PUT-CALL RATIO RESULT
// =============================================================================

/**
 * @brief Put-Call Ratio result
 */
struct alignas(CACHE_LINE_SIZE) PCRResult {
    // OI-based PCR
    double pcr_oi{0.0};          // Put OI / Call OI
    int64_t put_oi{0};
    int64_t call_oi{0};
    
    // Volume-based PCR
    double pcr_volume{0.0};      // Put Volume / Call Volume
    int64_t put_volume{0};
    int64_t call_volume{0};
    
    // Change from previous
    double pcr_oi_change{0.0};
    double pcr_volume_change{0.0};
    
    // Sentiment
    int sentiment{0};           // -1=bearish, 0=neutral, 1=bullish
    
    // Metadata
    bool is_valid{false};
};

// =============================================================================
// PUT-CALL RATIO CALCULATOR
// =============================================================================

/**
 * @brief Put-Call Ratio Calculator
 */
class alignas(CACHE_LINE_SIZE) PCRCalculator {
public:
    PCRCalculator() = default;
    
    /**
     * @brief Update with new put and call data
     */
    void update(int64_t put_oi, int64_t call_oi, 
                int64_t put_volume = 0, int64_t call_volume = 0) noexcept {
        
        // Save previous values
        prev_pcr_oi_ = current_pcr_oi_;
        prev_pcr_volume_ = current_pcr_volume_;
        
        // Update current values
        put_oi_ = put_oi;
        call_oi_ = call_oi;
        put_volume_ = put_volume;
        call_volume_ = call_volume;
        
        // Calculate PCR OI
        if (call_oi > 0) {
            current_pcr_oi_ = static_cast<double>(put_oi) / call_oi;
        }
        
        // Calculate PCR Volume
        if (call_volume > 0) {
            current_pcr_volume_ = static_cast<double>(put_volume) / call_volume;
        }
        
        // Track history
        pcr_oi_history_.push_back(current_pcr_oi_);
        if (pcr_oi_history_.size() > 20) {
            pcr_oi_history_.pop_front();
        }
    }
    
    /**
     * @brief Get PCR result
     */
    [[nodiscard]] PCRResult get_result() const noexcept {
        PCRResult result;
        
        result.put_oi = put_oi_;
        result.call_oi = call_oi_;
        result.put_volume = put_volume_;
        result.call_volume = call_volume_;
        
        result.pcr_oi = current_pcr_oi_;
        result.pcr_volume = current_pcr_volume_;
        
        result.pcr_oi_change = current_pcr_oi_ - prev_pcr_oi_;
        result.pcr_volume_change = current_pcr_volume_ - prev_pcr_volume_;
        
        // Sentiment analysis based on PCR levels
        // PCR > 1.2 is typically bullish (contrarian view - too many puts)
        // PCR < 0.7 is typically bearish (contrarian view - too many calls)
        // PCR 0.8-1.0 is neutral
        if (current_pcr_oi_ > 1.2) {
            result.sentiment = 1;  // Bullish (extreme put buying)
        } else if (current_pcr_oi_ < 0.7) {
            result.sentiment = -1; // Bearish (extreme call buying)
        } else {
            result.sentiment = 0;
        }
        
        result.is_valid = (call_oi_ > 0);
        return result;
    }
    
    /**
     * @brief Get 20-period PCR average
     */
    [[nodiscard]] double get_average_pcr() const noexcept {
        if (pcr_oi_history_.empty()) return 0.0;
        
        double sum = 0.0;
        for (double pcr : pcr_oi_history_) {
            sum += pcr;
        }
        return sum / pcr_oi_history_.size();
    }
    
    /**
     * @brief Get PCR percentile vs recent history
     */
    [[nodiscard]] double get_pcr_percentile() const noexcept {
        if (pcr_oi_history_.size() < 5) return -1.0;
        
        size_t count_below = 0;
        for (double pcr : pcr_oi_history_) {
            if (pcr < current_pcr_oi_) ++count_below;
        }
        
        return (static_cast<double>(count_below) / pcr_oi_history_.size()) * 100.0;
    }
    
    /**
     * @brief Reset calculator
     */
    void reset() noexcept {
        put_oi_ = 0;
        call_oi_ = 0;
        put_volume_ = 0;
        call_volume_ = 0;
        current_pcr_oi_ = 0.0;
        current_pcr_volume_ = 0.0;
        prev_pcr_oi_ = 0.0;
        prev_pcr_volume_ = 0.0;
        pcr_oi_history_.clear();
    }

private:
    int64_t put_oi_{0};
    int64_t call_oi_{0};
    int64_t put_volume_{0};
    int64_t call_volume_{0};
    
    double current_pcr_oi_{0.0};
    double current_pcr_volume_{0.0};
    double prev_pcr_oi_{0.0};
    double prev_pcr_volume_{0.0};
    
    std::deque<double> pcr_oi_history_;
};

// =============================================================================
// CUMULATIVE DELTA RESULT
// =============================================================================

/**
 * @brief Cumulative Delta result
 */
struct alignas(CACHE_LINE_SIZE) CumulativeDeltaResult {
    // Delta values
    double cumulative_delta{0.0};    // Cumulative buy - sell
    double delta_change{0.0};        // Change from previous period
    double delta_ema{0.0};           // Smoothed delta
    
    // Volume breakdown
    int64_t buy_volume{0};
    int64_t sell_volume{0};
    int64_t total_volume{0};
    
    // Ratios
    double buy_ratio{0.0};           // Buy volume / Total
    double sell_ratio{0.0};          // Sell volume / Total
    double aggressor_ratio{0.0};     // Aggressive side ratio
    
    // Direction
    int pressure{0};                 // -1=sell, 0=neutral, 1=buy
    double pressure_strength{0.0};   // 0-1 strength
    
    // Metadata
    bool is_valid{false};
};

// =============================================================================
// CUMULATIVE DELTA CALCULATOR
// =============================================================================

/**
 * @brief Cumulative Delta Calculator
 * Tracks buy vs sell pressure based on trade direction inference
 */
class alignas(CACHE_LINE_SIZE) CumulativeDeltaCalculator {
public:
    CumulativeDeltaCalculator() = default;
    
    /**
     * @brief Add trade with known direction
     * @param volume Trade volume
     * @param is_buy true if buy aggressor, false if sell aggressor
     */
    void add_trade(int64_t volume, bool is_buy) noexcept {
        if (volume <= 0) return;
        
        if (is_buy) {
            buy_volume_ += volume;
            cumulative_delta_ += volume;
        } else {
            sell_volume_ += volume;
            cumulative_delta_ -= volume;
        }
        
        total_volume_ += volume;
        
        // Update EMA
        double delta = is_buy ? volume : -volume;
        delta_ema_ = DELTA_EMA_ALPHA * delta + (1.0 - DELTA_EMA_ALPHA) * delta_ema_;
    }
    
    /**
     * @brief Infer trade direction from tick rule
     * If price > prev price: buy aggressor
     * If price < prev price: sell aggressor
     * If price == prev price: use previous direction
     */
    void add_trade_tick_rule(int64_t volume, double price) noexcept {
        if (volume <= 0 || price <= 0.0) return;
        
        bool is_buy;
        if (price > last_price_ && last_price_ > 0.0) {
            is_buy = true;
            last_direction_ = 1;
        } else if (price < last_price_ && last_price_ > 0.0) {
            is_buy = false;
            last_direction_ = -1;
        } else {
            is_buy = (last_direction_ > 0);
        }
        
        last_price_ = price;
        add_trade(volume, is_buy);
    }
    
    /**
     * @brief Infer trade direction from bid-ask
     * Trade at ask or above: buy aggressor
     * Trade at bid or below: sell aggressor
     */
    void add_trade_quote_rule(int64_t volume, double trade_price, 
                               double bid, double ask) noexcept {
        if (volume <= 0) return;
        
        double mid = (bid + ask) / 2.0;
        bool is_buy = (trade_price >= mid);
        
        add_trade(volume, is_buy);
    }
    
    /**
     * @brief Get cumulative delta result
     */
    [[nodiscard]] CumulativeDeltaResult get_result() const noexcept {
        CumulativeDeltaResult result;
        
        result.cumulative_delta = cumulative_delta_;
        result.delta_ema = delta_ema_;
        result.buy_volume = buy_volume_;
        result.sell_volume = sell_volume_;
        result.total_volume = total_volume_;
        
        if (total_volume_ > 0) {
            result.buy_ratio = static_cast<double>(buy_volume_) / total_volume_;
            result.sell_ratio = static_cast<double>(sell_volume_) / total_volume_;
        }
        
        // Determine pressure direction and strength
        if (total_volume_ > 0) {
            result.aggressor_ratio = std::abs(result.buy_ratio - result.sell_ratio);
            
            if (result.buy_ratio > 0.55) {
                result.pressure = 1;  // Buy pressure
                result.pressure_strength = (result.buy_ratio - 0.5) * 2.0;
            } else if (result.sell_ratio > 0.55) {
                result.pressure = -1; // Sell pressure
                result.pressure_strength = (result.sell_ratio - 0.5) * 2.0;
            } else {
                result.pressure = 0;
                result.pressure_strength = 0.0;
            }
            
            result.pressure_strength = std::min(1.0, result.pressure_strength);
        }
        
        result.is_valid = (total_volume_ > 0);
        return result;
    }
    
    /**
     * @brief Get delta for period (buy_vol - sell_vol)
     */
    [[nodiscard]] int64_t get_period_delta() const noexcept {
        return buy_volume_ - sell_volume_;
    }
    
    /**
     * @brief Reset for new period (keeps cumulative, resets period values)
     */
    void reset_period() noexcept {
        prev_cumulative_delta_ = cumulative_delta_;
        buy_volume_ = 0;
        sell_volume_ = 0;
        total_volume_ = 0;
    }
    
    /**
     * @brief Full reset
     */
    void reset() noexcept {
        cumulative_delta_ = 0.0;
        prev_cumulative_delta_ = 0.0;
        delta_ema_ = 0.0;
        buy_volume_ = 0;
        sell_volume_ = 0;
        total_volume_ = 0;
        last_price_ = 0.0;
        last_direction_ = 0;
    }

private:
    double cumulative_delta_{0.0};
    double prev_cumulative_delta_{0.0};
    double delta_ema_{0.0};
    
    int64_t buy_volume_{0};
    int64_t sell_volume_{0};
    int64_t total_volume_{0};
    
    double last_price_{0.0};
    int last_direction_{0};  // 1=buy, -1=sell
};

// =============================================================================
// UNIFIED ORDER FLOW FEATURES
// =============================================================================

/**
 * @brief Complete order flow features for an instrument
 */
struct OrderFlowFeatures {
    // OI Analysis
    int64_t current_oi{0};
    double oi_change_pct{0.0};
    int oi_direction{0};
    bool long_buildup{false};
    bool short_buildup{false};
    bool long_unwinding{false};
    bool short_covering{false};
    
    // PCR
    double pcr_oi{0.0};
    double pcr_volume{0.0};
    double pcr_change{0.0};
    int pcr_sentiment{0};
    
    // Cumulative Delta
    double cumulative_delta{0.0};
    double buy_ratio{0.0};
    double sell_ratio{0.0};
    int pressure{0};
    double pressure_strength{0.0};
    
    // Metadata
    int64_t timestamp_ns{0};
    bool is_valid{false};
};

// =============================================================================
// ORDER FLOW FEATURE ENGINE
// =============================================================================

/**
 * @brief High-performance Order Flow Feature Engine
 * Manages all order flow calculations for a single instrument
 */
class OrderFlowFeatureEngine {
public:
    explicit OrderFlowFeatureEngine(uint32_t instrument_token)
        : instrument_token_(instrument_token) {}
    
    /**
     * @brief Update OI data
     */
    void update_oi(int64_t oi, double price) {
        oi_calc_.update(oi, price);
    }
    
    /**
     * @brief Update PCR data
     */
    void update_pcr(int64_t put_oi, int64_t call_oi,
                    int64_t put_volume = 0, int64_t call_volume = 0) {
        pcr_calc_.update(put_oi, call_oi, put_volume, call_volume);
    }
    
    /**
     * @brief Add trade for delta calculation (tick rule)
     */
    void add_trade(int64_t volume, double price) {
        delta_calc_.add_trade_tick_rule(volume, price);
    }
    
    /**
     * @brief Add trade for delta calculation (quote rule)
     */
    void add_trade(int64_t volume, double price, double bid, double ask) {
        delta_calc_.add_trade_quote_rule(volume, price, bid, ask);
    }
    
    /**
     * @brief Get all current order flow features
     */
    [[nodiscard]] OrderFlowFeatures get_features() const {
        OrderFlowFeatures features;
        
        // OI
        auto oi_result = oi_calc_.analyze();
        features.current_oi = oi_result.current_oi;
        features.oi_change_pct = oi_result.oi_change_pct;
        features.oi_direction = oi_result.direction;
        features.long_buildup = oi_result.long_buildup;
        features.short_buildup = oi_result.short_buildup;
        features.long_unwinding = oi_result.long_unwinding;
        features.short_covering = oi_result.short_covering;
        
        // PCR
        auto pcr_result = pcr_calc_.get_result();
        features.pcr_oi = pcr_result.pcr_oi;
        features.pcr_volume = pcr_result.pcr_volume;
        features.pcr_change = pcr_result.pcr_oi_change;
        features.pcr_sentiment = pcr_result.sentiment;
        
        // Delta
        auto delta_result = delta_calc_.get_result();
        features.cumulative_delta = delta_result.cumulative_delta;
        features.buy_ratio = delta_result.buy_ratio;
        features.sell_ratio = delta_result.sell_ratio;
        features.pressure = delta_result.pressure;
        features.pressure_strength = delta_result.pressure_strength;
        
        features.timestamp_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::high_resolution_clock::now().time_since_epoch()).count();
        features.is_valid = true;
        
        return features;
    }
    
    /**
     * @brief Reset for new period (delta)
     */
    void reset_period() {
        delta_calc_.reset_period();
    }
    
    /**
     * @brief Full reset for new day
     */
    void reset_day() {
        oi_calc_.reset();
        pcr_calc_.reset();
        delta_calc_.reset();
    }
    
    /**
     * @brief Get instrument token
     */
    [[nodiscard]] uint32_t instrument_token() const noexcept { return instrument_token_; }

private:
    uint32_t instrument_token_;
    
    OIBuildupCalculator oi_calc_;
    PCRCalculator pcr_calc_;
    CumulativeDeltaCalculator delta_calc_;
};

}  // namespace features
}  // namespace mft

