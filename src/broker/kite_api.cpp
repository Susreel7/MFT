// =============================================================================
// MFT Trading System - Kite Connect API Implementation
// =============================================================================
// High-performance, thread-safe REST API client for Zerodha Kite Connect
// =============================================================================

#include "kite_api.h"

#include <httplib.h>
#include <nlohmann/json.hpp>
#include <spdlog/spdlog.h>
#include <openssl/sha.h>

#include <sstream>
#include <iomanip>
#include <fstream>
#include <thread>
#include <chrono>
#include <algorithm>
#include <cstring>

namespace mft::broker {

using json = nlohmann::json;
using namespace std::chrono;

// =============================================================================
// IMPLEMENTATION CLASS
// =============================================================================

class KiteApi::Impl {
public:
    explicit Impl(const KiteConfig& config)
        : config_(config)
        , http_client_(std::make_unique<httplib::Client>(config.base_url))
    {
        // Configure HTTP client
        http_client_->set_connection_timeout(config.connection_timeout_ms / 1000,
                                             (config.connection_timeout_ms % 1000) * 1000);
        http_client_->set_read_timeout(config.request_timeout_ms / 1000,
                                       (config.request_timeout_ms % 1000) * 1000);
        http_client_->set_write_timeout(config.request_timeout_ms / 1000,
                                        (config.request_timeout_ms % 1000) * 1000);
        
        // Enable keep-alive for connection reuse
        http_client_->set_keep_alive(true);
        
        spdlog::info("[KiteApi] Initialized with API key: {}***", 
                     config.api_key.substr(0, 8));
    }
    
    ~Impl() = default;
    
    // =========================================================================
    // HTTP HELPERS
    // =========================================================================
    
    httplib::Headers get_auth_headers() const {
        std::shared_lock lock(token_mutex_);
        return {
            {"X-Kite-Version", "3"},
            {"Authorization", "token " + config_.api_key + ":" + config_.access_token}
        };
    }
    
    // Rate limiting with token bucket algorithm
    void wait_for_rate_limit() {
        std::unique_lock lock(rate_limit_mutex_);
        
        auto now = steady_clock::now();
        auto elapsed_since_last = duration_cast<milliseconds>(now - last_request_time_);
        
        // Reset per-second counter if a second has passed
        if (elapsed_since_last >= seconds(1)) {
            requests_this_second_ = 0;
        }
        
        // Reset per-minute counter if a minute has passed
        auto elapsed_since_minute = duration_cast<seconds>(now - minute_start_);
        if (elapsed_since_minute >= seconds(60)) {
            requests_this_minute_ = 0;
            minute_start_ = now;
        }
        
        // Wait if we've hit the per-second limit
        if (requests_this_second_ >= config_.max_requests_per_second) {
            auto wait_time = seconds(1) - elapsed_since_last;
            if (wait_time > milliseconds(0)) {
                lock.unlock();
                std::this_thread::sleep_for(wait_time);
                lock.lock();
                requests_this_second_ = 0;
            }
        }
        
        // Wait if we've hit the per-minute limit
        if (requests_this_minute_ >= config_.max_requests_per_minute) {
            auto wait_time = seconds(60) - elapsed_since_minute;
            if (wait_time > milliseconds(0)) {
                spdlog::warn("[KiteApi] Rate limit reached, waiting {} seconds", 
                            duration_cast<seconds>(wait_time).count());
                stats_.rate_limited_requests++;
                lock.unlock();
                std::this_thread::sleep_for(wait_time);
                lock.lock();
                requests_this_minute_ = 0;
                minute_start_ = steady_clock::now();
            }
        }
        
        requests_this_second_++;
        requests_this_minute_++;
        last_request_time_ = steady_clock::now();
    }
    
    // Execute HTTP request with retries and error handling
    template<typename Func>
    auto execute_with_retry(const std::string& method, const std::string& path, 
                           Func&& request_func) 
        -> decltype(request_func())
    {
        auto start_time = high_resolution_clock::now();
        
        for (uint32_t attempt = 0; attempt <= config_.max_retries; ++attempt) {
            // Rate limiting
            wait_for_rate_limit();
            
            stats_.total_requests++;
            
            if (config_.enable_request_logging) {
                spdlog::debug("[KiteApi] {} {} (attempt {})", method, path, attempt + 1);
            }
            
            try {
                auto result = request_func();
                
                auto end_time = high_resolution_clock::now();
                auto latency = duration_cast<microseconds>(end_time - start_time);
                
                // Update stats
                stats_.total_latency_us += latency.count();
                stats_.min_latency_us.store(
                    std::min(stats_.min_latency_us.load(), 
                            static_cast<uint64_t>(latency.count())));
                stats_.max_latency_us.store(
                    std::max(stats_.max_latency_us.load(), 
                            static_cast<uint64_t>(latency.count())));
                
                if (result) {
                    if (result->status >= 200 && result->status < 300) {
                        stats_.successful_requests++;
                        return result;
                    }
                    
                    // Handle specific HTTP errors
                    auto error_body = result->body;
                    std::string error_type = "GeneralException";
                    std::string error_message = "Request failed";
                    
                    try {
                        auto error_json = json::parse(error_body);
                        if (error_json.contains("error_type")) {
                            error_type = error_json["error_type"].get<std::string>();
                        }
                        if (error_json.contains("message")) {
                            error_message = error_json["message"].get<std::string>();
                        }
                    } catch (...) {
                        error_message = error_body;
                    }
                    
                    // Check if we should retry
                    if (result->status == 429) {  // Rate limited
                        uint32_t delay = config_.retry_delay_ms * 
                                        std::pow(config_.retry_backoff_multiplier, attempt);
                        spdlog::warn("[KiteApi] Rate limited, retrying in {}ms", delay);
                        std::this_thread::sleep_for(milliseconds(delay));
                        continue;
                    }
                    
                    if (result->status >= 500 && attempt < config_.max_retries) {
                        uint32_t delay = config_.retry_delay_ms * 
                                        std::pow(config_.retry_backoff_multiplier, attempt);
                        spdlog::warn("[KiteApi] Server error {}, retrying in {}ms", 
                                    result->status, delay);
                        std::this_thread::sleep_for(milliseconds(delay));
                        continue;
                    }
                    
                    stats_.failed_requests++;
                    spdlog::error("[KiteApi] {} {} failed: {} - {}", 
                                 method, path, error_type, error_message);
                    throw_kite_exception(error_type, error_message, result->status);
                }
                
                // Connection error - retry
                if (attempt < config_.max_retries) {
                    uint32_t delay = config_.retry_delay_ms * 
                                    std::pow(config_.retry_backoff_multiplier, attempt);
                    spdlog::warn("[KiteApi] Connection failed, retrying in {}ms", delay);
                    std::this_thread::sleep_for(milliseconds(delay));
                    continue;
                }
                
                stats_.failed_requests++;
                throw ConnectionException("Failed to connect to Kite API after " +
                                         std::to_string(config_.max_retries) + " retries");
            }
            catch (const KiteException&) {
                throw;
            }
            catch (const std::exception& e) {
                if (attempt < config_.max_retries) {
                    uint32_t delay = config_.retry_delay_ms * 
                                    std::pow(config_.retry_backoff_multiplier, attempt);
                    spdlog::warn("[KiteApi] Error: {}, retrying in {}ms", e.what(), delay);
                    std::this_thread::sleep_for(milliseconds(delay));
                    continue;
                }
                stats_.failed_requests++;
                throw NetworkException(std::string("Request failed: ") + e.what());
            }
        }
        
        stats_.failed_requests++;
        throw NetworkException("Request failed after all retries");
    }
    
    // Parse JSON response
    template<typename T>
    ApiResponse<T> parse_response(const httplib::Result& result,
                                  std::function<T(const json&)> parser) {
        ApiResponse<T> response;
        
        if (!result) {
            response.success = false;
            response.message = "Connection failed";
            return response;
        }
        
        response.status = std::to_string(result->status);
        
        if (result->status >= 200 && result->status < 300) {
            try {
                auto j = json::parse(result->body);
                
                if (j.contains("status") && j["status"] == "success") {
                    response.success = true;
                    if (j.contains("data")) {
                        response.data = parser(j["data"]);
                    }
                } else if (j.contains("status") && j["status"] == "error") {
                    response.success = false;
                    response.error_type = j.value("error_type", "");
                    response.message = j.value("message", "Unknown error");
                } else {
                    // Some endpoints return data directly
                    response.success = true;
                    response.data = parser(j);
                }
            }
            catch (const json::exception& e) {
                response.success = false;
                response.message = std::string("JSON parse error: ") + e.what();
            }
        } else {
            response.success = false;
            try {
                auto j = json::parse(result->body);
                response.error_type = j.value("error_type", "");
                response.message = j.value("message", "Request failed");
            } catch (...) {
                response.message = result->body;
            }
        }
        
        return response;
    }
    
    // URL encode helper
    static std::string url_encode(const std::string& value) {
        std::ostringstream escaped;
        escaped.fill('0');
        escaped << std::hex;
        
        for (char c : value) {
            if (isalnum(c) || c == '-' || c == '_' || c == '.' || c == '~') {
                escaped << c;
            } else {
                escaped << std::uppercase;
                escaped << '%' << std::setw(2) << int((unsigned char)c);
                escaped << std::nouppercase;
            }
        }
        
        return escaped.str();
    }
    
    // SHA256 hash helper
    static std::string sha256(const std::string& input) {
        unsigned char hash[SHA256_DIGEST_LENGTH];
        SHA256(reinterpret_cast<const unsigned char*>(input.c_str()), 
               input.length(), hash);
        
        std::stringstream ss;
        for (int i = 0; i < SHA256_DIGEST_LENGTH; i++) {
            ss << std::hex << std::setw(2) << std::setfill('0') << (int)hash[i];
        }
        return ss.str();
    }
    
    // =========================================================================
    // AUTHENTICATION
    // =========================================================================
    
    std::string get_login_url() const {
        return config_.login_url + "?api_key=" + config_.api_key + "&v=3";
    }
    
    ApiResponse<Session> generate_session(const std::string& request_token) {
        // Generate checksum: SHA256(api_key + request_token + api_secret)
        std::string checksum = sha256(config_.api_key + request_token + config_.api_secret);
        
        httplib::Params params = {
            {"api_key", config_.api_key},
            {"request_token", request_token},
            {"checksum", checksum}
        };
        
        auto result = execute_with_retry("POST", "/session/token", [&]() {
            return http_client_->Post("/session/token", 
                                      {{"X-Kite-Version", "3"}},
                                      params);
        });
        
        return parse_response<Session>(result, [this](const json& data) {
            Session session;
            session.user_id = data.value("user_id", "");
            session.access_token = data.value("access_token", "");
            session.public_token = data.value("public_token", "");
            session.refresh_token = data.value("refresh_token", "");
            session.login_time = data.value("login_time", "");
            
            // Update internal token
            {
                std::unique_lock lock(token_mutex_);
                config_.access_token = session.access_token;
                config_.user_id = session.user_id;
            }
            
            spdlog::info("[KiteApi] Session generated for user: {}", session.user_id);
            
            // Call refresh callback if set
            if (token_refresh_callback_) {
                token_refresh_callback_(session);
            }
            
            return session;
        });
    }
    
    void set_access_token(const std::string& access_token) {
        std::unique_lock lock(token_mutex_);
        config_.access_token = access_token;
        spdlog::info("[KiteApi] Access token updated");
    }
    
    ApiResponse<bool> invalidate_session() {
        auto result = execute_with_retry("DELETE", "/session/token", [&]() {
            return http_client_->Delete("/session/token", get_auth_headers());
        });
        
        auto response = parse_response<bool>(result, [](const json&) { return true; });
        
        if (response.success) {
            std::unique_lock lock(token_mutex_);
            config_.access_token.clear();
            spdlog::info("[KiteApi] Session invalidated");
        }
        
        return response;
    }
    
    bool is_session_valid() const {
        std::shared_lock lock(token_mutex_);
        return !config_.access_token.empty();
    }
    
    // =========================================================================
    // USER PROFILE & MARGINS
    // =========================================================================
    
    ApiResponse<UserProfile> get_profile() {
        auto result = execute_with_retry("GET", "/user/profile", [&]() {
            return http_client_->Get("/user/profile", get_auth_headers());
        });
        
        return parse_response<UserProfile>(result, [](const json& data) {
            UserProfile profile;
            profile.user_id = data.value("user_id", "");
            profile.user_name = data.value("user_name", "");
            profile.user_shortname = data.value("user_shortname", "");
            profile.email = data.value("email", "");
            profile.user_type = data.value("user_type", "");
            profile.broker = data.value("broker", "");
            
            if (data.contains("exchanges") && data["exchanges"].is_array()) {
                for (const auto& ex : data["exchanges"]) {
                    profile.exchanges.push_back(ex.get<std::string>());
                }
            }
            
            if (data.contains("products") && data["products"].is_array()) {
                for (const auto& p : data["products"]) {
                    profile.products.push_back(p.get<std::string>());
                }
            }
            
            if (data.contains("order_types") && data["order_types"].is_array()) {
                for (const auto& ot : data["order_types"]) {
                    profile.order_types.push_back(ot.get<std::string>());
                }
            }
            
            return profile;
        });
    }
    
    ApiResponse<Margins> get_margins() {
        auto result = execute_with_retry("GET", "/user/margins", [&]() {
            return http_client_->Get("/user/margins", get_auth_headers());
        });
        
        return parse_response<Margins>(result, [](const json& data) {
            Margins margins;
            
            auto parse_margin = [](const json& m) {
                Margin margin;
                if (m.contains("available")) {
                    const auto& avail = m["available"];
                    margin.available_cash = avail.value("cash", 0.0);
                    margin.available_collateral = avail.value("collateral", 0.0);
                    margin.available_intraday = avail.value("intraday_payin", 0.0);
                    margin.available_live_balance = avail.value("live_balance", 0.0);
                }
                if (m.contains("utilised")) {
                    const auto& util = m["utilised"];
                    margin.utilised_debits = util.value("debits", 0.0);
                    margin.utilised_exposure = util.value("exposure", 0.0);
                    margin.utilised_m2m = util.value("m2m_unrealised", 0.0) + 
                                         util.value("m2m_realised", 0.0);
                    margin.utilised_option_premium = util.value("option_premium", 0.0);
                    margin.utilised_payout = util.value("payout", 0.0);
                    margin.utilised_span = util.value("span", 0.0);
                    margin.utilised_holding_sales = util.value("holding_sales", 0.0);
                    margin.utilised_turnover = util.value("turnover", 0.0);
                }
                margin.net = m.value("net", 0.0);
                return margin;
            };
            
            if (data.contains("equity")) {
                margins.equity = parse_margin(data["equity"]);
            }
            if (data.contains("commodity")) {
                margins.commodity = parse_margin(data["commodity"]);
            }
            
            return margins;
        });
    }
    
    // =========================================================================
    // INSTRUMENTS
    // =========================================================================
    
    ApiResponse<std::vector<Instrument>> get_instruments() {
        // Use a separate client for the instruments endpoint (large download)
        httplib::Client instruments_client("https://api.kite.trade");
        instruments_client.set_read_timeout(120, 0);  // 2 minute timeout for large file
        
        auto result = instruments_client.Get("/instruments", get_auth_headers());
        
        ApiResponse<std::vector<Instrument>> response;
        
        if (!result || result->status != 200) {
            response.success = false;
            response.message = "Failed to download instruments";
            return response;
        }
        
        response.success = true;
        
        // Parse CSV
        std::istringstream stream(result->body);
        std::string line;
        
        // Skip header
        std::getline(stream, line);
        
        while (std::getline(stream, line)) {
            if (line.empty()) continue;
            
            try {
                Instrument inst = parse_instrument_csv(line);
                response.data.push_back(inst);
                
                // Update cache
                std::unique_lock lock(instrument_cache_mutex_);
                instrument_by_token_[inst.instrument_token] = inst;
                symbol_to_token_[inst.tradingsymbol] = inst.instrument_token;
            }
            catch (const std::exception& e) {
                spdlog::warn("[KiteApi] Failed to parse instrument line: {}", e.what());
            }
        }
        
        spdlog::info("[KiteApi] Loaded {} instruments", response.data.size());
        
        return response;
    }
    
    Instrument parse_instrument_csv(const std::string& line) {
        Instrument inst;
        std::vector<std::string> fields;
        
        // Parse CSV line (handle quoted fields)
        std::istringstream ss(line);
        std::string field;
        bool in_quotes = false;
        std::string current_field;
        
        for (char c : line) {
            if (c == '"') {
                in_quotes = !in_quotes;
            } else if (c == ',' && !in_quotes) {
                fields.push_back(current_field);
                current_field.clear();
            } else {
                current_field += c;
            }
        }
        fields.push_back(current_field);
        
        if (fields.size() >= 12) {
            inst.instrument_token = std::stoul(fields[0]);
            inst.exchange_token = std::stoul(fields[1]);
            inst.tradingsymbol = fields[2];
            inst.name = fields[3];
            inst.last_price = fields[4].empty() ? 0.0 : std::stod(fields[4]);
            inst.expiry = fields[5];
            inst.strike = fields[6].empty() ? 0.0 : std::stod(fields[6]);
            inst.tick_size = fields[7].empty() ? 0.05 : std::stod(fields[7]);
            inst.lot_size = fields[8].empty() ? 1 : std::stoul(fields[8]);
            inst.instrument_type = parse_instrument_type(fields[9]);
            // fields[10] is segment
            inst.exchange = parse_exchange(fields[11]);
        }
        
        return inst;
    }
    
    std::optional<Instrument> get_instrument_by_token(uint32_t token) const {
        std::shared_lock lock(instrument_cache_mutex_);
        auto it = instrument_by_token_.find(token);
        if (it != instrument_by_token_.end()) {
            return it->second;
        }
        return std::nullopt;
    }
    
    std::optional<Instrument> get_instrument_by_symbol(const std::string& symbol) const {
        std::shared_lock lock(instrument_cache_mutex_);
        auto it = symbol_to_token_.find(symbol);
        if (it != symbol_to_token_.end()) {
            auto inst_it = instrument_by_token_.find(it->second);
            if (inst_it != instrument_by_token_.end()) {
                return inst_it->second;
            }
        }
        return std::nullopt;
    }
    
    // =========================================================================
    // MARKET DATA - QUOTES
    // =========================================================================
    
    ApiResponse<std::vector<Quote>> get_quote(const std::vector<std::string>& instruments) {
        // Build query string
        std::string query = "?";
        for (size_t i = 0; i < instruments.size(); ++i) {
            if (i > 0) query += "&";
            query += "i=" + url_encode(instruments[i]);
        }
        
        auto result = execute_with_retry("GET", "/quote" + query, [&]() {
            return http_client_->Get(("/quote" + query).c_str(), get_auth_headers());
        });
        
        return parse_response<std::vector<Quote>>(result, [](const json& data) {
            std::vector<Quote> quotes;
            
            for (auto& [key, value] : data.items()) {
                Quote q;
                q.instrument_token = value.value("instrument_token", 0u);
                q.tradingsymbol = key;
                q.last_price = value.value("last_price", 0.0);
                q.last_quantity = value.value("last_quantity", 0.0);
                q.average_price = value.value("average_price", 0.0);
                q.volume = value.value("volume", 0ull);
                q.buy_quantity = value.value("buy_quantity", 0ull);
                q.sell_quantity = value.value("sell_quantity", 0ull);
                q.oi = value.value("oi", 0ull);
                q.oi_day_high = value.value("oi_day_high", 0ull);
                q.oi_day_low = value.value("oi_day_low", 0ull);
                q.change = value.value("net_change", 0.0);
                
                if (value.contains("ohlc")) {
                    q.ohlc.open = value["ohlc"].value("open", 0.0);
                    q.ohlc.high = value["ohlc"].value("high", 0.0);
                    q.ohlc.low = value["ohlc"].value("low", 0.0);
                    q.ohlc.close = value["ohlc"].value("close", 0.0);
                }
                
                // Parse depth
                if (value.contains("depth")) {
                    if (value["depth"].contains("buy")) {
                        size_t i = 0;
                        for (const auto& d : value["depth"]["buy"]) {
                            if (i >= 5) break;
                            q.buy_depth[i].price = d.value("price", 0.0);
                            q.buy_depth[i].quantity = d.value("quantity", 0u);
                            q.buy_depth[i].orders = d.value("orders", 0u);
                            i++;
                        }
                    }
                    if (value["depth"].contains("sell")) {
                        size_t i = 0;
                        for (const auto& d : value["depth"]["sell"]) {
                            if (i >= 5) break;
                            q.sell_depth[i].price = d.value("price", 0.0);
                            q.sell_depth[i].quantity = d.value("quantity", 0u);
                            q.sell_depth[i].orders = d.value("orders", 0u);
                            i++;
                        }
                    }
                }
                
                quotes.push_back(std::move(q));
            }
            
            return quotes;
        });
    }
    
    ApiResponse<std::unordered_map<std::string, LTP>> get_ltp(
        const std::vector<std::string>& instruments) 
    {
        std::string query = "?";
        for (size_t i = 0; i < instruments.size(); ++i) {
            if (i > 0) query += "&";
            query += "i=" + url_encode(instruments[i]);
        }
        
        auto result = execute_with_retry("GET", "/quote/ltp" + query, [&]() {
            return http_client_->Get(("/quote/ltp" + query).c_str(), get_auth_headers());
        });
        
        return parse_response<std::unordered_map<std::string, LTP>>(result, 
            [](const json& data) {
                std::unordered_map<std::string, LTP> ltps;
                
                for (auto& [key, value] : data.items()) {
                    LTP ltp;
                    ltp.instrument_token = value.value("instrument_token", 0u);
                    ltp.last_price = value.value("last_price", 0.0);
                    ltps[key] = ltp;
                }
                
                return ltps;
            });
    }
    
    // =========================================================================
    // ORDERS
    // =========================================================================
    
    ApiResponse<std::string> place_order(const OrderParams& params) {
        httplib::Params form_params = {
            {"tradingsymbol", params.tradingsymbol},
            {"exchange", to_string(params.exchange)},
            {"transaction_type", to_string(params.transaction_type)},
            {"order_type", to_string(params.order_type)},
            {"product", to_string(params.product)},
            {"validity", to_string(params.validity)},
            {"quantity", std::to_string(params.quantity)}
        };
        
        if (params.price > 0) {
            form_params.emplace("price", std::to_string(params.price));
        }
        
        if (params.trigger_price > 0) {
            form_params.emplace("trigger_price", std::to_string(params.trigger_price));
        }
        
        if (params.disclosed_quantity > 0) {
            form_params.emplace("disclosed_quantity", 
                               std::to_string(params.disclosed_quantity));
        }
        
        if (!params.tag.empty()) {
            form_params.emplace("tag", params.tag.substr(0, 20));  // Max 20 chars
        }
        
        std::string variety = params.is_amo ? "amo" : "regular";
        std::string path = "/orders/" + variety;
        
        auto result = execute_with_retry("POST", path, [&]() {
            return http_client_->Post(path.c_str(), get_auth_headers(), form_params);
        });
        
        auto response = parse_response<std::string>(result, [](const json& data) {
            return data.value("order_id", "");
        });
        
        if (response.success) {
            stats_.orders_placed++;
            spdlog::info("[KiteApi] Order placed: {} {} {} {} @ {}", 
                        response.data,
                        to_string(params.transaction_type),
                        params.quantity,
                        params.tradingsymbol,
                        params.price);
        }
        
        return response;
    }
    
    ApiResponse<std::string> modify_order(const std::string& order_id,
                                          const ModifyOrderParams& params) {
        httplib::Params form_params;
        
        if (params.order_type) {
            form_params.emplace("order_type", to_string(*params.order_type));
        }
        if (params.quantity) {
            form_params.emplace("quantity", std::to_string(*params.quantity));
        }
        if (params.price) {
            form_params.emplace("price", std::to_string(*params.price));
        }
        if (params.trigger_price) {
            form_params.emplace("trigger_price", std::to_string(*params.trigger_price));
        }
        if (params.disclosed_quantity) {
            form_params.emplace("disclosed_quantity", 
                               std::to_string(*params.disclosed_quantity));
        }
        if (params.validity) {
            form_params.emplace("validity", to_string(*params.validity));
        }
        
        std::string path = "/orders/regular/" + order_id;
        
        auto result = execute_with_retry("PUT", path, [&]() {
            return http_client_->Put(path.c_str(), get_auth_headers(), form_params);
        });
        
        auto response = parse_response<std::string>(result, [](const json& data) {
            return data.value("order_id", "");
        });
        
        if (response.success) {
            stats_.orders_modified++;
            spdlog::info("[KiteApi] Order modified: {}", order_id);
        }
        
        return response;
    }
    
    ApiResponse<std::string> cancel_order(const std::string& order_id,
                                          const std::string& variety) {
        std::string path = "/orders/" + variety + "/" + order_id;
        
        auto result = execute_with_retry("DELETE", path, [&]() {
            return http_client_->Delete(path.c_str(), get_auth_headers());
        });
        
        auto response = parse_response<std::string>(result, [](const json& data) {
            return data.value("order_id", "");
        });
        
        if (response.success) {
            stats_.orders_cancelled++;
            spdlog::info("[KiteApi] Order cancelled: {}", order_id);
        }
        
        return response;
    }
    
    ApiResponse<std::vector<Order>> get_orders() {
        auto result = execute_with_retry("GET", "/orders", [&]() {
            return http_client_->Get("/orders", get_auth_headers());
        });
        
        return parse_response<std::vector<Order>>(result, [](const json& data) {
            std::vector<Order> orders;
            
            for (const auto& o : data) {
                Order order;
                order.order_id = o.value("order_id", "");
                order.exchange_order_id = o.value("exchange_order_id", "");
                order.parent_order_id = o.value("parent_order_id", "");
                order.tradingsymbol = o.value("tradingsymbol", "");
                order.exchange = parse_exchange(o.value("exchange", ""));
                order.status = parse_order_status(o.value("status", ""));
                order.quantity = o.value("quantity", 0u);
                order.filled_quantity = o.value("filled_quantity", 0u);
                order.pending_quantity = o.value("pending_quantity", 0u);
                order.cancelled_quantity = o.value("cancelled_quantity", 0u);
                order.price = o.value("price", 0.0);
                order.trigger_price = o.value("trigger_price", 0.0);
                order.average_price = o.value("average_price", 0.0);
                order.disclosed_quantity = o.value("disclosed_quantity", 0u);
                order.status_message = o.value("status_message", "");
                order.tag = o.value("tag", "");
                
                // Parse transaction type
                std::string txn = o.value("transaction_type", "BUY");
                order.transaction_type = (txn == "SELL") ? TransactionType::SELL 
                                                         : TransactionType::BUY;
                
                // Parse order type
                std::string ot = o.value("order_type", "LIMIT");
                if (ot == "MARKET") order.order_type = OrderType::MARKET;
                else if (ot == "SL") order.order_type = OrderType::SL;
                else if (ot == "SL-M") order.order_type = OrderType::SL_M;
                else order.order_type = OrderType::LIMIT;
                
                // Parse product
                std::string prod = o.value("product", "NRML");
                if (prod == "CNC") order.product = ProductType::CNC;
                else if (prod == "MIS") order.product = ProductType::MIS;
                else order.product = ProductType::NRML;
                
                orders.push_back(std::move(order));
            }
            
            return orders;
        });
    }
    
    ApiResponse<std::vector<Order>> get_order_history(const std::string& order_id) {
        std::string path = "/orders/" + order_id;
        
        auto result = execute_with_retry("GET", path, [&]() {
            return http_client_->Get(path.c_str(), get_auth_headers());
        });
        
        return parse_response<std::vector<Order>>(result, [](const json& data) {
            std::vector<Order> orders;
            // Similar parsing as get_orders()
            for (const auto& o : data) {
                Order order;
                order.order_id = o.value("order_id", "");
                order.exchange_order_id = o.value("exchange_order_id", "");
                order.tradingsymbol = o.value("tradingsymbol", "");
                order.status = parse_order_status(o.value("status", ""));
                order.quantity = o.value("quantity", 0u);
                order.filled_quantity = o.value("filled_quantity", 0u);
                order.price = o.value("price", 0.0);
                order.average_price = o.value("average_price", 0.0);
                order.status_message = o.value("status_message", "");
                orders.push_back(std::move(order));
            }
            return orders;
        });
    }
    
    // =========================================================================
    // POSITIONS & HOLDINGS
    // =========================================================================
    
    ApiResponse<std::vector<Position>> get_positions() {
        auto result = execute_with_retry("GET", "/portfolio/positions", [&]() {
            return http_client_->Get("/portfolio/positions", get_auth_headers());
        });
        
        return parse_response<std::vector<Position>>(result, [](const json& data) {
            std::vector<Position> positions;
            
            auto parse_positions = [](const json& arr, std::vector<Position>& out) {
                for (const auto& p : arr) {
                    Position pos;
                    pos.tradingsymbol = p.value("tradingsymbol", "");
                    pos.exchange = parse_exchange(p.value("exchange", ""));
                    pos.quantity = p.value("quantity", 0);
                    pos.overnight_quantity = p.value("overnight_quantity", 0);
                    pos.day_buy_quantity = p.value("day_buy_quantity", 0);
                    pos.day_sell_quantity = p.value("day_sell_quantity", 0);
                    pos.buy_price = p.value("buy_price", 0.0);
                    pos.sell_price = p.value("sell_price", 0.0);
                    pos.average_price = p.value("average_price", 0.0);
                    pos.last_price = p.value("last_price", 0.0);
                    pos.pnl = p.value("pnl", 0.0);
                    pos.unrealized_pnl = p.value("unrealised", 0.0);
                    pos.m2m = p.value("m2m", 0.0);
                    pos.multiplier = p.value("multiplier", 1.0);
                    pos.close_price = p.value("close_price", 0.0);
                    pos.value = p.value("value", 0.0);
                    pos.instrument_token = p.value("instrument_token", 0u);
                    
                    std::string prod = p.value("product", "NRML");
                    if (prod == "CNC") pos.product = ProductType::CNC;
                    else if (prod == "MIS") pos.product = ProductType::MIS;
                    else pos.product = ProductType::NRML;
                    
                    out.push_back(std::move(pos));
                }
            };
            
            if (data.contains("day") && data["day"].is_array()) {
                parse_positions(data["day"], positions);
            }
            if (data.contains("net") && data["net"].is_array()) {
                parse_positions(data["net"], positions);
            }
            
            return positions;
        });
    }
    
    ApiResponse<std::vector<Holding>> get_holdings() {
        auto result = execute_with_retry("GET", "/portfolio/holdings", [&]() {
            return http_client_->Get("/portfolio/holdings", get_auth_headers());
        });
        
        return parse_response<std::vector<Holding>>(result, [](const json& data) {
            std::vector<Holding> holdings;
            
            for (const auto& h : data) {
                Holding holding;
                holding.tradingsymbol = h.value("tradingsymbol", "");
                holding.exchange = parse_exchange(h.value("exchange", ""));
                holding.isin = h.value("isin", "");
                holding.quantity = h.value("quantity", 0u);
                holding.t1_quantity = h.value("t1_quantity", 0u);
                holding.average_price = h.value("average_price", 0.0);
                holding.last_price = h.value("last_price", 0.0);
                holding.close_price = h.value("close_price", 0.0);
                holding.pnl = h.value("pnl", 0.0);
                holding.day_change = h.value("day_change", 0.0);
                holding.day_change_percent = h.value("day_change_percentage", 0.0);
                holding.instrument_token = h.value("instrument_token", 0u);
                holdings.push_back(std::move(holding));
            }
            
            return holdings;
        });
    }
    
    // =========================================================================
    // STATS & MONITORING
    // =========================================================================
    
    const Stats& get_stats() const { return stats_; }
    
    void reset_stats() {
        stats_.total_requests = 0;
        stats_.successful_requests = 0;
        stats_.failed_requests = 0;
        stats_.rate_limited_requests = 0;
        stats_.total_latency_us = 0;
        stats_.min_latency_us = UINT64_MAX;
        stats_.max_latency_us = 0;
        stats_.orders_placed = 0;
        stats_.orders_modified = 0;
        stats_.orders_cancelled = 0;
    }
    
    RateLimitInfo get_rate_limit_info() const {
        std::shared_lock lock(rate_limit_mutex_);
        RateLimitInfo info;
        info.requests_per_second = config_.max_requests_per_second;
        info.requests_per_minute = config_.max_requests_per_minute;
        info.last_request = last_request_time_;
        info.requests_this_second = requests_this_second_;
        info.requests_this_minute = requests_this_minute_;
        return info;
    }
    
    void set_token_refresh_callback(TokenRefreshCallback callback) {
        token_refresh_callback_ = std::move(callback);
    }
    
    void set_error_callback(ErrorCallback callback) {
        error_callback_ = std::move(callback);
    }
    
private:
    KiteConfig config_;
    std::unique_ptr<httplib::Client> http_client_;
    
    // Token management
    mutable std::shared_mutex token_mutex_;
    TokenRefreshCallback token_refresh_callback_;
    ErrorCallback error_callback_;
    
    // Rate limiting
    mutable std::shared_mutex rate_limit_mutex_;
    steady_clock::time_point last_request_time_{steady_clock::now()};
    steady_clock::time_point minute_start_{steady_clock::now()};
    uint32_t requests_this_second_{0};
    uint32_t requests_this_minute_{0};
    
    // Instrument cache
    mutable std::shared_mutex instrument_cache_mutex_;
    InstrumentMap instrument_by_token_;
    SymbolToTokenMap symbol_to_token_;
    
    // Statistics
    mutable Stats stats_;
};

// =============================================================================
// PUBLIC API IMPLEMENTATION
// =============================================================================

KiteApi::KiteApi(const KiteConfig& config) 
    : impl_(std::make_unique<Impl>(config)) {}

KiteApi::~KiteApi() = default;

KiteApi::KiteApi(KiteApi&&) noexcept = default;
KiteApi& KiteApi::operator=(KiteApi&&) noexcept = default;

std::string KiteApi::get_login_url() const { 
    return impl_->get_login_url(); 
}

ApiResponse<Session> KiteApi::generate_session(const std::string& request_token) {
    return impl_->generate_session(request_token);
}

void KiteApi::set_access_token(const std::string& access_token) {
    impl_->set_access_token(access_token);
}

ApiResponse<bool> KiteApi::invalidate_session() {
    return impl_->invalidate_session();
}

bool KiteApi::is_session_valid() const {
    return impl_->is_session_valid();
}

ApiResponse<Session> KiteApi::renew_access_token() {
    // Not implemented - Kite doesn't support token refresh via API
    // User must re-login daily
    ApiResponse<Session> response;
    response.success = false;
    response.message = "Token refresh not supported. Please re-login.";
    return response;
}

void KiteApi::set_token_refresh_callback(TokenRefreshCallback callback) {
    impl_->set_token_refresh_callback(std::move(callback));
}

ApiResponse<UserProfile> KiteApi::get_profile() {
    return impl_->get_profile();
}

ApiResponse<Margins> KiteApi::get_margins() {
    return impl_->get_margins();
}

ApiResponse<std::vector<Instrument>> KiteApi::get_instruments() {
    return impl_->get_instruments();
}

ApiResponse<std::vector<Instrument>> KiteApi::get_instruments(Exchange exchange) {
    auto all = impl_->get_instruments();
    if (!all.success) return all;
    
    std::vector<Instrument> filtered;
    std::copy_if(all.data.begin(), all.data.end(), std::back_inserter(filtered),
                 [exchange](const Instrument& i) { return i.exchange == exchange; });
    
    all.data = std::move(filtered);
    return all;
}

std::optional<Instrument> KiteApi::get_instrument_by_token(uint32_t token) const {
    return impl_->get_instrument_by_token(token);
}

std::optional<Instrument> KiteApi::get_instrument_by_symbol(const std::string& symbol) const {
    return impl_->get_instrument_by_symbol(symbol);
}

OptionChain KiteApi::get_option_chain(const std::string& underlying, 
                                      const std::string& expiry) {
    OptionChain chain;
    
    // Iterate through cached instruments and build option chain
    // This requires instruments to be loaded first
    
    return chain;  // Implementation depends on cached instruments
}

void KiteApi::refresh_instruments() {
    impl_->get_instruments();
}

ApiResponse<std::vector<Quote>> KiteApi::get_quote(const std::vector<std::string>& instruments) {
    return impl_->get_quote(instruments);
}

ApiResponse<Quote> KiteApi::get_quote(uint32_t instrument_token) {
    auto inst = get_instrument_by_token(instrument_token);
    if (!inst) {
        ApiResponse<Quote> response;
        response.success = false;
        response.message = "Instrument not found";
        return response;
    }
    
    std::string symbol = to_string(inst->exchange) + std::string(":") + inst->tradingsymbol;
    auto quotes = get_quote({symbol});
    
    ApiResponse<Quote> response;
    response.success = quotes.success;
    response.message = quotes.message;
    if (quotes.success && !quotes.data.empty()) {
        response.data = quotes.data[0];
    }
    return response;
}

ApiResponse<std::unordered_map<std::string, LTP>> KiteApi::get_ltp(
    const std::vector<std::string>& instruments) {
    return impl_->get_ltp(instruments);
}

ApiResponse<std::string> KiteApi::place_order(const OrderParams& params) {
    return impl_->place_order(params);
}

std::vector<ApiResponse<std::string>> KiteApi::place_orders(
    const std::vector<OrderParams>& params) {
    std::vector<ApiResponse<std::string>> results;
    results.reserve(params.size());
    
    for (const auto& p : params) {
        results.push_back(impl_->place_order(p));
    }
    
    return results;
}

ApiResponse<std::string> KiteApi::modify_order(const std::string& order_id,
                                               const ModifyOrderParams& params) {
    return impl_->modify_order(order_id, params);
}

ApiResponse<std::string> KiteApi::cancel_order(const std::string& order_id,
                                               const std::string& variety) {
    return impl_->cancel_order(order_id, variety);
}

ApiResponse<std::vector<Order>> KiteApi::get_orders() {
    return impl_->get_orders();
}

ApiResponse<std::vector<Order>> KiteApi::get_order_history(const std::string& order_id) {
    return impl_->get_order_history(order_id);
}

ApiResponse<Order> KiteApi::get_order(const std::string& order_id) {
    auto history = impl_->get_order_history(order_id);
    
    ApiResponse<Order> response;
    response.success = history.success;
    response.message = history.message;
    
    if (history.success && !history.data.empty()) {
        // Return the most recent order state
        response.data = history.data.back();
    }
    
    return response;
}

ApiResponse<std::vector<Trade>> KiteApi::get_trades() {
    // Not implemented in this version - would need similar structure
    ApiResponse<std::vector<Trade>> response;
    response.success = false;
    response.message = "Not implemented";
    return response;
}

ApiResponse<std::vector<Trade>> KiteApi::get_order_trades(const std::string& order_id) {
    ApiResponse<std::vector<Trade>> response;
    response.success = false;
    response.message = "Not implemented";
    return response;
}

ApiResponse<std::vector<Position>> KiteApi::get_positions() {
    return impl_->get_positions();
}

ApiResponse<std::vector<Position>> KiteApi::get_day_positions() {
    auto all = get_positions();
    // Filter for day positions (day_buy_quantity > 0 or day_sell_quantity > 0)
    if (all.success) {
        std::vector<Position> day_pos;
        std::copy_if(all.data.begin(), all.data.end(), std::back_inserter(day_pos),
                     [](const Position& p) { 
                         return p.day_buy_quantity > 0 || p.day_sell_quantity > 0; 
                     });
        all.data = std::move(day_pos);
    }
    return all;
}

ApiResponse<std::vector<Position>> KiteApi::get_net_positions() {
    auto all = get_positions();
    if (all.success) {
        std::vector<Position> net_pos;
        std::copy_if(all.data.begin(), all.data.end(), std::back_inserter(net_pos),
                     [](const Position& p) { return p.quantity != 0; });
        all.data = std::move(net_pos);
    }
    return all;
}

ApiResponse<bool> KiteApi::convert_position(const std::string& tradingsymbol,
                                            Exchange exchange,
                                            TransactionType transaction_type,
                                            ProductType from_product,
                                            ProductType to_product,
                                            uint32_t quantity) {
    // Not implemented in this version
    ApiResponse<bool> response;
    response.success = false;
    response.message = "Not implemented";
    return response;
}

ApiResponse<std::vector<Holding>> KiteApi::get_holdings() {
    return impl_->get_holdings();
}

// Async operations
std::future<ApiResponse<std::string>> KiteApi::place_order_async(const OrderParams& params) {
    return std::async(std::launch::async, [this, params]() {
        return this->place_order(params);
    });
}

std::future<ApiResponse<std::vector<Quote>>> KiteApi::get_quote_async(
    const std::vector<std::string>& instruments) {
    return std::async(std::launch::async, [this, instruments]() {
        return this->get_quote(instruments);
    });
}

std::future<ApiResponse<std::vector<Position>>> KiteApi::get_positions_async() {
    return std::async(std::launch::async, [this]() {
        return this->get_positions();
    });
}

std::future<ApiResponse<Margins>> KiteApi::get_margins_async() {
    return std::async(std::launch::async, [this]() {
        return this->get_margins();
    });
}

const KiteApi::Stats& KiteApi::get_stats() const {
    return impl_->get_stats();
}

void KiteApi::reset_stats() {
    impl_->reset_stats();
}

RateLimitInfo KiteApi::get_rate_limit_info() const {
    return impl_->get_rate_limit_info();
}

void KiteApi::set_error_callback(ErrorCallback callback) {
    impl_->set_error_callback(std::move(callback));
}

// =============================================================================
// FACTORY FUNCTIONS
// =============================================================================

std::unique_ptr<KiteApi> create_kite_api(const std::string& credentials_path) {
    // Load credentials from YAML file
    // This would use yaml-cpp in production
    KiteConfig config;
    
    std::ifstream file(credentials_path);
    if (!file.is_open()) {
        throw std::runtime_error("Failed to open credentials file: " + credentials_path);
    }
    
    // Basic parsing - in production, use yaml-cpp
    std::string line;
    while (std::getline(file, line)) {
        // Skip comments and empty lines
        if (line.empty() || line[0] == '#') continue;
        
        auto pos = line.find(':');
        if (pos == std::string::npos) continue;
        
        std::string key = line.substr(0, pos);
        std::string value = line.substr(pos + 1);
        
        // Trim whitespace and quotes
        auto trim = [](std::string& s) {
            s.erase(0, s.find_first_not_of(" \t\"'"));
            s.erase(s.find_last_not_of(" \t\"'") + 1);
        };
        
        trim(key);
        trim(value);
        
        if (key == "api_key") config.api_key = value;
        else if (key == "api_secret") config.api_secret = value;
        else if (key == "access_token") config.access_token = value;
        else if (key == "user_id") config.user_id = value;
    }
    
    return std::make_unique<KiteApi>(config);
}

std::unique_ptr<KiteApi> create_kite_api_from_env() {
    KiteConfig config;
    
    if (const char* key = std::getenv("KITE_API_KEY")) {
        config.api_key = key;
    }
    if (const char* secret = std::getenv("KITE_API_SECRET")) {
        config.api_secret = secret;
    }
    if (const char* token = std::getenv("KITE_ACCESS_TOKEN")) {
        config.access_token = token;
    }
    if (const char* user = std::getenv("KITE_USER_ID")) {
        config.user_id = user;
    }
    
    if (config.api_key.empty()) {
        throw std::runtime_error("KITE_API_KEY environment variable not set");
    }
    
    return std::make_unique<KiteApi>(config);
}

} // namespace mft::broker


