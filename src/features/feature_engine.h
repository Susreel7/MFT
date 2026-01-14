/**
 * @file feature_engine.h
 * @brief Feature Engine Service for MFT Trading System
 * 
 * Main service class that:
 * - Subscribes to market data events
 * - Calculates all features on each bar/tick
 * - Publishes feature vectors to Redis
 * - Stores feature history in TimescaleDB
 * - Exposes REST API endpoints
 */

#pragma once

#include "feature_vector.h"
#include "volatility_features.h"
#include "price_features.h"
#include "orderflow_features.h"

#include <string>
#include <memory>
#include <unordered_map>
#include <atomic>
#include <mutex>
#include <thread>
#include <functional>
#include <chrono>

namespace mft {
namespace features {

// =============================================================================
// FORWARD DECLARATIONS
// =============================================================================

class RedisClient;
class TimescaleClient;

// =============================================================================
// GREEKS DATA
// =============================================================================

/**
 * @brief Greeks data for an instrument/position
 */
struct GreeksData {
    double delta{0.0};
    double gamma{0.0};
    double theta{0.0};
    double vega{0.0};
    double rho{0.0};
    int64_t quantity{0};
    double spot_price{0.0};
    double option_price{0.0};
    bool is_call{true};
    
    // Portfolio contribution
    double position_delta() const { return delta * quantity; }
    double position_gamma() const { return gamma * quantity; }
    double position_theta() const { return theta * quantity; }
    double position_vega() const { return vega * quantity; }
};

// =============================================================================
// TIME FEATURES CALCULATOR
// =============================================================================

/**
 * @brief Calculate time-based features
 */
class TimeFeatureCalculator {
public:
    /**
     * @brief Calculate time features for current moment
     */
    void calculate(FeatureVector& fv) const {
        auto now = std::chrono::system_clock::now();
        auto now_time = std::chrono::system_clock::to_time_t(now);
        std::tm* tm_info = std::localtime(&now_time);
        
        // IST offset: UTC + 5:30
        int hour = (tm_info->tm_hour + 5) % 24;
        int min = tm_info->tm_min + 30;
        if (min >= 60) {
            min -= 60;
            hour = (hour + 1) % 24;
        }
        
        // Minutes since market open (9:15 AM IST)
        int current_minutes = hour * 60 + min;
        int market_open = 9 * 60 + 15;   // 9:15 AM
        int market_close = 15 * 60 + 30; // 3:30 PM
        
        fv.minutes_since_open = std::max(0, current_minutes - market_open);
        fv.minutes_to_close = std::max(0, market_close - current_minutes);
        
        // Day of week (0 = Monday)
        fv.day_of_week = (tm_info->tm_wday + 6) % 7;
        
        // Days to expiry (needs to be set externally)
        // fv.days_to_expiry = calculated elsewhere
        
        // Weekly expiry is Thursday (day 3)
        fv.is_weekly_expiry = (fv.day_of_week == 3 && fv.days_to_expiry == 0);
        
        // Monthly expiry is last Thursday of month
        // Simplified check - proper implementation needs calendar
        fv.is_monthly_expiry = fv.is_expiry_day && !fv.is_weekly_expiry;
    }
    
    /**
     * @brief Set expiry information
     */
    void set_expiry_info(FeatureVector& fv, int days_to_expiry, 
                         bool is_expiry_day) {
        fv.days_to_expiry = days_to_expiry;
        fv.is_expiry_day = is_expiry_day;
    }
};

// =============================================================================
// INSTRUMENT FEATURE CALCULATOR
// =============================================================================

/**
 * @brief Complete feature calculator for a single instrument
 */
class InstrumentFeatureCalculator {
public:
    explicit InstrumentFeatureCalculator(uint32_t instrument_token)
        : instrument_token_(instrument_token),
          vol_engine_(instrument_token),
          price_engine_(instrument_token),
          orderflow_engine_(instrument_token) {}
    
    /**
     * @brief Update with new tick data
     */
    void update_tick(double price, int64_t volume, double bid, double ask) {
        // Update price features
        price_engine_.update_tick(price, volume);
        
        // Update order flow
        orderflow_engine_.add_trade(volume, price);
        
        // Update market structure
        last_bid_ = bid;
        last_ask_ = ask;
        last_price_ = price;
    }
    
    /**
     * @brief Update with OHLCV bar
     */
    void update_bar(const OHLCVBar& bar) {
        price_engine_.update_bar(bar);
    }
    
    /**
     * @brief Update volatility features
     */
    void update_volatility(double spot, double atm_option_price, double atm_strike,
                           double time_to_expiry, double risk_free_rate,
                           double put_25d_iv = 0.0, double call_25d_iv = 0.0) {
        vol_engine_.update(spot, atm_option_price, atm_strike, 
                          time_to_expiry, risk_free_rate,
                          put_25d_iv, call_25d_iv);
    }
    
    /**
     * @brief Update order flow features
     */
    void update_oi(int64_t oi, double price) {
        orderflow_engine_.update_oi(oi, price);
    }
    
    /**
     * @brief Update PCR
     */
    void update_pcr(int64_t put_oi, int64_t call_oi,
                    int64_t put_vol = 0, int64_t call_vol = 0) {
        orderflow_engine_.update_pcr(put_oi, call_oi, put_vol, call_vol);
    }
    
    /**
     * @brief Set gap info
     */
    void set_prev_close(double prev_close) {
        price_engine_.set_prev_close(prev_close);
    }
    
    void set_open(double open_price) {
        price_engine_.set_open(open_price);
    }
    
    /**
     * @brief Set greeks
     */
    void set_greeks(const GreeksData& greeks) {
        greeks_ = greeks;
    }
    
    /**
     * @brief Set VIX level
     */
    void set_vix(double vix) {
        vix_level_ = vix;
    }
    
    /**
     * @brief Calculate and return complete feature vector
     */
    [[nodiscard]] FeatureVector calculate_features() {
        FeatureVector fv;
        
        // Metadata
        fv.timestamp_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::high_resolution_clock::now().time_since_epoch()).count();
        fv.instrument_token = instrument_token_;
        
        // Get volatility features
        auto vol_features = vol_engine_.get_features();
        fv.atm_iv = vol_features.implied_vol;
        fv.iv_percentile = vol_features.iv_percentile;
        fv.iv_rank = vol_features.iv_rank;
        fv.iv_skew = vol_features.iv_skew;
        fv.rv_iv_spread = vol_features.iv_rv_spread;
        fv.iv_min_252d = vol_features.iv_min_252d;
        fv.iv_max_252d = vol_features.iv_max_252d;
        fv.vix_level = vix_level_;
        fv.has_volatility = vol_features.is_valid;
        
        // Get price features
        auto price_features = price_engine_.get_features();
        fv.spot_price = last_price_;
        fv.vwap = price_features.vwap;
        fv.vwap_deviation = price_features.vwap_deviation_pct;
        fv.atr = price_features.atr;
        fv.atr_pct = price_features.atr_pct;
        fv.atr_compression = price_features.atr_compression;
        fv.momentum_5 = price_features.roc_5;
        fv.momentum_10 = price_features.roc_10;
        fv.momentum_20 = price_features.roc_20;
        fv.day_range_pct = price_features.day_range_pct;
        fv.gap_size = price_features.gap_pct;
        fv.position_in_range = price_features.position_in_range;
        
        // Get order flow features
        auto flow_features = orderflow_engine_.get_features();
        fv.open_interest = flow_features.current_oi;
        fv.oi_change_pct = flow_features.oi_change_pct;
        fv.oi_direction = flow_features.oi_direction;
        fv.pcr_oi = flow_features.pcr_oi;
        fv.pcr_volume = flow_features.pcr_volume;
        fv.pcr_change = flow_features.pcr_change;
        fv.cumulative_delta = flow_features.cumulative_delta;
        fv.buy_ratio = flow_features.buy_ratio;
        fv.sell_ratio = flow_features.sell_ratio;
        fv.order_imbalance = flow_features.pressure_strength * flow_features.pressure;
        fv.long_buildup = flow_features.long_buildup;
        fv.short_buildup = flow_features.short_buildup;
        fv.long_unwinding = flow_features.long_unwinding;
        fv.short_covering = flow_features.short_covering;
        fv.has_orderflow = flow_features.is_valid;
        
        // Greeks
        fv.net_delta = greeks_.position_delta();
        fv.net_gamma = greeks_.position_gamma();
        fv.net_theta = greeks_.position_theta();
        fv.net_vega = greeks_.position_vega();
        fv.delta_hedge_qty = -greeks_.position_delta() * 50;  // NIFTY lot size
        fv.gamma_exposure = greeks_.position_gamma() * last_price_ * last_price_ / 100.0;
        fv.theta_decay = greeks_.position_theta();
        fv.vega_exposure = greeks_.position_vega();
        fv.has_greeks = (greeks_.quantity != 0);
        
        // Market structure
        fv.best_bid = last_bid_;
        fv.best_ask = last_ask_;
        if (last_ask_ > 0 && last_bid_ > 0) {
            fv.bid_ask_spread = ((last_ask_ - last_bid_) / last_bid_) * 100.0;
        }
        fv.bid_qty = bid_qty_;
        fv.ask_qty = ask_qty_;
        if (bid_qty_ + ask_qty_ > 0) {
            fv.market_depth_imbalance = static_cast<double>(bid_qty_ - ask_qty_) / 
                                        (bid_qty_ + ask_qty_);
        }
        fv.liquidity_score = calculate_liquidity_score();
        
        // Time features
        time_calc_.calculate(fv);
        
        fv.is_valid = (last_price_ > 0);
        
        return fv;
    }
    
    /**
     * @brief Reset for new trading day
     */
    void reset_day() {
        price_engine_.reset_day();
        orderflow_engine_.reset_day();
    }
    
    /**
     * @brief Set market depth quantities
     */
    void set_depth(int64_t bid_qty, int64_t ask_qty) {
        bid_qty_ = bid_qty;
        ask_qty_ = ask_qty;
    }

private:
    double calculate_liquidity_score() const {
        // Simple liquidity score based on spread and depth
        double score = 0.0;
        
        // Tighter spread = higher score
        if (bid_ask_spread_pct_ < 0.1) score += 0.4;
        else if (bid_ask_spread_pct_ < 0.2) score += 0.3;
        else if (bid_ask_spread_pct_ < 0.5) score += 0.2;
        else score += 0.1;
        
        // Higher depth = higher score
        int64_t total_depth = bid_qty_ + ask_qty_;
        if (total_depth > 10000) score += 0.4;
        else if (total_depth > 5000) score += 0.3;
        else if (total_depth > 1000) score += 0.2;
        else score += 0.1;
        
        // Balanced depth = higher score
        if (bid_qty_ > 0 && ask_qty_ > 0) {
            double ratio = std::min(bid_qty_, ask_qty_) / 
                          static_cast<double>(std::max(bid_qty_, ask_qty_));
            score += 0.2 * ratio;
        }
        
        return std::min(1.0, score);
    }
    
    uint32_t instrument_token_;
    
    // Feature calculators
    VolatilityFeatureEngine vol_engine_;
    PriceFeatureEngine price_engine_;
    OrderFlowFeatureEngine orderflow_engine_;
    TimeFeatureCalculator time_calc_;
    
    // Greeks
    GreeksData greeks_;
    
    // Market data
    double last_price_{0.0};
    double last_bid_{0.0};
    double last_ask_{0.0};
    int64_t bid_qty_{0};
    int64_t ask_qty_{0};
    double bid_ask_spread_pct_{0.0};
    double vix_level_{0.0};
};

// =============================================================================
// FEATURE ENGINE SERVICE
// =============================================================================

/**
 * @brief Configuration for Feature Engine
 */
struct FeatureEngineConfig {
    // Redis config
    std::string redis_host{"localhost"};
    int redis_port{6379};
    std::string redis_password;
    
    // TimescaleDB config
    std::string timescale_host{"localhost"};
    int timescale_port{5434};
    std::string timescale_db{"mft_timeseries"};
    std::string timescale_user{"mft_admin"};
    std::string timescale_password;
    
    // Feature calculation config
    int calculation_interval_ms{100};  // Calculate every 100ms
    bool enable_redis_cache{true};
    bool enable_timescale_storage{true};
    
    // API config
    int api_port{8003};
    
    // Instruments to track
    std::vector<uint32_t> instrument_tokens;
};

/**
 * @brief Feature Engine Statistics
 */
struct FeatureEngineStats {
    std::atomic<uint64_t> features_calculated{0};
    std::atomic<uint64_t> features_cached{0};
    std::atomic<uint64_t> features_stored{0};
    std::atomic<uint64_t> api_requests{0};
    std::atomic<uint64_t> errors{0};
    std::atomic<int64_t> last_calculation_ns{0};
    std::atomic<double> avg_calculation_time_us{0};
};

/**
 * @brief Main Feature Engine Service
 */
class FeatureEngine {
public:
    using FeatureCallback = std::function<void(const FeatureVector&)>;
    
    explicit FeatureEngine(const FeatureEngineConfig& config);
    ~FeatureEngine();
    
    // Lifecycle
    bool start();
    void stop();
    bool is_running() const { return running_.load(); }
    
    // Instrument management
    void register_instrument(uint32_t token);
    void unregister_instrument(uint32_t token);
    
    // Data updates
    void on_tick(uint32_t token, double price, int64_t volume, 
                 double bid, double ask);
    void on_bar(uint32_t token, const OHLCVBar& bar);
    void on_oi_update(uint32_t token, int64_t oi);
    void on_pcr_update(int64_t put_oi, int64_t call_oi,
                       int64_t put_vol, int64_t call_vol);
    void on_vix_update(double vix);
    void on_greeks_update(uint32_t token, const GreeksData& greeks);
    
    // Feature access
    std::optional<FeatureVector> get_current_features(uint32_t token) const;
    std::vector<FeatureVector> get_features_history(uint32_t token,
                                                     int64_t start_ns,
                                                     int64_t end_ns) const;
    
    // Statistics
    FeatureEngineStats get_stats() const { return stats_; }
    
    // Callbacks
    void set_feature_callback(FeatureCallback callback) {
        feature_callback_ = std::move(callback);
    }

private:
    void calculation_loop();
    void store_features(const FeatureVector& fv);
    void cache_features(const FeatureVector& fv);
    
    FeatureEngineConfig config_;
    std::atomic<bool> running_{false};
    
    // Instrument calculators
    mutable std::mutex calculators_mutex_;
    std::unordered_map<uint32_t, std::unique_ptr<InstrumentFeatureCalculator>> calculators_;
    
    // Current feature vectors
    mutable std::mutex features_mutex_;
    std::unordered_map<uint32_t, FeatureVector> current_features_;
    
    // Global state
    std::atomic<double> vix_level_{0.0};
    int64_t put_oi_{0};
    int64_t call_oi_{0};
    
    // Worker thread
    std::thread calculation_thread_;
    
    // Statistics
    FeatureEngineStats stats_;
    
    // Callback
    FeatureCallback feature_callback_;
};

}  // namespace features
}  // namespace mft

