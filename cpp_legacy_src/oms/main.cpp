// =============================================================================
// MFT Trading System - OMS Service Entry Point
// =============================================================================

#include "oms_service.h"
#include "config_loader.h"
#include "../utils/logger.h"

#include <csignal>
#include <iostream>
#include <atomic>
#include <cstdlib>

using namespace mft;

// Global service instance for signal handling
static std::atomic<bool> g_running{true};
static oms::OMSService* g_service = nullptr;

void signal_handler(int signum) {
    LOG_INFO("Received signal {}, initiating shutdown...", signum);
    g_running = false;
    if (g_service) {
        g_service->stop();
    }
}

int main(int argc, char* argv[]) {
    // Initialize logger
    utils::Logger::initMFT("mft-oms");
    
    LOG_INFO("========================================");
    LOG_INFO("MFT Order Management Service (OMS)");
    LOG_INFO("========================================");
    
    // Parse command line for config path
    std::string config_path = "config/services_config.yaml";
    
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if ((arg == "--config" || arg == "-c") && i + 1 < argc) {
            config_path = argv[++i];
        } else if (arg == "--help" || arg == "-h") {
            std::cout << "MFT OMS Service\n"
                      << "Usage: " << argv[0] << " [options]\n"
                      << "Options:\n"
                      << "  --config, -c PATH  Services config path (default: config/services_config.yaml)\n"
                      << "  --help, -h         Show this help message\n"
                      << "\n"
                      << "Config files loaded:\n"
                      << "  config/services_config.yaml  - Service ports, execution algos\n"
                      << "  config/trading_config.yaml   - Order settings, instruments\n"
                      << "\n"
                      << "Environment variables (override config file):\n"
                      << "  OMS_HOST                    HTTP server host\n"
                      << "  OMS_PORT                    HTTP server port\n"
                      << "  ORDER_TIMEOUT_SECONDS       Order timeout in seconds\n"
                      << "  PARTIAL_FILL_THRESHOLD      Partial fill threshold (0.0-1.0)\n"
                      << "  MAX_ORDER_RETRIES           Maximum order retries\n"
                      << "  SLIPPAGE_ABORT_MULTIPLIER   Slippage abort multiplier\n"
                      << "  PERSIST_TO_DB               Enable database persistence (true/false)\n"
                      << "  ENABLE_AUDIT                Enable audit logging (true/false)\n";
            return 0;
        }
    }
    
    // Setup signal handlers
    std::signal(SIGINT, signal_handler);
    std::signal(SIGTERM, signal_handler);
#ifndef _WIN32
    std::signal(SIGHUP, signal_handler);
#endif
    
    try {
        // Load configuration from file
        LOG_INFO("Loading configuration from: {}", config_path);
        auto file_config = oms::ConfigLoader::load(config_path);
        
        // Load environment variable overrides
        auto env_config = oms::ConfigLoader::load_from_env();
        
        // Merge configurations (env overrides file)
        auto config = oms::ConfigLoader::merge(file_config, env_config);
        
        // Validate configuration
        auto validation = oms::validate_config(config);
        if (!validation) {
            LOG_ERROR("Configuration validation failed:");
            for (const auto& err : validation.errors) {
                LOG_ERROR("  - {}", err);
            }
            return 1;
        }
        
        // Log warnings
        for (const auto& warn : validation.warnings) {
            LOG_WARN("Config warning: {}", warn);
        }
        
        // Log effective configuration
        LOG_INFO("Effective configuration:");
        LOG_INFO("  Host: {}:{}", config.host, config.port);
        LOG_INFO("  Order timeout: {}s", config.order_config.order_timeout_seconds);
        LOG_INFO("  Partial fill threshold: {:.0f}%", 
                 config.order_config.partial_fill_threshold * 100);
        LOG_INFO("  Max retries: {}", config.order_config.max_order_retries);
        LOG_INFO("  Slippage abort: {}x", config.execution_config.slippage.abort_multiplier);
        LOG_INFO("  Audit enabled: {}", config.enable_audit ? "yes" : "no");
        LOG_INFO("  DB persistence: {}", config.persist_to_db ? "yes" : "no");
        
        // Create and start service
        oms::OMSService service(config);
        g_service = &service;
        
        LOG_INFO("Starting OMS service...");
        service.start();
        
        LOG_INFO("OMS service is running. Press Ctrl+C to stop.");
        
        // Wait for shutdown signal
        while (g_running.load() && service.is_running()) {
            std::this_thread::sleep_for(std::chrono::seconds(1));
        }
        
        LOG_INFO("Shutting down OMS service...");
        service.stop();
        
        g_service = nullptr;
        
        LOG_INFO("OMS service stopped successfully.");
        
    } catch (const std::exception& e) {
        LOG_CRITICAL("Fatal error: {}", e.what());
        return 1;
    }
    
    utils::Logger::shutdown();
    return 0;
}
