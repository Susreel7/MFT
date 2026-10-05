// =============================================================================
// MFT Trading System - OMS Configuration Loader
// =============================================================================
// Loads OMS configuration from consolidated YAML files:
//   - config/trading_config.yaml   - Order settings, instruments, trading rules
//   - config/services_config.yaml  - Service settings, execution algorithms
//   - config/risk_config.yaml      - Risk limits, alerting configuration
//
// Supports environment variable substitution in config values.
// =============================================================================

#pragma once

#include "order_manager.h"
#include "execution_algo.h"
#include "oms_service.h"

#include <string>
#include <optional>
#include <filesystem>

namespace mft {
namespace oms {

// =============================================================================
// Configuration Loader
// =============================================================================

class ConfigLoader {
public:
    // Load configuration from default paths
    // Reads: config/services_config.yaml + config/trading_config.yaml
    static OMSServiceConfig load_default();
    
    // Load configuration from specific services config file
    // Also loads trading config from default location
    static OMSServiceConfig load(const std::string& config_path);
    
    // Load from environment variables (override file config)
    static OMSServiceConfig load_from_env();
    
    // Merge configurations (env overrides file)
    static OMSServiceConfig merge(const OMSServiceConfig& file_config,
                                   const OMSServiceConfig& env_config);
    
    // Load individual config components
    static OrderManagerConfig load_order_config(const std::string& config_path);
    static ExecutionAlgoConfig load_execution_config(const std::string& config_path);
    
    // Environment variable helpers
    static std::string get_env(const std::string& name, const std::string& default_val = "");
    static int get_env_int(const std::string& name, int default_val);
    static double get_env_double(const std::string& name, double default_val);
    static bool get_env_bool(const std::string& name, bool default_val);
    
private:
    // Load specific config sections
    static void load_services_config(OMSServiceConfig& config, const std::string& path);
    static void load_trading_config(OMSServiceConfig& config, const std::string& path);
    
    // Substitute environment variables in string (${VAR:-default})
    static std::string substitute_env_vars(const std::string& value);
    
    // Default config paths
    static const std::string DEFAULT_CONFIG_PATH;
    static const std::string DEFAULT_TRADING_CONFIG_PATH;
};

// =============================================================================
// Configuration Validation
// =============================================================================

struct ConfigValidationResult {
    bool valid{true};
    std::vector<std::string> errors;
    std::vector<std::string> warnings;
    
    explicit operator bool() const { return valid; }
};

// Validate configuration
ConfigValidationResult validate_config(const OMSServiceConfig& config);

} // namespace oms
} // namespace mft
