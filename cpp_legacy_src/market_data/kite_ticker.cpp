// =============================================================================
// MFT Trading System - Kite Ticker Implementation
// =============================================================================

#include "kite_ticker.h"

#include <boost/beast/core.hpp>
#include <boost/beast/ssl.hpp>
#include <boost/beast/websocket.hpp>
#include <boost/beast/websocket/ssl.hpp>
#include <boost/asio/connect.hpp>
#include <boost/asio/ip/tcp.hpp>
#include <boost/asio/ssl/stream.hpp>
#include <boost/asio/strand.hpp>
#include <boost/asio/steady_timer.hpp>

#include <nlohmann/json.hpp>
#include <spdlog/spdlog.h>

#include <queue>
#include <regex>

namespace mft::market_data {

namespace beast = boost::beast;
namespace http = beast::http;
namespace websocket = beast::websocket;
namespace net = boost::asio;
namespace ssl = boost::asio::ssl;
using tcp = boost::asio::ip::tcp;
using json = nlohmann::json;

// =============================================================================
// IMPLEMENTATION CLASS
// =============================================================================

class KiteTicker::Impl : public std::enable_shared_from_this<KiteTicker::Impl> {
public:
    explicit Impl(const KiteTickerConfig& config)
        : config_(config)
        , ssl_ctx_(ssl::context::tlsv12_client)
        , resolver_(ioc_)
        , ws_(ioc_, ssl_ctx_)
        , ping_timer_(ioc_)
        , reconnect_timer_(ioc_)
    {
        // Configure SSL
        ssl_ctx_.set_default_verify_paths();
        ssl_ctx_.set_verify_mode(ssl::verify_peer);
        
        // Parse WebSocket URL
        parse_url(config_.ws_url);
        
        spdlog::info("[KiteTicker] Initialized for {}", host_);
    }
    
    ~Impl() {
        stop();
    }
    
    // =========================================================================
    // CONNECTION
    // =========================================================================
    
    bool connect() {
        if (state_ == ConnectionState::CONNECTED || 
            state_ == ConnectionState::AUTHENTICATED) {
            return true;
        }
        
        state_ = ConnectionState::CONNECTING;
        spdlog::info("[KiteTicker] Connecting to {}:{}", host_, port_);
        
        try {
            // Start the IO context in a separate thread
            if (!io_thread_.joinable()) {
                should_run_ = true;
                io_thread_ = std::thread([this]() {
                    run_io_context();
                });
            }
            
            // Resolve host
            auto results = resolver_.resolve(host_, port_);
            
            // Set SNI hostname
            if (!SSL_set_tlsext_host_name(ws_.next_layer().native_handle(), 
                                          host_.c_str())) {
                beast::error_code ec{static_cast<int>(::ERR_get_error()),
                                    net::error::get_ssl_category()};
                throw beast::system_error{ec};
            }
            
            // Connect TCP
            auto ep = net::connect(beast::get_lowest_layer(ws_), results);
            
            // SSL handshake
            ws_.next_layer().handshake(ssl::stream_base::client);
            
            // Set WebSocket options
            ws_.set_option(websocket::stream_base::timeout::suggested(
                beast::role_type::client));
            
            ws_.set_option(websocket::stream_base::decorator(
                [this](websocket::request_type& req) {
                    req.set(http::field::host, host_);
                    req.set(http::field::user_agent, "MFT-Trading-System/1.0");
                }));
            
            // Build WebSocket path with authentication
            std::string ws_path = "/?api_key=" + config_.api_key + 
                                 "&access_token=" + config_.access_token;
            
            // WebSocket handshake
            ws_.handshake(host_, ws_path);
            
            state_ = ConnectionState::CONNECTED;
            spdlog::info("[KiteTicker] Connected successfully");
            
            // Start reading
            do_read();
            
            // Start ping timer
            start_ping_timer();
            
            // Trigger callback
            if (on_connect_) {
                on_connect_();
            }
            
            // Resubscribe if we had previous subscriptions
            resubscribe();
            
            return true;
        }
        catch (const std::exception& e) {
            state_ = ConnectionState::ERROR;
            spdlog::error("[KiteTicker] Connection failed: {}", e.what());
            
            if (on_error_) {
                on_error_(-1, e.what());
            }
            
            // Attempt reconnection
            if (config_.auto_reconnect) {
                schedule_reconnect();
            }
            
            return false;
        }
    }
    
    void disconnect() {
        should_run_ = false;
        
        try {
            if (ws_.is_open()) {
                beast::error_code ec;
                ws_.close(websocket::close_code::normal, ec);
            }
        }
        catch (...) {}
        
        state_ = ConnectionState::DISCONNECTED;
        
        // Stop timers
        ping_timer_.cancel();
        reconnect_timer_.cancel();
        
        // Stop IO context
        ioc_.stop();
        
        if (io_thread_.joinable()) {
            io_thread_.join();
        }
        
        spdlog::info("[KiteTicker] Disconnected");
        
        if (on_disconnect_) {
            on_disconnect_(1000, "Normal closure");
        }
    }
    
    void stop() {
        disconnect();
    }
    
    bool is_connected() const {
        return state_ == ConnectionState::CONNECTED || 
               state_ == ConnectionState::AUTHENTICATED ||
               state_ == ConnectionState::SUBSCRIBED;
    }
    
    ConnectionState get_state() const {
        return state_;
    }
    
    // =========================================================================
    // SUBSCRIPTIONS
    // =========================================================================
    
    bool subscribe(const std::vector<uint32_t>& tokens) {
        return subscribe(tokens, TickMode::QUOTE);
    }
    
    bool subscribe(const std::vector<uint32_t>& tokens, TickMode mode) {
        if (!is_connected()) {
            spdlog::warn("[KiteTicker] Cannot subscribe - not connected");
            return false;
        }
        
        // Add to subscription set
        {
            std::unique_lock lock(subscription_mutex_);
            for (uint32_t token : tokens) {
                subscriptions_.insert(token);
                subscription_modes_[token] = mode;
            }
        }
        
        // Send subscribe message
        json msg;
        msg["a"] = "subscribe";
        msg["v"] = tokens;
        
        return send_message(msg.dump());
    }
    
    bool unsubscribe(const std::vector<uint32_t>& tokens) {
        if (!is_connected()) {
            return false;
        }
        
        // Remove from subscription set
        {
            std::unique_lock lock(subscription_mutex_);
            for (uint32_t token : tokens) {
                subscriptions_.erase(token);
                subscription_modes_.erase(token);
            }
        }
        
        // Send unsubscribe message
        json msg;
        msg["a"] = "unsubscribe";
        msg["v"] = tokens;
        
        return send_message(msg.dump());
    }
    
    bool set_mode(TickMode mode, const std::vector<uint32_t>& tokens) {
        if (!is_connected()) {
            return false;
        }
        
        // Update modes
        {
            std::unique_lock lock(subscription_mutex_);
            for (uint32_t token : tokens) {
                if (subscriptions_.count(token)) {
                    subscription_modes_[token] = mode;
                }
            }
        }
        
        // Send mode message
        json msg;
        msg["a"] = "mode";
        msg["v"] = json::array({mode_to_string(mode), tokens});
        
        return send_message(msg.dump());
    }
    
    std::vector<uint32_t> get_subscriptions() const {
        std::shared_lock lock(subscription_mutex_);
        return std::vector<uint32_t>(subscriptions_.begin(), subscriptions_.end());
    }
    
    TickMode get_mode(uint32_t token) const {
        std::shared_lock lock(subscription_mutex_);
        auto it = subscription_modes_.find(token);
        return it != subscription_modes_.end() ? it->second : TickMode::LTP;
    }
    
    void clear_subscriptions() {
        std::unique_lock lock(subscription_mutex_);
        subscriptions_.clear();
        subscription_modes_.clear();
    }
    
    // =========================================================================
    // CALLBACKS
    // =========================================================================
    
    void on_ticks(OnTicksCallback callback) { on_ticks_ = std::move(callback); }
    void on_tick(OnTickCallback callback) { on_tick_ = std::move(callback); }
    void on_connect(OnConnectCallback callback) { on_connect_ = std::move(callback); }
    void on_disconnect(OnDisconnectCallback callback) { on_disconnect_ = std::move(callback); }
    void on_reconnect(OnReconnectCallback callback) { on_reconnect_ = std::move(callback); }
    void on_error(OnErrorCallback callback) { on_error_ = std::move(callback); }
    void on_order_update(OnOrderUpdateCallback callback) { on_order_update_ = std::move(callback); }
    
    // =========================================================================
    // STATS
    // =========================================================================
    
    const TickerStats& get_stats() const { return stats_; }
    void reset_stats() { stats_.reset(); }
    
    std::optional<Tick> get_last_tick(uint32_t token) const {
        std::shared_lock lock(tick_cache_mutex_);
        auto it = tick_cache_.find(token);
        if (it != tick_cache_.end()) {
            return it->second;
        }
        return std::nullopt;
    }
    
    std::unordered_map<uint32_t, Tick> get_all_ticks() const {
        std::shared_lock lock(tick_cache_mutex_);
        return tick_cache_;
    }
    
    void reconnect() {
        disconnect();
        connect();
    }
    
    void set_auto_reconnect(bool enable) {
        config_.auto_reconnect = enable;
    }
    
    void update_credentials(const std::string& api_key, 
                           const std::string& access_token) {
        config_.api_key = api_key;
        config_.access_token = access_token;
    }
    
private:
    // =========================================================================
    // WEBSOCKET OPERATIONS
    // =========================================================================
    
    void run_io_context() {
        while (should_run_) {
            try {
                ioc_.run();
                break;
            }
            catch (const std::exception& e) {
                spdlog::error("[KiteTicker] IO error: {}", e.what());
                if (should_run_) {
                    ioc_.restart();
                }
            }
        }
    }
    
    void do_read() {
        ws_.async_read(
            read_buffer_,
            [self = shared_from_this()](beast::error_code ec, 
                                        std::size_t bytes_transferred) {
                self->on_read(ec, bytes_transferred);
            });
    }
    
    void on_read(beast::error_code ec, std::size_t bytes_transferred) {
        if (ec) {
            if (ec == websocket::error::closed) {
                spdlog::info("[KiteTicker] Connection closed by server");
                handle_disconnect(1000, "Connection closed");
                return;
            }
            
            spdlog::error("[KiteTicker] Read error: {}", ec.message());
            stats_.errors++;
            
            if (on_error_) {
                on_error_(ec.value(), ec.message());
            }
            
            handle_disconnect(ec.value(), ec.message());
            return;
        }
        
        stats_.bytes_received += bytes_transferred;
        stats_.messages_received++;
        
        // Process the message
        process_message(bytes_transferred);
        
        // Clear buffer for next read
        read_buffer_.consume(read_buffer_.size());
        
        // Continue reading
        if (is_connected()) {
            do_read();
        }
    }
    
    void process_message(std::size_t bytes_transferred) {
        auto data = static_cast<const uint8_t*>(read_buffer_.data().data());
        size_t length = read_buffer_.size();
        
        if (length == 0) return;
        
        // Check if it's a text message (JSON) or binary (tick data)
        if (ws_.got_text()) {
            // JSON message - could be order update or error
            std::string text(reinterpret_cast<const char*>(data), length);
            handle_text_message(text);
        } else {
            // Binary message - tick data
            handle_binary_message(data, length);
        }
    }
    
    void handle_text_message(const std::string& text) {
        try {
            auto j = json::parse(text);
            
            if (j.contains("type")) {
                std::string type = j["type"];
                
                if (type == "order") {
                    // Order update
                    if (on_order_update_) {
                        on_order_update_(text);
                    }
                } else if (type == "error") {
                    spdlog::error("[KiteTicker] Server error: {}", 
                                 j.value("data", "Unknown error"));
                    stats_.errors++;
                    
                    if (on_error_) {
                        on_error_(-1, j.value("data", "Unknown error"));
                    }
                }
            }
        }
        catch (const json::exception& e) {
            spdlog::warn("[KiteTicker] Failed to parse JSON: {}", e.what());
        }
    }
    
    void handle_binary_message(const uint8_t* data, size_t length) {
        // Parse tick data
        std::vector<Tick> ticks;
        size_t parsed = TickParser::parse(data, length, ticks);
        
        if (parsed == 0) {
            spdlog::warn("[KiteTicker] Failed to parse binary message");
            return;
        }
        
        stats_.ticks_received += parsed;
        
        // Update tick cache
        {
            std::unique_lock lock(tick_cache_mutex_);
            for (const auto& tick : ticks) {
                tick_cache_[tick.instrument_token] = tick;
            }
        }
        
        // Call callbacks
        if (on_ticks_ && !ticks.empty()) {
            on_ticks_(ticks);
        }
        
        if (on_tick_) {
            for (const auto& tick : ticks) {
                on_tick_(tick);
            }
        }
        
        stats_.ticks_processed += parsed;
    }
    
    bool send_message(const std::string& message) {
        try {
            ws_.write(net::buffer(message));
            return true;
        }
        catch (const std::exception& e) {
            spdlog::error("[KiteTicker] Send failed: {}", e.what());
            stats_.errors++;
            return false;
        }
    }
    
    // =========================================================================
    // HEARTBEAT
    // =========================================================================
    
    void start_ping_timer() {
        ping_timer_.expires_after(
            std::chrono::milliseconds(config_.ping_interval_ms));
        
        ping_timer_.async_wait(
            [self = shared_from_this()](beast::error_code ec) {
                if (!ec && self->is_connected()) {
                    self->send_ping();
                    self->start_ping_timer();
                }
            });
    }
    
    void send_ping() {
        try {
            ws_.ping({});
            spdlog::debug("[KiteTicker] Ping sent");
        }
        catch (const std::exception& e) {
            spdlog::warn("[KiteTicker] Ping failed: {}", e.what());
        }
    }
    
    // =========================================================================
    // RECONNECTION
    // =========================================================================
    
    void handle_disconnect(int code, const std::string& reason) {
        ConnectionState prev_state = state_;
        state_ = ConnectionState::DISCONNECTED;
        
        if (on_disconnect_ && prev_state != ConnectionState::DISCONNECTED) {
            on_disconnect_(code, reason);
        }
        
        if (config_.auto_reconnect && should_run_) {
            schedule_reconnect();
        }
    }
    
    void schedule_reconnect() {
        if (reconnect_attempt_ >= config_.max_reconnect_attempts && 
            config_.max_reconnect_attempts > 0) {
            spdlog::error("[KiteTicker] Max reconnect attempts reached");
            return;
        }
        
        uint32_t delay = std::min(
            static_cast<uint32_t>(config_.reconnect_delay_ms * 
                                  std::pow(config_.reconnect_backoff, reconnect_attempt_)),
            config_.max_reconnect_delay_ms);
        
        reconnect_attempt_++;
        state_ = ConnectionState::RECONNECTING;
        stats_.reconnect_count++;
        
        spdlog::info("[KiteTicker] Reconnecting in {}ms (attempt {})", 
                    delay, reconnect_attempt_);
        
        if (on_reconnect_) {
            on_reconnect_(reconnect_attempt_);
        }
        
        reconnect_timer_.expires_after(std::chrono::milliseconds(delay));
        reconnect_timer_.async_wait(
            [self = shared_from_this()](beast::error_code ec) {
                if (!ec && self->should_run_) {
                    self->do_reconnect();
                }
            });
    }
    
    void do_reconnect() {
        // Create new WebSocket stream
        ws_ = websocket::stream<ssl::stream<tcp::socket>>(ioc_, ssl_ctx_);
        
        if (connect()) {
            reconnect_attempt_ = 0;
        }
    }
    
    void resubscribe() {
        std::shared_lock lock(subscription_mutex_);
        
        if (subscriptions_.empty()) {
            return;
        }
        
        // Group by mode
        std::unordered_map<TickMode, std::vector<uint32_t>> mode_groups;
        for (uint32_t token : subscriptions_) {
            TickMode mode = subscription_modes_.count(token) 
                ? subscription_modes_.at(token) : TickMode::QUOTE;
            mode_groups[mode].push_back(token);
        }
        
        lock.unlock();
        
        // Subscribe each group
        for (const auto& [mode, tokens] : mode_groups) {
            subscribe(tokens, mode);
        }
        
        spdlog::info("[KiteTicker] Resubscribed to {} instruments", 
                    subscriptions_.size());
    }
    
    // =========================================================================
    // HELPERS
    // =========================================================================
    
    void parse_url(const std::string& url) {
        // Parse wss://host:port/path
        std::regex url_regex(R"(wss?://([^:/]+)(?::(\d+))?(/.*)?)", 
                            std::regex::icase);
        std::smatch match;
        
        if (std::regex_match(url, match, url_regex)) {
            host_ = match[1].str();
            port_ = match[2].length() > 0 ? match[2].str() : "443";
            path_ = match[3].length() > 0 ? match[3].str() : "/";
        } else {
            host_ = "ws.kite.trade";
            port_ = "443";
            path_ = "/";
        }
    }
    
    static std::string mode_to_string(TickMode mode) {
        switch (mode) {
            case TickMode::LTP: return "ltp";
            case TickMode::QUOTE: return "quote";
            case TickMode::FULL: return "full";
            default: return "quote";
        }
    }
    
private:
    KiteTickerConfig config_;
    
    // Networking
    net::io_context ioc_;
    ssl::context ssl_ctx_;
    tcp::resolver resolver_;
    websocket::stream<ssl::stream<tcp::socket>> ws_;
    beast::flat_buffer read_buffer_;
    
    // URL components
    std::string host_;
    std::string port_;
    std::string path_;
    
    // State
    std::atomic<ConnectionState> state_{ConnectionState::DISCONNECTED};
    std::atomic<bool> should_run_{false};
    std::thread io_thread_;
    
    // Timers
    net::steady_timer ping_timer_;
    net::steady_timer reconnect_timer_;
    uint32_t reconnect_attempt_{0};
    
    // Subscriptions
    mutable std::shared_mutex subscription_mutex_;
    std::unordered_set<uint32_t> subscriptions_;
    std::unordered_map<uint32_t, TickMode> subscription_modes_;
    
    // Tick cache
    mutable std::shared_mutex tick_cache_mutex_;
    std::unordered_map<uint32_t, Tick> tick_cache_;
    
    // Statistics
    mutable TickerStats stats_;
    
    // Callbacks
    OnTicksCallback on_ticks_;
    OnTickCallback on_tick_;
    OnConnectCallback on_connect_;
    OnDisconnectCallback on_disconnect_;
    OnReconnectCallback on_reconnect_;
    OnErrorCallback on_error_;
    OnOrderUpdateCallback on_order_update_;
};

// =============================================================================
// PUBLIC API IMPLEMENTATION
// =============================================================================

KiteTicker::KiteTicker(const KiteTickerConfig& config)
    : impl_(std::make_shared<Impl>(config)) {}

KiteTicker::~KiteTicker() = default;

KiteTicker::KiteTicker(KiteTicker&&) noexcept = default;
KiteTicker& KiteTicker::operator=(KiteTicker&&) noexcept = default;

bool KiteTicker::connect() { return impl_->connect(); }
void KiteTicker::disconnect() { impl_->disconnect(); }
bool KiteTicker::is_connected() const { return impl_->is_connected(); }
ConnectionState KiteTicker::get_state() const { return impl_->get_state(); }

bool KiteTicker::subscribe(const std::vector<uint32_t>& tokens) { 
    return impl_->subscribe(tokens); 
}

bool KiteTicker::subscribe(const std::vector<uint32_t>& tokens, TickMode mode) {
    return impl_->subscribe(tokens, mode);
}

bool KiteTicker::unsubscribe(const std::vector<uint32_t>& tokens) { 
    return impl_->unsubscribe(tokens); 
}

bool KiteTicker::set_mode(TickMode mode, const std::vector<uint32_t>& tokens) {
    return impl_->set_mode(mode, tokens);
}

std::vector<uint32_t> KiteTicker::get_subscriptions() const {
    return impl_->get_subscriptions();
}

TickMode KiteTicker::get_mode(uint32_t token) const {
    return impl_->get_mode(token);
}

void KiteTicker::clear_subscriptions() { impl_->clear_subscriptions(); }

void KiteTicker::on_ticks(OnTicksCallback cb) { impl_->on_ticks(std::move(cb)); }
void KiteTicker::on_tick(OnTickCallback cb) { impl_->on_tick(std::move(cb)); }
void KiteTicker::on_connect(OnConnectCallback cb) { impl_->on_connect(std::move(cb)); }
void KiteTicker::on_disconnect(OnDisconnectCallback cb) { impl_->on_disconnect(std::move(cb)); }
void KiteTicker::on_reconnect(OnReconnectCallback cb) { impl_->on_reconnect(std::move(cb)); }
void KiteTicker::on_error(OnErrorCallback cb) { impl_->on_error(std::move(cb)); }
void KiteTicker::on_order_update(OnOrderUpdateCallback cb) { impl_->on_order_update(std::move(cb)); }

const TickerStats& KiteTicker::get_stats() const { return impl_->get_stats(); }
void KiteTicker::reset_stats() { impl_->reset_stats(); }

std::optional<Tick> KiteTicker::get_last_tick(uint32_t token) const {
    return impl_->get_last_tick(token);
}

std::unordered_map<uint32_t, Tick> KiteTicker::get_all_ticks() const {
    return impl_->get_all_ticks();
}

void KiteTicker::reconnect() { impl_->reconnect(); }
void KiteTicker::set_auto_reconnect(bool enable) { impl_->set_auto_reconnect(enable); }

void KiteTicker::update_credentials(const std::string& api_key, 
                                    const std::string& access_token) {
    impl_->update_credentials(api_key, access_token);
}

// =============================================================================
// FACTORY FUNCTIONS
// =============================================================================

std::unique_ptr<KiteTicker> create_ticker(const KiteTickerConfig& config) {
    return std::make_unique<KiteTicker>(config);
}

std::unique_ptr<KiteTicker> create_ticker_from_credentials(
    const std::string& credentials_path) {
    
    KiteTickerConfig config;
    
    // Simple YAML parsing (same as KiteCredentials)
    std::ifstream file(credentials_path);
    if (!file.is_open()) {
        throw std::runtime_error("Failed to open credentials: " + credentials_path);
    }
    
    std::string line;
    while (std::getline(file, line)) {
        if (line.empty() || line[0] == '#') continue;
        
        auto pos = line.find(':');
        if (pos == std::string::npos) continue;
        
        std::string key = line.substr(0, pos);
        std::string value = line.substr(pos + 1);
        
        // Trim
        auto trim = [](std::string& s) {
            s.erase(0, s.find_first_not_of(" \t\"'"));
            s.erase(s.find_last_not_of(" \t\"'") + 1);
        };
        
        trim(key);
        trim(value);
        
        if (key == "api_key") config.api_key = value;
        else if (key == "access_token") config.access_token = value;
    }
    
    if (config.api_key.empty()) {
        throw std::runtime_error("api_key not found in credentials file");
    }
    
    return std::make_unique<KiteTicker>(config);
}

} // namespace mft::market_data


