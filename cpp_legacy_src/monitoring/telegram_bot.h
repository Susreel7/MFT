// =============================================================================
// MFT Trading System - Telegram Bot Integration
// =============================================================================
// Send alerts and notifications via Telegram Bot API
// =============================================================================

#pragma once

#include "alerter.h"

#include <string>
#include <memory>
#include <atomic>
#include <chrono>
#include <functional>

namespace mft::monitoring {

// =============================================================================
// Telegram Configuration
// =============================================================================

struct TelegramConfig {
    std::string bot_token;
    std::string chat_id;                        // Primary chat ID
    
    // Optional: Different chats for different severities
    std::string critical_chat_id;               // For critical alerts
    std::string info_chat_id;                   // For info messages
    
    // Message settings
    std::string parse_mode{"Markdown"};         // Markdown or HTML
    bool disable_notification{false};
    bool disable_web_page_preview{true};
    
    // Rate limiting
    int max_messages_per_second{1};
    int max_messages_per_minute{20};
    
    // Retry settings
    int max_retries{3};
    int retry_delay_ms{1000};
    int request_timeout_ms{10000};
    
    bool is_valid() const {
        return !bot_token.empty() && !chat_id.empty();
    }
};

// =============================================================================
// Telegram Alert Channel
// =============================================================================

class TelegramChannel : public AlertChannel {
public:
    explicit TelegramChannel(const TelegramConfig& config);
    ~TelegramChannel() override;
    
    // AlertChannel interface
    std::string name() const override { return "telegram"; }
    bool send(const Alert& alert) override;
    bool is_enabled() const override { return enabled_ && config_.is_valid(); }
    void enable(bool enabled) override { enabled_ = enabled; }
    void set_min_severity(AlertSeverity severity) override { min_severity_ = severity; }
    AlertSeverity min_severity() const override { return min_severity_; }
    
    // =========================================================================
    // Direct Messaging
    // =========================================================================
    
    // Send raw message
    bool send_message(const std::string& text, 
                      const std::string& chat_id = "");
    
    // Send formatted alert
    bool send_alert(const Alert& alert);
    
    // Send trade notification
    bool send_trade_notification(const std::string& symbol,
                                 const std::string& action,
                                 double price, int quantity,
                                 double pnl = 0);
    
    // Send daily summary
    bool send_daily_summary(double realized_pnl, int trades,
                            int wins, int losses,
                            double max_drawdown);
    
    // =========================================================================
    // Bot Commands (for future interactive bot)
    // =========================================================================
    
    using CommandHandler = std::function<std::string(const std::string& args)>;
    void register_command(const std::string& command, CommandHandler handler);
    
    // =========================================================================
    // Status
    // =========================================================================
    
    struct Stats {
        std::atomic<uint64_t> messages_sent{0};
        std::atomic<uint64_t> messages_failed{0};
        std::atomic<uint64_t> rate_limited{0};
        std::chrono::system_clock::time_point last_message;
    };
    
    const Stats& get_stats() const { return stats_; }
    bool test_connection();
    
private:
    TelegramConfig config_;
    std::atomic<bool> enabled_{true};
    AlertSeverity min_severity_{AlertSeverity::WARNING};
    Stats stats_;
    
    // Rate limiting
    std::chrono::steady_clock::time_point last_send_;
    std::atomic<int> messages_this_minute_{0};
    std::chrono::steady_clock::time_point minute_start_;
    
    // HTTP sending
    bool send_request(const std::string& method,
                      const std::string& payload);
    std::string get_chat_for_severity(AlertSeverity severity) const;
    bool should_rate_limit();
    void wait_for_rate_limit();
    
    // Message formatting
    std::string format_message(const Alert& alert) const;
    std::string escape_markdown(const std::string& text) const;
};

// =============================================================================
// Factory Functions
// =============================================================================

std::unique_ptr<TelegramChannel> create_telegram_channel(
    const std::string& config_path = "");

std::unique_ptr<TelegramChannel> create_telegram_channel(
    const TelegramConfig& config);

// Quick setup
void setup_telegram_alerts(const std::string& bot_token,
                           const std::string& chat_id);

} // namespace mft::monitoring

