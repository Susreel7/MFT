// =============================================================================
// MFT Trading System - Telegram Bot Implementation
// =============================================================================

#include "telegram_bot.h"

#include <spdlog/spdlog.h>
#include <yaml-cpp/yaml.h>

#include <sstream>
#include <iomanip>
#include <thread>
#include <regex>

// CURL for HTTP requests
#ifdef _WIN32
#include <winsock2.h>
#endif
#include <curl/curl.h>

namespace mft::monitoring {

// =============================================================================
// CURL Helpers
// =============================================================================

namespace {

struct CurlInit {
    CurlInit() {
        curl_global_init(CURL_GLOBAL_ALL);
    }
    ~CurlInit() {
        curl_global_cleanup();
    }
};

static CurlInit g_curl_init;

size_t write_callback(void* contents, size_t size, size_t nmemb, std::string* s) {
    size_t newLength = size * nmemb;
    try {
        s->append(static_cast<char*>(contents), newLength);
    } catch (...) {
        return 0;
    }
    return newLength;
}

} // anonymous namespace

// =============================================================================
// TelegramChannel Implementation
// =============================================================================

TelegramChannel::TelegramChannel(const TelegramConfig& config)
    : config_(config)
    , last_send_(std::chrono::steady_clock::now())
    , minute_start_(std::chrono::steady_clock::now()) {
    
    if (config_.is_valid()) {
        spdlog::info("[Telegram] Channel initialized with bot token: {}...",
                     config_.bot_token.substr(0, 10));
    } else {
        spdlog::warn("[Telegram] Channel initialized but configuration is invalid");
    }
}

TelegramChannel::~TelegramChannel() = default;

bool TelegramChannel::send(const Alert& alert) {
    if (!is_enabled()) {
        return false;
    }
    
    if (alert.severity < min_severity_) {
        return true; // Filtered out, not an error
    }
    
    return send_alert(alert);
}

bool TelegramChannel::send_message(const std::string& text, 
                                   const std::string& chat_id) {
    if (!config_.is_valid()) {
        spdlog::error("[Telegram] Cannot send - invalid configuration");
        return false;
    }
    
    // Rate limiting
    if (should_rate_limit()) {
        wait_for_rate_limit();
    }
    
    std::string target_chat = chat_id.empty() ? config_.chat_id : chat_id;
    
    // Build JSON payload
    std::stringstream payload;
    payload << "{";
    payload << "\"chat_id\":\"" << target_chat << "\",";
    payload << "\"text\":\"" << escape_markdown(text) << "\",";
    payload << "\"parse_mode\":\"" << config_.parse_mode << "\",";
    payload << "\"disable_notification\":" << (config_.disable_notification ? "true" : "false") << ",";
    payload << "\"disable_web_page_preview\":" << (config_.disable_web_page_preview ? "true" : "false");
    payload << "}";
    
    bool success = send_request("sendMessage", payload.str());
    
    if (success) {
        stats_.messages_sent++;
        stats_.last_message = std::chrono::system_clock::now();
    } else {
        stats_.messages_failed++;
    }
    
    return success;
}

bool TelegramChannel::send_alert(const Alert& alert) {
    std::string chat_id = get_chat_for_severity(alert.severity);
    std::string message = format_message(alert);
    return send_message(message, chat_id);
}

bool TelegramChannel::send_trade_notification(const std::string& symbol,
                                               const std::string& action,
                                               double price, int quantity,
                                               double pnl) {
    std::stringstream msg;
    
    if (action == "ENTRY" || action == "BUY" || action == "SELL") {
        msg << "📈 *Trade Entry*\n\n";
    } else {
        msg << "📊 *Trade Exit*\n\n";
    }
    
    msg << "Symbol: `" << symbol << "`\n";
    msg << "Action: " << action << "\n";
    msg << "Price: ₹" << std::fixed << std::setprecision(2) << price << "\n";
    msg << "Quantity: " << quantity << "\n";
    
    if (pnl != 0) {
        msg << "P&L: " << (pnl >= 0 ? "🟢" : "🔴") << " ₹" << pnl << "\n";
    }
    
    return send_message(msg.str());
}

bool TelegramChannel::send_daily_summary(double realized_pnl, int trades,
                                          int wins, int losses,
                                          double max_drawdown) {
    std::stringstream msg;
    
    msg << "📋 *Daily Trading Summary*\n\n";
    msg << "═══════════════════\n\n";
    
    // P&L
    msg << "💰 *P&L*: " << (realized_pnl >= 0 ? "🟢" : "🔴") << " ₹"
        << std::fixed << std::setprecision(2) << realized_pnl << "\n\n";
    
    // Trade stats
    msg << "📊 *Trades*: " << trades << "\n";
    msg << "✅ Wins: " << wins << "\n";
    msg << "❌ Losses: " << losses << "\n";
    
    if (trades > 0) {
        double win_rate = 100.0 * wins / trades;
        msg << "📈 Win Rate: " << std::setprecision(1) << win_rate << "%\n\n";
    }
    
    // Drawdown
    msg << "📉 Max Drawdown: ₹" << std::setprecision(2) << max_drawdown << "\n\n";
    
    msg << "═══════════════════";
    
    return send_message(msg.str());
}

bool TelegramChannel::test_connection() {
    if (!config_.is_valid()) {
        return false;
    }
    
    return send_request("getMe", "{}");
}

// =============================================================================
// HTTP Request Handling
// =============================================================================

bool TelegramChannel::send_request(const std::string& method,
                                    const std::string& payload) {
    std::string url = "https://api.telegram.org/bot" + config_.bot_token + "/" + method;
    
    CURL* curl = curl_easy_init();
    if (!curl) {
        spdlog::error("[Telegram] Failed to initialize CURL");
        return false;
    }
    
    std::string response;
    struct curl_slist* headers = nullptr;
    headers = curl_slist_append(headers, "Content-Type: application/json");
    
    curl_easy_setopt(curl, CURLOPT_URL, url.c_str());
    curl_easy_setopt(curl, CURLOPT_HTTPHEADER, headers);
    curl_easy_setopt(curl, CURLOPT_POSTFIELDS, payload.c_str());
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, write_callback);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, &response);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT_MS, config_.request_timeout_ms);
    
    // SSL settings
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYPEER, 1L);
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYHOST, 2L);
    
    bool success = false;
    int retries = 0;
    
    while (retries <= config_.max_retries) {
        CURLcode res = curl_easy_perform(curl);
        
        if (res == CURLE_OK) {
            long http_code = 0;
            curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &http_code);
            
            if (http_code == 200) {
                success = true;
                break;
            } else if (http_code == 429) {
                // Rate limited
                stats_.rate_limited++;
                spdlog::warn("[Telegram] Rate limited, waiting...");
                std::this_thread::sleep_for(std::chrono::seconds(1));
            } else {
                spdlog::warn("[Telegram] HTTP {}: {}", http_code, response);
            }
        } else {
            spdlog::warn("[Telegram] CURL error: {}", curl_easy_strerror(res));
        }
        
        retries++;
        if (retries <= config_.max_retries) {
            int delay = config_.retry_delay_ms * retries; // Exponential backoff
            std::this_thread::sleep_for(std::chrono::milliseconds(delay));
        }
    }
    
    curl_slist_free_all(headers);
    curl_easy_cleanup(curl);
    
    // Update rate limit tracking
    last_send_ = std::chrono::steady_clock::now();
    messages_this_minute_++;
    
    return success;
}

std::string TelegramChannel::get_chat_for_severity(AlertSeverity severity) const {
    switch (severity) {
        case AlertSeverity::CRITICAL:
            return config_.critical_chat_id.empty() 
                   ? config_.chat_id : config_.critical_chat_id;
        case AlertSeverity::INFO:
            return config_.info_chat_id.empty() 
                   ? config_.chat_id : config_.info_chat_id;
        default:
            return config_.chat_id;
    }
}

bool TelegramChannel::should_rate_limit() {
    auto now = std::chrono::steady_clock::now();
    
    // Reset minute counter
    auto minute_elapsed = std::chrono::duration_cast<std::chrono::seconds>(
        now - minute_start_);
    if (minute_elapsed.count() >= 60) {
        messages_this_minute_ = 0;
        minute_start_ = now;
    }
    
    // Check per-minute limit
    if (messages_this_minute_ >= config_.max_messages_per_minute) {
        return true;
    }
    
    // Check per-second limit
    auto since_last = std::chrono::duration_cast<std::chrono::milliseconds>(
        now - last_send_);
    int min_interval_ms = 1000 / config_.max_messages_per_second;
    
    return since_last.count() < min_interval_ms;
}

void TelegramChannel::wait_for_rate_limit() {
    int min_interval_ms = 1000 / config_.max_messages_per_second;
    auto since_last = std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now() - last_send_);
    
    if (since_last.count() < min_interval_ms) {
        std::this_thread::sleep_for(
            std::chrono::milliseconds(min_interval_ms - since_last.count()));
    }
}

// =============================================================================
// Message Formatting
// =============================================================================

std::string TelegramChannel::format_message(const Alert& alert) const {
    return alert.format_telegram();
}

std::string TelegramChannel::escape_markdown(const std::string& text) const {
    std::string result = text;
    
    // Escape special characters for JSON
    std::string escaped;
    for (char c : result) {
        switch (c) {
            case '\\': escaped += "\\\\"; break;
            case '"': escaped += "\\\""; break;
            case '\n': escaped += "\\n"; break;
            case '\r': escaped += "\\r"; break;
            case '\t': escaped += "\\t"; break;
            default: escaped += c; break;
        }
    }
    
    return escaped;
}

void TelegramChannel::register_command(const std::string& command,
                                        CommandHandler handler) {
    // Future: implement webhook-based command handling
    spdlog::debug("[Telegram] Command registered: {}", command);
}

// =============================================================================
// Factory Functions
// =============================================================================

std::unique_ptr<TelegramChannel> create_telegram_channel(
    const std::string& config_path) {
    
    try {
        std::string path = config_path.empty() 
                           ? "config/credentials.yaml" : config_path;
        
        YAML::Node config = YAML::LoadFile(path);
        
        TelegramConfig tg_config;
        
        if (config["telegram"]) {
            auto tg = config["telegram"];
            tg_config.bot_token = tg["bot_token"].as<std::string>("");
            
            if (tg["chat_ids"]) {
                auto chats = tg["chat_ids"];
                tg_config.chat_id = chats["medium"].as<std::string>(
                    chats["critical"].as<std::string>(""));
                tg_config.critical_chat_id = chats["critical"].as<std::string>("");
                tg_config.info_chat_id = chats["low"].as<std::string>("");
            } else {
                tg_config.chat_id = tg["chat_id"].as<std::string>("");
            }
            
            tg_config.max_messages_per_minute = tg["max_messages_per_minute"].as<int>(20);
            tg_config.max_retries = tg["max_retries"].as<int>(3);
        }
        
        return std::make_unique<TelegramChannel>(tg_config);
        
    } catch (const std::exception& e) {
        spdlog::error("[Telegram] Failed to load config: {}", e.what());
        return std::make_unique<TelegramChannel>(TelegramConfig{});
    }
}

std::unique_ptr<TelegramChannel> create_telegram_channel(
    const TelegramConfig& config) {
    return std::make_unique<TelegramChannel>(config);
}

void setup_telegram_alerts(const std::string& bot_token,
                           const std::string& chat_id) {
    TelegramConfig config;
    config.bot_token = bot_token;
    config.chat_id = chat_id;
    
    auto channel = std::make_unique<TelegramChannel>(config);
    get_alerter().add_channel(std::move(channel));
    
    spdlog::info("[Telegram] Alerts configured with chat_id: {}", chat_id);
}

} // namespace mft::monitoring

