// =============================================================================
// MFT Trading System - Price Level Data Structures
// =============================================================================
// Ultra-low latency, cache-aligned price level structures for order books.
// Designed for MFT-grade performance with lock-free access patterns.
// =============================================================================

#pragma once

#include <cstdint>
#include <atomic>
#include <array>
#include <limits>
#include <cstring>
#include <algorithm>

namespace mft::orderbook {

// =============================================================================
// COMPILE-TIME CONFIGURATION
// =============================================================================

// L2 order book depth (top N bid/ask levels)
constexpr size_t L2_DEPTH = 5;

// Maximum instruments per order book manager
constexpr size_t MAX_INSTRUMENTS = 10000;

// Cache line size for alignment
constexpr size_t CACHE_LINE_SIZE = 64;

// Price precision (for fixed-point representation)
constexpr int64_t PRICE_MULTIPLIER = 100;  // 2 decimal places (paise)

// =============================================================================
// PRICE LEVEL STRUCTURE
// =============================================================================
// Represents a single price level in the order book.
// Cache-aligned for optimal CPU cache utilization.

struct alignas(CACHE_LINE_SIZE) PriceLevel {
    double price{0.0};           // Price at this level
    int64_t quantity{0};         // Total quantity at this level
    int32_t order_count{0};      // Number of orders at this level
    int32_t reserved{0};         // Padding for alignment
    
    // ==========================================================================
    // CONSTRUCTORS
    // ==========================================================================
    
    PriceLevel() noexcept = default;
    
    PriceLevel(double p, int64_t qty, int32_t orders) noexcept
        : price(p), quantity(qty), order_count(orders) {}
    
    // ==========================================================================
    // OPERATIONS
    // ==========================================================================
    
    void clear() noexcept {
        price = 0.0;
        quantity = 0;
        order_count = 0;
    }
    
    [[nodiscard]] bool is_valid() const noexcept {
        return price > 0.0 && quantity > 0;
    }
    
    [[nodiscard]] bool is_empty() const noexcept {
        return quantity == 0;
    }
    
    // Average order size at this level
    [[nodiscard]] double avg_order_size() const noexcept {
        if (order_count == 0) return 0.0;
        return static_cast<double>(quantity) / order_count;
    }
    
    // Notional value at this level
    [[nodiscard]] double notional() const noexcept {
        return price * static_cast<double>(quantity);
    }
    
    // ==========================================================================
    // COMPARISON
    // ==========================================================================
    
    bool operator==(const PriceLevel& other) const noexcept {
        return price == other.price && 
               quantity == other.quantity && 
               order_count == other.order_count;
    }
    
    bool operator!=(const PriceLevel& other) const noexcept {
        return !(*this == other);
    }
};

// Ensure cache line alignment
static_assert(alignof(PriceLevel) == CACHE_LINE_SIZE, "PriceLevel must be cache-line aligned");

// =============================================================================
// L2 ORDER BOOK SNAPSHOT
// =============================================================================
// A complete snapshot of the L2 order book at a point in time.
// Used for thread-safe publishing and consuming of order book state.

struct alignas(CACHE_LINE_SIZE) L2Snapshot {
    uint32_t instrument_token{0};       // Instrument identifier
    uint64_t sequence_number{0};        // Update sequence for ordering
    int64_t timestamp_ns{0};            // Snapshot timestamp (nanoseconds)
    int64_t exchange_timestamp_ns{0};   // Exchange timestamp (nanoseconds)
    
    std::array<PriceLevel, L2_DEPTH> bids{};  // Best bids (highest first)
    std::array<PriceLevel, L2_DEPTH> asks{};  // Best asks (lowest first)
    
    // Summary fields (pre-calculated for fast access)
    double best_bid{0.0};
    double best_ask{0.0};
    double mid_price{0.0};
    double spread{0.0};
    double spread_bps{0.0};             // Spread in basis points
    
    int64_t total_bid_qty{0};
    int64_t total_ask_qty{0};
    
    // ==========================================================================
    // ACCESSORS
    // ==========================================================================
    
    [[nodiscard]] const PriceLevel& top_bid() const noexcept { return bids[0]; }
    [[nodiscard]] const PriceLevel& top_ask() const noexcept { return asks[0]; }
    
    [[nodiscard]] bool has_valid_quote() const noexcept {
        return bids[0].is_valid() && asks[0].is_valid();
    }
    
    [[nodiscard]] bool is_crossed() const noexcept {
        return has_valid_quote() && bids[0].price >= asks[0].price;
    }
    
    [[nodiscard]] bool is_locked() const noexcept {
        return has_valid_quote() && bids[0].price == asks[0].price;
    }
    
    // ==========================================================================
    // CALCULATIONS
    // ==========================================================================
    
    void calculate_summary() noexcept {
        best_bid = bids[0].price;
        best_ask = asks[0].price;
        
        if (best_bid > 0.0 && best_ask > 0.0) {
            mid_price = (best_bid + best_ask) / 2.0;
            spread = best_ask - best_bid;
            spread_bps = (spread / mid_price) * 10000.0;
        } else {
            mid_price = 0.0;
            spread = 0.0;
            spread_bps = 0.0;
        }
        
        total_bid_qty = 0;
        total_ask_qty = 0;
        for (size_t i = 0; i < L2_DEPTH; ++i) {
            total_bid_qty += bids[i].quantity;
            total_ask_qty += asks[i].quantity;
        }
    }
    
    // Order book imbalance: (bid_qty - ask_qty) / (bid_qty + ask_qty)
    // Range: [-1, 1], positive = more buying pressure
    [[nodiscard]] double imbalance() const noexcept {
        const int64_t total = total_bid_qty + total_ask_qty;
        if (total == 0) return 0.0;
        return static_cast<double>(total_bid_qty - total_ask_qty) / static_cast<double>(total);
    }
    
    // Top-of-book imbalance (only best bid/ask)
    [[nodiscard]] double tob_imbalance() const noexcept {
        const int64_t total = bids[0].quantity + asks[0].quantity;
        if (total == 0) return 0.0;
        return static_cast<double>(bids[0].quantity - asks[0].quantity) / static_cast<double>(total);
    }
    
    // ==========================================================================
    // CLEARING
    // ==========================================================================
    
    void clear() noexcept {
        instrument_token = 0;
        sequence_number = 0;
        timestamp_ns = 0;
        exchange_timestamp_ns = 0;
        
        for (auto& bid : bids) bid.clear();
        for (auto& ask : asks) ask.clear();
        
        best_bid = 0.0;
        best_ask = 0.0;
        mid_price = 0.0;
        spread = 0.0;
        spread_bps = 0.0;
        total_bid_qty = 0;
        total_ask_qty = 0;
    }
};

// =============================================================================
// VWAP DATA STRUCTURE
// =============================================================================
// Rolling VWAP calculation with configurable window.

struct alignas(CACHE_LINE_SIZE) VWAPData {
    double vwap{0.0};                   // Current VWAP value
    double cumulative_value{0.0};       // Sum of (price * quantity)
    int64_t cumulative_volume{0};       // Sum of quantities
    int64_t last_update_ns{0};          // Last update timestamp
    int64_t window_start_ns{0};         // Current window start time
    
    // Rolling window trades (circular buffer indices)
    static constexpr size_t MAX_WINDOW_TRADES = 1000;
    size_t trade_count{0};
    size_t head_index{0};
    
    struct TradeData {
        double price{0.0};
        int64_t quantity{0};
        int64_t timestamp_ns{0};
    };
    std::array<TradeData, MAX_WINDOW_TRADES> trades{};
    
    // ==========================================================================
    // OPERATIONS
    // ==========================================================================
    
    void add_trade(double price, int64_t quantity, int64_t timestamp_ns, 
                   int64_t window_duration_ns) noexcept {
        // Add new trade
        const size_t idx = (head_index + trade_count) % MAX_WINDOW_TRADES;
        trades[idx] = {price, quantity, timestamp_ns};
        
        if (trade_count < MAX_WINDOW_TRADES) {
            ++trade_count;
        } else {
            // Remove oldest trade from cumulative
            cumulative_value -= trades[head_index].price * 
                               static_cast<double>(trades[head_index].quantity);
            cumulative_volume -= trades[head_index].quantity;
            head_index = (head_index + 1) % MAX_WINDOW_TRADES;
        }
        
        // Add to cumulative
        cumulative_value += price * static_cast<double>(quantity);
        cumulative_volume += quantity;
        
        // Remove trades outside window
        prune_old_trades(timestamp_ns - window_duration_ns);
        
        // Calculate VWAP
        if (cumulative_volume > 0) {
            vwap = cumulative_value / static_cast<double>(cumulative_volume);
        }
        
        last_update_ns = timestamp_ns;
    }
    
    void prune_old_trades(int64_t cutoff_ns) noexcept {
        while (trade_count > 0) {
            const size_t idx = head_index;
            if (trades[idx].timestamp_ns >= cutoff_ns) break;
            
            // Remove from cumulative
            cumulative_value -= trades[idx].price * 
                               static_cast<double>(trades[idx].quantity);
            cumulative_volume -= trades[idx].quantity;
            
            head_index = (head_index + 1) % MAX_WINDOW_TRADES;
            --trade_count;
        }
    }
    
    void reset() noexcept {
        vwap = 0.0;
        cumulative_value = 0.0;
        cumulative_volume = 0;
        last_update_ns = 0;
        window_start_ns = 0;
        trade_count = 0;
        head_index = 0;
    }
    
    [[nodiscard]] int64_t volume() const noexcept { return cumulative_volume; }
};

// =============================================================================
// OPEN INTEREST DATA
// =============================================================================

struct alignas(CACHE_LINE_SIZE) OpenInterestData {
    int64_t current_oi{0};              // Current open interest
    int64_t previous_oi{0};             // Previous snapshot OI
    int64_t day_high_oi{0};             // Day's high OI
    int64_t day_low_oi{0};              // Day's low OI
    int64_t day_change{0};              // Change since day start
    double day_change_pct{0.0};         // Percentage change
    int64_t last_update_ns{0};          // Last update timestamp
    
    // ==========================================================================
    // OPERATIONS
    // ==========================================================================
    
    void update(int64_t new_oi, int64_t timestamp_ns) noexcept {
        previous_oi = current_oi;
        current_oi = new_oi;
        
        if (day_high_oi == 0 || new_oi > day_high_oi) day_high_oi = new_oi;
        if (day_low_oi == 0 || new_oi < day_low_oi) day_low_oi = new_oi;
        
        last_update_ns = timestamp_ns;
    }
    
    void set_day_open(int64_t oi) noexcept {
        day_high_oi = oi;
        day_low_oi = oi;
        calculate_day_change(oi);
    }
    
    void calculate_day_change(int64_t day_open_oi) noexcept {
        day_change = current_oi - day_open_oi;
        if (day_open_oi > 0) {
            day_change_pct = (static_cast<double>(day_change) / 
                             static_cast<double>(day_open_oi)) * 100.0;
        }
    }
    
    [[nodiscard]] int64_t change() const noexcept { 
        return current_oi - previous_oi; 
    }
    
    [[nodiscard]] bool has_increased() const noexcept { 
        return current_oi > previous_oi; 
    }
    
    [[nodiscard]] bool has_decreased() const noexcept { 
        return current_oi < previous_oi; 
    }
    
    void reset() noexcept {
        current_oi = 0;
        previous_oi = 0;
        day_high_oi = 0;
        day_low_oi = 0;
        day_change = 0;
        day_change_pct = 0.0;
        last_update_ns = 0;
    }
};

// =============================================================================
// ORDER FLOW IMBALANCE DATA
// =============================================================================
// Tracks order flow direction and imbalance metrics.

struct alignas(CACHE_LINE_SIZE) OrderFlowData {
    // Cumulative buy/sell metrics
    int64_t buy_volume{0};
    int64_t sell_volume{0};
    int64_t buy_trades{0};
    int64_t sell_trades{0};
    
    // Recent window metrics
    int64_t window_buy_volume{0};
    int64_t window_sell_volume{0};
    
    // Delta metrics
    double volume_delta{0.0};           // buy - sell volume ratio
    double trade_delta{0.0};            // buy - sell trade count ratio
    double aggressor_ratio{0.0};        // Aggressive buy/sell ratio
    
    // Moving averages (exponential)
    double ema_imbalance{0.0};
    double ema_alpha{0.1};              // EMA smoothing factor
    
    int64_t last_update_ns{0};
    
    // ==========================================================================
    // OPERATIONS
    // ==========================================================================
    
    void add_trade(bool is_buy, int64_t quantity, int64_t timestamp_ns) noexcept {
        if (is_buy) {
            buy_volume += quantity;
            ++buy_trades;
            window_buy_volume += quantity;
        } else {
            sell_volume += quantity;
            ++sell_trades;
            window_sell_volume += quantity;
        }
        
        calculate_metrics();
        last_update_ns = timestamp_ns;
    }
    
    void calculate_metrics() noexcept {
        const int64_t total_volume = buy_volume + sell_volume;
        const int64_t total_trades = buy_trades + sell_trades;
        
        if (total_volume > 0) {
            volume_delta = static_cast<double>(buy_volume - sell_volume) / 
                          static_cast<double>(total_volume);
        }
        
        if (total_trades > 0) {
            trade_delta = static_cast<double>(buy_trades - sell_trades) / 
                         static_cast<double>(total_trades);
        }
        
        // Calculate aggressor ratio
        if (sell_volume > 0) {
            aggressor_ratio = static_cast<double>(buy_volume) / 
                             static_cast<double>(sell_volume);
        }
        
        // Update EMA
        const double current_imbalance = volume_delta;
        ema_imbalance = ema_alpha * current_imbalance + 
                       (1.0 - ema_alpha) * ema_imbalance;
    }
    
    void reset_window() noexcept {
        window_buy_volume = 0;
        window_sell_volume = 0;
    }
    
    [[nodiscard]] double window_imbalance() const noexcept {
        const int64_t total = window_buy_volume + window_sell_volume;
        if (total == 0) return 0.0;
        return static_cast<double>(window_buy_volume - window_sell_volume) / 
               static_cast<double>(total);
    }
    
    void reset() noexcept {
        buy_volume = 0;
        sell_volume = 0;
        buy_trades = 0;
        sell_trades = 0;
        window_buy_volume = 0;
        window_sell_volume = 0;
        volume_delta = 0.0;
        trade_delta = 0.0;
        aggressor_ratio = 0.0;
        ema_imbalance = 0.0;
        last_update_ns = 0;
    }
};

// =============================================================================
// INSTRUMENT STATISTICS
// =============================================================================
// Aggregated statistics for an instrument.

struct alignas(CACHE_LINE_SIZE) InstrumentStats {
    uint32_t instrument_token{0};
    
    // Price statistics
    double last_price{0.0};
    double day_open{0.0};
    double day_high{0.0};
    double day_low{0.0};
    double day_close{0.0};              // Previous day close
    double change{0.0};
    double change_pct{0.0};
    
    // Volume statistics
    int64_t volume{0};
    int64_t day_volume{0};
    double avg_trade_size{0.0};
    
    // Trade statistics
    int64_t trade_count{0};
    int64_t last_trade_qty{0};
    int64_t last_trade_time_ns{0};
    
    // Book statistics (from L2 snapshot)
    double bid_ask_spread{0.0};
    double spread_bps{0.0};
    double book_imbalance{0.0};
    
    // Derived metrics
    double vwap{0.0};
    int64_t open_interest{0};
    double oi_change_pct{0.0};
    
    // Timestamps
    int64_t last_update_ns{0};
    int64_t session_start_ns{0};
    
    // ==========================================================================
    // OPERATIONS
    // ==========================================================================
    
    void update_price(double price, int64_t quantity, int64_t timestamp_ns) noexcept {
        last_price = price;
        
        if (day_open == 0.0) day_open = price;
        if (price > day_high || day_high == 0.0) day_high = price;
        if (price < day_low || day_low == 0.0) day_low = price;
        
        if (day_close > 0.0) {
            change = price - day_close;
            change_pct = (change / day_close) * 100.0;
        }
        
        volume += quantity;
        day_volume += quantity;
        ++trade_count;
        last_trade_qty = quantity;
        last_trade_time_ns = timestamp_ns;
        
        if (trade_count > 0) {
            avg_trade_size = static_cast<double>(volume) / 
                            static_cast<double>(trade_count);
        }
        
        last_update_ns = timestamp_ns;
    }
    
    void set_previous_close(double close) noexcept {
        day_close = close;
        if (last_price > 0.0) {
            change = last_price - close;
            change_pct = (change / close) * 100.0;
        }
    }
    
    void start_new_session(int64_t timestamp_ns) noexcept {
        day_open = 0.0;
        day_high = 0.0;
        day_low = 0.0;
        volume = 0;
        day_volume = 0;
        trade_count = 0;
        session_start_ns = timestamp_ns;
    }
    
    void reset() noexcept {
        *this = InstrumentStats{};
    }
};

// =============================================================================
// TICK-TO-TRADE LATENCY TRACKER
// =============================================================================
// Tracks latency metrics for monitoring.

struct alignas(CACHE_LINE_SIZE) LatencyTracker {
    // Latency buckets (nanoseconds)
    std::atomic<uint64_t> count_0_1us{0};      // 0-1 microseconds
    std::atomic<uint64_t> count_1_10us{0};     // 1-10 microseconds
    std::atomic<uint64_t> count_10_100us{0};   // 10-100 microseconds
    std::atomic<uint64_t> count_100_1000us{0}; // 100-1000 microseconds
    std::atomic<uint64_t> count_above_1ms{0};  // Above 1 millisecond
    
    std::atomic<int64_t> min_latency_ns{std::numeric_limits<int64_t>::max()};
    std::atomic<int64_t> max_latency_ns{0};
    std::atomic<int64_t> total_latency_ns{0};
    std::atomic<uint64_t> total_count{0};
    
    void record(int64_t latency_ns) noexcept {
        total_count.fetch_add(1, std::memory_order_relaxed);
        total_latency_ns.fetch_add(latency_ns, std::memory_order_relaxed);
        
        // Update min/max atomically
        int64_t current_min = min_latency_ns.load(std::memory_order_relaxed);
        while (latency_ns < current_min && 
               !min_latency_ns.compare_exchange_weak(current_min, latency_ns,
                   std::memory_order_relaxed, std::memory_order_relaxed)) {}
        
        int64_t current_max = max_latency_ns.load(std::memory_order_relaxed);
        while (latency_ns > current_max && 
               !max_latency_ns.compare_exchange_weak(current_max, latency_ns,
                   std::memory_order_relaxed, std::memory_order_relaxed)) {}
        
        // Bucket
        if (latency_ns < 1000) {
            count_0_1us.fetch_add(1, std::memory_order_relaxed);
        } else if (latency_ns < 10000) {
            count_1_10us.fetch_add(1, std::memory_order_relaxed);
        } else if (latency_ns < 100000) {
            count_10_100us.fetch_add(1, std::memory_order_relaxed);
        } else if (latency_ns < 1000000) {
            count_100_1000us.fetch_add(1, std::memory_order_relaxed);
        } else {
            count_above_1ms.fetch_add(1, std::memory_order_relaxed);
        }
    }
    
    [[nodiscard]] double avg_latency_us() const noexcept {
        const uint64_t count = total_count.load(std::memory_order_relaxed);
        if (count == 0) return 0.0;
        return static_cast<double>(total_latency_ns.load(std::memory_order_relaxed)) / 
               (static_cast<double>(count) * 1000.0);
    }
    
    void reset() noexcept {
        count_0_1us.store(0, std::memory_order_relaxed);
        count_1_10us.store(0, std::memory_order_relaxed);
        count_10_100us.store(0, std::memory_order_relaxed);
        count_100_1000us.store(0, std::memory_order_relaxed);
        count_above_1ms.store(0, std::memory_order_relaxed);
        min_latency_ns.store(std::numeric_limits<int64_t>::max(), std::memory_order_relaxed);
        max_latency_ns.store(0, std::memory_order_relaxed);
        total_latency_ns.store(0, std::memory_order_relaxed);
        total_count.store(0, std::memory_order_relaxed);
    }
};

} // namespace mft::orderbook

