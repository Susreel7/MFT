// =============================================================================
// MFT Trading System - Alert Manager
// =============================================================================
// Centralized alerting with:
// - Severity levels
// - Alert routing
// - Throttling (no spam)
// - Multiple notification channels
// =============================================================================

#pragma once

#include <string>
#include <memory>
#include <mutex>
#include <unordered_map>
#include <vector>
#include <chrono>
#include <functional>
#include <queue>
#include <atomic>
#include <thread>
#include <condition_variable>

namespace mft::monitoring {

// =============================================================================
// Alert Types & Severity
// =============================================================================

enum class AlertSeverity {
    INFO,       // Informational - log only
    WARNING,    // Warning - needs attention
    CRITICAL    // Critical - immediate action required
};

enum class AlertType {
    // Trading alerts
    TRADE_ENTRY,        // New trade entered
    TRADE_EXIT,         // Trade exited with P&L
    POSITION_CLOSED,    // Position closed
    
    // Risk alerts
    KILL_SWITCH,        // Kill switch activated
    RISK_BREACH,        // Risk limit breached
    DAILY_LOSS_WARNING, // Approaching daily loss limit
    MARGIN_WARNING,     // Margin utilization high
    
    // System alerts
    API_ERROR,          // Broker API error
    API_DISCONNECT,     // Lost connection to broker
    SERVICE_ERROR,      // Internal service error
    SERVICE_DOWN,       // Service health check failed
    HIGH_LATENCY,       // Latency threshold exceeded
    
    // General
    SYSTEM_STARTUP,     // System started
    SYSTEM_SHUTDOWN,    // System shutting down
    CUSTOM              // Custom alert
};

inline const char* to_string(AlertSeverity severity) {
    switch (severity) {
        case AlertSeverity::INFO: return "INFO";
        case AlertSeverity::WARNING: return "WARNING";
        case AlertSeverity::CRITICAL: return "CRITICAL";
        default: return "UNKNOWN";
    }
}

inline const char* to_string(AlertType type) {
    switch (type) {
        case AlertType::TRADE_ENTRY: return "TRADE_ENTRY";
        case AlertType::TRADE_EXIT: return "TRADE_EXIT";
        case AlertType::POSITION_CLOSED: return "POSITION_CLOSED";
        case AlertType::KILL_SWITCH: return "KILL_SWITCH";
        case AlertType::RISK_BREACH: return "RISK_BREACH";
        case AlertType::DAILY_LOSS_WARNING: return "DAILY_LOSS_WARNING";
        case AlertType::MARGIN_WARNING: return "MARGIN_WARNING";
        case AlertType::API_ERROR: return "API_ERROR";
        case AlertType::API_DISCONNECT: return "API_DISCONNECT";
        case AlertType::SERVICE_ERROR: return "SERVICE_ERROR";
        case AlertType::SERVICE_DOWN: return "SERVICE_DOWN";
        case AlertType::HIGH_LATENCY: return "HIGH_LATENCY";
        case AlertType::SYSTEM_STARTUP: return "SYSTEM_STARTUP";
        case AlertType::SYSTEM_SHUTDOWN: return "SYSTEM_SHUTDOWN";
        case AlertType::CUSTOM: return "CUSTOM";
        default: return "UNKNOWN";
    }
}

inline const char* severity_emoji(AlertSeverity severity) {
    switch (severity) {
        case AlertSeverity::INFO: return "ℹ️";
        case AlertSeverity::WARNING: return "⚠️";
        case AlertSeverity::CRITICAL: return "🔴";
        default: return "📢";
    }
}

inline const char* type_emoji(AlertType type) {
    switch (type) {
        case AlertType::TRADE_ENTRY: return "📈";
        case AlertType::TRADE_EXIT: return "📊";
        case AlertType::POSITION_CLOSED: return "✅";
        case AlertType::KILL_SWITCH: return "🛑";
        case AlertType::RISK_BREACH: return "🚨";
        case AlertType::DAILY_LOSS_WARNING: return "💰";
        case AlertType::MARGIN_WARNING: return "💳";
        case AlertType::API_ERROR: return "❌";
        case AlertType::API_DISCONNECT: return "🔌";
        case AlertType::SERVICE_ERROR: return "⚙️";
        case AlertType::SERVICE_DOWN: return "💀";
        case AlertType::HIGH_LATENCY: return "🐢";
        case AlertType::SYSTEM_STARTUP: return "🚀";
        case AlertType::SYSTEM_SHUTDOWN: return "🔻";
        default: return "📢";
    }
}

// =============================================================================
// Alert Structure
// =============================================================================

struct Alert {
    std::string id;                             // Unique alert ID
    AlertType type{AlertType::CUSTOM};
    AlertSeverity severity{AlertSeverity::INFO};
    std::string title;
    std::string message;
    std::string source;                         // Service that generated alert
    std::chrono::system_clock::time_point timestamp;
    
    // Additional data
    std::unordered_map<std::string, std::string> metadata;
    
    // Formatting
    std::string format_telegram() const;
    std::string format_log() const;
};

// =============================================================================
// Alert Channel Interface
// =============================================================================

class AlertChannel {
public:
    virtual ~AlertChannel() = default;
    
    virtual std::string name() const = 0;
    virtual bool send(const Alert& alert) = 0;
    virtual bool is_enabled() const = 0;
    virtual void enable(bool enabled) = 0;
    
    // Filter by severity
    virtual void set_min_severity(AlertSeverity severity) = 0;
    virtual AlertSeverity min_severity() const = 0;
};

// =============================================================================
// Alerter Configuration
// =============================================================================

struct AlerterConfig {
    // Throttling
    int throttle_seconds{60};           // Min time between same alert type
    int max_alerts_per_minute{10};      // Max alerts per minute (spam protection)
    
    // Severity routing
    std::vector<AlertSeverity> telegram_severities{
        AlertSeverity::WARNING, AlertSeverity::CRITICAL};
    std::vector<AlertSeverity> log_severities{
        AlertSeverity::INFO, AlertSeverity::WARNING, AlertSeverity::CRITICAL};
    
    // Alert types to suppress
    std::vector<AlertType> suppressed_types;
    
    // Recovery alerts
    bool send_recovery_alerts{true};
};

// =============================================================================
// Alerter - Main Class
// =============================================================================

class Alerter {
public:
    explicit Alerter(const AlerterConfig& config = AlerterConfig{});
    ~Alerter();
    
    // Non-copyable
    Alerter(const Alerter&) = delete;
    Alerter& operator=(const Alerter&) = delete;
    
    // =========================================================================
    // Channel Management
    // =========================================================================
    
    void add_channel(std::shared_ptr<AlertChannel> channel);
    void remove_channel(const std::string& name);
    AlertChannel* get_channel(const std::string& name);
    
    // =========================================================================
    // Send Alerts
    // =========================================================================
    
    // Generic alert
    void alert(AlertType type, AlertSeverity severity,
               const std::string& title, const std::string& message,
               const std::string& source = "");
    
    // Convenience methods
    void info(const std::string& title, const std::string& message,
              AlertType type = AlertType::CUSTOM);
    void warning(const std::string& title, const std::string& message,
                 AlertType type = AlertType::CUSTOM);
    void critical(const std::string& title, const std::string& message,
                  AlertType type = AlertType::CUSTOM);
    
    // Trading-specific alerts
    void trade_entry(const std::string& symbol, const std::string& strategy,
                     double price, int quantity);
    void trade_exit(const std::string& symbol, double entry_price,
                    double exit_price, double pnl, int quantity);
    void kill_switch_activated(const std::string& switch_type,
                               const std::string& reason);
    void risk_breach(const std::string& limit_type, double current, double limit);
    void api_error(const std::string& endpoint, const std::string& error);
    void service_error(const std::string& service, const std::string& error);
    
    // =========================================================================
    // Throttling
    // =========================================================================
    
    bool is_throttled(AlertType type) const;
    void clear_throttle(AlertType type);
    void clear_all_throttles();
    
    // =========================================================================
    // Statistics
    // =========================================================================
    
    struct Stats {
        std::atomic<uint64_t> alerts_sent{0};
        std::atomic<uint64_t> alerts_throttled{0};
        std::atomic<uint64_t> alerts_failed{0};
        std::unordered_map<AlertType, uint64_t> by_type;
        std::unordered_map<AlertSeverity, uint64_t> by_severity;
    };
    
    const Stats& get_stats() const { return stats_; }
    
    // =========================================================================
    // Configuration
    // =========================================================================
    
    void update_config(const AlerterConfig& config);
    const AlerterConfig& get_config() const { return config_; }
    
    // Start/stop background processing
    void start();
    void stop();
    
private:
    AlerterConfig config_;
    Stats stats_;
    
    // Channels
    mutable std::mutex channels_mutex_;
    std::vector<std::shared_ptr<AlertChannel>> channels_;
    
    // Throttling
    mutable std::mutex throttle_mutex_;
    std::unordered_map<AlertType, std::chrono::steady_clock::time_point> last_alert_time_;
    std::atomic<int> alerts_this_minute_{0};
    std::chrono::steady_clock::time_point minute_start_;
    
    // Background processing
    std::atomic<bool> running_{false};
    std::thread worker_thread_;
    std::queue<Alert> alert_queue_;
    std::mutex queue_mutex_;
    std::condition_variable queue_cv_;
    
    // Internal methods
    void process_alerts();
    void send_to_channels(const Alert& alert);
    std::string generate_alert_id();
    bool should_throttle(AlertType type);
    void update_throttle(AlertType type);
};

// =============================================================================
// Global Alerter Access
// =============================================================================

Alerter& get_alerter();
void init_alerter(const AlerterConfig& config);

// Convenience macros
#define MFT_ALERT_INFO(title, msg) \
    mft::monitoring::get_alerter().info(title, msg)

#define MFT_ALERT_WARNING(title, msg) \
    mft::monitoring::get_alerter().warning(title, msg)

#define MFT_ALERT_CRITICAL(title, msg) \
    mft::monitoring::get_alerter().critical(title, msg)

} // namespace mft::monitoring

