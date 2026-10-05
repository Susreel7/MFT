// =============================================================================
// MFT Trading System - OMS Configuration Loader Implementation
// =============================================================================
// Loads configuration from consolidated YAML files:
//   - config/trading_config.yaml - Order settings, instruments
//   - config/services_config.yaml - Service settings, execution algos
//   - config/risk_config.yaml - Alerting, risk limits
// =============================================================================

#include "config_loader.h"
#include "../utils/logger.h"

#include <yaml-cpp/yaml.h>
#include <fstream>
#include <sstream>
#include <regex>
#include <cstdlib>

namespace mft {
namespace oms {

// Config file paths (relative to working directory)
const std::string ConfigLoader::DEFAULT_CONFIG_PATH = "config/services_config.yaml";
const std::string ConfigLoader::DEFAULT_TRADING_CONFIG_PATH = "config/trading_config.yaml";

// =============================================================================
// Environment Variable Helpers
// =============================================================================

std::string ConfigLoader::get_env(const std::string& name, const std::string& default_val) {
    const char* value = std::getenv(name.c_str());
    return value ? std::string(value) : default_val;
}

int ConfigLoader::get_env_int(const std::string& name, int default_val) {
    const char* value = std::getenv(name.c_str());
    if (!value) return default_val;
    try {
        return std::stoi(value);
    } catch (...) {
        return default_val;
    }
}

double ConfigLoader::get_env_double(const std::string& name, double default_val) {
    const char* value = std::getenv(name.c_str());
    if (!value) return default_val;
    try {
        return std::stod(value);
    } catch (...) {
        return default_val;
    }
}

bool ConfigLoader::get_env_bool(const std::string& name, bool default_val) {
    const char* value = std::getenv(name.c_str());
    if (!value) return default_val;
    std::string s(value);
    std::transform(s.begin(), s.end(), s.begin(), ::tolower);
    return s == "true" || s == "1" || s == "yes" || s == "on";
}

std::string ConfigLoader::substitute_env_vars(const std::string& value) {
    // Match ${VAR:-default} or ${VAR} or $VAR
    std::regex env_regex(R"(\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}|\$([A-Za-z_][A-Za-z0-9_]*))");
    std::string result = value;
    std::smatch match;
    
    while (std::regex_search(result, match, env_regex)) {
        std::string var_name;
        std::string default_val;
        
        if (match[1].matched) {
            var_name = match[1].str();
            if (match[2].matched) {
                default_val = match[2].str();
            }
        } else if (match[3].matched) {
            var_name = match[3].str();
        }
        
        std::string replacement = get_env(var_name, default_val);
        result = result.replace(match.position(), match.length(), replacement);
    }
    
    return result;
}

// =============================================================================
// Load from YAML Files
// =============================================================================

OMSServiceConfig ConfigLoader::load_default() {
    OMSServiceConfig config;
    
    // Load services config (service settings, execution algorithms)
    load_services_config(config, DEFAULT_CONFIG_PATH);
    
    // Load trading config (order settings)
    load_trading_config(config, DEFAULT_TRADING_CONFIG_PATH);
    
    return config;
}

OMSServiceConfig ConfigLoader::load(const std::string& config_path) {
    OMSServiceConfig config;
    
    // If specific path provided, assume it's services_config
    load_services_config(config, config_path);
    
    // Also load trading config from default location
    load_trading_config(config, DEFAULT_TRADING_CONFIG_PATH);
    
    return config;
}

void ConfigLoader::load_services_config(OMSServiceConfig& config, const std::string& path) {
    if (!std::filesystem::exists(path)) {
        LOG_WARN("Services config file not found: {}, using defaults", path);
        return;
    }
    
    try {
        YAML::Node yaml = YAML::LoadFile(path);
        
        // OMS Service settings
        if (yaml["services"] && yaml["services"]["oms"]) {
            auto oms = yaml["services"]["oms"];
            if (oms["name"]) config.service_name = oms["name"].as<std::string>();
            if (oms["version"]) config.service_version = oms["version"].as<std::string>();
            if (oms["host"]) config.host = substitute_env_vars(oms["host"].as<std::string>());
            if (oms["port"]) config.port = oms["port"].as<int>();
            if (oms["worker_threads"]) config.worker_threads = oms["worker_threads"].as<int>();
            if (oms["max_requests_per_second"]) 
                config.max_requests_per_second = oms["max_requests_per_second"].as<int>();
            if (oms["health_check_interval_ms"]) 
                config.health_check_interval_ms = oms["health_check_interval_ms"].as<int>();
        }
        
        // Execution algorithm settings
        if (yaml["execution"]) {
            auto exec = yaml["execution"];
            auto& ec = config.execution_config;
            
            // Aggressive algorithm
            if (exec["aggressive"]) {
                auto agg = exec["aggressive"];
                if (agg["cross_spread"]) 
                    ec.aggressive.cross_spread = agg["cross_spread"].as<bool>();
                if (agg["max_spread_ticks"]) 
                    ec.aggressive.max_spread_ticks = agg["max_spread_ticks"].as<int>();
                if (agg["use_market_orders"]) 
                    ec.aggressive.use_market_orders = agg["use_market_orders"].as<bool>();
            }
            
            // Passive algorithm
            if (exec["passive"]) {
                auto pas = exec["passive"];
                if (pas["post_at_mid"]) 
                    ec.passive.post_at_mid = pas["post_at_mid"].as<bool>();
                if (pas["wait_seconds"]) 
                    ec.passive.wait_seconds = pas["wait_seconds"].as<int>();
                if (pas["improvement_ticks"]) 
                    ec.passive.improvement_ticks = pas["improvement_ticks"].as<int>();
                if (pas["max_improvements"]) 
                    ec.passive.max_improvements = pas["max_improvements"].as<int>();
                if (pas["price_move_threshold"]) 
                    ec.passive.price_move_threshold = pas["price_move_threshold"].as<double>();
            }
            
            // Smart algorithm
            if (exec["smart"]) {
                auto smart = exec["smart"];
                if (smart["spread_threshold_bps"]) 
                    ec.smart.spread_threshold_bps = smart["spread_threshold_bps"].as<double>();
                if (smart["urgency_threshold_sec"]) 
                    ec.smart.urgency_threshold_sec = smart["urgency_threshold_sec"].as<double>();
                if (smart["volume_threshold"]) 
                    ec.smart.volume_threshold = smart["volume_threshold"].as<double>();
                if (smart["adapt_to_fills"]) 
                    ec.smart.adapt_to_fills = smart["adapt_to_fills"].as<bool>();
            }
        }
        
        // Slippage estimation settings
        if (yaml["slippage_estimation"]) {
            auto slip = yaml["slippage_estimation"];
            auto& sc = config.execution_config.slippage;
            
            if (slip["abort_multiplier"]) 
                sc.abort_multiplier = slip["abort_multiplier"].as<double>();
            if (slip["base_estimate_bps"]) 
                sc.base_estimate_bps = slip["base_estimate_bps"].as<double>();
            if (slip["spread_factor"]) 
                sc.spread_factor = slip["spread_factor"].as<double>();
            if (slip["volume_impact_factor"]) 
                sc.volume_impact_factor = slip["volume_impact_factor"].as<double>();
        }
        
        // Audit settings
        if (yaml["audit"]) {
            auto audit = yaml["audit"];
            if (audit["enabled"]) 
                config.enable_audit = audit["enabled"].as<bool>();
            if (audit["flush_interval_ms"]) 
                config.audit_flush_interval_ms = audit["flush_interval_ms"].as<int>();
            if (audit["persist_to_db"]) 
                config.persist_to_db = audit["persist_to_db"].as<bool>();
        }
        
        LOG_INFO("Loaded services configuration from: {}", path);
        
    } catch (const YAML::Exception& e) {
        LOG_ERROR("Failed to parse services config {}: {}", path, e.what());
    } catch (const std::exception& e) {
        LOG_ERROR("Error loading services config from {}: {}", path, e.what());
    }
}

void ConfigLoader::load_trading_config(OMSServiceConfig& config, const std::string& path) {
    if (!std::filesystem::exists(path)) {
        LOG_WARN("Trading config file not found: {}, using defaults", path);
        return;
    }
    
    try {
        YAML::Node yaml = YAML::LoadFile(path);
        
        // Order settings -> OrderManagerConfig
        if (yaml["order_settings"]) {
            auto os = yaml["order_settings"];
            auto& oc = config.order_config;
            
            if (os["order_timeout_seconds"]) 
                oc.order_timeout_seconds = os["order_timeout_seconds"].as<int>();
            if (os["partial_fill_threshold"]) 
                oc.partial_fill_threshold = os["partial_fill_threshold"].as<double>();
            if (os["max_order_retries"]) 
                oc.max_order_retries = os["max_order_retries"].as<int>();
            if (os["retry_delay_ms"]) 
                oc.retry_delay_ms = os["retry_delay_ms"].as<int>();
            if (os["price_improvement_ticks"]) 
                oc.price_improvement_ticks = os["price_improvement_ticks"].as<int>();
            if (os["hedge_first"]) 
                oc.hedge_first = os["hedge_first"].as<bool>();
            if (os["leg_wait_timeout_ms"]) 
                oc.leg_wait_timeout_ms = os["leg_wait_timeout_ms"].as<int>();
            if (os["max_price_deviation_pct"]) 
                oc.max_price_deviation_pct = os["max_price_deviation_pct"].as<double>();
            if (os["max_lot_multiple"]) 
                oc.max_lot_multiple = os["max_lot_multiple"].as<int>();
            if (os["persist_to_db"]) 
                oc.persist_to_db = os["persist_to_db"].as<bool>();
            if (os["db_flush_interval_ms"]) 
                oc.db_flush_interval_ms = os["db_flush_interval_ms"].as<int>();
        }
        
        LOG_INFO("Loaded trading configuration from: {}", path);
        
    } catch (const YAML::Exception& e) {
        LOG_ERROR("Failed to parse trading config {}: {}", path, e.what());
    } catch (const std::exception& e) {
        LOG_ERROR("Error loading trading config from {}: {}", path, e.what());
    }
}

OMSServiceConfig ConfigLoader::load_from_env() {
    OMSServiceConfig config;
    
    // Service settings
    config.host = get_env("OMS_HOST", config.host);
    config.port = get_env_int("OMS_PORT", config.port);
    config.service_name = get_env("OMS_SERVICE_NAME", config.service_name);
    
    // Order manager settings
    config.order_config.order_timeout_seconds = 
        get_env_int("ORDER_TIMEOUT_SECONDS", config.order_config.order_timeout_seconds);
    config.order_config.partial_fill_threshold = 
        get_env_double("PARTIAL_FILL_THRESHOLD", config.order_config.partial_fill_threshold);
    config.order_config.max_order_retries = 
        get_env_int("MAX_ORDER_RETRIES", config.order_config.max_order_retries);
    config.order_config.retry_delay_ms = 
        get_env_int("RETRY_DELAY_MS", config.order_config.retry_delay_ms);
    config.order_config.price_improvement_ticks = 
        get_env_int("PRICE_IMPROVEMENT_TICKS", config.order_config.price_improvement_ticks);
    config.order_config.hedge_first = 
        get_env_bool("HEDGE_FIRST", config.order_config.hedge_first);
    config.order_config.max_price_deviation_pct = 
        get_env_double("MAX_PRICE_DEVIATION_PCT", config.order_config.max_price_deviation_pct);
    config.order_config.max_lot_multiple = 
        get_env_int("MAX_LOT_MULTIPLE", config.order_config.max_lot_multiple);
    config.order_config.persist_to_db = 
        get_env_bool("PERSIST_TO_DB", config.order_config.persist_to_db);
    
    // Execution settings
    config.execution_config.slippage.abort_multiplier = 
        get_env_double("SLIPPAGE_ABORT_MULTIPLIER", config.execution_config.slippage.abort_multiplier);
    
    // Audit settings
    config.enable_audit = get_env_bool("ENABLE_AUDIT", config.enable_audit);
    config.persist_to_db = get_env_bool("PERSIST_TO_DB", config.persist_to_db);
    
    return config;
}

OMSServiceConfig ConfigLoader::merge(const OMSServiceConfig& file_config,
                                      const OMSServiceConfig& env_config) {
    OMSServiceConfig merged = file_config;
    OMSServiceConfig defaults;
    
    // Service settings
    if (env_config.host != defaults.host) 
        merged.host = env_config.host;
    if (env_config.port != defaults.port) 
        merged.port = env_config.port;
    
    // Order manager
    if (env_config.order_config.order_timeout_seconds != defaults.order_config.order_timeout_seconds)
        merged.order_config.order_timeout_seconds = env_config.order_config.order_timeout_seconds;
    if (env_config.order_config.partial_fill_threshold != defaults.order_config.partial_fill_threshold)
        merged.order_config.partial_fill_threshold = env_config.order_config.partial_fill_threshold;
    if (env_config.order_config.max_order_retries != defaults.order_config.max_order_retries)
        merged.order_config.max_order_retries = env_config.order_config.max_order_retries;
    if (env_config.order_config.persist_to_db != defaults.order_config.persist_to_db)
        merged.order_config.persist_to_db = env_config.order_config.persist_to_db;
    
    // Execution
    if (env_config.execution_config.slippage.abort_multiplier != 
        defaults.execution_config.slippage.abort_multiplier)
        merged.execution_config.slippage.abort_multiplier = 
            env_config.execution_config.slippage.abort_multiplier;
    
    return merged;
}

OrderManagerConfig ConfigLoader::load_order_config(const std::string& config_path) {
    auto full_config = load(config_path);
    return full_config.order_config;
}

ExecutionAlgoConfig ConfigLoader::load_execution_config(const std::string& config_path) {
    auto full_config = load(config_path);
    return full_config.execution_config;
}

// =============================================================================
// Configuration Validation
// =============================================================================

ConfigValidationResult validate_config(const OMSServiceConfig& config) {
    ConfigValidationResult result;
    
    // Service validation
    if (config.port < 1 || config.port > 65535) {
        result.valid = false;
        result.errors.push_back("Invalid port number: " + std::to_string(config.port));
    }
    
    if (config.worker_threads < 1) {
        result.valid = false;
        result.errors.push_back("Worker threads must be at least 1");
    }
    
    // Order manager validation
    const auto& oc = config.order_config;
    
    if (oc.order_timeout_seconds < 1) {
        result.valid = false;
        result.errors.push_back("Order timeout must be at least 1 second");
    }
    
    if (oc.partial_fill_threshold < 0 || oc.partial_fill_threshold > 1.0) {
        result.valid = false;
        result.errors.push_back("Partial fill threshold must be between 0 and 1");
    }
    
    if (oc.max_order_retries < 0) {
        result.valid = false;
        result.errors.push_back("Max order retries cannot be negative");
    }
    
    if (oc.max_price_deviation_pct <= 0 || oc.max_price_deviation_pct > 0.5) {
        result.warnings.push_back("Price deviation threshold of " + 
            std::to_string(oc.max_price_deviation_pct * 100) + "% may be too extreme");
    }
    
    if (oc.max_lot_multiple > 500) {
        result.warnings.push_back("Max lot multiple of " + 
            std::to_string(oc.max_lot_multiple) + " is very high");
    }
    
    // Execution config validation
    const auto& ec = config.execution_config;
    
    if (ec.slippage.abort_multiplier < 1.0) {
        result.valid = false;
        result.errors.push_back("Slippage abort multiplier must be at least 1.0");
    }
    
    if (ec.passive.wait_seconds < 1) {
        result.valid = false;
        result.errors.push_back("Passive wait time must be at least 1 second");
    }
    
    if (ec.passive.max_improvements < 1) {
        result.warnings.push_back("Max improvements less than 1 means no price improvement");
    }
    
    if (ec.smart.spread_threshold_bps < 0) {
        result.valid = false;
        result.errors.push_back("Spread threshold cannot be negative");
    }
    
    return result;
}

} // namespace oms
} // namespace mft
