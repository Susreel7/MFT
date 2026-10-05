// =============================================================================
// MFT Trading System - Order Book Service Entry Point
// =============================================================================
// High-performance order book service for maintaining L2 order books,
// calculating real-time metrics (VWAP, OI, spread, imbalance), and
// providing REST API access for trading strategies.
// =============================================================================

#include "orderbook_service.h"
#include "../utils/logger.h"
#include "../core/config_manager.h"

#include <iostream>
#include <csignal>
#include <atomic>
#include <cstdlib>
#include <thread>

// Global service pointer for signal handling
static std::atomic<mft::orderbook::OrderBookService*> g_service{nullptr};
static std::atomic<bool> g_shutdown_requested{false};

// =============================================================================
// SIGNAL HANDLERS
// =============================================================================

void signal_handler(int signal) {
    if (signal == SIGINT || signal == SIGTERM) {
        LOG_INFO("OrderBookService", "Received signal {}, initiating shutdown...", signal);
        g_shutdown_requested.store(true, std::memory_order_release);
        
        auto* service = g_service.load(std::memory_order_acquire);
        if (service) {
            service->stop();
        }
    }
}

// =============================================================================
// CONFIGURATION LOADING
// =============================================================================

mft::orderbook::OrderBookServiceConfig load_config() {
    mft::orderbook::OrderBookServiceConfig config;
    
    // Load from environment variables
    
    // HTTP Server config
    if (const char* host = std::getenv("ORDERBOOK_HOST")) {
        config.host = host;
    }
    if (const char* port = std::getenv("ORDERBOOK_PORT")) {
        config.port = std::stoi(port);
    }
    if (const char* threads = std::getenv("ORDERBOOK_THREADS")) {
        config.thread_pool_size = static_cast<size_t>(std::stoi(threads));
    }
    
    // Redis config
    if (const char* host = std::getenv("REDIS_HOST")) {
        config.manager_config.redis_host = host;
    }
    if (const char* port = std::getenv("REDIS_PORT")) {
        config.manager_config.redis_port = std::stoi(port);
    }
    if (const char* pass = std::getenv("REDIS_PASSWORD")) {
        config.manager_config.redis_password = pass;
    }
    
    // Redis Sentinel config
    if (const char* use_sentinel = std::getenv("REDIS_USE_SENTINEL")) {
        config.manager_config.use_sentinel = 
            (std::string(use_sentinel) == "true" || std::string(use_sentinel) == "1");
    }
    if (const char* master = std::getenv("REDIS_SENTINEL_MASTER")) {
        config.manager_config.sentinel_master_name = master;
    }
    
    // Parse Sentinel nodes: REDIS_SENTINEL_NODES="host1:port1,host2:port2"
    if (const char* nodes = std::getenv("REDIS_SENTINEL_NODES")) {
        std::string nodes_str(nodes);
        size_t pos = 0;
        while ((pos = nodes_str.find(',')) != std::string::npos || !nodes_str.empty()) {
            std::string node = (pos != std::string::npos) ? 
                nodes_str.substr(0, pos) : nodes_str;
            
            size_t colon = node.find(':');
            if (colon != std::string::npos) {
                std::string host = node.substr(0, colon);
                int port = std::stoi(node.substr(colon + 1));
                config.manager_config.sentinel_nodes.emplace_back(host, port);
            }
            
            if (pos == std::string::npos) break;
            nodes_str.erase(0, pos + 1);
        }
    }
    
    // Stream names
    if (const char* stream = std::getenv("TICK_STREAM")) {
        config.manager_config.tick_stream = stream;
    }
    if (const char* stream = std::getenv("DEPTH_STREAM")) {
        config.manager_config.depth_stream = stream;
    }
    if (const char* stream = std::getenv("OI_STREAM")) {
        config.manager_config.oi_stream = stream;
    }
    
    // Consumer config
    if (const char* group = std::getenv("CONSUMER_GROUP")) {
        config.manager_config.consumer_group = group;
    }
    if (const char* name = std::getenv("CONSUMER_NAME")) {
        config.manager_config.consumer_name = name;
    }
    if (const char* batch = std::getenv("BATCH_SIZE")) {
        config.manager_config.batch_size = static_cast<size_t>(std::stoi(batch));
    }
    if (const char* workers = std::getenv("WORKER_THREADS")) {
        config.manager_config.worker_threads = static_cast<size_t>(std::stoi(workers));
    }
    
    // VWAP window (in seconds, converted to nanoseconds)
    if (const char* window = std::getenv("VWAP_WINDOW_SEC")) {
        config.manager_config.vwap_window_ns = 
            static_cast<int64_t>(std::stoll(window)) * 1'000'000'000LL;
    }
    
    // Metrics
    if (const char* enable = std::getenv("ENABLE_METRICS")) {
        config.manager_config.enable_metrics = 
            (std::string(enable) == "true" || std::string(enable) == "1");
    }
    if (const char* interval = std::getenv("METRICS_INTERVAL_MS")) {
        config.manager_config.metrics_interval_ms = std::stoll(interval);
    }
    
    // Log level
    if (const char* level = std::getenv("LOG_LEVEL")) {
        std::string level_str(level);
        if (level_str == "DEBUG") {
            mft::utils::Logger::instance().set_level(mft::utils::LogLevel::DEBUG);
        } else if (level_str == "INFO") {
            mft::utils::Logger::instance().set_level(mft::utils::LogLevel::INFO);
        } else if (level_str == "WARN") {
            mft::utils::Logger::instance().set_level(mft::utils::LogLevel::WARNING);
        } else if (level_str == "ERROR") {
            mft::utils::Logger::instance().set_level(mft::utils::LogLevel::ERR);
        }
    }
    
    return config;
}

void print_banner() {
    std::cout << R"(
╔═══════════════════════════════════════════════════════════════════════════╗
║                    MFT Trading System - Order Book Service                ║
║                              High-Performance L2 Order Books              ║
╚═══════════════════════════════════════════════════════════════════════════╝
)" << std::endl;
}

void print_config(const mft::orderbook::OrderBookServiceConfig& config) {
    LOG_INFO("OrderBookService", "=== Configuration ===");
    LOG_INFO("OrderBookService", "HTTP Server: {}:{}", config.host, config.port);
    LOG_INFO("OrderBookService", "Thread Pool: {} threads", config.thread_pool_size);
    LOG_INFO("OrderBookService", "Redis: {}:{}", 
            config.manager_config.redis_host, config.manager_config.redis_port);
    LOG_INFO("OrderBookService", "Sentinel: {} (master: {})", 
            config.manager_config.use_sentinel ? "enabled" : "disabled",
            config.manager_config.sentinel_master_name);
    LOG_INFO("OrderBookService", "Worker Threads: {}", config.manager_config.worker_threads);
    LOG_INFO("OrderBookService", "Batch Size: {}", config.manager_config.batch_size);
    LOG_INFO("OrderBookService", "VWAP Window: {} seconds", 
            config.manager_config.vwap_window_ns / 1'000'000'000);
    LOG_INFO("OrderBookService", "===================");
}

// =============================================================================
// MAIN
// =============================================================================

int main(int argc, char* argv[]) {
    print_banner();
    
    // Initialize logging
    try {
        mft::utils::Logger::instance().init("orderbook", 
            "/var/log/mft/orderbook.log",
            mft::utils::LogLevel::INFO);
    } catch (const std::exception& e) {
        std::cerr << "Failed to initialize logger: " << e.what() << std::endl;
        // Continue with default console logging
    }
    
    LOG_INFO("OrderBookService", "Starting Order Book Service...");
    
    // Install signal handlers
    std::signal(SIGINT, signal_handler);
    std::signal(SIGTERM, signal_handler);
    #ifndef _WIN32
    std::signal(SIGHUP, SIG_IGN);  // Ignore hangup signal
    #endif
    
    try {
        // Load configuration
        auto config = load_config();
        print_config(config);
        
        // Create and start service
        mft::orderbook::OrderBookService service(config);
        g_service.store(&service, std::memory_order_release);
        
        if (!service.start()) {
            LOG_CRITICAL("OrderBookService", "Failed to start service");
            return 1;
        }
        
        LOG_INFO("OrderBookService", "Service started successfully");
        LOG_INFO("OrderBookService", "REST API available at http://{}:{}", 
                config.host, config.port);
        LOG_INFO("OrderBookService", "Health check: http://{}:{}/health", 
                config.host, config.port);
        
        // Main loop - wait for shutdown signal
        while (!g_shutdown_requested.load(std::memory_order_acquire)) {
            std::this_thread::sleep_for(std::chrono::seconds(1));
        }
        
        LOG_INFO("OrderBookService", "Shutting down gracefully...");
        
        // Service destructor handles cleanup
        g_service.store(nullptr, std::memory_order_release);
        
    } catch (const std::exception& e) {
        LOG_CRITICAL("OrderBookService", "Fatal error: {}", e.what());
        return 1;
    }
    
    LOG_INFO("OrderBookService", "Shutdown complete");
    return 0;
}

