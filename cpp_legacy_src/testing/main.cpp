// =============================================================================
// MFT Trading System - Replay Tool CLI
// =============================================================================
// Command-line interface for data replay
// =============================================================================

#include "replay_publisher.h"

#include <spdlog/spdlog.h>
#include <spdlog/sinks/stdout_color_sinks.h>

#include <iostream>
#include <csignal>
#include <atomic>

using namespace mft::testing;

// Global replay instance for signal handling
static std::atomic<bool> g_stop_requested{false};
static ReplayPublisher* g_replay = nullptr;

void signal_handler(int signal) {
    if (signal == SIGINT || signal == SIGTERM) {
        spdlog::info("[Replay] Shutdown requested...");
        g_stop_requested = true;
        if (g_replay) {
            g_replay->stop();
        }
    }
}

void print_usage(const char* program) {
    std::cout << "MFT Data Replay Tool\n"
              << "====================\n\n"
              << "Usage: " << program << " [options]\n\n"
              << "Options:\n"
              << "  --start DATE       Start date (YYYY-MM-DD)\n"
              << "  --end DATE         End date (YYYY-MM-DD)\n"
              << "  --speed SPEED      Replay speed (1=realtime, 10=10x, 0=max)\n"
              << "  --symbol SYM       Symbol to replay (NIFTY, BANKNIFTY, etc.)\n"
              << "  --source TYPE      Data source (timescaledb, csv)\n"
              << "  --file PATH        Data file path (for csv source)\n"
              << "  --db-host HOST     TimescaleDB host (default: localhost)\n"
              << "  --db-port PORT     TimescaleDB port (default: 5434)\n"
              << "  --redis-host HOST  Redis host (default: localhost)\n"
              << "  --redis-port PORT  Redis port (default: 6379)\n"
              << "  --config FILE      Config file path\n"
              << "  --help             Show this help\n\n"
              << "Examples:\n"
              << "  " << program << " --start 2025-01-01 --end 2025-01-31 --speed 10\n"
              << "  " << program << " --start 2025-01-01 --symbol NIFTY --speed 0\n"
              << "  " << program << " --source csv --file data.csv --speed max\n";
}

ReplayConfig parse_args(int argc, char* argv[]) {
    ReplayConfig config;
    
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        
        if (arg == "--help" || arg == "-h") {
            print_usage(argv[0]);
            std::exit(0);
        }
        else if (arg == "--start" && i + 1 < argc) {
            config.start_date = argv[++i];
        }
        else if (arg == "--end" && i + 1 < argc) {
            config.end_date = argv[++i];
        }
        else if (arg == "--speed" && i + 1 < argc) {
            std::string speed_str = argv[++i];
            if (speed_str == "max") {
                config.speed = 0.0;
            } else {
                config.speed = std::stod(speed_str);
            }
        }
        else if (arg == "--symbol" && i + 1 < argc) {
            config.symbols.clear();
            config.symbols.push_back(argv[++i]);
        }
        else if (arg == "--source" && i + 1 < argc) {
            config.source = argv[++i];
        }
        else if (arg == "--file" && i + 1 < argc) {
            config.data_file = argv[++i];
            config.source = "csv";
        }
        else if (arg == "--db-host" && i + 1 < argc) {
            config.db_host = argv[++i];
        }
        else if (arg == "--db-port" && i + 1 < argc) {
            config.db_port = std::stoi(argv[++i]);
        }
        else if (arg == "--redis-host" && i + 1 < argc) {
            config.redis_host = argv[++i];
        }
        else if (arg == "--redis-port" && i + 1 < argc) {
            config.redis_port = std::stoi(argv[++i]);
        }
        else if (arg == "--config" && i + 1 < argc) {
            // Load from config file
            config = load_replay_config(argv[++i]);
        }
    }
    
    return config;
}

int main(int argc, char* argv[]) {
    // Setup logging
    auto console = spdlog::stdout_color_mt("replay");
    spdlog::set_default_logger(console);
    spdlog::set_level(spdlog::level::info);
    spdlog::set_pattern("[%Y-%m-%d %H:%M:%S.%e] [%^%l%$] %v");
    
    // Parse arguments
    if (argc < 2) {
        print_usage(argv[0]);
        return 1;
    }
    
    ReplayConfig config = parse_args(argc, argv);
    
    // Validate config
    if (config.start_date.empty()) {
        spdlog::error("Start date is required (--start YYYY-MM-DD)");
        return 1;
    }
    
    if (config.end_date.empty()) {
        // Default to today
        auto now = std::chrono::system_clock::now();
        auto time_t = std::chrono::system_clock::to_time_t(now);
        std::stringstream ss;
        ss << std::put_time(std::localtime(&time_t), "%Y-%m-%d");
        config.end_date = ss.str();
    }
    
    // Log configuration
    spdlog::info("=== MFT Data Replay ===");
    spdlog::info("Source: {}", config.source);
    spdlog::info("Date Range: {} to {}", config.start_date, config.end_date);
    spdlog::info("Speed: {}", config.speed == 0 ? "MAX" : std::to_string(config.speed) + "x");
    
    std::string symbols_str;
    for (const auto& s : config.symbols) {
        if (!symbols_str.empty()) symbols_str += ", ";
        symbols_str += s;
    }
    spdlog::info("Symbols: {}", symbols_str);
    spdlog::info("========================");
    
    // Setup signal handlers
    std::signal(SIGINT, signal_handler);
    std::signal(SIGTERM, signal_handler);
    
    // Create and run replay
    ReplayPublisher replay;
    g_replay = &replay;
    
    // Setup progress callback
    replay.on_progress([](const ReplayStats& stats) {
        spdlog::info("Progress: {:.1f}% | Ticks: {} | Speed: {:.0f}/sec",
                    stats.progress.load(),
                    stats.ticks_published.load(),
                    stats.ticks_per_second.load());
    });
    
    // Setup state callback
    replay.on_state_change([](ReplayState state) {
        spdlog::info("State changed: {}", to_string(state));
    });
    
    // Initialize
    if (!replay.initialize(config)) {
        spdlog::error("Failed to initialize replay");
        return 1;
    }
    
    // Start replay
    if (!replay.start()) {
        spdlog::error("Failed to start replay");
        return 1;
    }
    
    // Wait for completion or interrupt
    while (replay.state() == ReplayState::RUNNING || 
           replay.state() == ReplayState::PAUSED ||
           replay.state() == ReplayState::SEEKING) {
        
        if (g_stop_requested) {
            break;
        }
        
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }
    
    // Cleanup
    replay.shutdown();
    
    // Print final stats
    const auto& stats = replay.stats();
    spdlog::info("=== Replay Complete ===");
    spdlog::info("Total Ticks: {}", stats.ticks_published.load());
    spdlog::info("Errors: {} publish, {} db", 
                stats.publish_errors.load(), stats.db_errors.load());
    
    return 0;
}

