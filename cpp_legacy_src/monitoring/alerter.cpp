// =============================================================================
// MFT Trading System - Alerter Implementation
// =============================================================================

#include "alerter.h"

#include <spdlog/spdlog.h>
#include <sstream>
#include <iomanip>
#include <random>

namespace mft::monitoring {

// =============================================================================
// Alert Formatting
// =============================================================================

std::string Alert::format_telegram() const {
    std::stringstream ss;
    
    // Header with emoji
    ss << severity_emoji(severity) << " *" << to_string(severity) << "*\n";
    ss << type_emoji(type) << " `" << to_string(type) << "`\n\n";
    
    // Title and message
    ss << "*" << title << "*\n";
    if (!message.empty()) {
        ss << message << "\n";
    }
    
    // Metadata
    if (!metadata.empty()) {
        ss << "\n";
        for (const auto& [key, value] : metadata) {
            ss << "• " << key << ": `" << value << "`\n";
        }
    }
    
    // Footer
    ss << "\n_" << source << " • ";
    auto time_t = std::chrono::system_clock::to_time_t(timestamp);
    ss << std::put_time(std::localtime(&time_t), "%H:%M:%S") << "_";
    
    return ss.str();
}

std::string Alert::format_log() const {
    std::stringstream ss;
    ss << "[" << to_string(severity) << "] ";
    ss << "[" << to_string(type) << "] ";
    ss << title;
    if (!message.empty()) {
        ss << " - " << message;
    }
    return ss.str();
}

// =============================================================================
// Alerter Implementation
// =============================================================================

Alerter::Alerter(const AlerterConfig& config)
    : config_(config)
    , minute_start_(std::chrono::steady_clock::now()) {
}

Alerter::~Alerter() {
    stop();
}

void Alerter::start() {
    if (running_.exchange(true)) {
        return; // Already running
    }
    
    worker_thread_ = std::thread([this]() {
        process_alerts();
    });
    
    spdlog::info("[Alerter] Started background alert processing");
}

void Alerter::stop() {
    if (!running_.exchange(false)) {
        return; // Already stopped
    }
    
    queue_cv_.notify_all();
    
    if (worker_thread_.joinable()) {
        worker_thread_.join();
    }
    
    spdlog::info("[Alerter] Stopped background alert processing");
}

void Alerter::process_alerts() {
    while (running_) {
        std::unique_lock lock(queue_mutex_);
        
        queue_cv_.wait_for(lock, std::chrono::milliseconds(100), [this] {
            return !alert_queue_.empty() || !running_;
        });
        
        while (!alert_queue_.empty()) {
            Alert alert = std::move(alert_queue_.front());
            alert_queue_.pop();
            lock.unlock();
            
            send_to_channels(alert);
            
            lock.lock();
        }
    }
    
    // Drain remaining alerts
    std::lock_guard drain_lock(queue_mutex_);
    while (!alert_queue_.empty()) {
        send_to_channels(alert_queue_.front());
        alert_queue_.pop();
    }
}

// =============================================================================
// Channel Management
// =============================================================================

void Alerter::add_channel(std::shared_ptr<AlertChannel> channel) {
    std::lock_guard lock(channels_mutex_);
    channels_.push_back(std::move(channel));
    spdlog::info("[Alerter] Added alert channel: {}", channels_.back()->name());
}

void Alerter::remove_channel(const std::string& name) {
    std::lock_guard lock(channels_mutex_);
    channels_.erase(
        std::remove_if(channels_.begin(), channels_.end(),
            [&name](const auto& ch) { return ch->name() == name; }),
        channels_.end());
}

AlertChannel* Alerter::get_channel(const std::string& name) {
    std::lock_guard lock(channels_mutex_);
    for (auto& ch : channels_) {
        if (ch->name() == name) {
            return ch.get();
        }
    }
    return nullptr;
}

// =============================================================================
// Send Alerts
// =============================================================================

void Alerter::alert(AlertType type, AlertSeverity severity,
                    const std::string& title, const std::string& message,
                    const std::string& source) {
    // Check if type is suppressed
    auto& suppressed = config_.suppressed_types;
    if (std::find(suppressed.begin(), suppressed.end(), type) != suppressed.end()) {
        return;
    }
    
    // Check throttling
    if (should_throttle(type)) {
        stats_.alerts_throttled++;
        spdlog::debug("[Alerter] Alert throttled: {}", to_string(type));
        return;
    }
    
    // Create alert
    Alert alert;
    alert.id = generate_alert_id();
    alert.type = type;
    alert.severity = severity;
    alert.title = title;
    alert.message = message;
    alert.source = source.empty() ? "MFT System" : source;
    alert.timestamp = std::chrono::system_clock::now();
    
    // Update throttle
    update_throttle(type);
    
    // Queue for async processing
    {
        std::lock_guard lock(queue_mutex_);
        alert_queue_.push(std::move(alert));
    }
    queue_cv_.notify_one();
    
    stats_.alerts_sent++;
}

void Alerter::info(const std::string& title, const std::string& message,
                   AlertType type) {
    alert(type, AlertSeverity::INFO, title, message);
}

void Alerter::warning(const std::string& title, const std::string& message,
                      AlertType type) {
    alert(type, AlertSeverity::WARNING, title, message);
}

void Alerter::critical(const std::string& title, const std::string& message,
                       AlertType type) {
    alert(type, AlertSeverity::CRITICAL, title, message);
}

// =============================================================================
// Trading-Specific Alerts
// =============================================================================

void Alerter::trade_entry(const std::string& symbol, const std::string& strategy,
                          double price, int quantity) {
    std::stringstream msg;
    msg << "Symbol: " << symbol << "\n";
    msg << "Strategy: " << strategy << "\n";
    msg << "Price: ₹" << std::fixed << std::setprecision(2) << price << "\n";
    msg << "Quantity: " << quantity;
    
    alert(AlertType::TRADE_ENTRY, AlertSeverity::INFO,
          "New Trade Entry", msg.str());
}

void Alerter::trade_exit(const std::string& symbol, double entry_price,
                         double exit_price, double pnl, int quantity) {
    std::stringstream msg;
    msg << "Symbol: " << symbol << "\n";
    msg << "Entry: ₹" << std::fixed << std::setprecision(2) << entry_price << "\n";
    msg << "Exit: ₹" << exit_price << "\n";
    msg << "P&L: ₹" << pnl << "\n";
    msg << "Quantity: " << quantity;
    
    AlertSeverity severity = (pnl >= 0) ? AlertSeverity::INFO : AlertSeverity::WARNING;
    alert(AlertType::TRADE_EXIT, severity, "Trade Exit", msg.str());
}

void Alerter::kill_switch_activated(const std::string& switch_type,
                                     const std::string& reason) {
    std::stringstream msg;
    msg << "Switch: " << switch_type << "\n";
    msg << "Reason: " << reason;
    
    alert(AlertType::KILL_SWITCH, AlertSeverity::CRITICAL,
          "🛑 KILL SWITCH ACTIVATED", msg.str());
}

void Alerter::risk_breach(const std::string& limit_type, double current, double limit) {
    std::stringstream msg;
    msg << "Limit Type: " << limit_type << "\n";
    msg << "Current: " << std::fixed << std::setprecision(2) << current << "\n";
    msg << "Limit: " << limit;
    
    alert(AlertType::RISK_BREACH, AlertSeverity::CRITICAL,
          "Risk Limit Breached", msg.str());
}

void Alerter::api_error(const std::string& endpoint, const std::string& error) {
    std::stringstream msg;
    msg << "Endpoint: " << endpoint << "\n";
    msg << "Error: " << error;
    
    alert(AlertType::API_ERROR, AlertSeverity::WARNING,
          "API Error", msg.str());
}

void Alerter::service_error(const std::string& service, const std::string& error) {
    std::stringstream msg;
    msg << "Service: " << service << "\n";
    msg << "Error: " << error;
    
    alert(AlertType::SERVICE_ERROR, AlertSeverity::WARNING,
          "Service Error", msg.str());
}

// =============================================================================
// Throttling
// =============================================================================

bool Alerter::is_throttled(AlertType type) const {
    std::lock_guard lock(throttle_mutex_);
    auto it = last_alert_time_.find(type);
    if (it == last_alert_time_.end()) {
        return false;
    }
    
    auto elapsed = std::chrono::duration_cast<std::chrono::seconds>(
        std::chrono::steady_clock::now() - it->second);
    return elapsed.count() < config_.throttle_seconds;
}

bool Alerter::should_throttle(AlertType type) {
    // Check per-minute limit
    auto now = std::chrono::steady_clock::now();
    auto minute_elapsed = std::chrono::duration_cast<std::chrono::seconds>(
        now - minute_start_);
    
    if (minute_elapsed.count() >= 60) {
        alerts_this_minute_ = 0;
        minute_start_ = now;
    }
    
    if (alerts_this_minute_ >= config_.max_alerts_per_minute) {
        return true;
    }
    
    // Check per-type throttle
    return is_throttled(type);
}

void Alerter::update_throttle(AlertType type) {
    std::lock_guard lock(throttle_mutex_);
    last_alert_time_[type] = std::chrono::steady_clock::now();
    alerts_this_minute_++;
}

void Alerter::clear_throttle(AlertType type) {
    std::lock_guard lock(throttle_mutex_);
    last_alert_time_.erase(type);
}

void Alerter::clear_all_throttles() {
    std::lock_guard lock(throttle_mutex_);
    last_alert_time_.clear();
    alerts_this_minute_ = 0;
}

// =============================================================================
// Internal Methods
// =============================================================================

void Alerter::send_to_channels(const Alert& alert) {
    std::lock_guard lock(channels_mutex_);
    
    for (auto& channel : channels_) {
        if (!channel->is_enabled()) {
            continue;
        }
        
        if (alert.severity < channel->min_severity()) {
            continue;
        }
        
        try {
            if (!channel->send(alert)) {
                stats_.alerts_failed++;
                spdlog::warn("[Alerter] Failed to send alert via {}",
                             channel->name());
            }
        } catch (const std::exception& e) {
            stats_.alerts_failed++;
            spdlog::error("[Alerter] Exception sending via {}: {}",
                          channel->name(), e.what());
        }
    }
    
    // Always log
    spdlog::info("{}", alert.format_log());
}

std::string Alerter::generate_alert_id() {
    static std::random_device rd;
    static std::mt19937_64 gen(rd());
    static std::uniform_int_distribution<uint64_t> dist;
    
    std::stringstream ss;
    ss << std::hex << dist(gen);
    return ss.str();
}

void Alerter::update_config(const AlerterConfig& config) {
    config_ = config;
}

// =============================================================================
// Global Instance
// =============================================================================

static std::unique_ptr<Alerter> g_alerter;
static std::once_flag g_alerter_init;

Alerter& get_alerter() {
    std::call_once(g_alerter_init, []() {
        g_alerter = std::make_unique<Alerter>();
        g_alerter->start();
    });
    return *g_alerter;
}

void init_alerter(const AlerterConfig& config) {
    if (g_alerter) {
        g_alerter->update_config(config);
    } else {
        g_alerter = std::make_unique<Alerter>(config);
        g_alerter->start();
    }
}

} // namespace mft::monitoring

