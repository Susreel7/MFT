// =============================================================================
// MFT Trading System - Tick Data Types
// =============================================================================
// High-performance data structures for real-time market data
// Optimized for cache efficiency and minimal allocations
// =============================================================================

#pragma once

#include <cstdint>
#include <array>
#include <string>
#include <chrono>
#include <atomic>

namespace mft::market_data {

// =============================================================================
// SUBSCRIPTION MODES
// =============================================================================

enum class TickMode : uint8_t {
    LTP = 1,      // Last Traded Price only (8 bytes per tick)
    QUOTE = 2,    // LTP + OHLC + Volume + OI (44 bytes per tick)
    FULL = 3      // Quote + Market Depth (184 bytes per tick)
};

// =============================================================================
// MARKET DEPTH ENTRY
// =============================================================================

struct alignas(16) DepthEntry {
    int32_t quantity{0};
    double price{0.0};
    int32_t orders{0};
    int32_t _padding{0};  // Align to 16 bytes
};

static_assert(sizeof(DepthEntry) == 24, "DepthEntry should be 24 bytes");

// =============================================================================
// TICK DATA STRUCTURE
// =============================================================================

struct alignas(64) Tick {
    // === Core fields (always present) ===
    uint32_t instrument_token{0};
    uint32_t _reserved{0};
    double last_price{0.0};
    
    // === Quote mode fields ===
    double open{0.0};
    double high{0.0};
    double low{0.0};
    double close{0.0};
    double change{0.0};
    
    int64_t volume{0};
    int64_t oi{0};                    // Open Interest
    int64_t oi_day_high{0};
    int64_t oi_day_low{0};
    
    // === Trading info ===
    double last_traded_quantity{0.0};
    double average_traded_price{0.0};
    
    // === Best bid/ask ===
    double bid_price{0.0};
    double ask_price{0.0};
    int32_t bid_quantity{0};
    int32_t ask_quantity{0};
    
    // === Timestamp ===
    uint64_t exchange_timestamp{0};   // Exchange timestamp (milliseconds)
    uint64_t local_timestamp{0};      // Local receive timestamp (nanoseconds)
    
    // === Mode indicator ===
    TickMode mode{TickMode::LTP};
    bool tradable{true};
    uint8_t _padding[6]{0};
    
    // === Market Depth (Full mode only) ===
    std::array<DepthEntry, 5> buy_depth{};
    std::array<DepthEntry, 5> sell_depth{};
    
    // === Convenience methods ===
    double spread() const { return ask_price - bid_price; }
    double mid_price() const { return (bid_price + ask_price) / 2.0; }
    double vwap() const { return average_traded_price; }
    
    bool is_valid() const { return instrument_token != 0 && last_price > 0; }
    
    // Get timestamp as chrono time_point
    std::chrono::system_clock::time_point get_exchange_time() const {
        return std::chrono::system_clock::time_point(
            std::chrono::milliseconds(exchange_timestamp));
    }
    
    std::chrono::steady_clock::time_point get_local_time() const {
        return std::chrono::steady_clock::time_point(
            std::chrono::nanoseconds(local_timestamp));
    }
};

// Ensure tick is cache-line aligned for performance
static_assert(alignof(Tick) == 64, "Tick should be 64-byte aligned");

// =============================================================================
// LIGHTWEIGHT TICK (for LTP mode - minimal memory)
// =============================================================================

struct alignas(16) LTPTick {
    uint32_t instrument_token{0};
    uint32_t _reserved{0};
    double last_price{0.0};
    uint64_t timestamp{0};
    
    LTPTick() = default;
    explicit LTPTick(const Tick& tick)
        : instrument_token(tick.instrument_token)
        , last_price(tick.last_price)
        , timestamp(tick.exchange_timestamp) {}
};

static_assert(sizeof(LTPTick) == 24, "LTPTick should be 24 bytes");

// =============================================================================
// QUOTE TICK (for Quote mode - medium memory)
// =============================================================================

struct alignas(32) QuoteTick {
    uint32_t instrument_token{0};
    uint32_t _reserved{0};
    double last_price{0.0};
    double open{0.0};
    double high{0.0};
    double low{0.0};
    double close{0.0};
    int64_t volume{0};
    int64_t oi{0};
    double bid_price{0.0};
    double ask_price{0.0};
    int32_t bid_quantity{0};
    int32_t ask_quantity{0};
    uint64_t timestamp{0};
    
    QuoteTick() = default;
    explicit QuoteTick(const Tick& tick)
        : instrument_token(tick.instrument_token)
        , last_price(tick.last_price)
        , open(tick.open)
        , high(tick.high)
        , low(tick.low)
        , close(tick.close)
        , volume(tick.volume)
        , oi(tick.oi)
        , bid_price(tick.bid_price)
        , ask_price(tick.ask_price)
        , bid_quantity(tick.bid_quantity)
        , ask_quantity(tick.ask_quantity)
        , timestamp(tick.exchange_timestamp) {}
};

// =============================================================================
// INDEX TICK (for index instruments)
// =============================================================================

struct alignas(32) IndexTick {
    uint32_t instrument_token{0};
    uint32_t _reserved{0};
    double last_price{0.0};
    double open{0.0};
    double high{0.0};
    double low{0.0};
    double close{0.0};
    double change{0.0};
    double change_percent{0.0};
    uint64_t timestamp{0};
    
    IndexTick() = default;
    explicit IndexTick(const Tick& tick)
        : instrument_token(tick.instrument_token)
        , last_price(tick.last_price)
        , open(tick.open)
        , high(tick.high)
        , low(tick.low)
        , close(tick.close)
        , change(tick.change)
        , timestamp(tick.exchange_timestamp) {
        if (close != 0) {
            change_percent = (change / close) * 100.0;
        }
    }
};

// =============================================================================
// TICKER STATISTICS
// =============================================================================

struct TickerStats {
    std::atomic<uint64_t> ticks_received{0};
    std::atomic<uint64_t> ticks_processed{0};
    std::atomic<uint64_t> ticks_dropped{0};
    std::atomic<uint64_t> bytes_received{0};
    std::atomic<uint64_t> messages_received{0};
    std::atomic<uint64_t> reconnect_count{0};
    std::atomic<uint64_t> errors{0};
    
    std::atomic<uint64_t> min_latency_ns{UINT64_MAX};
    std::atomic<uint64_t> max_latency_ns{0};
    std::atomic<uint64_t> total_latency_ns{0};
    
    double avg_latency_us() const {
        return ticks_received > 0 
            ? static_cast<double>(total_latency_ns) / ticks_received / 1000.0 
            : 0.0;
    }
    
    double throughput_tps() const {
        // Would need time window tracking for accurate TPS
        return 0.0;
    }
    
    void reset() {
        ticks_received = 0;
        ticks_processed = 0;
        ticks_dropped = 0;
        bytes_received = 0;
        messages_received = 0;
        reconnect_count = 0;
        errors = 0;
        min_latency_ns = UINT64_MAX;
        max_latency_ns = 0;
        total_latency_ns = 0;
    }
};

// =============================================================================
// CONNECTION STATE
// =============================================================================

enum class ConnectionState : uint8_t {
    DISCONNECTED = 0,
    CONNECTING = 1,
    CONNECTED = 2,
    AUTHENTICATED = 3,
    SUBSCRIBED = 4,
    RECONNECTING = 5,
    ERROR = 6
};

inline const char* to_string(ConnectionState state) {
    switch (state) {
        case ConnectionState::DISCONNECTED: return "DISCONNECTED";
        case ConnectionState::CONNECTING: return "CONNECTING";
        case ConnectionState::CONNECTED: return "CONNECTED";
        case ConnectionState::AUTHENTICATED: return "AUTHENTICATED";
        case ConnectionState::SUBSCRIBED: return "SUBSCRIBED";
        case ConnectionState::RECONNECTING: return "RECONNECTING";
        case ConnectionState::ERROR: return "ERROR";
        default: return "UNKNOWN";
    }
}

// =============================================================================
// WEBSOCKET MESSAGE TYPES (Kite Ticker protocol)
// =============================================================================

namespace protocol {

// Message packet types
constexpr uint8_t PACKET_LTP = 1;
constexpr uint8_t PACKET_INDEX_LTP = 2;
constexpr uint8_t PACKET_QUOTE = 3;
constexpr uint8_t PACKET_INDEX_QUOTE = 4;
constexpr uint8_t PACKET_FULL = 5;
constexpr uint8_t PACKET_INDEX_FULL = 6;

// Packet sizes
constexpr size_t LTP_PACKET_SIZE = 8;
constexpr size_t INDEX_LTP_PACKET_SIZE = 8;
constexpr size_t QUOTE_PACKET_SIZE = 44;
constexpr size_t INDEX_QUOTE_PACKET_SIZE = 28;
constexpr size_t FULL_PACKET_SIZE = 184;
constexpr size_t INDEX_FULL_PACKET_SIZE = 32;

// Segment codes (in instrument token)
constexpr uint32_t SEGMENT_NSE = 1;
constexpr uint32_t SEGMENT_NFO = 2;
constexpr uint32_t SEGMENT_BSE = 3;
constexpr uint32_t SEGMENT_BFO = 4;
constexpr uint32_t SEGMENT_MCX = 5;
constexpr uint32_t SEGMENT_CDS = 6;
constexpr uint32_t SEGMENT_INDICES = 7;

// Get segment from instrument token
inline uint32_t get_segment(uint32_t token) {
    return token & 0xFF;
}

// Check if instrument is an index
inline bool is_index(uint32_t token) {
    return get_segment(token) == SEGMENT_INDICES;
}

} // namespace protocol

} // namespace mft::market_data


