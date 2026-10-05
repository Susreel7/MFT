// =============================================================================
// MFT Trading System - Bar Aggregator
// =============================================================================
// High-performance OHLCV bar aggregation from tick data
// Supports multiple timeframes with minimal latency
// =============================================================================

#pragma once

#include "tick_types.h"

#include <string>
#include <vector>
#include <unordered_map>
#include <functional>
#include <mutex>
#include <shared_mutex>
#include <chrono>
#include <atomic>

namespace mft::market_data {

// =============================================================================
// OHLCV BAR STRUCTURE
// =============================================================================

struct alignas(64) OHLCVBar {
    uint32_t instrument_token{0};
    uint32_t timeframe_seconds{30};   // 30, 60, 300, etc.
    
    double open{0.0};
    double high{0.0};
    double low{0.0};
    double close{0.0};
    
    int64_t volume{0};
    int64_t oi{0};                    // Open Interest at bar close
    int64_t oi_change{0};             // OI change during bar
    
    double vwap{0.0};                 // Volume Weighted Average Price
    int64_t trade_count{0};           // Number of ticks/trades
    
    uint64_t bar_start_time{0};       // Bar start timestamp (ms)
    uint64_t bar_end_time{0};         // Bar end timestamp (ms)
    uint64_t first_tick_time{0};      // First tick in bar (ms)
    uint64_t last_tick_time{0};       // Last tick in bar (ms)
    
    bool is_complete{false};          // Bar is complete
    bool is_partial{false};           // Bar has some data but not complete
    
    // Convenience methods
    double range() const { return high - low; }
    double body() const { return close - open; }
    double body_percent() const { return open > 0 ? (body() / open) * 100.0 : 0.0; }
    bool is_bullish() const { return close > open; }
    bool is_bearish() const { return close < open; }
    bool is_doji() const { return std::abs(body()) < 0.01 * range(); }
    
    // Get bar start as time_point
    std::chrono::system_clock::time_point get_start_time() const {
        return std::chrono::system_clock::time_point(
            std::chrono::milliseconds(bar_start_time));
    }
    
    // Reset bar for reuse
    void reset(uint64_t start_time) {
        open = high = low = close = 0.0;
        volume = oi = oi_change = trade_count = 0;
        vwap = 0.0;
        bar_start_time = start_time;
        bar_end_time = start_time + (timeframe_seconds * 1000);
        first_tick_time = last_tick_time = 0;
        is_complete = false;
        is_partial = false;
    }
};

// =============================================================================
// TIMEFRAME ENUM
// =============================================================================

enum class Timeframe : uint32_t {
    SECONDS_30 = 30,
    MINUTES_1 = 60,
    MINUTES_5 = 300,
    MINUTES_15 = 900,
    MINUTES_30 = 1800,
    HOURS_1 = 3600
};

inline uint32_t to_seconds(Timeframe tf) {
    return static_cast<uint32_t>(tf);
}

// =============================================================================
// CALLBACKS
// =============================================================================

// Called when a bar completes
using OnBarCompleteCallback = std::function<void(const OHLCVBar&)>;

// Called when a bar updates (for live bars)
using OnBarUpdateCallback = std::function<void(const OHLCVBar&)>;

// =============================================================================
// BAR AGGREGATOR
// =============================================================================

class BarAggregator {
public:
    struct Config {
        std::vector<Timeframe> timeframes = {Timeframe::SECONDS_30, Timeframe::MINUTES_1};
        bool publish_partial_bars = true;      // Emit updates for in-progress bars
        uint32_t partial_update_interval_ms = 1000;  // How often to emit partial updates
        bool track_vwap = true;                // Calculate VWAP
        bool track_oi = true;                  // Track open interest
    };
    
    explicit BarAggregator(const Config& config = Config{});
    ~BarAggregator();
    
    // Non-copyable
    BarAggregator(const BarAggregator&) = delete;
    BarAggregator& operator=(const BarAggregator&) = delete;
    
    // =========================================================================
    // TICK PROCESSING
    // =========================================================================
    
    // Process a single tick
    void process_tick(const Tick& tick);
    
    // Process multiple ticks (batch)
    void process_ticks(const std::vector<Tick>& ticks);
    
    // =========================================================================
    // CALLBACKS
    // =========================================================================
    
    // Set callback for bar completion
    void on_bar_complete(OnBarCompleteCallback callback);
    
    // Set callback for bar updates (partial bars)
    void on_bar_update(OnBarUpdateCallback callback);
    
    // =========================================================================
    // BAR ACCESS
    // =========================================================================
    
    // Get current (in-progress) bar for instrument/timeframe
    std::optional<OHLCVBar> get_current_bar(uint32_t instrument_token, 
                                            Timeframe timeframe) const;
    
    // Get last completed bar
    std::optional<OHLCVBar> get_last_bar(uint32_t instrument_token,
                                         Timeframe timeframe) const;
    
    // Get recent completed bars (up to count)
    std::vector<OHLCVBar> get_recent_bars(uint32_t instrument_token,
                                          Timeframe timeframe,
                                          size_t count = 10) const;
    
    // =========================================================================
    // MANAGEMENT
    // =========================================================================
    
    // Add instrument to track
    void add_instrument(uint32_t instrument_token);
    
    // Remove instrument
    void remove_instrument(uint32_t instrument_token);
    
    // Clear all data
    void clear();
    
    // Force close all current bars (e.g., at market close)
    void close_all_bars();
    
    // =========================================================================
    // STATISTICS
    // =========================================================================
    
    struct Stats {
        std::atomic<uint64_t> ticks_processed{0};
        std::atomic<uint64_t> bars_completed{0};
        std::atomic<uint64_t> bars_emitted{0};
        
        void reset() {
            ticks_processed = 0;
            bars_completed = 0;
            bars_emitted = 0;
        }
    };
    
    const Stats& get_stats() const { return stats_; }
    
private:
    // Internal bar state per instrument/timeframe
    struct BarState {
        OHLCVBar current_bar;
        OHLCVBar last_completed_bar;
        std::vector<OHLCVBar> history;  // Recent history for lookback
        
        // VWAP calculation state
        double cumulative_volume_price{0.0};
        int64_t cumulative_volume{0};
        
        // Last OI for change tracking
        int64_t last_oi{0};
    };
    
    // Key for instrument + timeframe
    struct BarKey {
        uint32_t instrument_token;
        Timeframe timeframe;
        
        bool operator==(const BarKey& other) const {
            return instrument_token == other.instrument_token && 
                   timeframe == other.timeframe;
        }
    };
    
    struct BarKeyHash {
        size_t operator()(const BarKey& k) const {
            return std::hash<uint64_t>()(
                (static_cast<uint64_t>(k.instrument_token) << 32) | 
                static_cast<uint32_t>(k.timeframe));
        }
    };
    
    // Process tick for a specific timeframe
    void process_tick_for_timeframe(const Tick& tick, Timeframe timeframe);
    
    // Get or create bar state
    BarState& get_or_create_state(uint32_t token, Timeframe tf);
    
    // Calculate bar start time from tick timestamp
    uint64_t calculate_bar_start(uint64_t tick_time_ms, uint32_t tf_seconds) const;
    
    // Complete current bar and start new one
    void complete_bar(BarState& state, uint64_t new_bar_start);
    
    // Emit bar complete callback
    void emit_bar_complete(const OHLCVBar& bar);
    
    // Emit bar update callback
    void emit_bar_update(const OHLCVBar& bar);
    
private:
    Config config_;
    
    mutable std::shared_mutex bars_mutex_;
    std::unordered_map<BarKey, BarState, BarKeyHash> bar_states_;
    
    OnBarCompleteCallback on_bar_complete_;
    OnBarUpdateCallback on_bar_update_;
    
    Stats stats_;
    
    static constexpr size_t MAX_HISTORY_SIZE = 100;  // Keep last N bars per instrument
};

} // namespace mft::market_data


