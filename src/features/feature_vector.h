/**
 * @file feature_vector.h
 * @brief Feature Vector data structure for MFT Trading System
 * 
 * Contains 50+ features organized by category:
 * - Volatility Features (10)
 * - Price Features (10)
 * - Order Flow Features (10)
 * - Greeks Features (8)
 * - Time Features (5)
 * - Market Structure Features (7)
 * 
 * Total: 50 features per instrument
 */

#pragma once

#include <cstdint>
#include <string>
#include <vector>
#include <chrono>
#include <cmath>
#include <nlohmann/json.hpp>

namespace mft {
namespace features {

// =============================================================================
// CONSTANTS
// =============================================================================

constexpr size_t CACHE_LINE_SIZE = 64;
constexpr size_t TOTAL_FEATURES = 50;

// =============================================================================
// FEATURE VECTOR
// =============================================================================

/**
 * @brief Complete feature vector for ML model input
 * Cache-aligned for optimal performance
 */
struct alignas(CACHE_LINE_SIZE) FeatureVector {
    // =========================================================================
    // METADATA
    // =========================================================================
    uint64_t timestamp_ns{0};      // Nanosecond timestamp
    uint32_t instrument_token{0};   // Zerodha instrument token
    uint32_t version{1};            // Feature vector version
    
    // =========================================================================
    // VOLATILITY FEATURES (10)
    // =========================================================================
    double atm_iv{0.0};             // At-the-money implied volatility
    double iv_percentile{0.0};      // IV percentile (0-100)
    double iv_rank{0.0};            // IV rank (0-1)
    double iv_skew{0.0};            // 25-delta skew (put - call IV)
    double rv_iv_spread{0.0};       // Realized vol - Implied vol
    double vix_level{0.0};          // India VIX level
    double iv_term_structure{0.0};  // Near month IV / Far month IV
    double iv_change_5min{0.0};     // IV change in last 5 minutes
    double iv_min_252d{0.0};        // 252-day IV minimum
    double iv_max_252d{0.0};        // 252-day IV maximum
    
    // =========================================================================
    // PRICE FEATURES (10)
    // =========================================================================
    double spot_price{0.0};         // Current spot price
    double vwap{0.0};               // Intraday VWAP
    double vwap_deviation{0.0};     // Price deviation from VWAP (%)
    double atr{0.0};                // Average True Range
    double atr_pct{0.0};            // ATR as % of price
    double atr_compression{0.0};    // Current TR / ATR ratio
    double momentum_5{0.0};         // 5-period ROC
    double momentum_10{0.0};        // 10-period ROC
    double momentum_20{0.0};        // 20-period ROC
    double day_range_pct{0.0};      // Intraday range as % of price
    double gap_size{0.0};           // Gap from prev close (%)
    double position_in_range{0.0};  // Position in day's range (0-1)
    
    // =========================================================================
    // ORDER FLOW FEATURES (10)
    // =========================================================================
    int64_t open_interest{0};       // Current open interest
    double oi_change_pct{0.0};      // OI change (%)
    int oi_direction{0};            // OI direction (-1, 0, 1)
    double pcr_oi{0.0};             // Put-Call ratio (OI)
    double pcr_volume{0.0};         // Put-Call ratio (Volume)
    double pcr_change{0.0};         // PCR change from previous
    double cumulative_delta{0.0};   // Cumulative buy-sell delta
    double buy_ratio{0.0};          // Buy volume ratio (0-1)
    double sell_ratio{0.0};         // Sell volume ratio (0-1)
    double order_imbalance{0.0};    // Order flow imbalance (-1 to 1)
    
    // =========================================================================
    // GREEKS FEATURES (8)
    // =========================================================================
    double net_delta{0.0};          // Portfolio delta
    double net_gamma{0.0};          // Portfolio gamma
    double net_theta{0.0};          // Portfolio theta (daily)
    double net_vega{0.0};           // Portfolio vega
    double delta_hedge_qty{0.0};    // Delta hedge quantity needed
    double gamma_exposure{0.0};     // Gamma exposure in Rs
    double theta_decay{0.0};        // Expected theta decay today
    double vega_exposure{0.0};      // Vega exposure per 1% IV move
    
    // =========================================================================
    // TIME FEATURES (5)
    // =========================================================================
    int minutes_since_open{0};      // Minutes since 9:15 AM
    int minutes_to_close{0};        // Minutes until 3:30 PM
    int day_of_week{0};             // 0=Mon, 4=Fri
    int days_to_expiry{0};          // Days to options expiry
    bool is_expiry_day{false};      // Is today expiry day
    bool is_weekly_expiry{false};   // Is weekly (Thursday) expiry
    bool is_monthly_expiry{false};  // Is monthly expiry
    
    // =========================================================================
    // MARKET STRUCTURE FEATURES (7)
    // =========================================================================
    double bid_ask_spread{0.0};     // Bid-ask spread (%)
    double best_bid{0.0};           // Best bid price
    double best_ask{0.0};           // Best ask price
    int64_t bid_qty{0};             // Best bid quantity
    int64_t ask_qty{0};             // Best ask quantity
    double market_depth_imbalance{0.0}; // (bid_qty - ask_qty) / total
    double liquidity_score{0.0};    // 0-1 liquidity score
    
    // =========================================================================
    // OI BUILDUP FLAGS
    // =========================================================================
    bool long_buildup{false};       // Price up + OI up
    bool short_buildup{false};      // Price down + OI up
    bool long_unwinding{false};     // Price down + OI down
    bool short_covering{false};     // Price up + OI down
    
    // =========================================================================
    // VALIDITY FLAGS
    // =========================================================================
    bool is_valid{false};           // Is feature vector valid
    bool has_volatility{false};     // Has volatility features
    bool has_greeks{false};         // Has greeks features
    bool has_orderflow{false};      // Has order flow features
    
    // =========================================================================
    // METHODS
    // =========================================================================
    
    /**
     * @brief Convert to JSON for serialization
     */
    [[nodiscard]] nlohmann::json to_json() const {
        nlohmann::json j;
        
        // Metadata
        j["timestamp_ns"] = timestamp_ns;
        j["instrument_token"] = instrument_token;
        j["version"] = version;
        
        // Volatility
        j["volatility"] = {
            {"atm_iv", atm_iv},
            {"iv_percentile", iv_percentile},
            {"iv_rank", iv_rank},
            {"iv_skew", iv_skew},
            {"rv_iv_spread", rv_iv_spread},
            {"vix_level", vix_level},
            {"iv_term_structure", iv_term_structure},
            {"iv_change_5min", iv_change_5min},
            {"iv_min_252d", iv_min_252d},
            {"iv_max_252d", iv_max_252d}
        };
        
        // Price
        j["price"] = {
            {"spot_price", spot_price},
            {"vwap", vwap},
            {"vwap_deviation", vwap_deviation},
            {"atr", atr},
            {"atr_pct", atr_pct},
            {"atr_compression", atr_compression},
            {"momentum_5", momentum_5},
            {"momentum_10", momentum_10},
            {"momentum_20", momentum_20},
            {"day_range_pct", day_range_pct},
            {"gap_size", gap_size},
            {"position_in_range", position_in_range}
        };
        
        // Order flow
        j["orderflow"] = {
            {"open_interest", open_interest},
            {"oi_change_pct", oi_change_pct},
            {"oi_direction", oi_direction},
            {"pcr_oi", pcr_oi},
            {"pcr_volume", pcr_volume},
            {"pcr_change", pcr_change},
            {"cumulative_delta", cumulative_delta},
            {"buy_ratio", buy_ratio},
            {"sell_ratio", sell_ratio},
            {"order_imbalance", order_imbalance}
        };
        
        // Greeks
        j["greeks"] = {
            {"net_delta", net_delta},
            {"net_gamma", net_gamma},
            {"net_theta", net_theta},
            {"net_vega", net_vega},
            {"delta_hedge_qty", delta_hedge_qty},
            {"gamma_exposure", gamma_exposure},
            {"theta_decay", theta_decay},
            {"vega_exposure", vega_exposure}
        };
        
        // Time
        j["time"] = {
            {"minutes_since_open", minutes_since_open},
            {"minutes_to_close", minutes_to_close},
            {"day_of_week", day_of_week},
            {"days_to_expiry", days_to_expiry},
            {"is_expiry_day", is_expiry_day},
            {"is_weekly_expiry", is_weekly_expiry},
            {"is_monthly_expiry", is_monthly_expiry}
        };
        
        // Market structure
        j["market_structure"] = {
            {"bid_ask_spread", bid_ask_spread},
            {"best_bid", best_bid},
            {"best_ask", best_ask},
            {"bid_qty", bid_qty},
            {"ask_qty", ask_qty},
            {"market_depth_imbalance", market_depth_imbalance},
            {"liquidity_score", liquidity_score}
        };
        
        // OI buildup
        j["oi_buildup"] = {
            {"long_buildup", long_buildup},
            {"short_buildup", short_buildup},
            {"long_unwinding", long_unwinding},
            {"short_covering", short_covering}
        };
        
        // Validity
        j["validity"] = {
            {"is_valid", is_valid},
            {"has_volatility", has_volatility},
            {"has_greeks", has_greeks},
            {"has_orderflow", has_orderflow}
        };
        
        return j;
    }
    
    /**
     * @brief Convert to flat array for ML model input
     */
    [[nodiscard]] std::vector<double> to_array() const {
        std::vector<double> arr;
        arr.reserve(TOTAL_FEATURES);
        
        // Volatility (10)
        arr.push_back(atm_iv);
        arr.push_back(iv_percentile / 100.0);  // Normalize to 0-1
        arr.push_back(iv_rank);
        arr.push_back(iv_skew);
        arr.push_back(rv_iv_spread);
        arr.push_back(vix_level / 100.0);  // Normalize
        arr.push_back(iv_term_structure);
        arr.push_back(iv_change_5min);
        arr.push_back(iv_min_252d);
        arr.push_back(iv_max_252d);
        
        // Price (10)
        arr.push_back(vwap_deviation / 100.0);  // Normalize
        arr.push_back(atr_pct / 100.0);
        arr.push_back(atr_compression);
        arr.push_back(momentum_5 / 100.0);
        arr.push_back(momentum_10 / 100.0);
        arr.push_back(momentum_20 / 100.0);
        arr.push_back(day_range_pct / 100.0);
        arr.push_back(gap_size / 100.0);
        arr.push_back(position_in_range);
        arr.push_back(bid_ask_spread / 100.0);
        
        // Order flow (10)
        arr.push_back(oi_change_pct / 100.0);
        arr.push_back(static_cast<double>(oi_direction));
        arr.push_back(pcr_oi);
        arr.push_back(pcr_volume);
        arr.push_back(pcr_change);
        arr.push_back(cumulative_delta);  // Already normalized
        arr.push_back(buy_ratio);
        arr.push_back(sell_ratio);
        arr.push_back(order_imbalance);
        arr.push_back(market_depth_imbalance);
        
        // Greeks (8)
        arr.push_back(net_delta);
        arr.push_back(net_gamma);
        arr.push_back(net_theta);
        arr.push_back(net_vega);
        arr.push_back(delta_hedge_qty);
        arr.push_back(gamma_exposure);
        arr.push_back(theta_decay);
        arr.push_back(vega_exposure);
        
        // Time (7)
        arr.push_back(static_cast<double>(minutes_since_open) / 375.0);  // Normalize
        arr.push_back(static_cast<double>(minutes_to_close) / 375.0);
        arr.push_back(static_cast<double>(day_of_week) / 4.0);
        arr.push_back(static_cast<double>(days_to_expiry) / 30.0);
        arr.push_back(is_expiry_day ? 1.0 : 0.0);
        arr.push_back(is_weekly_expiry ? 1.0 : 0.0);
        arr.push_back(is_monthly_expiry ? 1.0 : 0.0);
        
        // OI Buildup (4)
        arr.push_back(long_buildup ? 1.0 : 0.0);
        arr.push_back(short_buildup ? 1.0 : 0.0);
        arr.push_back(long_unwinding ? 1.0 : 0.0);
        arr.push_back(short_covering ? 1.0 : 0.0);
        
        // Liquidity (1)
        arr.push_back(liquidity_score);
        
        return arr;
    }
    
    /**
     * @brief Create from JSON
     */
    static FeatureVector from_json(const nlohmann::json& j) {
        FeatureVector fv;
        
        // Metadata
        fv.timestamp_ns = j.value("timestamp_ns", 0ULL);
        fv.instrument_token = j.value("instrument_token", 0U);
        fv.version = j.value("version", 1U);
        
        // Volatility
        if (j.contains("volatility")) {
            auto& v = j["volatility"];
            fv.atm_iv = v.value("atm_iv", 0.0);
            fv.iv_percentile = v.value("iv_percentile", 0.0);
            fv.iv_rank = v.value("iv_rank", 0.0);
            fv.iv_skew = v.value("iv_skew", 0.0);
            fv.rv_iv_spread = v.value("rv_iv_spread", 0.0);
            fv.vix_level = v.value("vix_level", 0.0);
            fv.iv_term_structure = v.value("iv_term_structure", 0.0);
            fv.iv_change_5min = v.value("iv_change_5min", 0.0);
            fv.iv_min_252d = v.value("iv_min_252d", 0.0);
            fv.iv_max_252d = v.value("iv_max_252d", 0.0);
        }
        
        // Price
        if (j.contains("price")) {
            auto& p = j["price"];
            fv.spot_price = p.value("spot_price", 0.0);
            fv.vwap = p.value("vwap", 0.0);
            fv.vwap_deviation = p.value("vwap_deviation", 0.0);
            fv.atr = p.value("atr", 0.0);
            fv.atr_pct = p.value("atr_pct", 0.0);
            fv.atr_compression = p.value("atr_compression", 0.0);
            fv.momentum_5 = p.value("momentum_5", 0.0);
            fv.momentum_10 = p.value("momentum_10", 0.0);
            fv.momentum_20 = p.value("momentum_20", 0.0);
            fv.day_range_pct = p.value("day_range_pct", 0.0);
            fv.gap_size = p.value("gap_size", 0.0);
            fv.position_in_range = p.value("position_in_range", 0.0);
        }
        
        // Order flow
        if (j.contains("orderflow")) {
            auto& o = j["orderflow"];
            fv.open_interest = o.value("open_interest", int64_t(0));
            fv.oi_change_pct = o.value("oi_change_pct", 0.0);
            fv.oi_direction = o.value("oi_direction", 0);
            fv.pcr_oi = o.value("pcr_oi", 0.0);
            fv.pcr_volume = o.value("pcr_volume", 0.0);
            fv.pcr_change = o.value("pcr_change", 0.0);
            fv.cumulative_delta = o.value("cumulative_delta", 0.0);
            fv.buy_ratio = o.value("buy_ratio", 0.0);
            fv.sell_ratio = o.value("sell_ratio", 0.0);
            fv.order_imbalance = o.value("order_imbalance", 0.0);
        }
        
        // Greeks
        if (j.contains("greeks")) {
            auto& g = j["greeks"];
            fv.net_delta = g.value("net_delta", 0.0);
            fv.net_gamma = g.value("net_gamma", 0.0);
            fv.net_theta = g.value("net_theta", 0.0);
            fv.net_vega = g.value("net_vega", 0.0);
            fv.delta_hedge_qty = g.value("delta_hedge_qty", 0.0);
            fv.gamma_exposure = g.value("gamma_exposure", 0.0);
            fv.theta_decay = g.value("theta_decay", 0.0);
            fv.vega_exposure = g.value("vega_exposure", 0.0);
        }
        
        // Time
        if (j.contains("time")) {
            auto& t = j["time"];
            fv.minutes_since_open = t.value("minutes_since_open", 0);
            fv.minutes_to_close = t.value("minutes_to_close", 0);
            fv.day_of_week = t.value("day_of_week", 0);
            fv.days_to_expiry = t.value("days_to_expiry", 0);
            fv.is_expiry_day = t.value("is_expiry_day", false);
            fv.is_weekly_expiry = t.value("is_weekly_expiry", false);
            fv.is_monthly_expiry = t.value("is_monthly_expiry", false);
        }
        
        // Market structure
        if (j.contains("market_structure")) {
            auto& m = j["market_structure"];
            fv.bid_ask_spread = m.value("bid_ask_spread", 0.0);
            fv.best_bid = m.value("best_bid", 0.0);
            fv.best_ask = m.value("best_ask", 0.0);
            fv.bid_qty = m.value("bid_qty", int64_t(0));
            fv.ask_qty = m.value("ask_qty", int64_t(0));
            fv.market_depth_imbalance = m.value("market_depth_imbalance", 0.0);
            fv.liquidity_score = m.value("liquidity_score", 0.0);
        }
        
        // OI buildup
        if (j.contains("oi_buildup")) {
            auto& ob = j["oi_buildup"];
            fv.long_buildup = ob.value("long_buildup", false);
            fv.short_buildup = ob.value("short_buildup", false);
            fv.long_unwinding = ob.value("long_unwinding", false);
            fv.short_covering = ob.value("short_covering", false);
        }
        
        // Validity
        if (j.contains("validity")) {
            auto& vld = j["validity"];
            fv.is_valid = vld.value("is_valid", false);
            fv.has_volatility = vld.value("has_volatility", false);
            fv.has_greeks = vld.value("has_greeks", false);
            fv.has_orderflow = vld.value("has_orderflow", false);
        }
        
        return fv;
    }
    
    /**
     * @brief Get feature names for ML
     */
    static std::vector<std::string> get_feature_names() {
        return {
            // Volatility
            "atm_iv", "iv_percentile", "iv_rank", "iv_skew", "rv_iv_spread",
            "vix_level", "iv_term_structure", "iv_change_5min", "iv_min_252d", "iv_max_252d",
            // Price
            "vwap_deviation", "atr_pct", "atr_compression",
            "momentum_5", "momentum_10", "momentum_20",
            "day_range_pct", "gap_size", "position_in_range", "bid_ask_spread",
            // Order flow
            "oi_change_pct", "oi_direction", "pcr_oi", "pcr_volume", "pcr_change",
            "cumulative_delta", "buy_ratio", "sell_ratio", "order_imbalance", "market_depth_imbalance",
            // Greeks
            "net_delta", "net_gamma", "net_theta", "net_vega",
            "delta_hedge_qty", "gamma_exposure", "theta_decay", "vega_exposure",
            // Time
            "minutes_since_open", "minutes_to_close", "day_of_week", "days_to_expiry",
            "is_expiry_day", "is_weekly_expiry", "is_monthly_expiry",
            // OI buildup
            "long_buildup", "short_buildup", "long_unwinding", "short_covering",
            // Liquidity
            "liquidity_score"
        };
    }
};

}  // namespace features
}  // namespace mft

