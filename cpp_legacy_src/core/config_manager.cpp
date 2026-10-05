/**
 * @file config_manager.cpp
 * @brief Implementation of Configuration Manager for MFT Trading System
 */

#include "config_manager.h"

#include <fstream>
#include <thread>
#include <sstream>
#include <iomanip>
#include <ctime>

namespace mft {
namespace config {

// =============================================================================
// Initialization
// =============================================================================

bool ConfigManager::initialize(const std::filesystem::path& config_dir) {
    if (initialized_.load()) {
        spdlog::warn("ConfigManager already initialized");
        return true;
    }
    
    config_dir_ = config_dir;
    
    // Create logger
    logger_ = spdlog::get("config");
    if (!logger_) {
        logger_ = spdlog::default_logger();
    }
    
    // Verify config directory exists
    if (!std::filesystem::exists(config_dir_)) {
        logger_->error("Config directory does not exist: {}", config_dir_.string());
        return false;
    }
    
    // Load all configurations
    if (!loadAll()) {
        logger_->error("Failed to load configurations");
        return false;
    }
    
    // Validate configurations
    auto errors = validate();
    if (!errors.empty()) {
        for (const auto& error : errors) {
            logger_->error("Config validation error in {}: {} - {}", 
                         error.config_file, error.field, error.message);
        }
        return false;
    }
    
    initialized_.store(true);
    last_reload_time_ = std::chrono::system_clock::now();
    
    logger_->info("ConfigManager initialized successfully from: {}", config_dir_.string());
    return true;
}

// =============================================================================
// Configuration Loading
// =============================================================================

bool ConfigManager::loadAll() {
    bool success = true;
    
    success &= loadTradingConfig();
    success &= loadRiskConfig();
    success &= loadStrategyConfig();
    
    // Credentials are optional (may not exist in all environments)
    if (std::filesystem::exists(config_dir_ / "credentials.yaml")) {
        success &= loadCredentials();
    } else {
        logger_->warn("credentials.yaml not found - using defaults");
    }
    
    if (success) {
        calculateDerivedValues();
    }
    
    return success;
}

bool ConfigManager::loadYamlFile(const std::string& filename, YAML::Node& node) {
    auto filepath = config_dir_ / filename;
    
    if (!std::filesystem::exists(filepath)) {
        logger_->error("Config file not found: {}", filepath.string());
        return false;
    }
    
    try {
        node = YAML::LoadFile(filepath.string());
        
        // Store file modification time for hot reload
        file_mod_times_[filename] = std::filesystem::last_write_time(filepath);
        
        // Store raw config
        raw_configs_[filename] = node;
        
        logger_->debug("Loaded config file: {}", filename);
        return true;
    }
    catch (const YAML::Exception& e) {
        logger_->error("YAML parse error in {}: {}", filename, e.what());
        return false;
    }
    catch (const std::exception& e) {
        logger_->error("Error loading {}: {}", filename, e.what());
        return false;
    }
}

bool ConfigManager::loadTradingConfig() {
    YAML::Node node;
    if (!loadYamlFile("trading_config.yaml", node)) {
        return false;
    }
    
    std::lock_guard<std::mutex> lock(config_mutex_);
    parseTradingConfig(node);
    return true;
}

bool ConfigManager::loadRiskConfig() {
    YAML::Node node;
    if (!loadYamlFile("risk_config.yaml", node)) {
        return false;
    }
    
    std::lock_guard<std::mutex> lock(config_mutex_);
    parseRiskConfig(node);
    return true;
}

bool ConfigManager::loadStrategyConfig() {
    YAML::Node node;
    if (!loadYamlFile("strategy_config.yaml", node)) {
        return false;
    }
    
    std::lock_guard<std::mutex> lock(config_mutex_);
    parseStrategyConfig(node);
    return true;
}

bool ConfigManager::loadCredentials() {
    YAML::Node node;
    if (!loadYamlFile("credentials.yaml", node)) {
        return false;
    }
    
    std::lock_guard<std::mutex> lock(config_mutex_);
    parseCredentials(node);
    return true;
}

// =============================================================================
// Configuration Parsing
// =============================================================================

void ConfigManager::parseTradingConfig(const YAML::Node& node) {
    // Trading hours
    if (node["trading_hours"]) {
        auto& th = node["trading_hours"];
        trading_config_.trading_hours.market_open = th["market_open"].as<std::string>("09:15");
        trading_config_.trading_hours.trading_start = th["trading_start"].as<std::string>("09:25");
        trading_config_.trading_hours.new_entry_stop = th["new_entry_stop"].as<std::string>("14:45");
        trading_config_.trading_hours.force_exit = th["force_exit"].as<std::string>("15:15");
        trading_config_.trading_hours.market_close = th["market_close"].as<std::string>("15:30");
        
        // Parse to minutes for fast comparison
        trading_config_.trading_hours.trading_start_mins = 
            parseTimeToMinutes(trading_config_.trading_hours.trading_start);
        trading_config_.trading_hours.new_entry_stop_mins = 
            parseTimeToMinutes(trading_config_.trading_hours.new_entry_stop);
        trading_config_.trading_hours.force_exit_mins = 
            parseTimeToMinutes(trading_config_.trading_hours.force_exit);
    }
    
    // Capital
    if (node["capital"]) {
        auto& cap = node["capital"];
        trading_config_.capital.total_capital = cap["total_capital"].as<double>(200000.0);
        trading_config_.capital.deployed_capital = cap["deployed_capital"].as<double>(200000.0);
        trading_config_.capital.reserve_capital = cap["reserve_capital"].as<double>(0.0);
    }
    
    // Position limits
    if (node["position_limits"]) {
        auto& pl = node["position_limits"];
        trading_config_.position_limits.max_open_positions = pl["max_open_positions"].as<int>(1);
        trading_config_.position_limits.max_trades_per_day = pl["max_trades_per_day"].as<int>(3);
        trading_config_.position_limits.pyramiding_allowed = pl["pyramiding_allowed"].as<bool>(false);
        trading_config_.position_limits.averaging_down_allowed = pl["averaging_down_allowed"].as<bool>(false);
    }
    
    // Risk parameters
    if (node["risk_parameters"]) {
        auto& rp = node["risk_parameters"];
        trading_config_.risk_parameters.max_risk_per_trade = rp["max_risk_per_trade"].as<double>(0.003);
        trading_config_.risk_parameters.max_daily_loss = rp["max_daily_loss"].as<double>(0.015);
        trading_config_.risk_parameters.max_margin_usage = rp["max_margin_usage"].as<double>(0.40);
    }
    
    // Instruments
    if (node["instruments"]) {
        for (const auto& inst : node["instruments"]) {
            std::string name = inst.first.as<std::string>();
            auto& data = inst.second;
            
            InstrumentConfig config;
            config.symbol = data["symbol"].as<std::string>(name);
            config.exchange = data["exchange"].as<std::string>("NSE");
            config.segment = data["segment"].as<std::string>("NFO");
            config.lot_size = data["lot_size"].as<int>(25);
            config.tick_size = data["tick_size"].as<double>(0.05);
            config.strike_interval = data["strike_interval"].as<int>(50);
            config.expiry_day = data["expiry_day"].as<std::string>("thursday");
            config.tradingsymbol_format = data["tradingsymbol_format"].as<std::string>("");
            
            trading_config_.instruments[name] = config;
        }
    }
    
    // Default instrument
    trading_config_.default_instrument = node["default_instrument"].as<std::string>("nifty");
    
    // Order settings
    if (node["order_settings"]) {
        auto& os = node["order_settings"];
        trading_config_.order_settings.order_type = os["order_type"].as<std::string>("LIMIT");
        trading_config_.order_settings.market_orders_allowed = os["market_orders_allowed"].as<bool>(false);
        trading_config_.order_settings.spread_entry_sequence = os["spread_entry_sequence"].as<std::string>("hedge_first");
        trading_config_.order_settings.spread_exit_sequence = os["spread_exit_sequence"].as<std::string>("main_first");
        trading_config_.order_settings.partial_fill_threshold = os["partial_fill_threshold"].as<double>(0.60);
        trading_config_.order_settings.order_timeout_seconds = os["order_timeout_seconds"].as<int>(30);
        trading_config_.order_settings.max_order_retries = os["max_order_retries"].as<int>(3);
        trading_config_.order_settings.retry_delay_ms = os["retry_delay_ms"].as<int>(500);
        trading_config_.order_settings.price_improvement_ticks = os["price_improvement_ticks"].as<int>(2);
    }
    
    // Slippage
    if (node["slippage"]) {
        auto& sl = node["slippage"];
        trading_config_.slippage.max_slippage_percent = sl["max_slippage_percent"].as<double>(0.10);
        trading_config_.slippage.expected_slippage_percent = sl["expected_slippage_percent"].as<double>(0.05);
        trading_config_.slippage.liquidity_factor = sl["liquidity_factor"].as<double>(0.02);
        trading_config_.slippage.volatility_factor = sl["volatility_factor"].as<double>(0.01);
    }
    
    // Execution mode
    trading_config_.execution_mode = node["execution_mode"].as<std::string>("paper");
}

void ConfigManager::parseRiskConfig(const YAML::Node& node) {
    // Kill switches
    if (node["kill_switches"]) {
        auto& ks = node["kill_switches"];
        
        auto parseKillSwitch = [](const YAML::Node& n, const std::string& name) -> KillSwitchConfig {
            KillSwitchConfig config;
            config.enabled = n["enabled"].as<bool>(true);
            config.threshold = n["threshold"].as<double>(0.0);
            config.action = n["action"].as<std::string>("");
            config.alert_priority = n["alert_priority"].as<std::string>("MEDIUM");
            config.recovery = n["recovery"].as<std::string>("");
            config.pause_duration_minutes = n["pause_duration_minutes"].as<int>(0);
            config.size_reduction_factor = n["size_reduction_factor"].as<double>(1.0);
            return config;
        };
        
        if (ks["daily_loss_limit"]) {
            risk_config_.kill_switches["daily_loss_limit"] = parseKillSwitch(ks["daily_loss_limit"], "daily_loss_limit");
        }
        if (ks["consecutive_loss"]) {
            risk_config_.kill_switches["consecutive_loss"] = parseKillSwitch(ks["consecutive_loss"], "consecutive_loss");
        }
        if (ks["api_health"]) {
            risk_config_.kill_switches["api_health"] = parseKillSwitch(ks["api_health"], "api_health");
        }
        if (ks["iv_spike"]) {
            risk_config_.kill_switches["iv_spike"] = parseKillSwitch(ks["iv_spike"], "iv_spike");
        }
        if (ks["end_of_day"]) {
            risk_config_.kill_switches["end_of_day"] = parseKillSwitch(ks["end_of_day"], "end_of_day");
        }
        if (ks["emergency_stop"]) {
            risk_config_.kill_switches["emergency_stop"] = parseKillSwitch(ks["emergency_stop"], "emergency_stop");
        }
    }
    
    // Greek limits
    if (node["greek_limits"]) {
        auto& gl = node["greek_limits"];
        
        auto parseGreekLimit = [](const YAML::Node& n) -> GreekLimit {
            GreekLimit limit;
            limit.enabled = n["enabled"].as<bool>(true);
            limit.max_positive = n["max_positive"].as<double>(0.0);
            limit.max_negative = n["max_negative"].as<double>(0.0);
            limit.warning_threshold = n["warning_threshold"].as<double>(0.80);
            limit.action_on_breach = n["action_on_breach"].as<std::string>("no_new_trades");
            return limit;
        };
        
        if (gl["delta"]) risk_config_.greek_limits.delta = parseGreekLimit(gl["delta"]);
        if (gl["gamma"]) risk_config_.greek_limits.gamma = parseGreekLimit(gl["gamma"]);
        if (gl["vega"]) risk_config_.greek_limits.vega = parseGreekLimit(gl["vega"]);
        if (gl["theta"]) risk_config_.greek_limits.theta = parseGreekLimit(gl["theta"]);
    }
    
    // Margin limits
    if (node["margin_limits"]) {
        auto& ml = node["margin_limits"];
        if (ml["max_utilization"]) {
            risk_config_.margin_limits.max_utilization = ml["max_utilization"]["threshold"].as<double>(0.40);
            risk_config_.margin_limits.warning_threshold = ml["max_utilization"]["warning_threshold"].as<double>(0.35);
        }
        if (ml["peak_margin"]) {
            risk_config_.margin_limits.peak_buffer_percent = ml["peak_margin"]["buffer_percent"].as<double>(0.20);
            risk_config_.margin_limits.intraday_spike_allowance = ml["peak_margin"]["intraday_spike_allowance"].as<double>(1.5);
        }
        if (ml["margin_call"]) {
            risk_config_.margin_limits.margin_call_threshold = ml["margin_call"]["threshold"].as<double>(0.80);
        }
    }
    
    // Liquidity requirements
    if (node["liquidity_requirements"]) {
        auto& lr = node["liquidity_requirements"];
        risk_config_.liquidity_requirements.max_bid_ask_spread_percent = lr["max_bid_ask_spread_percent"].as<double>(0.02);
        risk_config_.liquidity_requirements.min_volume_contracts = lr["min_volume_contracts"].as<int>(50);
        risk_config_.liquidity_requirements.max_order_size_percent = lr["max_order_size_percent"].as<double>(0.10);
        risk_config_.liquidity_requirements.min_open_interest = lr["min_open_interest"].as<int>(1000);
    }
}

void ConfigManager::parseStrategyConfig(const YAML::Node& node) {
    // Global settings
    if (node["global"]) {
        auto& global = node["global"];
        
        // Regime-strategy map
        if (global["regime_strategy_map"]) {
            for (const auto& regime : global["regime_strategy_map"]) {
                std::string regime_name = regime.first.as<std::string>();
                std::vector<std::string> strategies;
                if (regime.second.IsSequence()) {
                    for (const auto& s : regime.second) {
                        strategies.push_back(s.as<std::string>());
                    }
                }
                strategy_config_.regime_strategy_map[regime_name] = strategies;
            }
        }
        
        // Enabled strategies
        if (global["enabled_strategies"]) {
            for (const auto& s : global["enabled_strategies"]) {
                strategy_config_.enabled_strategies.push_back(s.as<std::string>());
            }
        }
        
        // Strategy priority
        if (global["strategy_priority"]) {
            for (const auto& p : global["strategy_priority"]) {
                strategy_config_.strategy_priority[p.first.as<std::string>()] = p.second.as<int>();
            }
        }
    }
    
    // Parse individual strategies
    auto parseStrategy = [this](const YAML::Node& n, const std::string& name) -> StrategyParams {
        StrategyParams params;
        params.name = name;
        params.enabled = n["enabled"].as<bool>(true);
        params.description = n["description"].as<std::string>("");
        
        // Entry conditions
        if (n["entry_conditions"]) {
            auto& ec = n["entry_conditions"];
            if (ec["allowed_regimes"]) {
                for (const auto& r : ec["allowed_regimes"]) {
                    params.entry.allowed_regimes.push_back(r.as<std::string>());
                }
            }
            params.entry.min_confidence = ec["min_confidence"].as<double>(0.65);
            if (ec["time_window"]) {
                params.entry.time_start = ec["time_window"]["start"].as<std::string>("09:25");
                params.entry.time_end = ec["time_window"]["end"].as<std::string>("14:45");
            }
            if (ec["iv_conditions"]) {
                params.entry.max_iv_percentile = ec["iv_conditions"]["max_iv_percentile"].as<double>(70.0);
                params.entry.min_iv_percentile = ec["iv_conditions"]["min_iv_percentile"].as<double>(20.0);
            }
        }
        
        // Exit conditions
        if (n["exit_conditions"]) {
            auto& ex = n["exit_conditions"];
            if (ex["target"]) {
                params.exit.target_type = ex["target"]["type"].as<std::string>("");
                params.exit.target_percent = ex["target"]["value"].as<double>(0.0);
            }
            if (ex["stop_loss"]) {
                params.exit.stop_loss_type = ex["stop_loss"]["type"].as<std::string>("");
                params.exit.stop_loss_percent = ex["stop_loss"]["value"].as<double>(0.0);
            }
            if (ex["time_stop"]) {
                params.exit.time_stop_enabled = ex["time_stop"]["enabled"].as<bool>(true);
                params.exit.max_holding_minutes = ex["time_stop"]["max_holding_minutes"].as<int>(20);
            }
            if (ex["regime_exit"] && ex["regime_exit"]["exit_on_regimes"]) {
                for (const auto& r : ex["regime_exit"]["exit_on_regimes"]) {
                    params.exit.exit_on_regimes.push_back(r.as<std::string>());
                }
            }
        }
        
        // Trade structure
        if (n["trade_structure"]) {
            auto& ts = n["trade_structure"];
            params.structure.spread_type = ts["spread_type"].as<std::string>("");
            params.structure.spread_width_points = ts["spread_width_points"].as<int>(50);
            params.structure.long_strike = ts["long_strike"].as<std::string>("ATM");
            params.structure.short_strike = ts["short_strike"].as<std::string>("OTM");
            params.structure.expiry_preference = ts["expiry_preference"].as<std::string>("weekly_current");
            params.structure.min_days_to_expiry = ts["min_days_to_expiry"].as<int>(1);
        }
        
        // Risk
        if (n["risk"]) {
            params.max_risk_per_trade = n["risk"]["max_risk_per_trade"].as<double>(0.003);
        }
        
        return params;
    };
    
    // Parse debit spread
    if (node["debit_spread"]) {
        strategy_config_.strategies["debit_spread"] = parseStrategy(node["debit_spread"], "debit_spread");
    }
    
    // Parse controlled straddle
    if (node["controlled_straddle"]) {
        strategy_config_.strategies["controlled_straddle"] = parseStrategy(node["controlled_straddle"], "controlled_straddle");
    }
    
    // Parse IV crush spread
    if (node["iv_crush_spread"]) {
        strategy_config_.strategies["iv_crush_spread"] = parseStrategy(node["iv_crush_spread"], "iv_crush_spread");
    }
}

void ConfigManager::parseCredentials(const YAML::Node& node) {
    // Zerodha
    if (node["zerodha"]) {
        auto& z = node["zerodha"];
        credentials_.zerodha.api_key = z["api_key"].as<std::string>("");
        credentials_.zerodha.api_secret = z["api_secret"].as<std::string>("");
        credentials_.zerodha.access_token = z["access_token"].as<std::string>("");
        credentials_.zerodha.user_id = z["user_id"].as<std::string>("");
        credentials_.zerodha.request_token = z["request_token"].as<std::string>("");
    }
    
    // PostgreSQL
    if (node["databases"] && node["databases"]["postgresql"]) {
        auto& pg = node["databases"]["postgresql"];
        credentials_.postgresql.host = pg["host"].as<std::string>("localhost");
        credentials_.postgresql.port = pg["port"].as<int>(5432);
        credentials_.postgresql.database = pg["database"].as<std::string>("mft_trading");
        credentials_.postgresql.username = pg["username"].as<std::string>("mft_user");
        credentials_.postgresql.password = pg["password"].as<std::string>("");
        credentials_.postgresql.ssl_mode = pg["ssl_mode"].as<std::string>("require");
    }
    
    // TimescaleDB
    if (node["databases"] && node["databases"]["timescaledb"]) {
        auto& ts = node["databases"]["timescaledb"];
        credentials_.timescaledb.host = ts["host"].as<std::string>("localhost");
        credentials_.timescaledb.port = ts["port"].as<int>(5432);
        credentials_.timescaledb.database = ts["database"].as<std::string>("mft_timeseries");
        credentials_.timescaledb.username = ts["username"].as<std::string>("mft_user");
        credentials_.timescaledb.password = ts["password"].as<std::string>("");
        credentials_.timescaledb.ssl_mode = ts["ssl_mode"].as<std::string>("require");
    }
    
    // Redis
    if (node["databases"] && node["databases"]["redis"]) {
        auto& r = node["databases"]["redis"];
        credentials_.redis_host = r["host"].as<std::string>("localhost");
        credentials_.redis_port = r["port"].as<int>(6379);
        credentials_.redis_password = r["password"].as<std::string>("");
    }
    
    // Telegram
    if (node["telegram"]) {
        auto& t = node["telegram"];
        credentials_.telegram.enabled = t["enabled"].as<bool>(false);
        credentials_.telegram.bot_token = t["bot_token"].as<std::string>("");
        credentials_.telegram.chat_id = t["chat_id"].as<std::string>("");
    }
    
    // Environment
    credentials_.environment = node["environment"].as<std::string>("development");
}

// =============================================================================
// Helper Methods
// =============================================================================

std::chrono::minutes ConfigManager::parseTimeToMinutes(const std::string& time_str) const {
    int hours = 0, minutes = 0;
    char colon;
    std::istringstream iss(time_str);
    iss >> hours >> colon >> minutes;
    return std::chrono::minutes(hours * 60 + minutes);
}

void ConfigManager::calculateDerivedValues() {
    std::lock_guard<std::mutex> lock(config_mutex_);
    
    double capital = trading_config_.capital.deployed_capital;
    
    trading_config_.risk_parameters.max_risk_per_trade_abs = 
        capital * trading_config_.risk_parameters.max_risk_per_trade;
    
    trading_config_.risk_parameters.max_daily_loss_abs = 
        capital * trading_config_.risk_parameters.max_daily_loss;
    
    trading_config_.risk_parameters.max_margin_usage_abs = 
        capital * trading_config_.risk_parameters.max_margin_usage;
    
    logger_->info("Calculated derived values - Max risk/trade: {:.2f}, Max daily loss: {:.2f}, Max margin: {:.2f}",
                 trading_config_.risk_parameters.max_risk_per_trade_abs,
                 trading_config_.risk_parameters.max_daily_loss_abs,
                 trading_config_.risk_parameters.max_margin_usage_abs);
}

// =============================================================================
// Configuration Access
// =============================================================================

TradingConfig ConfigManager::getTradingConfig() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return trading_config_;
}

RiskConfig ConfigManager::getRiskConfig() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return risk_config_;
}

StrategyConfig ConfigManager::getStrategyConfig() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return strategy_config_;
}

Credentials ConfigManager::getCredentials() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return credentials_;
}

// =============================================================================
// Convenience Getters
// =============================================================================

TradingHours ConfigManager::getTradingHours() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return trading_config_.trading_hours;
}

bool ConfigManager::isWithinTradingHours() const {
    auto now = std::chrono::system_clock::now();
    auto time_t_now = std::chrono::system_clock::to_time_t(now);
    std::tm local_tm = *std::localtime(&time_t_now);
    
    auto current_mins = std::chrono::minutes(local_tm.tm_hour * 60 + local_tm.tm_min);
    
    std::lock_guard<std::mutex> lock(config_mutex_);
    return current_mins >= trading_config_.trading_hours.trading_start_mins &&
           current_mins <= trading_config_.trading_hours.force_exit_mins;
}

bool ConfigManager::isWithinEntryWindow() const {
    auto now = std::chrono::system_clock::now();
    auto time_t_now = std::chrono::system_clock::to_time_t(now);
    std::tm local_tm = *std::localtime(&time_t_now);
    
    auto current_mins = std::chrono::minutes(local_tm.tm_hour * 60 + local_tm.tm_min);
    
    std::lock_guard<std::mutex> lock(config_mutex_);
    return current_mins >= trading_config_.trading_hours.trading_start_mins &&
           current_mins <= trading_config_.trading_hours.new_entry_stop_mins;
}

bool ConfigManager::shouldForceExit() const {
    auto now = std::chrono::system_clock::now();
    auto time_t_now = std::chrono::system_clock::to_time_t(now);
    std::tm local_tm = *std::localtime(&time_t_now);
    
    auto current_mins = std::chrono::minutes(local_tm.tm_hour * 60 + local_tm.tm_min);
    
    std::lock_guard<std::mutex> lock(config_mutex_);
    return current_mins >= trading_config_.trading_hours.force_exit_mins;
}

double ConfigManager::getTotalCapital() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return trading_config_.capital.total_capital;
}

double ConfigManager::getMaxRiskPerTrade() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return trading_config_.risk_parameters.max_risk_per_trade;
}

double ConfigManager::getMaxRiskPerTradeAbsolute() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return trading_config_.risk_parameters.max_risk_per_trade_abs;
}

double ConfigManager::getMaxDailyLoss() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return trading_config_.risk_parameters.max_daily_loss;
}

double ConfigManager::getMaxDailyLossAbsolute() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return trading_config_.risk_parameters.max_daily_loss_abs;
}

double ConfigManager::getMaxMarginUsage() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return trading_config_.risk_parameters.max_margin_usage;
}

int ConfigManager::getMaxOpenPositions() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return trading_config_.position_limits.max_open_positions;
}

int ConfigManager::getMaxTradesPerDay() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return trading_config_.position_limits.max_trades_per_day;
}

InstrumentConfig ConfigManager::getInstrument(const std::string& symbol) const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    auto it = trading_config_.instruments.find(symbol);
    if (it != trading_config_.instruments.end()) {
        return it->second;
    }
    logger_->warn("Instrument not found: {}", symbol);
    return InstrumentConfig{};
}

InstrumentConfig ConfigManager::getDefaultInstrument() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return getInstrument(trading_config_.default_instrument);
}

int ConfigManager::getLotSize(const std::string& symbol) const {
    return getInstrument(symbol).lot_size;
}

int ConfigManager::getStrikeInterval(const std::string& symbol) const {
    return getInstrument(symbol).strike_interval;
}

KillSwitchConfig ConfigManager::getKillSwitchConfig(const std::string& name) const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    auto it = risk_config_.kill_switches.find(name);
    if (it != risk_config_.kill_switches.end()) {
        return it->second;
    }
    return KillSwitchConfig{};
}

GreekLimits ConfigManager::getGreekLimits() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return risk_config_.greek_limits;
}

StrategyParams ConfigManager::getStrategyParams(const std::string& strategy_name) const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    auto it = strategy_config_.strategies.find(strategy_name);
    if (it != strategy_config_.strategies.end()) {
        return it->second;
    }
    return StrategyParams{};
}

std::vector<std::string> ConfigManager::getStrategiesForRegime(const std::string& regime) const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    auto it = strategy_config_.regime_strategy_map.find(regime);
    if (it != strategy_config_.regime_strategy_map.end()) {
        return it->second;
    }
    return {};
}

bool ConfigManager::isStrategyEnabled(const std::string& strategy_name) const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    auto& enabled = strategy_config_.enabled_strategies;
    return std::find(enabled.begin(), enabled.end(), strategy_name) != enabled.end();
}

std::string ConfigManager::getExecutionMode() const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    return trading_config_.execution_mode;
}

bool ConfigManager::isLiveMode() const {
    return getExecutionMode() == "live";
}

bool ConfigManager::isPaperMode() const {
    return getExecutionMode() == "paper";
}

// =============================================================================
// Hot Reload
// =============================================================================

void ConfigManager::enableHotReload(int interval_seconds) {
    hot_reload_interval_seconds_ = interval_seconds;
    hot_reload_enabled_.store(true);
    
    if (!hot_reload_running_.load()) {
        hot_reload_running_.store(true);
        std::thread(&ConfigManager::hotReloadWorker, this).detach();
    }
    
    logger_->info("Hot reload enabled with {}s interval", interval_seconds);
}

void ConfigManager::disableHotReload() {
    hot_reload_enabled_.store(false);
    logger_->info("Hot reload disabled");
}

bool ConfigManager::reload() {
    logger_->info("Reloading configurations...");
    
    if (!loadAll()) {
        logger_->error("Failed to reload configurations");
        return false;
    }
    
    auto errors = validate();
    if (!errors.empty()) {
        for (const auto& error : errors) {
            logger_->error("Validation error after reload: {} - {}", error.field, error.message);
        }
        return false;
    }
    
    last_reload_time_ = std::chrono::system_clock::now();
    
    // Notify callbacks
    for (const auto& callback : reload_callbacks_) {
        try {
            callback();
        } catch (const std::exception& e) {
            logger_->error("Reload callback error: {}", e.what());
        }
    }
    
    logger_->info("Configuration reload complete");
    return true;
}

void ConfigManager::registerReloadCallback(ConfigReloadCallback callback) {
    reload_callbacks_.push_back(std::move(callback));
}

void ConfigManager::hotReloadWorker() {
    while (hot_reload_running_.load()) {
        if (!hot_reload_enabled_.load()) {
            std::this_thread::sleep_for(std::chrono::seconds(1));
            continue;
        }
        
        std::this_thread::sleep_for(std::chrono::seconds(hot_reload_interval_seconds_));
        
        // Check for file modifications
        bool files_changed = false;
        for (const auto& [filename, mod_time] : file_mod_times_) {
            auto filepath = config_dir_ / filename;
            if (std::filesystem::exists(filepath)) {
                auto current_mod_time = std::filesystem::last_write_time(filepath);
                if (current_mod_time != mod_time) {
                    logger_->info("Config file changed: {}", filename);
                    files_changed = true;
                    break;
                }
            }
        }
        
        if (files_changed) {
            reload();
        }
    }
}

std::chrono::system_clock::time_point ConfigManager::getLastReloadTime() const {
    return last_reload_time_;
}

YAML::Node ConfigManager::getRawConfig(const std::string& config_name) const {
    auto it = raw_configs_.find(config_name);
    if (it != raw_configs_.end()) {
        return it->second;
    }
    return YAML::Node();
}

// =============================================================================
// Validation
// =============================================================================

std::vector<ConfigValidationError> ConfigManager::validate() const {
    std::vector<ConfigValidationError> errors;
    
    validateTradingConfig(errors);
    validateRiskConfig(errors);
    validateStrategyConfig(errors);
    
    return errors;
}

bool ConfigManager::isValid() const {
    return validate().empty();
}

void ConfigManager::validateTradingConfig(std::vector<ConfigValidationError>& errors) const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    
    // Capital validation
    if (trading_config_.capital.total_capital <= 0) {
        errors.push_back({"trading_config.yaml", "capital.total_capital", "Must be positive"});
    }
    
    // Risk parameters validation
    if (trading_config_.risk_parameters.max_risk_per_trade <= 0 || 
        trading_config_.risk_parameters.max_risk_per_trade > 0.05) {
        errors.push_back({"trading_config.yaml", "risk_parameters.max_risk_per_trade", 
                         "Must be between 0 and 0.05 (5%)"});
    }
    
    if (trading_config_.risk_parameters.max_daily_loss <= 0 || 
        trading_config_.risk_parameters.max_daily_loss > 0.10) {
        errors.push_back({"trading_config.yaml", "risk_parameters.max_daily_loss", 
                         "Must be between 0 and 0.10 (10%)"});
    }
    
    // Position limits
    if (trading_config_.position_limits.max_open_positions < 1) {
        errors.push_back({"trading_config.yaml", "position_limits.max_open_positions", 
                         "Must be at least 1"});
    }
    
    // Instruments
    if (trading_config_.instruments.empty()) {
        errors.push_back({"trading_config.yaml", "instruments", "At least one instrument required"});
    }
    
    // Default instrument must exist
    if (trading_config_.instruments.find(trading_config_.default_instrument) == 
        trading_config_.instruments.end()) {
        errors.push_back({"trading_config.yaml", "default_instrument", 
                         "Default instrument not found in instruments list"});
    }
    
    // Validate execution mode
    std::vector<std::string> valid_modes = {"live", "paper", "shadow", "backtest"};
    if (std::find(valid_modes.begin(), valid_modes.end(), trading_config_.execution_mode) == 
        valid_modes.end()) {
        errors.push_back({"trading_config.yaml", "execution_mode", 
                         "Must be one of: live, paper, shadow, backtest"});
    }
}

void ConfigManager::validateRiskConfig(std::vector<ConfigValidationError>& errors) const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    
    // Greek limits validation
    if (risk_config_.greek_limits.delta.enabled) {
        if (risk_config_.greek_limits.delta.max_positive <= 0) {
            errors.push_back({"risk_config.yaml", "greek_limits.delta.max_positive", 
                             "Must be positive when enabled"});
        }
    }
    
    // Liquidity requirements
    if (risk_config_.liquidity_requirements.max_bid_ask_spread_percent <= 0 ||
        risk_config_.liquidity_requirements.max_bid_ask_spread_percent > 0.10) {
        errors.push_back({"risk_config.yaml", "liquidity_requirements.max_bid_ask_spread_percent", 
                         "Must be between 0 and 0.10 (10%)"});
    }
}

void ConfigManager::validateStrategyConfig(std::vector<ConfigValidationError>& errors) const {
    std::lock_guard<std::mutex> lock(config_mutex_);
    
    // Ensure all enabled strategies exist
    for (const auto& strategy_name : strategy_config_.enabled_strategies) {
        if (strategy_config_.strategies.find(strategy_name) == strategy_config_.strategies.end()) {
            errors.push_back({"strategy_config.yaml", "enabled_strategies", 
                             "Strategy '" + strategy_name + "' is enabled but not defined"});
        }
    }
    
    // Validate each strategy
    for (const auto& [name, params] : strategy_config_.strategies) {
        if (params.entry.allowed_regimes.empty()) {
            errors.push_back({"strategy_config.yaml", name + ".entry_conditions.allowed_regimes", 
                             "At least one regime required"});
        }
        
        if (params.exit.target_percent <= 0) {
            errors.push_back({"strategy_config.yaml", name + ".exit_conditions.target", 
                             "Target must be positive"});
        }
        
        if (params.exit.stop_loss_percent <= 0) {
            errors.push_back({"strategy_config.yaml", name + ".exit_conditions.stop_loss", 
                             "Stop loss must be positive"});
        }
    }
}

} // namespace config
} // namespace mft

