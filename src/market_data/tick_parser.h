// =============================================================================
// MFT Trading System - Tick Data Binary Parser
// =============================================================================
// High-performance binary parser for Zerodha Kite Ticker WebSocket data
// Optimized for minimal allocations and maximum throughput
// =============================================================================

#pragma once

#include "tick_types.h"

#include <vector>
#include <span>
#include <cstdint>
#include <cstring>
#include <bit>

namespace mft::market_data {

// =============================================================================
// BINARY PARSER
// =============================================================================

class TickParser {
public:
    // =========================================================================
    // PARSING INTERFACE
    // =========================================================================
    
    // Parse a binary WebSocket message containing tick data
    // Returns the number of ticks parsed
    // Ticks are appended to the output vector
    static size_t parse(const uint8_t* data, size_t length, 
                       std::vector<Tick>& ticks_out);
    
    // Parse a single tick packet at the given offset
    // Returns true if parsing succeeded
    static bool parse_tick(const uint8_t* data, size_t length, 
                          size_t offset, Tick& tick_out);
    
    // Get the packet size for a given instrument token
    static size_t get_packet_size(uint32_t instrument_token, TickMode mode);
    
    // Determine the mode from packet size
    static TickMode detect_mode(size_t packet_size, bool is_index);
    
private:
    // =========================================================================
    // BINARY HELPERS (Big-Endian to Little-Endian conversion)
    // =========================================================================
    
    // Read big-endian integer from buffer
    template<typename T>
    static T read_be(const uint8_t* data) {
        T value;
        std::memcpy(&value, data, sizeof(T));
        
        if constexpr (std::endian::native == std::endian::little) {
            // Byte swap for little-endian systems
            if constexpr (sizeof(T) == 2) {
                return static_cast<T>(__builtin_bswap16(value));
            } else if constexpr (sizeof(T) == 4) {
                return static_cast<T>(__builtin_bswap32(value));
            } else if constexpr (sizeof(T) == 8) {
                return static_cast<T>(__builtin_bswap64(value));
            }
        }
        return value;
    }
    
    // Read big-endian signed integer
    static int32_t read_be_int32(const uint8_t* data) {
        return static_cast<int32_t>(read_be<uint32_t>(data));
    }
    
    static int64_t read_be_int64(const uint8_t* data) {
        return static_cast<int64_t>(read_be<uint64_t>(data));
    }
    
    // Parse price (stored as integer * 100 in Kite format)
    static double parse_price(const uint8_t* data) {
        return static_cast<double>(read_be_int32(data)) / 100.0;
    }
    
    // Parse 64-bit price
    static double parse_price64(const uint8_t* data) {
        return static_cast<double>(read_be_int64(data)) / 100.0;
    }
    
    // =========================================================================
    // PACKET PARSERS
    // =========================================================================
    
    // Parse LTP packet (8 bytes)
    static void parse_ltp_packet(const uint8_t* data, Tick& tick);
    
    // Parse Index LTP packet (8 bytes)
    static void parse_index_ltp_packet(const uint8_t* data, Tick& tick);
    
    // Parse Quote packet (44 bytes)
    static void parse_quote_packet(const uint8_t* data, Tick& tick);
    
    // Parse Index Quote packet (28 bytes)
    static void parse_index_quote_packet(const uint8_t* data, Tick& tick);
    
    // Parse Full packet (184 bytes)
    static void parse_full_packet(const uint8_t* data, Tick& tick);
    
    // Parse Index Full packet (32 bytes)
    static void parse_index_full_packet(const uint8_t* data, Tick& tick);
    
    // Parse market depth (5 levels each side)
    static void parse_depth(const uint8_t* data, Tick& tick);
};

// =============================================================================
// INLINE IMPLEMENTATIONS FOR PERFORMANCE
// =============================================================================

inline size_t TickParser::get_packet_size(uint32_t instrument_token, TickMode mode) {
    bool is_idx = protocol::is_index(instrument_token);
    
    switch (mode) {
        case TickMode::LTP:
            return is_idx ? protocol::INDEX_LTP_PACKET_SIZE 
                          : protocol::LTP_PACKET_SIZE;
        case TickMode::QUOTE:
            return is_idx ? protocol::INDEX_QUOTE_PACKET_SIZE 
                          : protocol::QUOTE_PACKET_SIZE;
        case TickMode::FULL:
            return is_idx ? protocol::INDEX_FULL_PACKET_SIZE 
                          : protocol::FULL_PACKET_SIZE;
        default:
            return protocol::LTP_PACKET_SIZE;
    }
}

inline TickMode TickParser::detect_mode(size_t packet_size, bool is_index) {
    if (is_index) {
        if (packet_size >= protocol::INDEX_FULL_PACKET_SIZE) return TickMode::FULL;
        if (packet_size >= protocol::INDEX_QUOTE_PACKET_SIZE) return TickMode::QUOTE;
        return TickMode::LTP;
    } else {
        if (packet_size >= protocol::FULL_PACKET_SIZE) return TickMode::FULL;
        if (packet_size >= protocol::QUOTE_PACKET_SIZE) return TickMode::QUOTE;
        return TickMode::LTP;
    }
}

inline void TickParser::parse_ltp_packet(const uint8_t* data, Tick& tick) {
    // Packet format (8 bytes):
    // [0-3]  instrument_token (4 bytes, big-endian)
    // [4-7]  last_price (4 bytes, big-endian, divided by 100)
    
    tick.instrument_token = read_be<uint32_t>(data);
    tick.last_price = parse_price(data + 4);
    tick.mode = TickMode::LTP;
}

inline void TickParser::parse_index_ltp_packet(const uint8_t* data, Tick& tick) {
    // Same format as LTP for indices
    parse_ltp_packet(data, tick);
}

inline void TickParser::parse_quote_packet(const uint8_t* data, Tick& tick) {
    // Packet format (44 bytes):
    // [0-3]   instrument_token
    // [4-7]   last_price
    // [8-11]  last_traded_quantity
    // [12-15] average_traded_price
    // [16-19] volume_traded
    // [20-23] total_buy_quantity
    // [24-27] total_sell_quantity
    // [28-31] open
    // [32-35] high
    // [36-39] low
    // [40-43] close
    
    tick.instrument_token = read_be<uint32_t>(data);
    tick.last_price = parse_price(data + 4);
    tick.last_traded_quantity = static_cast<double>(read_be<uint32_t>(data + 8));
    tick.average_traded_price = parse_price(data + 12);
    tick.volume = read_be<uint32_t>(data + 16);
    tick.bid_quantity = read_be_int32(data + 20);  // Total buy quantity
    tick.ask_quantity = read_be_int32(data + 24);  // Total sell quantity
    tick.open = parse_price(data + 28);
    tick.high = parse_price(data + 32);
    tick.low = parse_price(data + 36);
    tick.close = parse_price(data + 40);
    tick.mode = TickMode::QUOTE;
}

inline void TickParser::parse_index_quote_packet(const uint8_t* data, Tick& tick) {
    // Packet format (28 bytes):
    // [0-3]   instrument_token
    // [4-7]   last_price
    // [8-11]  high
    // [12-15] low
    // [16-19] open
    // [20-23] close
    // [24-27] change (from previous close)
    
    tick.instrument_token = read_be<uint32_t>(data);
    tick.last_price = parse_price(data + 4);
    tick.high = parse_price(data + 8);
    tick.low = parse_price(data + 12);
    tick.open = parse_price(data + 16);
    tick.close = parse_price(data + 20);
    tick.change = parse_price(data + 24);
    tick.mode = TickMode::QUOTE;
}

inline void TickParser::parse_full_packet(const uint8_t* data, Tick& tick) {
    // Packet format (184 bytes):
    // [0-43]    Same as quote packet
    // [44-47]   last_trade_time
    // [48-51]   oi
    // [52-55]   oi_day_high
    // [56-59]   oi_day_low
    // [60-63]   exchange_timestamp
    // [64-183]  depth (10 entries * 12 bytes each)
    
    // Parse quote portion first
    parse_quote_packet(data, tick);
    
    // Additional fields
    tick.exchange_timestamp = read_be<uint32_t>(data + 44) * 1000;  // Convert to ms
    tick.oi = read_be<uint32_t>(data + 48);
    tick.oi_day_high = read_be<uint32_t>(data + 52);
    tick.oi_day_low = read_be<uint32_t>(data + 56);
    // [60-63] is another timestamp field
    
    // Parse market depth
    parse_depth(data + 64, tick);
    tick.mode = TickMode::FULL;
}

inline void TickParser::parse_index_full_packet(const uint8_t* data, Tick& tick) {
    // Packet format (32 bytes):
    // [0-27]  Same as index quote
    // [28-31] exchange_timestamp
    
    parse_index_quote_packet(data, tick);
    tick.exchange_timestamp = read_be<uint32_t>(data + 28) * 1000;
    tick.mode = TickMode::FULL;
}

inline void TickParser::parse_depth(const uint8_t* data, Tick& tick) {
    // Depth format: 5 buy entries + 5 sell entries
    // Each entry: 12 bytes
    // [0-3]  quantity
    // [4-7]  price
    // [8-11] orders
    
    for (int i = 0; i < 5; ++i) {
        const uint8_t* buy_entry = data + (i * 12);
        tick.buy_depth[i].quantity = read_be_int32(buy_entry);
        tick.buy_depth[i].price = parse_price(buy_entry + 4);
        tick.buy_depth[i].orders = read_be_int32(buy_entry + 8);
    }
    
    for (int i = 0; i < 5; ++i) {
        const uint8_t* sell_entry = data + 60 + (i * 12);  // 5 buy * 12 = 60 offset
        tick.sell_depth[i].quantity = read_be_int32(sell_entry);
        tick.sell_depth[i].price = parse_price(sell_entry + 4);
        tick.sell_depth[i].orders = read_be_int32(sell_entry + 8);
    }
    
    // Set best bid/ask from depth
    tick.bid_price = tick.buy_depth[0].price;
    tick.ask_price = tick.sell_depth[0].price;
}

} // namespace mft::market_data


