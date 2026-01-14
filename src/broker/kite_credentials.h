// =============================================================================
// MFT Trading System - Kite Connect Credentials Loader
// =============================================================================
// Securely loads and manages Zerodha Kite Connect credentials
// =============================================================================

#pragma once

#include "kite_api.h"
#include <string>
#include <fstream>
#include <sstream>
#include <cstdlib>
#include <stdexcept>

namespace mft::broker {

// =============================================================================
// CREDENTIALS LOADER
// =============================================================================

class KiteCredentials {
public:
    // Load credentials from various sources (in priority order)
    static KiteConfig load() {
        KiteConfig config;
        
        // 1. Try environment variables first (highest priority)
        if (load_from_env(config)) {
            return config;
        }
        
        // 2. Try credentials.yaml in config directory
        if (load_from_yaml("config/credentials.yaml", config)) {
            return config;
        }
        
        // 3. Try .env file
        if (load_from_dotenv(".env", config)) {
            return config;
        }
        
        throw std::runtime_error(
            "No Kite credentials found. Set environment variables "
            "(KITE_API_KEY, KITE_API_SECRET) or create config/credentials.yaml"
        );
    }
    
    // Load from specific YAML file
    static KiteConfig load_from_file(const std::string& path) {
        KiteConfig config;
        if (!load_from_yaml(path, config)) {
            throw std::runtime_error("Failed to load credentials from: " + path);
        }
        return config;
    }
    
    // Load from environment only
    static KiteConfig load_from_environment() {
        KiteConfig config;
        if (!load_from_env(config)) {
            throw std::runtime_error("Required environment variables not set");
        }
        return config;
    }
    
    // Validate that we have minimum required credentials
    static bool validate(const KiteConfig& config) {
        if (config.api_key.empty()) {
            return false;
        }
        // api_secret is needed for session generation
        // access_token is optional (can be generated)
        return true;
    }
    
    // Get credentials summary (for logging, masks sensitive data)
    static std::string get_summary(const KiteConfig& config) {
        std::ostringstream ss;
        ss << "KiteConfig {\n";
        ss << "  api_key: " << mask_string(config.api_key) << "\n";
        ss << "  api_secret: " << (config.api_secret.empty() ? "(not set)" : "***") << "\n";
        ss << "  access_token: " << (config.access_token.empty() ? "(not set)" : "***") << "\n";
        ss << "  user_id: " << config.user_id << "\n";
        ss << "  base_url: " << config.base_url << "\n";
        ss << "  rate_limit: " << config.max_requests_per_second << " req/sec\n";
        ss << "}";
        return ss.str();
    }
    
private:
    // Load from environment variables
    static bool load_from_env(KiteConfig& config) {
        bool found = false;
        
        if (const char* val = std::getenv("KITE_API_KEY")) {
            config.api_key = val;
            found = true;
        }
        if (const char* val = std::getenv("KITE_API_SECRET")) {
            config.api_secret = val;
        }
        if (const char* val = std::getenv("KITE_ACCESS_TOKEN")) {
            config.access_token = val;
        }
        if (const char* val = std::getenv("KITE_USER_ID")) {
            config.user_id = val;
        }
        if (const char* val = std::getenv("KITE_BASE_URL")) {
            config.base_url = val;
        }
        
        return found;
    }
    
    // Load from YAML file (simplified parser)
    static bool load_from_yaml(const std::string& path, KiteConfig& config) {
        std::ifstream file(path);
        if (!file.is_open()) {
            return false;
        }
        
        std::string line;
        std::string current_section;
        bool in_zerodha_section = false;
        
        while (std::getline(file, line)) {
            // Skip empty lines and comments
            if (line.empty() || line[0] == '#') continue;
            
            // Check for section header
            if (line.find("zerodha:") != std::string::npos) {
                in_zerodha_section = true;
                continue;
            }
            
            // Check if we left the zerodha section
            if (!line.empty() && line[0] != ' ' && line[0] != '\t') {
                if (line.find(':') != std::string::npos && 
                    line.find(':') == line.length() - 1) {
                    in_zerodha_section = false;
                }
            }
            
            if (!in_zerodha_section) continue;
            
            // Parse key-value pairs
            auto colon_pos = line.find(':');
            if (colon_pos == std::string::npos) continue;
            
            std::string key = line.substr(0, colon_pos);
            std::string value = line.substr(colon_pos + 1);
            
            // Trim whitespace
            trim(key);
            trim(value);
            
            // Remove quotes
            if (value.size() >= 2 && 
                (value.front() == '"' || value.front() == '\'')) {
                value = value.substr(1, value.size() - 2);
            }
            
            // Map to config fields
            if (key == "api_key") config.api_key = value;
            else if (key == "api_secret") config.api_secret = value;
            else if (key == "access_token") config.access_token = value;
            else if (key == "user_id") config.user_id = value;
        }
        
        return !config.api_key.empty();
    }
    
    // Load from .env file
    static bool load_from_dotenv(const std::string& path, KiteConfig& config) {
        std::ifstream file(path);
        if (!file.is_open()) {
            return false;
        }
        
        std::string line;
        while (std::getline(file, line)) {
            // Skip empty lines and comments
            if (line.empty() || line[0] == '#') continue;
            
            auto eq_pos = line.find('=');
            if (eq_pos == std::string::npos) continue;
            
            std::string key = line.substr(0, eq_pos);
            std::string value = line.substr(eq_pos + 1);
            
            trim(key);
            trim(value);
            
            // Remove quotes
            if (value.size() >= 2 && 
                (value.front() == '"' || value.front() == '\'')) {
                value = value.substr(1, value.size() - 2);
            }
            
            if (key == "KITE_API_KEY") config.api_key = value;
            else if (key == "KITE_API_SECRET") config.api_secret = value;
            else if (key == "KITE_ACCESS_TOKEN") config.access_token = value;
            else if (key == "KITE_USER_ID") config.user_id = value;
        }
        
        return !config.api_key.empty();
    }
    
    // Helper: trim whitespace
    static void trim(std::string& s) {
        s.erase(0, s.find_first_not_of(" \t\r\n"));
        s.erase(s.find_last_not_of(" \t\r\n") + 1);
    }
    
    // Helper: mask string for logging
    static std::string mask_string(const std::string& s, size_t visible = 4) {
        if (s.empty()) return "(not set)";
        if (s.length() <= visible * 2) return "***";
        return s.substr(0, visible) + "***" + s.substr(s.length() - visible);
    }
};

// =============================================================================
// ENVIRONMENT VARIABLES HELPER
// =============================================================================

// Set environment variables (useful for testing)
inline void set_kite_env(const std::string& api_key, 
                         const std::string& api_secret = "",
                         const std::string& access_token = "") {
#ifdef _WIN32
    _putenv_s("KITE_API_KEY", api_key.c_str());
    if (!api_secret.empty()) _putenv_s("KITE_API_SECRET", api_secret.c_str());
    if (!access_token.empty()) _putenv_s("KITE_ACCESS_TOKEN", access_token.c_str());
#else
    setenv("KITE_API_KEY", api_key.c_str(), 1);
    if (!api_secret.empty()) setenv("KITE_API_SECRET", api_secret.c_str(), 1);
    if (!access_token.empty()) setenv("KITE_ACCESS_TOKEN", access_token.c_str(), 1);
#endif
}

} // namespace mft::broker


