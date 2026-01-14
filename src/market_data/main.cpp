// =============================================================================
// MFT Trading System - Market Data Gateway Service Entry Point
// =============================================================================
// Main executable for the Market Data Gateway microservice
// =============================================================================

#include "gateway.h"

#include <spdlog/spdlog.h>
#include <spdlog/sinks/stdout_color_sinks.h>
#include <spdlog/sinks/rotating_file_sink.h>

#include <iostream>
#include <csignal>
#include <atomic>
#include <cstdlib>
#include <fstream>

using namespace mft::market_data;

// =============================================================================
// GLOBAL STATE FOR SIGNAL HANDLING
// =============================================================================

static std::atomic<bool> g_shutdown_requested{false};
static MarketDataGateway* g_gateway = nullptr;

void signal_handler(int signal) {
    spdlog::info("Received signal {}, initiating shutdown...", signal);
    g_shutdown_requested = true;
    
    if (g_gateway) {
        g_gateway->stop();
    }
}

// =============================================================================
// CONFIGURATION LOADING
// =============================================================================

GatewayConfig load_config(const std::string& config_path) {
    GatewayConfig config;
    
    // Default timeframes
    config.aggregator_config.timeframes = {
        Timeframe::SECONDS_30,
        Timeframe::MINUTES_1
    };
    
    // Try to load from file
    std::ifstream file(config_path);
    if (!file.is_open()) {
        spdlog::warn("Config file not found: {}, using defaults", config_path);
        return config;
    }
    
    std::string line;
    std::string current_section;
    
    while (std::getline(file, line)) {
        // Skip empty lines and comments
        if (line.empty() || line[0] == '#') continue;
        
        // Trim whitespace
        auto trim = [](std::string& s) {
            s.erase(0, s.find_first_not_of(" \t"));
            s.erase(s.find_last_not_of(" \t") + 1);
        };
        trim(line);
        
        // Check for section
        if (line.back() == ':' && line.find(':') == line.length() - 1) {
            current_section = line.substr(0, line.length() - 1);
            continue;
        }
        
        // Parse key: value
        auto pos = line.find(':');
        if (pos == std::string::npos) continue;
        
        std::string key = line.substr(0, pos);
        std::string value = line.substr(pos + 1);
        trim(key);
        trim(value);
        
        // Remove quotes
        if (value.size() >= 2 && (value.front() == '"' || value.front() == '\'')) {
            value = value.substr(1, value.size() - 2);
        }
        
        // Map to config
        if (current_section == "zerodha" || key.find("api_") == 0 || key.find("access_") == 0) {
            if (key == "api_key") config.ticker_config.api_key = value;
            else if (key == "api_secret") {}  // Not needed for ticker
            else if (key == "access_token") config.ticker_config.access_token = value;
        }
        else if (current_section == "redis" || key.find("redis_") == 0) {
            if (key == "host" || key == "redis_host") config.publisher_config.redis_host = value;
            else if (key == "port" || key == "redis_port") config.publisher_config.redis_port = std::stoi(value);
            else if (key == "password" || key == "redis_password") config.publisher_config.redis_password = value;
        }
        else if (key == "api_port" || key == "port") {
            config.api_port = std::stoi(value);
        }
        else if (key == "service_name") {
            config.service_name = value;
        }
    }
    
    return config;
}

GatewayConfig load_from_env() {
    GatewayConfig config;
    
    // Kite credentials
    if (const char* val = std::getenv("KITE_API_KEY")) {
        config.ticker_config.api_key = val;
    }
    if (const char* val = std::getenv("KITE_ACCESS_TOKEN")) {
        config.ticker_config.access_token = val;
    }
    
    // API port
    if (const char* val = std::getenv("API_PORT")) {
        config.api_port = std::stoi(val);
    }
    if (const char* val = std::getenv("PORT")) {
        config.api_port = std::stoi(val);
    }
    
    // Redis
    if (const char* val = std::getenv("REDIS_HOST")) {
        config.publisher_config.redis_host = val;
    }
    if (const char* val = std::getenv("REDIS_PORT")) {
        config.publisher_config.redis_port = std::stoi(val);
    }
    if (const char* val = std::getenv("REDIS_PASSWORD")) {
        config.publisher_config.redis_password = val;
    }
    
    // Default instruments (comma-separated)
    if (const char* val = std::getenv("DEFAULT_INSTRUMENTS")) {
        std::string instruments(val);
        std::stringstream ss(instruments);
        std::string token;
        while (std::getline(ss, token, ',')) {
            if (!token.empty()) {
                config.default_instruments.push_back(std::stoul(token));
            }
        }
    }
    
    // Default timeframes
    config.aggregator_config.timeframes = {
        Timeframe::SECONDS_30,
        Timeframe::MINUTES_1
    };
    
    return config;
}

// =============================================================================
// LOGGING SETUP
// =============================================================================

void setup_logging(const std::string& log_level = "info") {
    // Create console sink
    auto console_sink = std::make_shared<spdlog::sinks::stdout_color_sink_mt>();
    console_sink->set_level(spdlog::level::debug);
    console_sink->set_pattern("[%Y-%m-%d %H:%M:%S.%e] [%^%l%$] [%n] %v");
    
    // Create file sink
    auto file_sink = std::make_shared<spdlog::sinks::rotating_file_sink_mt>(
        "logs/market-data-gateway.log", 
        10 * 1024 * 1024,  // 10MB
        5                   // 5 files
    );
    file_sink->set_level(spdlog::level::debug);
    file_sink->set_pattern("[%Y-%m-%d %H:%M:%S.%e] [%l] [%n] [%t] %v");
    
    // Create logger
    auto logger = std::make_shared<spdlog::logger>("gateway", 
        spdlog::sinks_init_list{console_sink, file_sink});
    
    // Set log level
    if (log_level == "debug") logger->set_level(spdlog::level::debug);
    else if (log_level == "warn") logger->set_level(spdlog::level::warn);
    else if (log_level == "error") logger->set_level(spdlog::level::err);
    else logger->set_level(spdlog::level::info);
    
    // Set as default
    spdlog::set_default_logger(logger);
    
    spdlog::info("Logging initialized at level: {}", log_level);
}

// =============================================================================
// MAIN
// =============================================================================

void print_usage(const char* program) {
    std::cout << "\nUsage: " << program << " [options]\n\n"
              << "Options:\n"
              << "  -c, --config <path>    Config file path (default: config/credentials.yaml)\n"
              << "  -p, --port <port>      API port (default: 8001)\n"
              << "  -l, --log-level <lvl>  Log level: debug, info, warn, error (default: info)\n"
              << "  -h, --help             Show this help message\n\n"
              << "Environment variables:\n"
              << "  KITE_API_KEY          Zerodha API key\n"
              << "  KITE_ACCESS_TOKEN     Zerodha access token\n"
              << "  REDIS_HOST            Redis host (default: localhost)\n"
              << "  REDIS_PORT            Redis port (default: 6379)\n"
              << "  REDIS_PASSWORD        Redis password\n"
              << "  API_PORT              API server port (default: 8001)\n"
              << "  DEFAULT_INSTRUMENTS   Comma-separated instrument tokens\n"
              << std::endl;
}

int main(int argc, char* argv[]) {
    // Parse command line arguments
    std::string config_path = "config/credentials.yaml";
    std::string log_level = "info";
    int api_port = 8001;
    
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        
        if (arg == "-h" || arg == "--help") {
            print_usage(argv[0]);
            return 0;
        }
        else if ((arg == "-c" || arg == "--config") && i + 1 < argc) {
            config_path = argv[++i];
        }
        else if ((arg == "-p" || arg == "--port") && i + 1 < argc) {
            api_port = std::stoi(argv[++i]);
        }
        else if ((arg == "-l" || arg == "--log-level") && i + 1 < argc) {
            log_level = argv[++i];
        }
    }
    
    // Setup logging
    setup_logging(log_level);
    
    spdlog::info("============================================");
    spdlog::info("MFT Trading System - Market Data Gateway");
    spdlog::info("============================================");
    
    // Load configuration
    GatewayConfig config;
    
    // Load from file first
    config = load_config(config_path);
    
    // Override with environment variables
    GatewayConfig env_config = load_from_env();
    
    if (!env_config.ticker_config.api_key.empty()) {
        config.ticker_config.api_key = env_config.ticker_config.api_key;
    }
    if (!env_config.ticker_config.access_token.empty()) {
        config.ticker_config.access_token = env_config.ticker_config.access_token;
    }
    if (!env_config.publisher_config.redis_host.empty()) {
        config.publisher_config.redis_host = env_config.publisher_config.redis_host;
    }
    if (env_config.publisher_config.redis_port != 6379) {
        config.publisher_config.redis_port = env_config.publisher_config.redis_port;
    }
    if (!env_config.publisher_config.redis_password.empty()) {
        config.publisher_config.redis_password = env_config.publisher_config.redis_password;
    }
    if (!env_config.default_instruments.empty()) {
        config.default_instruments = env_config.default_instruments;
    }
    
    // Apply command line overrides
    if (api_port != 8001) {
        config.api_port = api_port;
    }
    
    // Validate configuration
    if (config.ticker_config.api_key.empty()) {
        spdlog::error("KITE_API_KEY not configured");
        spdlog::error("Set via environment variable or config file");
        return 1;
    }
    
    if (config.ticker_config.access_token.empty()) {
        spdlog::warn("KITE_ACCESS_TOKEN not configured");
        spdlog::warn("WebSocket connection will fail until token is provided");
    }
    
    // Log configuration summary
    spdlog::info("Configuration:");
    spdlog::info("  API Key: {}***", config.ticker_config.api_key.substr(0, 8));
    spdlog::info("  Access Token: {}", 
                config.ticker_config.access_token.empty() ? "(not set)" : "***");
    spdlog::info("  API Port: {}", config.api_port);
    spdlog::info("  Redis: {}:{}", 
                config.publisher_config.redis_host, 
                config.publisher_config.redis_port);
    spdlog::info("  Default Instruments: {}", config.default_instruments.size());
    
    // Setup signal handlers
    std::signal(SIGINT, signal_handler);
    std::signal(SIGTERM, signal_handler);
#ifndef _WIN32
    std::signal(SIGHUP, signal_handler);
#endif
    
    // Create and start gateway
    try {
        auto gateway = create_gateway(config);
        g_gateway = gateway.get();
        
        gateway->on_shutdown([]() {
            spdlog::info("Gateway shutdown complete");
        });
        
        if (!gateway->initialize()) {
            spdlog::error("Gateway initialization failed");
            return 1;
        }
        
        spdlog::info("Starting Market Data Gateway...");
        spdlog::info("REST API: http://{}:{}", config.api_host, config.api_port);
        spdlog::info("Health check: http://{}:{}/health", config.api_host, config.api_port);
        
        // Run gateway (blocking)
        gateway->run();
        
        spdlog::info("Market Data Gateway stopped");
        g_gateway = nullptr;
        
    } catch (const std::exception& e) {
        spdlog::error("Fatal error: {}", e.what());
        return 1;
    }
    
    return 0;
}


