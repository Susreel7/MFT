// =============================================================================
// MFT Trading System - Broker Adapter Implementation
// =============================================================================

#include "broker_adapter.h"
#include "../utils/logger.h"

#include <yaml-cpp/yaml.h>
#include <random>
#include <sstream>
#include <iomanip>
#include <filesystem>

namespace mft::broker {

// =============================================================================
// Constructor / Destructor
// =============================================================================

BrokerAdapter::BrokerAdapter(const BrokerAdapterConfig& config)
    : config_(config)
{
    // Create KiteApi configuration
    KiteConfig kite_config;
    kite_config.api_key = config.api_key;
    kite_config.api_secret = config.api_secret;
    kite_config.access_token = config.access_token;
    kite_config.user_id = config.user_id;
    kite_config.max_requests_per_second = config.requests_per_second;
    kite_config.max_requests_per_minute = config.requests_per_minute;
    kite_config.connection_timeout_ms = config.connection_timeout_ms;
    kite_config.request_timeout_ms = config.request_timeout_ms;
    kite_config.max_retries = config.max_retries;
    kite_config.retry_delay_ms = config.retry_delay_ms;
    kite_config.retry_backoff_multiplier = config.retry_backoff;
    kite_config.enable_request_logging = config.log_requests;
    kite_config.enable_response_logging = config.log_responses;
    
    // Create KiteApi instance
    kite_api_ = std::make_unique<KiteApi>(kite_config);
    
    // Set initial auth state if token provided
    if (!config.access_token.empty()) {
        std::unique_lock lock(auth_mutex_);
        auth_state_.access_token = config.access_token;
        auth_state_.user_id = config.user_id;
        auth_state_.is_authenticated = true;
        auth_state_.last_login = std::chrono::system_clock::now();
        // Token expires at 6 AM next day (Zerodha)
        auth_state_.token_expiry = std::chrono::system_clock::now() + 
                                   std::chrono::hours(24);
    }
    
    LOG_INFO("BrokerAdapter initialized for user: {}", config.user_id);
}

BrokerAdapter::~BrokerAdapter() = default;

// =============================================================================
// Authentication
// =============================================================================

std::string BrokerAdapter::get_login_url() const {
    return kite_api_->get_login_url();
}

bool BrokerAdapter::authenticate(const std::string& request_token) {
    LOG_INFO("Authenticating with request token...");
    
    auto response = kite_api_->generate_session(request_token);
    
    if (response.success) {
        std::unique_lock lock(auth_mutex_);
        auth_state_.access_token = response.data.access_token;
        auth_state_.user_id = response.data.user_id;
        auth_state_.token_expiry = response.data.token_expiry;
        auth_state_.last_login = std::chrono::system_clock::now();
        auth_state_.is_authenticated = true;
        
        LOG_INFO("Authentication successful for user: {}", auth_state_.user_id);
        return true;
    }
    
    LOG_ERROR("Authentication failed: {}", response.message);
    return false;
}

bool BrokerAdapter::set_access_token(const std::string& access_token) {
    if (access_token.empty()) {
        LOG_ERROR("Cannot set empty access token");
        return false;
    }
    
    kite_api_->set_access_token(access_token);
    
    std::unique_lock lock(auth_mutex_);
    auth_state_.access_token = access_token;
    auth_state_.is_authenticated = true;
    auth_state_.last_login = std::chrono::system_clock::now();
    // Token expires at 6 AM next day (Zerodha)
    auth_state_.token_expiry = std::chrono::system_clock::now() + 
                               std::chrono::hours(24);
    
    LOG_INFO("Access token set successfully");
    return true;
}

bool BrokerAdapter::is_authenticated() const {
    std::shared_lock lock(auth_mutex_);
    return auth_state_.is_valid();
}

AuthState BrokerAdapter::get_auth_state() const {
    std::shared_lock lock(auth_mutex_);
    return auth_state_;
}

bool BrokerAdapter::logout() {
    LOG_INFO("Logging out...");
    
    auto response = kite_api_->invalidate_session();
    
    std::unique_lock lock(auth_mutex_);
    auth_state_.is_authenticated = false;
    auth_state_.access_token.clear();
    
    if (response.success) {
        LOG_INFO("Logout successful");
    } else {
        LOG_WARN("Logout failed on server side: {}", response.message);
    }
    
    return response.success;
}

bool BrokerAdapter::ensure_authenticated() {
    std::shared_lock lock(auth_mutex_);
    if (!auth_state_.is_valid()) {
        LOG_ERROR("Not authenticated - API call blocked");
        return false;
    }
    return true;
}

// =============================================================================
// Orders - Core Operations
// =============================================================================

ApiResponse<std::string> BrokerAdapter::place_order(const OrderParams& params) {
    if (!ensure_authenticated()) {
        return ApiResponse<std::string>{false, "error", "auth", "Not authenticated", "", {}};
    }
    
    auto request_id = generate_request_id();
    LOG_INFO("[{}] Placing order: {} {} {} @ {}", 
             request_id, 
             to_string(params.transaction_type),
             params.quantity,
             params.tradingsymbol,
             params.price);
    
    log_request("/orders/regular", "POST", 
                fmt::format("symbol={}&qty={}&price={}", 
                           params.tradingsymbol, params.quantity, params.price));
    
    auto start = std::chrono::steady_clock::now();
    auto response = kite_api_->place_order(params);
    auto latency = std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now() - start);
    
    log_response(request_id, response.success ? 200 : 400,
                 response.data, response.success, response.message, latency);
    
    if (response.success) {
        LOG_INFO("[{}] Order placed successfully: order_id={}", request_id, response.data);
    } else {
        LOG_ERROR("[{}] Order placement failed: {}", request_id, response.message);
    }
    
    return response;
}

ApiResponse<std::string> BrokerAdapter::modify_order(const std::string& order_id,
                                                      const ModifyOrderParams& params) {
    if (!ensure_authenticated()) {
        return ApiResponse<std::string>{false, "error", "auth", "Not authenticated", "", {}};
    }
    
    auto request_id = generate_request_id();
    LOG_INFO("[{}] Modifying order: {}", request_id, order_id);
    
    log_request("/orders/regular/" + order_id, "PUT", "modification");
    
    auto start = std::chrono::steady_clock::now();
    auto response = kite_api_->modify_order(order_id, params);
    auto latency = std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now() - start);
    
    log_response(request_id, response.success ? 200 : 400,
                 response.data, response.success, response.message, latency);
    
    if (response.success) {
        LOG_INFO("[{}] Order modified successfully", request_id);
    } else {
        LOG_ERROR("[{}] Order modification failed: {}", request_id, response.message);
    }
    
    return response;
}

ApiResponse<std::string> BrokerAdapter::cancel_order(const std::string& order_id,
                                                      const std::string& variety) {
    if (!ensure_authenticated()) {
        return ApiResponse<std::string>{false, "error", "auth", "Not authenticated", "", {}};
    }
    
    auto request_id = generate_request_id();
    LOG_INFO("[{}] Cancelling order: {}", request_id, order_id);
    
    log_request("/orders/" + variety + "/" + order_id, "DELETE", "");
    
    auto start = std::chrono::steady_clock::now();
    auto response = kite_api_->cancel_order(order_id, variety);
    auto latency = std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now() - start);
    
    log_response(request_id, response.success ? 200 : 400,
                 response.data, response.success, response.message, latency);
    
    if (response.success) {
        LOG_INFO("[{}] Order cancelled successfully", request_id);
    } else {
        LOG_ERROR("[{}] Order cancellation failed: {}", request_id, response.message);
    }
    
    return response;
}

// =============================================================================
// Orders - Queries
// =============================================================================

ApiResponse<std::vector<Order>> BrokerAdapter::get_orders() {
    if (!ensure_authenticated()) {
        return ApiResponse<std::vector<Order>>{false, "error", "auth", "Not authenticated", {}, {}};
    }
    
    auto request_id = generate_request_id();
    LOG_DEBUG("[{}] Fetching all orders", request_id);
    
    log_request("/orders", "GET", "");
    
    auto start = std::chrono::steady_clock::now();
    auto response = kite_api_->get_orders();
    auto latency = std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now() - start);
    
    log_response(request_id, response.success ? 200 : 400,
                 fmt::format("orders_count={}", response.data.size()),
                 response.success, response.message, latency);
    
    return response;
}

ApiResponse<Order> BrokerAdapter::get_order(const std::string& order_id) {
    if (!ensure_authenticated()) {
        return ApiResponse<Order>{false, "error", "auth", "Not authenticated", {}, {}};
    }
    
    auto request_id = generate_request_id();
    LOG_DEBUG("[{}] Fetching order: {}", request_id, order_id);
    
    log_request("/orders/" + order_id, "GET", "");
    
    auto start = std::chrono::steady_clock::now();
    auto response = kite_api_->get_order(order_id);
    auto latency = std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now() - start);
    
    log_response(request_id, response.success ? 200 : 400,
                 fmt::format("status={}", to_string(response.data.status)),
                 response.success, response.message, latency);
    
    return response;
}

ApiResponse<std::vector<Order>> BrokerAdapter::get_order_history(const std::string& order_id) {
    if (!ensure_authenticated()) {
        return ApiResponse<std::vector<Order>>{false, "error", "auth", "Not authenticated", {}, {}};
    }
    
    return kite_api_->get_order_history(order_id);
}

ApiResponse<std::vector<Trade>> BrokerAdapter::get_trades() {
    if (!ensure_authenticated()) {
        return ApiResponse<std::vector<Trade>>{false, "error", "auth", "Not authenticated", {}, {}};
    }
    
    return kite_api_->get_trades();
}

ApiResponse<std::vector<Trade>> BrokerAdapter::get_order_trades(const std::string& order_id) {
    if (!ensure_authenticated()) {
        return ApiResponse<std::vector<Trade>>{false, "error", "auth", "Not authenticated", {}, {}};
    }
    
    return kite_api_->get_order_trades(order_id);
}

// =============================================================================
// Positions
// =============================================================================

ApiResponse<std::vector<Position>> BrokerAdapter::get_positions() {
    if (!ensure_authenticated()) {
        return ApiResponse<std::vector<Position>>{false, "error", "auth", "Not authenticated", {}, {}};
    }
    
    auto request_id = generate_request_id();
    LOG_DEBUG("[{}] Fetching positions", request_id);
    
    log_request("/portfolio/positions", "GET", "");
    
    auto start = std::chrono::steady_clock::now();
    auto response = kite_api_->get_positions();
    auto latency = std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now() - start);
    
    log_response(request_id, response.success ? 200 : 400,
                 fmt::format("positions_count={}", response.data.size()),
                 response.success, response.message, latency);
    
    return response;
}

ApiResponse<std::vector<Position>> BrokerAdapter::get_net_positions() {
    if (!ensure_authenticated()) {
        return ApiResponse<std::vector<Position>>{false, "error", "auth", "Not authenticated", {}, {}};
    }
    
    return kite_api_->get_net_positions();
}

ApiResponse<std::vector<Position>> BrokerAdapter::get_day_positions() {
    if (!ensure_authenticated()) {
        return ApiResponse<std::vector<Position>>{false, "error", "auth", "Not authenticated", {}, {}};
    }
    
    return kite_api_->get_day_positions();
}

ApiResponse<bool> BrokerAdapter::convert_position(const std::string& tradingsymbol,
                                                   Exchange exchange,
                                                   TransactionType side,
                                                   ProductType from_product,
                                                   ProductType to_product,
                                                   uint32_t quantity) {
    if (!ensure_authenticated()) {
        return ApiResponse<bool>{false, "error", "auth", "Not authenticated", false, {}};
    }
    
    LOG_INFO("Converting position: {} from {} to {}", 
             tradingsymbol, to_string(from_product), to_string(to_product));
    
    return kite_api_->convert_position(tradingsymbol, exchange, side,
                                       from_product, to_product, quantity);
}

// =============================================================================
// Margins
// =============================================================================

ApiResponse<Margins> BrokerAdapter::get_margins() {
    if (!ensure_authenticated()) {
        return ApiResponse<Margins>{false, "error", "auth", "Not authenticated", {}, {}};
    }
    
    auto request_id = generate_request_id();
    LOG_DEBUG("[{}] Fetching margins", request_id);
    
    log_request("/user/margins", "GET", "");
    
    auto start = std::chrono::steady_clock::now();
    auto response = kite_api_->get_margins();
    auto latency = std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now() - start);
    
    log_response(request_id, response.success ? 200 : 400,
                 fmt::format("equity_available={:.2f}", response.data.equity.total_available()),
                 response.success, response.message, latency);
    
    return response;
}

ApiResponse<Margin> BrokerAdapter::get_segment_margin(const std::string& segment) {
    if (!ensure_authenticated()) {
        return ApiResponse<Margin>{false, "error", "auth", "Not authenticated", {}, {}};
    }
    
    return kite_api_->get_margins(segment);
}

// =============================================================================
// Holdings
// =============================================================================

ApiResponse<std::vector<Holding>> BrokerAdapter::get_holdings() {
    if (!ensure_authenticated()) {
        return ApiResponse<std::vector<Holding>>{false, "error", "auth", "Not authenticated", {}, {}};
    }
    
    return kite_api_->get_holdings();
}

// =============================================================================
// Profile
// =============================================================================

ApiResponse<UserProfile> BrokerAdapter::get_profile() {
    if (!ensure_authenticated()) {
        return ApiResponse<UserProfile>{false, "error", "auth", "Not authenticated", {}, {}};
    }
    
    return kite_api_->get_profile();
}

// =============================================================================
// Market Data
// =============================================================================

ApiResponse<std::vector<Quote>> BrokerAdapter::get_quote(
    const std::vector<std::string>& instruments) {
    if (!ensure_authenticated()) {
        return ApiResponse<std::vector<Quote>>{false, "error", "auth", "Not authenticated", {}, {}};
    }
    
    return kite_api_->get_quote(instruments);
}

ApiResponse<std::unordered_map<std::string, LTP>> BrokerAdapter::get_ltp(
    const std::vector<std::string>& instruments) {
    if (!ensure_authenticated()) {
        return ApiResponse<std::unordered_map<std::string, LTP>>{
            false, "error", "auth", "Not authenticated", {}, {}};
    }
    
    return kite_api_->get_ltp(instruments);
}

// =============================================================================
// Instruments
// =============================================================================

std::optional<Instrument> BrokerAdapter::get_instrument(uint32_t token) const {
    return kite_api_->get_instrument_by_token(token);
}

std::optional<Instrument> BrokerAdapter::get_instrument(const std::string& symbol) const {
    return kite_api_->get_instrument_by_symbol(symbol);
}

void BrokerAdapter::refresh_instruments() {
    LOG_INFO("Refreshing instrument cache...");
    kite_api_->refresh_instruments();
}

// =============================================================================
// Logging & Monitoring
// =============================================================================

void BrokerAdapter::set_request_log_callback(RequestLogCallback callback) {
    std::lock_guard lock(log_mutex_);
    request_log_callback_ = std::move(callback);
}

void BrokerAdapter::set_response_log_callback(ResponseLogCallback callback) {
    std::lock_guard lock(log_mutex_);
    response_log_callback_ = std::move(callback);
}

const KiteApi::Stats& BrokerAdapter::get_stats() const {
    return kite_api_->get_stats();
}

void BrokerAdapter::reset_stats() {
    kite_api_->reset_stats();
}

RateLimitInfo BrokerAdapter::get_rate_limit_info() const {
    return kite_api_->get_rate_limit_info();
}

bool BrokerAdapter::is_healthy() const {
    // Check authentication
    if (!is_authenticated()) {
        return false;
    }
    
    // Check rate limits not exceeded
    auto rate_info = get_rate_limit_info();
    if (rate_info.requests_this_minute > rate_info.requests_per_minute * 0.9) {
        return false;  // Near rate limit
    }
    
    return true;
}

// =============================================================================
// Internal Helpers
// =============================================================================

void BrokerAdapter::log_request(const std::string& endpoint, 
                                 const std::string& method,
                                 const std::string& body) {
    if (!config_.log_requests) return;
    
    std::lock_guard lock(log_mutex_);
    if (request_log_callback_) {
        RequestLog log;
        log.request_id = generate_request_id();
        log.endpoint = endpoint;
        log.method = method;
        log.request_body = config_.log_sensitive_data ? body : "[REDACTED]";
        log.timestamp = std::chrono::system_clock::now();
        request_log_callback_(log);
    }
}

void BrokerAdapter::log_response(const std::string& request_id,
                                  int status_code,
                                  const std::string& body,
                                  bool success,
                                  const std::string& error,
                                  std::chrono::microseconds latency) {
    if (!config_.log_responses) return;
    
    std::lock_guard lock(log_mutex_);
    if (response_log_callback_) {
        ResponseLog log;
        log.request_id = request_id;
        log.status_code = status_code;
        log.response_body = config_.log_sensitive_data ? body : "[REDACTED]";
        log.success = success;
        log.error_message = error;
        log.latency = latency;
        log.timestamp = std::chrono::system_clock::now();
        response_log_callback_(log);
    }
}

std::string BrokerAdapter::generate_request_id() const {
    static std::atomic<uint64_t> counter{0};
    auto now = std::chrono::system_clock::now();
    auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(
        now.time_since_epoch()).count();
    
    std::stringstream ss;
    ss << std::hex << (ms & 0xFFFFFFFF) << "-" << (++counter);
    return ss.str();
}

// =============================================================================
// Factory Functions
// =============================================================================

std::unique_ptr<BrokerAdapter> create_broker_adapter(const std::string& config_path) {
    BrokerAdapterConfig config;
    
    // Load services_config.yaml for service settings
    std::string services_path = config_path.empty() ? "config/services_config.yaml" : config_path;
    if (std::filesystem::exists(services_path)) {
        try {
            YAML::Node yaml = YAML::LoadFile(services_path);
            
            if (yaml["services"] && yaml["services"]["broker_adapter"]) {
                auto svc = yaml["services"]["broker_adapter"];
                if (svc["host"]) config.host = svc["host"].as<std::string>();
                if (svc["port"]) config.port = svc["port"].as<int>();
                if (svc["worker_threads"]) config.worker_threads = svc["worker_threads"].as<int>();
            }
            
            // Rate limits
            if (yaml["rate_limits"] && yaml["rate_limits"]["broker"]) {
                auto rl = yaml["rate_limits"]["broker"];
                if (rl["requests_per_second"]) 
                    config.requests_per_second = rl["requests_per_second"].as<int>();
                if (rl["requests_per_minute"]) 
                    config.requests_per_minute = rl["requests_per_minute"].as<int>();
            }
            
        } catch (const std::exception& e) {
            LOG_WARN("Failed to load services config: {}", e.what());
        }
    }
    
    // Load credentials from credentials.yaml
    std::string creds_path = "config/credentials.yaml";
    if (std::filesystem::exists(creds_path)) {
        try {
            YAML::Node yaml = YAML::LoadFile(creds_path);
            
            if (yaml["zerodha"]) {
                auto z = yaml["zerodha"];
                if (z["api_key"]) config.api_key = z["api_key"].as<std::string>();
                if (z["api_secret"]) config.api_secret = z["api_secret"].as<std::string>();
                if (z["access_token"]) config.access_token = z["access_token"].as<std::string>();
                if (z["user_id"]) config.user_id = z["user_id"].as<std::string>();
            }
            
        } catch (const std::exception& e) {
            LOG_WARN("Failed to load credentials: {}", e.what());
        }
    }
    
    // Override with environment variables
    if (const char* val = std::getenv("KITE_API_KEY")) config.api_key = val;
    if (const char* val = std::getenv("KITE_API_SECRET")) config.api_secret = val;
    if (const char* val = std::getenv("KITE_ACCESS_TOKEN")) config.access_token = val;
    if (const char* val = std::getenv("KITE_USER_ID")) config.user_id = val;
    if (const char* val = std::getenv("BROKER_HOST")) config.host = val;
    if (const char* val = std::getenv("BROKER_PORT")) config.port = std::stoi(val);
    
    return std::make_unique<BrokerAdapter>(config);
}

std::unique_ptr<BrokerAdapter> create_broker_adapter_from_env() {
    return create_broker_adapter("");
}

} // namespace mft::broker

