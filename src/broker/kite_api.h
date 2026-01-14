// =============================================================================
// MFT Trading System - Kite Connect API Client
// =============================================================================
// High-performance, thread-safe REST API client for Zerodha Kite Connect
// Designed for MFT-grade throughput with connection pooling and rate limiting
// =============================================================================

#pragma once

#include "kite_types.h"
#include "kite_exceptions.h"

#include <memory>
#include <mutex>
#include <shared_mutex>
#include <atomic>
#include <functional>
#include <future>
#include <queue>
#include <condition_variable>

namespace mft::broker {

// =============================================================================
// CONFIGURATION
// =============================================================================

struct KiteConfig {
    std::string api_key;
    std::string api_secret;
    std::string access_token;
    std::string user_id;
    
    // API endpoints
    std::string base_url = "https://api.kite.trade";
    std::string login_url = "https://kite.zerodha.com/connect/login";
    
    // Rate limiting (Zerodha limits: 3 req/sec, 200 req/min)
    uint32_t max_requests_per_second = 3;
    uint32_t max_requests_per_minute = 180;
    
    // Connection settings
    uint32_t connection_timeout_ms = 5000;
    uint32_t request_timeout_ms = 30000;
    uint32_t max_retries = 3;
    uint32_t retry_delay_ms = 500;
    double retry_backoff_multiplier = 2.0;
    
    // Connection pool
    uint32_t connection_pool_size = 5;
    
    // Logging
    bool enable_request_logging = true;
    bool enable_response_logging = true;
    
    // Auto token refresh
    bool auto_refresh_token = false;
    std::string refresh_token;
};

// =============================================================================
// CALLBACK TYPES
// =============================================================================

using TokenRefreshCallback = std::function<void(const Session&)>;
using OrderUpdateCallback = std::function<void(const Order&)>;
using ErrorCallback = std::function<void(const KiteException&)>;

// =============================================================================
// KITE API CLIENT
// =============================================================================

class KiteApi {
public:
    // =========================================================================
    // LIFECYCLE
    // =========================================================================
    
    explicit KiteApi(const KiteConfig& config);
    ~KiteApi();
    
    // Non-copyable, movable
    KiteApi(const KiteApi&) = delete;
    KiteApi& operator=(const KiteApi&) = delete;
    KiteApi(KiteApi&&) noexcept;
    KiteApi& operator=(KiteApi&&) noexcept;
    
    // =========================================================================
    // AUTHENTICATION
    // =========================================================================
    
    // Get login URL for user authentication
    std::string get_login_url() const;
    
    // Generate access token from request token
    ApiResponse<Session> generate_session(const std::string& request_token);
    
    // Set access token directly (if already have one)
    void set_access_token(const std::string& access_token);
    
    // Invalidate current session
    ApiResponse<bool> invalidate_session();
    
    // Check if session is valid
    bool is_session_valid() const;
    
    // Renew access token (if refresh token available)
    ApiResponse<Session> renew_access_token();
    
    // Set callback for token refresh
    void set_token_refresh_callback(TokenRefreshCallback callback);
    
    // =========================================================================
    // USER PROFILE & MARGINS
    // =========================================================================
    
    // Get user profile
    ApiResponse<UserProfile> get_profile();
    
    // Get margins (both equity and commodity)
    ApiResponse<Margins> get_margins();
    
    // Get margins for specific segment
    ApiResponse<Margin> get_margins(const std::string& segment); // "equity" or "commodity"
    
    // =========================================================================
    // INSTRUMENTS
    // =========================================================================
    
    // Get all instruments (downloads ~50MB CSV, cached internally)
    ApiResponse<std::vector<Instrument>> get_instruments();
    
    // Get instruments for specific exchange
    ApiResponse<std::vector<Instrument>> get_instruments(Exchange exchange);
    
    // Get instrument by token (from cache)
    std::optional<Instrument> get_instrument_by_token(uint32_t token) const;
    
    // Get instrument by symbol (from cache)
    std::optional<Instrument> get_instrument_by_symbol(const std::string& symbol) const;
    
    // Get option chain for underlying
    OptionChain get_option_chain(const std::string& underlying, 
                                 const std::string& expiry);
    
    // Refresh instrument cache
    void refresh_instruments();
    
    // =========================================================================
    // MARKET DATA - QUOTES
    // =========================================================================
    
    // Get full quote for multiple instruments (max 500)
    ApiResponse<std::vector<Quote>> get_quote(const std::vector<std::string>& instruments);
    
    // Get quote by instrument token
    ApiResponse<Quote> get_quote(uint32_t instrument_token);
    
    // Get OHLC for multiple instruments (max 1000)
    ApiResponse<std::unordered_map<std::string, OHLC>> get_ohlc(
        const std::vector<std::string>& instruments);
    
    // Get LTP for multiple instruments (max 1000)
    ApiResponse<std::unordered_map<std::string, LTP>> get_ltp(
        const std::vector<std::string>& instruments);
    
    // =========================================================================
    // ORDERS
    // =========================================================================
    
    // Place a new order
    ApiResponse<std::string> place_order(const OrderParams& params);
    
    // Place multiple orders (returns vector of order IDs)
    std::vector<ApiResponse<std::string>> place_orders(
        const std::vector<OrderParams>& params);
    
    // Modify existing order
    ApiResponse<std::string> modify_order(const std::string& order_id,
                                          const ModifyOrderParams& params);
    
    // Cancel order
    ApiResponse<std::string> cancel_order(const std::string& order_id,
                                          const std::string& variety = "regular");
    
    // Get all orders for today
    ApiResponse<std::vector<Order>> get_orders();
    
    // Get order history
    ApiResponse<std::vector<Order>> get_order_history(const std::string& order_id);
    
    // Get order by ID
    ApiResponse<Order> get_order(const std::string& order_id);
    
    // Get all trades for today
    ApiResponse<std::vector<Trade>> get_trades();
    
    // Get trades for specific order
    ApiResponse<std::vector<Trade>> get_order_trades(const std::string& order_id);
    
    // =========================================================================
    // POSITIONS & HOLDINGS
    // =========================================================================
    
    // Get all positions
    ApiResponse<std::vector<Position>> get_positions();
    
    // Get day positions only
    ApiResponse<std::vector<Position>> get_day_positions();
    
    // Get net positions only
    ApiResponse<std::vector<Position>> get_net_positions();
    
    // Convert position (MIS to NRML or vice versa)
    ApiResponse<bool> convert_position(const std::string& tradingsymbol,
                                       Exchange exchange,
                                       TransactionType transaction_type,
                                       ProductType from_product,
                                       ProductType to_product,
                                       uint32_t quantity);
    
    // Get all holdings
    ApiResponse<std::vector<Holding>> get_holdings();
    
    // =========================================================================
    // ASYNC OPERATIONS
    // =========================================================================
    
    // Async versions of key methods
    std::future<ApiResponse<std::string>> place_order_async(const OrderParams& params);
    std::future<ApiResponse<std::vector<Quote>>> get_quote_async(
        const std::vector<std::string>& instruments);
    std::future<ApiResponse<std::vector<Position>>> get_positions_async();
    std::future<ApiResponse<Margins>> get_margins_async();
    
    // =========================================================================
    // STATISTICS & MONITORING
    // =========================================================================
    
    struct Stats {
        std::atomic<uint64_t> total_requests{0};
        std::atomic<uint64_t> successful_requests{0};
        std::atomic<uint64_t> failed_requests{0};
        std::atomic<uint64_t> rate_limited_requests{0};
        std::atomic<uint64_t> total_latency_us{0};
        std::atomic<uint64_t> min_latency_us{UINT64_MAX};
        std::atomic<uint64_t> max_latency_us{0};
        std::atomic<uint64_t> orders_placed{0};
        std::atomic<uint64_t> orders_modified{0};
        std::atomic<uint64_t> orders_cancelled{0};
        
        double avg_latency_ms() const {
            return total_requests > 0 
                ? static_cast<double>(total_latency_us) / total_requests / 1000.0 
                : 0.0;
        }
        
        double success_rate() const {
            return total_requests > 0
                ? static_cast<double>(successful_requests) / total_requests * 100.0
                : 0.0;
        }
    };
    
    const Stats& get_stats() const;
    void reset_stats();
    
    // Get current rate limit status
    RateLimitInfo get_rate_limit_info() const;
    
    // =========================================================================
    // ERROR HANDLING
    // =========================================================================
    
    void set_error_callback(ErrorCallback callback);
    
private:
    class Impl;
    std::unique_ptr<Impl> impl_;
};

// =============================================================================
// FACTORY FUNCTION
// =============================================================================

// Create KiteApi from credentials file
std::unique_ptr<KiteApi> create_kite_api(const std::string& credentials_path);

// Create KiteApi from environment variables
std::unique_ptr<KiteApi> create_kite_api_from_env();

} // namespace mft::broker


