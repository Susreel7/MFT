#pragma once

/**
 * @file logger.h
 * @brief High-Performance Logging Framework for MFT Trading System
 * 
 * Optimized for ultra-low latency with:
 * - Large async queue (1M+ messages)
 * - Multiple async threads for I/O
 * - Lock-free paths for hot logging
 * - Compile-time log level filtering
 * - Category-specific loggers for filtering
 */

#include <string>
#include <memory>
#include <mutex>
#include <unordered_map>
#include <filesystem>

#include <spdlog/spdlog.h>
#include <spdlog/async.h>
#include <spdlog/sinks/stdout_color_sinks.h>
#include <spdlog/sinks/rotating_file_sink.h>
#include <spdlog/sinks/basic_file_sink.h>
#include <spdlog/fmt/ostr.h>

namespace mft {
namespace utils {

// =============================================================================
// MFT Logging Performance Constants
// =============================================================================

/**
 * @brief High-performance logging defaults for MFT
 */
struct MFTLoggingDefaults {
    // Async queue size (must handle bursts of 100K+ logs/sec)
    static constexpr size_t ASYNC_QUEUE_SIZE = 1 << 20;  // 1M messages
    
    // Number of background I/O threads
    static constexpr size_t ASYNC_THREAD_COUNT = 4;
    
    // File rotation settings
    static constexpr size_t MAX_FILE_SIZE = 500 * 1024 * 1024;  // 500 MB
    static constexpr size_t MAX_FILES = 10;
    
    // Flush interval (ms) - balance between latency and throughput
    static constexpr size_t FLUSH_INTERVAL_MS = 100;
};

// =============================================================================
// Log Level Enum
// =============================================================================

enum class LogLevel {
    TRACE = spdlog::level::trace,
    DEBUG = spdlog::level::debug,
    INFO = spdlog::level::info,
    WARN = spdlog::level::warn,
    ERROR = spdlog::level::err,
    CRITICAL = spdlog::level::critical,
    OFF = spdlog::level::off
};

// =============================================================================
// Log Category for specialized loggers
// =============================================================================

enum class LogCategory {
    GENERAL,    // General application logs
    TRADE,      // Trade execution events
    RISK,       // Risk management events
    MARKET,     // Market data events
    ORDER,      // Order lifecycle events
    STRATEGY,   // Strategy signals and decisions
    SYSTEM,     // System health and status
    AUDIT,      // Audit trail (never filtered)
    PERF        // Performance metrics (latency, throughput)
};

// =============================================================================
// Logger Configuration
// =============================================================================

struct LoggerConfig {
    // Basic settings
    std::string service_name{"mft-service"};
    LogLevel log_level{LogLevel::INFO};
    
    // Console sink
    bool enable_console{true};
    bool console_colored{true};
    
    // File sink (rotating)
    bool enable_file{true};
    std::filesystem::path log_directory{"logs"};
    std::string log_filename{"mft.log"};
    size_t max_file_size{MFTLoggingDefaults::MAX_FILE_SIZE};
    size_t max_files{MFTLoggingDefaults::MAX_FILES};
    
    // JSON sink (for ELK/structured logging)
    bool enable_json{true};
    std::string json_filename{"mft.json.log"};
    
    // High-performance async settings (MFT optimized)
    bool async_logging{true};
    size_t async_queue_size{MFTLoggingDefaults::ASYNC_QUEUE_SIZE};
    size_t async_thread_count{MFTLoggingDefaults::ASYNC_THREAD_COUNT};
    
    // Overflow policy: block (safer) or drop (faster)
    bool drop_on_overflow{false};
    
    // Pattern settings
    std::string console_pattern{"[%Y-%m-%d %H:%M:%S.%e] [%n] [%^%l%$] [%t] [%s:%#] %v"};
    std::string file_pattern{"[%Y-%m-%d %H:%M:%S.%e] [%n] [%l] [%t] [%s:%#] %v"};
    
    // Category-specific log levels (optional overrides)
    std::unordered_map<LogCategory, LogLevel> category_levels;
    
    // Periodic flush
    size_t flush_interval_ms{MFTLoggingDefaults::FLUSH_INTERVAL_MS};
};

// =============================================================================
// Logger Class (Singleton)
// =============================================================================

class Logger {
public:
    /**
     * @brief Get singleton instance
     */
    static Logger& instance();
    
    /**
     * @brief Initialize the logging system
     * @param service_name Name of the service (appears in logs)
     * @param level Default log level
     */
    static void init(const std::string& service_name, 
                     LogLevel level = LogLevel::INFO);
    
    /**
     * @brief Initialize with full configuration
     * @param config Logger configuration
     */
    static void init(const LoggerConfig& config);
    
    /**
     * @brief Initialize with MFT high-performance defaults
     */
    static void initMFT(const std::string& service_name);
    
    /**
     * @brief Shutdown logging system (flush and cleanup)
     */
    static void shutdown();
    
    /**
     * @brief Check if logger is initialized
     */
    static bool isInitialized() { return instance().initialized_; }
    
    // =========================================================================
    // Logger Access (inline for performance)
    // =========================================================================
    
    /**
     * @brief Get the main application logger
     */
    std::shared_ptr<spdlog::logger> getLogger() { return main_logger_; }
    
    /**
     * @brief Get a category-specific logger
     * @param category Log category
     */
    std::shared_ptr<spdlog::logger> getLogger(LogCategory category);
    
    /**
     * @brief Get logger by name
     * @param name Logger name
     */
    std::shared_ptr<spdlog::logger> getLogger(const std::string& name);
    
    // =========================================================================
    // Log Level Control
    // =========================================================================
    
    void setLevel(LogLevel level);
    void setLevel(LogCategory category, LogLevel level);
    LogLevel getLevel() const;
    
    // =========================================================================
    // Utility
    // =========================================================================
    
    void flush();
    const std::string& getServiceName() const { return config_.service_name; }
    
    static std::string levelToString(LogLevel level);
    static LogLevel stringToLevel(const std::string& level_str);
    static std::string categoryToString(LogCategory category);
    
private:
    Logger() = default;
    ~Logger();
    Logger(const Logger&) = delete;
    Logger& operator=(const Logger&) = delete;
    
    void initializeInternal(const LoggerConfig& config);
    void createConsoleSink();
    void createFileSink();
    void createJsonSink();
    void createCategoryLoggers();
    
    std::shared_ptr<spdlog::logger> createLogger(
        const std::string& name,
        const std::vector<spdlog::sink_ptr>& sinks);
    
private:
    bool initialized_{false};
    LoggerConfig config_;
    std::mutex mutex_;
    
    // Sinks
    std::vector<spdlog::sink_ptr> sinks_;
    spdlog::sink_ptr console_sink_;
    spdlog::sink_ptr file_sink_;
    spdlog::sink_ptr json_sink_;
    
    // Loggers
    std::shared_ptr<spdlog::logger> main_logger_;
    std::unordered_map<LogCategory, std::shared_ptr<spdlog::logger>> category_loggers_;
};

// =============================================================================
// JSON Formatter for ELK/Structured Logging
// =============================================================================

class JsonFormatter : public spdlog::custom_flag_formatter {
public:
    void format(const spdlog::details::log_msg& msg, 
                const std::tm& tm_time, 
                spdlog::memory_buf_t& dest) override;
    
    std::unique_ptr<custom_flag_formatter> clone() const override {
        return std::make_unique<JsonFormatter>();
    }
};

// =============================================================================
// Compile-Time Log Level (for hot paths)
// =============================================================================

#ifndef MFT_LOG_LEVEL
    #ifdef NDEBUG
        #define MFT_LOG_LEVEL 2  // INFO in release
    #else
        #define MFT_LOG_LEVEL 1  // DEBUG in debug builds
    #endif
#endif

// =============================================================================
// High-Performance Logging Macros
// =============================================================================

// Helper macro to get source location
#define MFT_LOG_SOURCE_LOC spdlog::source_loc{__FILE__, __LINE__, __FUNCTION__}

// Compile-time filtered logging (zero-cost when disabled)
#if MFT_LOG_LEVEL <= 0
#define LOG_TRACE(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger()->log(MFT_LOG_SOURCE_LOC, spdlog::level::trace, __VA_ARGS__)
#else
#define LOG_TRACE(...) (void)0
#endif

#if MFT_LOG_LEVEL <= 1
#define LOG_DEBUG(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger()->log(MFT_LOG_SOURCE_LOC, spdlog::level::debug, __VA_ARGS__)
#else
#define LOG_DEBUG(...) (void)0
#endif

#define LOG_INFO(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger()->log(MFT_LOG_SOURCE_LOC, spdlog::level::info, __VA_ARGS__)

#define LOG_WARN(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger()->log(MFT_LOG_SOURCE_LOC, spdlog::level::warn, __VA_ARGS__)

#define LOG_ERROR(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger()->log(MFT_LOG_SOURCE_LOC, spdlog::level::err, __VA_ARGS__)

#define LOG_CRITICAL(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger()->log(MFT_LOG_SOURCE_LOC, spdlog::level::critical, __VA_ARGS__)

// Category-specific logging macros
#define LOG_TRADE(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger(mft::utils::LogCategory::TRADE)->log( \
            MFT_LOG_SOURCE_LOC, spdlog::level::info, "[TRADE] " __VA_ARGS__)

#define LOG_RISK(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger(mft::utils::LogCategory::RISK)->log( \
            MFT_LOG_SOURCE_LOC, spdlog::level::info, "[RISK] " __VA_ARGS__)

#define LOG_MARKET(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger(mft::utils::LogCategory::MARKET)->log( \
            MFT_LOG_SOURCE_LOC, spdlog::level::info, "[MARKET] " __VA_ARGS__)

#define LOG_ORDER(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger(mft::utils::LogCategory::ORDER)->log( \
            MFT_LOG_SOURCE_LOC, spdlog::level::info, "[ORDER] " __VA_ARGS__)

#define LOG_STRATEGY(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger(mft::utils::LogCategory::STRATEGY)->log( \
            MFT_LOG_SOURCE_LOC, spdlog::level::info, "[STRATEGY] " __VA_ARGS__)

#define LOG_SYSTEM(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger(mft::utils::LogCategory::SYSTEM)->log( \
            MFT_LOG_SOURCE_LOC, spdlog::level::info, "[SYSTEM] " __VA_ARGS__)

#define LOG_AUDIT(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger(mft::utils::LogCategory::AUDIT)->log( \
            MFT_LOG_SOURCE_LOC, spdlog::level::info, "[AUDIT] " __VA_ARGS__)

#define LOG_PERF(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger(mft::utils::LogCategory::PERF)->log( \
            MFT_LOG_SOURCE_LOC, spdlog::level::info, "[PERF] " __VA_ARGS__)

// Category-specific with log level
#define LOG_TRADE_DEBUG(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger(mft::utils::LogCategory::TRADE)->log( \
            MFT_LOG_SOURCE_LOC, spdlog::level::debug, "[TRADE] " __VA_ARGS__)

#define LOG_TRADE_ERROR(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger(mft::utils::LogCategory::TRADE)->log( \
            MFT_LOG_SOURCE_LOC, spdlog::level::err, "[TRADE] " __VA_ARGS__)

#define LOG_RISK_WARN(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger(mft::utils::LogCategory::RISK)->log( \
            MFT_LOG_SOURCE_LOC, spdlog::level::warn, "[RISK] " __VA_ARGS__)

#define LOG_RISK_ERROR(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger(mft::utils::LogCategory::RISK)->log( \
            MFT_LOG_SOURCE_LOC, spdlog::level::err, "[RISK] " __VA_ARGS__)

#define LOG_ORDER_DEBUG(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger(mft::utils::LogCategory::ORDER)->log( \
            MFT_LOG_SOURCE_LOC, spdlog::level::debug, "[ORDER] " __VA_ARGS__)

#define LOG_ORDER_ERROR(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger(mft::utils::LogCategory::ORDER)->log( \
            MFT_LOG_SOURCE_LOC, spdlog::level::err, "[ORDER] " __VA_ARGS__)

#define LOG_MARKET_DEBUG(...) \
    if (mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger(mft::utils::LogCategory::MARKET)->log( \
            MFT_LOG_SOURCE_LOC, spdlog::level::debug, "[MARKET] " __VA_ARGS__)

// Conditional logging (for expensive-to-compute messages)
#define LOG_DEBUG_IF(cond, ...) \
    if ((cond) && mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger()->log(MFT_LOG_SOURCE_LOC, spdlog::level::debug, __VA_ARGS__)

#define LOG_TRACE_IF(cond, ...) \
    if ((cond) && mft::utils::Logger::isInitialized()) \
        mft::utils::Logger::instance().getLogger()->log(MFT_LOG_SOURCE_LOC, spdlog::level::trace, __VA_ARGS__)

// Latency logging macro (automatically adds timing)
#define LOG_LATENCY(name, start_time) \
    LOG_PERF("{} latency: {}us", name, \
        std::chrono::duration_cast<std::chrono::microseconds>( \
            std::chrono::steady_clock::now() - (start_time)).count())

} // namespace utils
} // namespace mft
