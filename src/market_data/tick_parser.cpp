// =============================================================================
// MFT Trading System - Tick Parser Implementation
// =============================================================================

#include "tick_parser.h"
#include <spdlog/spdlog.h>
#include <chrono>

namespace mft::market_data {

size_t TickParser::parse(const uint8_t* data, size_t length, 
                         std::vector<Tick>& ticks_out) {
    if (!data || length < 2) {
        return 0;
    }
    
    // Get local timestamp for latency tracking
    auto local_ts = std::chrono::steady_clock::now();
    uint64_t local_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
        local_ts.time_since_epoch()).count();
    
    size_t ticks_parsed = 0;
    size_t offset = 0;
    
    // First 2 bytes contain the number of packets
    uint16_t num_packets = read_be<uint16_t>(data);
    offset += 2;
    
    // Reserve space to avoid reallocations
    ticks_out.reserve(ticks_out.size() + num_packets);
    
    while (offset < length && ticks_parsed < num_packets) {
        // Read packet length (2 bytes)
        if (offset + 2 > length) {
            spdlog::warn("[TickParser] Incomplete packet length at offset {}", offset);
            break;
        }
        
        uint16_t packet_length = read_be<uint16_t>(data + offset);
        offset += 2;
        
        // Validate packet length
        if (packet_length == 0 || offset + packet_length > length) {
            spdlog::warn("[TickParser] Invalid packet length {} at offset {}", 
                        packet_length, offset);
            break;
        }
        
        // Parse the tick packet
        Tick tick;
        
        // Read instrument token first to determine packet type
        if (packet_length >= 4) {
            uint32_t token = read_be<uint32_t>(data + offset);
            bool is_idx = protocol::is_index(token);
            
            // Determine packet type from size
            if (is_idx) {
                if (packet_length >= protocol::INDEX_FULL_PACKET_SIZE) {
                    parse_index_full_packet(data + offset, tick);
                } else if (packet_length >= protocol::INDEX_QUOTE_PACKET_SIZE) {
                    parse_index_quote_packet(data + offset, tick);
                } else {
                    parse_index_ltp_packet(data + offset, tick);
                }
            } else {
                if (packet_length >= protocol::FULL_PACKET_SIZE) {
                    parse_full_packet(data + offset, tick);
                } else if (packet_length >= protocol::QUOTE_PACKET_SIZE) {
                    parse_quote_packet(data + offset, tick);
                } else {
                    parse_ltp_packet(data + offset, tick);
                }
            }
            
            tick.local_timestamp = local_ns;
            tick.tradable = !is_idx;
            
            ticks_out.push_back(tick);
            ticks_parsed++;
        }
        
        offset += packet_length;
    }
    
    return ticks_parsed;
}

bool TickParser::parse_tick(const uint8_t* data, size_t length, 
                           size_t offset, Tick& tick_out) {
    if (!data || offset >= length || length - offset < 4) {
        return false;
    }
    
    // Read instrument token
    uint32_t token = read_be<uint32_t>(data + offset);
    bool is_idx = protocol::is_index(token);
    size_t remaining = length - offset;
    
    // Parse based on available data
    if (is_idx) {
        if (remaining >= protocol::INDEX_FULL_PACKET_SIZE) {
            parse_index_full_packet(data + offset, tick_out);
        } else if (remaining >= protocol::INDEX_QUOTE_PACKET_SIZE) {
            parse_index_quote_packet(data + offset, tick_out);
        } else if (remaining >= protocol::INDEX_LTP_PACKET_SIZE) {
            parse_index_ltp_packet(data + offset, tick_out);
        } else {
            return false;
        }
    } else {
        if (remaining >= protocol::FULL_PACKET_SIZE) {
            parse_full_packet(data + offset, tick_out);
        } else if (remaining >= protocol::QUOTE_PACKET_SIZE) {
            parse_quote_packet(data + offset, tick_out);
        } else if (remaining >= protocol::LTP_PACKET_SIZE) {
            parse_ltp_packet(data + offset, tick_out);
        } else {
            return false;
        }
    }
    
    tick_out.tradable = !is_idx;
    tick_out.local_timestamp = std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
    
    return true;
}

} // namespace mft::market_data


