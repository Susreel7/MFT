// =============================================================================
// MFT Trading System - Kite Ticker WebSocket Client
// =============================================================================
// High-performance WebSocket client for Zerodha Kite real-time market data
// Designed for MFT-grade throughput with minimal latency
// =============================================================================

#pragma once

#include "tick_types.h"
#include "tick_parser.h"

#include <string>
#include <vector>
#include <unordered_set>
#include <unordered_map>
#include <memory>
#include <mutex>
#include <shared_mutex>
#include <atomic>
#include <functional>
#include <thread>
#include <condition_variable>

namespace mft::market_data {

// =============================================================================
// CONFIGURATION
// =============================================================================

struct KiteTickerConfig {
    // API credentials
    std::string api_key;
    std::string access_token;
    
    // WebSocket endpoint
    std::string ws_url = "wss://ws.kite.trade";
    
    // Connection settings
    uint32_t connect_timeout_ms = 10000;
    uint32_t read_timeout_ms = 30000;
    uint32_t ping_interval_ms = 30000;      // Send ping every 30s
    uint32_t pong_timeout_ms = 5000;        // Wait 5s for pong
    
    // Reconnection settings
    bool auto_reconnect = true;
    uint32_t reconnect_delay_ms = 1000;     // Initial delay
    uint32_t max_reconnect_delay_ms = 60000; // Max delay
    double reconnect_backoff = 2.0;         // Exponential backoff
    uint32_t max_reconnect_attempts = 0;    // 0 = infinite
    
    // Buffer settings
    size_t receive_buffer_size = 1024 * 1024;  // 1MB receive buffer
    size_t max_ticks_per_callback = 1000;      // Batch size for callbacks
    
    // Threading
    bool use_dedicated_thread = true;          // Separate thread for callbacks
};

// =============================================================================
// CALLBACK TYPES
// =============================================================================

// Called when ticks are received (high-frequency, batch)
using OnTicksCallback = std::function<void(const std::vector<Tick>&)>;

// Called when a single tick is received (for compatibility)
using OnTickCallback = std::function<void(const Tick&)>;

// Called when connection state changes
using OnConnectCallback = std::function<void()>;
using OnDisconnectCallback = std::function<void(int code, const std::string& reason)>;

// Called on error
using OnErrorCallback = std::function<void(int code, const std::string& message)>;

// Called when order update is received (postback)
using OnOrderUpdateCallback = std::function<void(const std::string& order_json)>;

// Called on reconnect
using OnReconnectCallback = std::function<void(uint32_t attempt)>;

// =============================================================================
// KITE TICKER CLASS
// =============================================================================

class KiteTicker {
public:
    // =========================================================================
    // LIFECYCLE
    // =========================================================================
    
    explicit KiteTicker(const KiteTickerConfig& config);
    ~KiteTicker();
    
    // Non-copyable
    KiteTicker(const KiteTicker&) = delete;
    KiteTicker& operator=(const KiteTicker&) = delete;
    
    // Movable
    KiteTicker(KiteTicker&&) noexcept;
    KiteTicker& operator=(KiteTicker&&) noexcept;
    
    // =========================================================================
    // CONNECTION
    // =========================================================================
    
    // Connect to WebSocket server
    // Blocking call - returns when connected or failed
    bool connect();
    
    // Disconnect from server
    void disconnect();
    
    // Check if connected
    bool is_connected() const;
    
    // Get current connection state
    ConnectionState get_state() const;
    
    // =========================================================================
    // SUBSCRIPTION MANAGEMENT
    // =========================================================================
    
    // Subscribe to instruments (adds to existing subscriptions)
    // Returns true if subscription message sent successfully
    bool subscribe(const std::vector<uint32_t>& instrument_tokens);
    
    // Unsubscribe from instruments
    bool unsubscribe(const std::vector<uint32_t>& instrument_tokens);
    
    // Set mode for instruments (LTP, Quote, Full)
    bool set_mode(TickMode mode, const std::vector<uint32_t>& instrument_tokens);
    
    // Get all subscribed instruments
    std::vector<uint32_t> get_subscriptions() const;
    
    // Get subscription mode for an instrument
    TickMode get_mode(uint32_t instrument_token) const;
    
    // Clear all subscriptions
    void clear_subscriptions();
    
    // Convenience: Subscribe with mode
    bool subscribe(const std::vector<uint32_t>& tokens, TickMode mode);
    
    // =========================================================================
    // CALLBACKS
    // =========================================================================
    
    // Set callback for tick batches (recommended for MFT)
    void on_ticks(OnTicksCallback callback);
    
    // Set callback for individual ticks (legacy)
    void on_tick(OnTickCallback callback);
    
    // Connection callbacks
    void on_connect(OnConnectCallback callback);
    void on_disconnect(OnDisconnectCallback callback);
    void on_reconnect(OnReconnectCallback callback);
    
    // Error callback
    void on_error(OnErrorCallback callback);
    
    // Order update callback (postback)
    void on_order_update(OnOrderUpdateCallback callback);
    
    // =========================================================================
    // STATISTICS & MONITORING
    // =========================================================================
    
    // Get ticker statistics
    const TickerStats& get_stats() const;
    
    // Reset statistics
    void reset_stats();
    
    // Get last tick for an instrument (from cache)
    std::optional<Tick> get_last_tick(uint32_t instrument_token) const;
    
    // Get all last ticks
    std::unordered_map<uint32_t, Tick> get_all_ticks() const;
    
    // =========================================================================
    // ADVANCED CONTROL
    // =========================================================================
    
    // Force reconnection
    void reconnect();
    
    // Set auto-reconnect
    void set_auto_reconnect(bool enable);
    
    // Update credentials (for token refresh)
    void update_credentials(const std::string& api_key, 
                           const std::string& access_token);
    
private:
    class Impl;
    std::unique_ptr<Impl> impl_;
};

// =============================================================================
// FACTORY FUNCTIONS
// =============================================================================

// Create KiteTicker from config
std::unique_ptr<KiteTicker> create_ticker(const KiteTickerConfig& config);

// Create KiteTicker from credentials file
std::unique_ptr<KiteTicker> create_ticker_from_credentials(
    const std::string& credentials_path);

// =============================================================================
// SUBSCRIPTION BUILDER (Fluent API)
// =============================================================================

class SubscriptionBuilder {
public:
    explicit SubscriptionBuilder(KiteTicker& ticker) : ticker_(ticker) {}
    
    // Add instruments with specific mode
    SubscriptionBuilder& ltp(const std::vector<uint32_t>& tokens) {
        ltp_tokens_.insert(ltp_tokens_.end(), tokens.begin(), tokens.end());
        return *this;
    }
    
    SubscriptionBuilder& quote(const std::vector<uint32_t>& tokens) {
        quote_tokens_.insert(quote_tokens_.end(), tokens.begin(), tokens.end());
        return *this;
    }
    
    SubscriptionBuilder& full(const std::vector<uint32_t>& tokens) {
        full_tokens_.insert(full_tokens_.end(), tokens.begin(), tokens.end());
        return *this;
    }
    
    // Execute subscriptions
    bool execute() {
        bool success = true;
        
        if (!ltp_tokens_.empty()) {
            success &= ticker_.subscribe(ltp_tokens_, TickMode::LTP);
        }
        if (!quote_tokens_.empty()) {
            success &= ticker_.subscribe(quote_tokens_, TickMode::QUOTE);
        }
        if (!full_tokens_.empty()) {
            success &= ticker_.subscribe(full_tokens_, TickMode::FULL);
        }
        
        return success;
    }
    
private:
    KiteTicker& ticker_;
    std::vector<uint32_t> ltp_tokens_;
    std::vector<uint32_t> quote_tokens_;
    std::vector<uint32_t> full_tokens_;
};

} // namespace mft::market_data


