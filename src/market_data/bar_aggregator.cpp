// =============================================================================
// MFT Trading System - Bar Aggregator Implementation
// =============================================================================

#include "bar_aggregator.h"
#include <spdlog/spdlog.h>
#include <algorithm>
#include <cmath>

namespace mft::market_data {

BarAggregator::BarAggregator(const Config& config)
    : config_(config)
{
    spdlog::info("[BarAggregator] Initialized with {} timeframes", 
                config_.timeframes.size());
}

BarAggregator::~BarAggregator() = default;

// =============================================================================
// TICK PROCESSING
// =============================================================================

void BarAggregator::process_tick(const Tick& tick) {
    if (tick.instrument_token == 0 || tick.last_price <= 0) {
        return;
    }
    
    stats_.ticks_processed++;
    
    // Process for each configured timeframe
    for (Timeframe tf : config_.timeframes) {
        process_tick_for_timeframe(tick, tf);
    }
}

void BarAggregator::process_ticks(const std::vector<Tick>& ticks) {
    for (const auto& tick : ticks) {
        process_tick(tick);
    }
}

void BarAggregator::process_tick_for_timeframe(const Tick& tick, Timeframe timeframe) {
    std::unique_lock lock(bars_mutex_);
    
    auto& state = get_or_create_state(tick.instrument_token, timeframe);
    auto& bar = state.current_bar;
    
    uint64_t tick_time = tick.exchange_timestamp > 0 
        ? tick.exchange_timestamp 
        : std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::system_clock::now().time_since_epoch()).count();
    
    uint32_t tf_seconds = to_seconds(timeframe);
    uint64_t bar_start = calculate_bar_start(tick_time, tf_seconds);
    
    // Check if we need to start a new bar
    if (bar.bar_start_time == 0) {
        // First tick for this bar
        bar.reset(bar_start);
        bar.instrument_token = tick.instrument_token;
        bar.timeframe_seconds = tf_seconds;
    } else if (tick_time >= bar.bar_end_time) {
        // Current bar is complete, start new one
        complete_bar(state, bar_start);
        bar.reset(bar_start);
        bar.instrument_token = tick.instrument_token;
        bar.timeframe_seconds = tf_seconds;
    }
    
    // Update bar with tick data
    double price = tick.last_price;
    
    if (bar.trade_count == 0) {
        // First tick in bar
        bar.open = bar.high = bar.low = bar.close = price;
        bar.first_tick_time = tick_time;
    } else {
        // Update OHLC
        bar.high = std::max(bar.high, price);
        bar.low = std::min(bar.low, price);
        bar.close = price;
    }
    
    bar.last_tick_time = tick_time;
    bar.trade_count++;
    bar.is_partial = true;
    
    // Update volume (use tick volume or default increment)
    int64_t tick_volume = tick.volume > state.last_completed_bar.volume 
        ? tick.volume - state.last_completed_bar.volume 
        : 1;
    bar.volume += tick_volume;
    
    // Update VWAP if tracking
    if (config_.track_vwap && tick_volume > 0) {
        state.cumulative_volume_price += price * tick_volume;
        state.cumulative_volume += tick_volume;
        bar.vwap = state.cumulative_volume > 0 
            ? state.cumulative_volume_price / state.cumulative_volume 
            : price;
    }
    
    // Update OI if tracking
    if (config_.track_oi && tick.oi > 0) {
        bar.oi = tick.oi;
        bar.oi_change = bar.oi - state.last_oi;
    }
    
    // Emit partial update if configured
    if (config_.publish_partial_bars && on_bar_update_) {
        lock.unlock();  // Unlock before callback
        emit_bar_update(bar);
    }
}

// =============================================================================
// BAR STATE MANAGEMENT
// =============================================================================

BarAggregator::BarState& BarAggregator::get_or_create_state(uint32_t token, 
                                                            Timeframe tf) {
    BarKey key{token, tf};
    auto it = bar_states_.find(key);
    
    if (it == bar_states_.end()) {
        auto [new_it, _] = bar_states_.emplace(key, BarState{});
        return new_it->second;
    }
    
    return it->second;
}

uint64_t BarAggregator::calculate_bar_start(uint64_t tick_time_ms, 
                                           uint32_t tf_seconds) const {
    uint64_t tf_ms = tf_seconds * 1000ULL;
    return (tick_time_ms / tf_ms) * tf_ms;
}

void BarAggregator::complete_bar(BarState& state, uint64_t new_bar_start) {
    auto& bar = state.current_bar;
    
    if (bar.trade_count > 0) {
        bar.is_complete = true;
        bar.is_partial = false;
        
        // Store as last completed
        state.last_completed_bar = bar;
        
        // Add to history
        state.history.push_back(bar);
        if (state.history.size() > MAX_HISTORY_SIZE) {
            state.history.erase(state.history.begin());
        }
        
        // Update OI tracking
        state.last_oi = bar.oi;
        
        // Reset VWAP accumulators
        state.cumulative_volume_price = 0.0;
        state.cumulative_volume = 0;
        
        stats_.bars_completed++;
        
        // Emit callback (unlock before callback in caller)
        if (on_bar_complete_) {
            emit_bar_complete(bar);
        }
    }
}

// =============================================================================
// CALLBACKS
// =============================================================================

void BarAggregator::on_bar_complete(OnBarCompleteCallback callback) {
    on_bar_complete_ = std::move(callback);
}

void BarAggregator::on_bar_update(OnBarUpdateCallback callback) {
    on_bar_update_ = std::move(callback);
}

void BarAggregator::emit_bar_complete(const OHLCVBar& bar) {
    if (on_bar_complete_) {
        try {
            on_bar_complete_(bar);
            stats_.bars_emitted++;
        } catch (const std::exception& e) {
            spdlog::error("[BarAggregator] Bar complete callback error: {}", e.what());
        }
    }
}

void BarAggregator::emit_bar_update(const OHLCVBar& bar) {
    if (on_bar_update_) {
        try {
            on_bar_update_(bar);
        } catch (const std::exception& e) {
            spdlog::error("[BarAggregator] Bar update callback error: {}", e.what());
        }
    }
}

// =============================================================================
// BAR ACCESS
// =============================================================================

std::optional<OHLCVBar> BarAggregator::get_current_bar(uint32_t instrument_token,
                                                       Timeframe timeframe) const {
    std::shared_lock lock(bars_mutex_);
    
    BarKey key{instrument_token, timeframe};
    auto it = bar_states_.find(key);
    
    if (it != bar_states_.end() && it->second.current_bar.trade_count > 0) {
        return it->second.current_bar;
    }
    
    return std::nullopt;
}

std::optional<OHLCVBar> BarAggregator::get_last_bar(uint32_t instrument_token,
                                                    Timeframe timeframe) const {
    std::shared_lock lock(bars_mutex_);
    
    BarKey key{instrument_token, timeframe};
    auto it = bar_states_.find(key);
    
    if (it != bar_states_.end() && it->second.last_completed_bar.is_complete) {
        return it->second.last_completed_bar;
    }
    
    return std::nullopt;
}

std::vector<OHLCVBar> BarAggregator::get_recent_bars(uint32_t instrument_token,
                                                     Timeframe timeframe,
                                                     size_t count) const {
    std::shared_lock lock(bars_mutex_);
    
    BarKey key{instrument_token, timeframe};
    auto it = bar_states_.find(key);
    
    if (it == bar_states_.end()) {
        return {};
    }
    
    const auto& history = it->second.history;
    size_t start = history.size() > count ? history.size() - count : 0;
    
    return std::vector<OHLCVBar>(history.begin() + start, history.end());
}

// =============================================================================
// MANAGEMENT
// =============================================================================

void BarAggregator::add_instrument(uint32_t instrument_token) {
    std::unique_lock lock(bars_mutex_);
    
    for (Timeframe tf : config_.timeframes) {
        get_or_create_state(instrument_token, tf);
    }
    
    spdlog::debug("[BarAggregator] Added instrument {}", instrument_token);
}

void BarAggregator::remove_instrument(uint32_t instrument_token) {
    std::unique_lock lock(bars_mutex_);
    
    for (Timeframe tf : config_.timeframes) {
        BarKey key{instrument_token, tf};
        bar_states_.erase(key);
    }
    
    spdlog::debug("[BarAggregator] Removed instrument {}", instrument_token);
}

void BarAggregator::clear() {
    std::unique_lock lock(bars_mutex_);
    bar_states_.clear();
    stats_.reset();
    spdlog::info("[BarAggregator] Cleared all bar data");
}

void BarAggregator::close_all_bars() {
    std::unique_lock lock(bars_mutex_);
    
    uint64_t now = std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::system_clock::now().time_since_epoch()).count();
    
    for (auto& [key, state] : bar_states_) {
        if (state.current_bar.trade_count > 0 && !state.current_bar.is_complete) {
            state.current_bar.is_complete = true;
            state.current_bar.is_partial = false;
            state.current_bar.bar_end_time = now;
            
            state.last_completed_bar = state.current_bar;
            state.history.push_back(state.current_bar);
            
            stats_.bars_completed++;
            
            if (on_bar_complete_) {
                lock.unlock();
                emit_bar_complete(state.current_bar);
                lock.lock();
            }
            
            // Reset current bar
            state.current_bar = OHLCVBar{};
        }
    }
    
    spdlog::info("[BarAggregator] Closed all open bars");
}

} // namespace mft::market_data


