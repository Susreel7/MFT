#pragma once

/**
 * @file config_manager.h
 * @brief Configuration Manager for MFT Trading System
 * 
 * Provides centralized configuration management with:
 * - YAML file loading and parsing
 * - Configuration validation
 * - Type-safe getters for all parameters
 * - Hot-reload capability for runtime updates
 * - Thread-safe access
 */

#include <string>
#include <memory>
#include <mutex>
#include <atomic>
#include <functional>
#include <chrono>
#include <optional>
#include <vector>
#include <unordered_map>
#include <filesystem>

#include <yaml-cpp/yaml.h>
#include <spdlog/spdlog.h>

namespace mft {
namespace config {

// =============================================================================
// Configuration Structures
// =============================================================================

/**
 * @brief Trading time configuration
 */
struct TradingHours {
    std::string market_open;        // "09:15"
    std::string trading_start;      // "09:25"
    std::string new_entry_stop;     // "14:45"
    std::string force_exit;         // "15:15"
    std::string market_close;       // "15:30"
    
    // Parsed time components for fast comparison
    std::chrono::minutes trading_start_mins;
    std::chrono::minutes new_entry_stop_mins;
    std::chrono::minutes force_exit_mins;
};

/**
 * @brief Capital configuration
 */
struct CapitalConfig {
    double total_capital{200000.0};
    double deployed_capital{200000.0};
    double reserve_capital{0.0};
};

/**
 * @brief Position limits configuration
 */
struct PositionLimits {
    int max_open_positions{1};
    int max_trades_per_day{3};
    bool pyramiding_allowed{false};
    bool averaging_down_allowed{false};
};

/**
 * @brief Risk parameters configuration
 */
struct RiskParameters {
    double max_risk_per_trade{0.003};   // 0.3%
    double max_daily_loss{0.015};       // 1.5%
    double max_margin_usage{0.40};      // 40%
    
    // Calculated absolute values (based on capital)
    double max_risk_per_trade_abs{0.0};
    double max_daily_loss_abs{0.0};
    double max_margin_usage_abs{0.0};
};

/**
 * @brief Instrument configuration
 */
struct InstrumentConfig {
    std::string symbol;
    std::string exchange;
    std::string segment;
    int lot_size{25};
    double tick_size{0.05};
    int strike_interval{50};
    std::string expiry_day;
    std::string tradingsymbol_format;
};

/**
 * @brief Order settings configuration
 */
struct OrderSettings {
    std::string order_type{"LIMIT"};
    bool market_orders_allowed{false};
    std::string spread_entry_sequence{"hedge_first"};
    std::string spread_exit_sequence{"main_first"};
    double partial_fill_threshold{0.60};
    int order_timeout_seconds{30};
    int max_order_retries{3};
    int retry_delay_ms{500};
    int price_improvement_ticks{2};
};

/**
 * @brief Slippage configuration
 */
struct SlippageConfig {
    double max_slippage_percent{0.10};
    double expected_slippage_percent{0.05};
    double liquidity_factor{0.02};
    double volatility_factor{0.01};
};

/**
 * @brief Complete trading configuration
 */
struct TradingConfig {
    TradingHours trading_hours;
    CapitalConfig capital;
    PositionLimits position_limits;
    RiskParameters risk_parameters;
    std::unordered_map<std::string, InstrumentConfig> instruments;
    std::string default_instrument{"nifty"};
    OrderSettings order_settings;
    SlippageConfig slippage;
    std::string execution_mode{"paper"};
};

// =============================================================================
// Risk Configuration Structures
// =============================================================================

/**
 * @brief Kill switch configuration
 */
struct KillSwitchConfig {
    bool enabled{true};
    double threshold{0.0};
    std::string action;
    std::string alert_priority;
    std::string recovery;
    int pause_duration_minutes{0};
    double size_reduction_factor{1.0};
};

/**
 * @brief Greek limit configuration
 */
struct GreekLimit {
    bool enabled{true};
    double max_positive{0.0};
    double max_negative{0.0};
    double warning_threshold{0.80};
    std::string action_on_breach;
};

/**
 * @brief Greek limits collection
 */
struct GreekLimits {
    GreekLimit delta;
    GreekLimit gamma;
    GreekLimit vega;
    GreekLimit theta;
};

/**
 * @brief Margin limits configuration
 */
struct MarginLimits {
    double max_utilization{0.40};
    double warning_threshold{0.35};
    double peak_buffer_percent{0.20};
    double intraday_spike_allowance{1.5};
    double margin_call_threshold{0.80};
};

/**
 * @brief Liquidity requirements
 */
struct LiquidityRequirements {
    double max_bid_ask_spread_percent{0.02};
    int min_volume_contracts{50};
    double max_order_size_percent{0.10};
    int min_open_interest{1000};
};

/**
 * @brief Complete risk configuration
 */
struct RiskConfig {
    std::unordered_map<std::string, KillSwitchConfig> kill_switches;
    GreekLimits greek_limits;
    MarginLimits margin_limits;
    LiquidityRequirements liquidity_requirements;
};

// =============================================================================
// Strategy Configuration Structures
// =============================================================================

/**
 * @brief Strategy entry conditions
 */
struct EntryConditions {
    std::vector<std::string> allowed_regimes;
    double min_confidence{0.65};
    std::string time_start;
    std::string time_end;
    double max_iv_percentile{70.0};
    double min_iv_percentile{20.0};
};

/**
 * @brief Strategy exit conditions
 */
struct ExitConditions {
    double target_percent{0.0};
    std::string target_type;
    double stop_loss_percent{0.0};
    std::string stop_loss_type;
    bool time_stop_enabled{true};
    int max_holding_minutes{20};
    std::vector<std::string> exit_on_regimes;
};

/**
 * @brief Trade structure configuration
 */
struct TradeStructure {
    std::string spread_type;
    int spread_width_points{50};
    std::string long_strike;
    std::string short_strike;
    std::string expiry_preference;
    int min_days_to_expiry{1};
};

/**
 * @brief Individual strategy configuration
 */
struct StrategyParams {
    bool enabled{true};
    std::string name;
    std::string description;
    EntryConditions entry;
    ExitConditions exit;
    TradeStructure structure;
    double max_risk_per_trade{0.003};
};

/**
 * @brief Complete strategy configuration
 */
struct StrategyConfig {
    std::unordered_map<std::string, std::vector<std::string>> regime_strategy_map;
    std::vector<std::string> enabled_strategies;
    std::unordered_map<std::string, int> strategy_priority;
    std::unordered_map<std::string, StrategyParams> strategies;
};

// =============================================================================
// Credentials Structure
// =============================================================================

/**
 * @brief Zerodha API credentials
 */
struct ZerodhaCredentials {
    std::string api_key;
    std::string api_secret;
    std::string access_token;
    std::string user_id;
    std::string request_token;
};

/**
 * @brief Database credentials
 */
struct DatabaseCredentials {
    std::string host;
    int port{5432};
    std::string database;
    std::string username;
    std::string password;
    std::string ssl_mode;
};

/**
 * @brief Telegram bot credentials
 */
struct TelegramCredentials {
    bool enabled{false};
    std::string bot_token;
    std::string chat_id;
};

/**
 * @brief Complete credentials configuration
 */
struct Credentials {
    ZerodhaCredentials zerodha;
    DatabaseCredentials postgresql;
    DatabaseCredentials timescaledb;
    std::string redis_host;
    int redis_port{6379};
    std::string redis_password;
    TelegramCredentials telegram;
    std::string environment{"development"};
};

// =============================================================================
// Configuration Manager Class
// =============================================================================

/**
 * @brief Callback type for configuration reload notifications
 */
using ConfigReloadCallback = std::function<void()>;

/**
 * @brief Configuration validation error
 */
struct ConfigValidationError {
    std::string config_file;
    std::string field;
    std::string message;
};

/**
 * @brief Configuration Manager - Singleton class for managing all configurations
 */
class ConfigManager {
public:
    /**
     * @brief Get singleton instance
     */
    static ConfigManager& instance();
    
    /**
     * @brief Initialize with config directory path
     * @param config_dir Path to configuration directory
     * @return true if initialization successful
     */
    bool initialize(const std::filesystem::path& config_dir);
    
    /**
     * @brief Check if manager is initialized
     */
    bool isInitialized() const { return initialized_.load(); }
    
    // =========================================================================
    // Configuration Loading
    // =========================================================================
    
    /**
     * @brief Load all configuration files
     * @return true if all configs loaded successfully
     */
    bool loadAll();
    
    /**
     * @brief Load trading configuration
     */
    bool loadTradingConfig();
    
    /**
     * @brief Load risk configuration
     */
    bool loadRiskConfig();
    
    /**
     * @brief Load strategy configuration
     */
    bool loadStrategyConfig();
    
    /**
     * @brief Load credentials (from secure file)
     */
    bool loadCredentials();
    
    // =========================================================================
    // Configuration Access (Thread-Safe)
    // =========================================================================
    
    /**
     * @brief Get trading configuration
     */
    TradingConfig getTradingConfig() const;
    
    /**
     * @brief Get risk configuration
     */
    RiskConfig getRiskConfig() const;
    
    /**
     * @brief Get strategy configuration
     */
    StrategyConfig getStrategyConfig() const;
    
    /**
     * @brief Get credentials
     */
    Credentials getCredentials() const;
    
    // =========================================================================
    // Convenience Getters
    // =========================================================================
    
    // Trading hours
    TradingHours getTradingHours() const;
    bool isWithinTradingHours() const;
    bool isWithinEntryWindow() const;
    bool shouldForceExit() const;
    
    // Capital and risk
    double getTotalCapital() const;
    double getMaxRiskPerTrade() const;
    double getMaxRiskPerTradeAbsolute() const;
    double getMaxDailyLoss() const;
    double getMaxDailyLossAbsolute() const;
    double getMaxMarginUsage() const;
    
    // Position limits
    int getMaxOpenPositions() const;
    int getMaxTradesPerDay() const;
    
    // Instrument
    InstrumentConfig getInstrument(const std::string& symbol) const;
    InstrumentConfig getDefaultInstrument() const;
    int getLotSize(const std::string& symbol) const;
    int getStrikeInterval(const std::string& symbol) const;
    
    // Kill switches
    KillSwitchConfig getKillSwitchConfig(const std::string& name) const;
    
    // Greek limits
    GreekLimits getGreekLimits() const;
    
    // Strategy
    StrategyParams getStrategyParams(const std::string& strategy_name) const;
    std::vector<std::string> getStrategiesForRegime(const std::string& regime) const;
    bool isStrategyEnabled(const std::string& strategy_name) const;
    
    // Execution mode
    std::string getExecutionMode() const;
    bool isLiveMode() const;
    bool isPaperMode() const;
    
    // =========================================================================
    // Hot Reload
    // =========================================================================
    
    /**
     * @brief Enable hot reload with file watching
     * @param interval_seconds Check interval for file changes
     */
    void enableHotReload(int interval_seconds = 5);
    
    /**
     * @brief Disable hot reload
     */
    void disableHotReload();
    
    /**
     * @brief Manually trigger reload
     * @return true if reload successful
     */
    bool reload();
    
    /**
     * @brief Register callback for reload notifications
     * @param callback Function to call after reload
     */
    void registerReloadCallback(ConfigReloadCallback callback);
    
    // =========================================================================
    // Validation
    // =========================================================================
    
    /**
     * @brief Validate all configurations
     * @return Vector of validation errors (empty if valid)
     */
    std::vector<ConfigValidationError> validate() const;
    
    /**
     * @brief Check if configurations are valid
     */
    bool isValid() const;
    
    // =========================================================================
    // Utility
    // =========================================================================
    
    /**
     * @brief Get configuration directory path
     */
    std::filesystem::path getConfigDir() const { return config_dir_; }
    
    /**
     * @brief Get last reload timestamp
     */
    std::chrono::system_clock::time_point getLastReloadTime() const;
    
    /**
     * @brief Get raw YAML node (for advanced access)
     */
    YAML::Node getRawConfig(const std::string& config_name) const;
    
private:
    // Singleton implementation
    ConfigManager() = default;
    ~ConfigManager() = default;
    ConfigManager(const ConfigManager&) = delete;
    ConfigManager& operator=(const ConfigManager&) = delete;
    
    // Internal loading methods
    bool loadYamlFile(const std::string& filename, YAML::Node& node);
    void parseTradingConfig(const YAML::Node& node);
    void parseRiskConfig(const YAML::Node& node);
    void parseStrategyConfig(const YAML::Node& node);
    void parseCredentials(const YAML::Node& node);
    
    // Validation helpers
    void validateTradingConfig(std::vector<ConfigValidationError>& errors) const;
    void validateRiskConfig(std::vector<ConfigValidationError>& errors) const;
    void validateStrategyConfig(std::vector<ConfigValidationError>& errors) const;
    
    // Time parsing helper
    std::chrono::minutes parseTimeToMinutes(const std::string& time_str) const;
    
    // Calculate derived values
    void calculateDerivedValues();
    
    // Hot reload worker
    void hotReloadWorker();
    
private:
    std::filesystem::path config_dir_;
    std::atomic<bool> initialized_{false};
    
    // Configuration data (protected by mutex)
    mutable std::mutex config_mutex_;
    TradingConfig trading_config_;
    RiskConfig risk_config_;
    StrategyConfig strategy_config_;
    Credentials credentials_;
    
    // Raw YAML nodes
    std::unordered_map<std::string, YAML::Node> raw_configs_;
    
    // File modification times for hot reload
    std::unordered_map<std::string, std::filesystem::file_time_type> file_mod_times_;
    
    // Hot reload
    std::atomic<bool> hot_reload_enabled_{false};
    std::atomic<bool> hot_reload_running_{false};
    int hot_reload_interval_seconds_{5};
    std::vector<ConfigReloadCallback> reload_callbacks_;
    
    // Last reload time
    std::chrono::system_clock::time_point last_reload_time_;
    
    // Logger
    std::shared_ptr<spdlog::logger> logger_;
};

// =============================================================================
// Inline Implementations
// =============================================================================

inline ConfigManager& ConfigManager::instance() {
    static ConfigManager instance;
    return instance;
}

} // namespace config
} // namespace mft

// Convenience macro for accessing config manager
#define CONFIG mft::config::ConfigManager::instance()

