/**
 * @file logger.cpp
 * @brief Implementation of High-Performance Logging Framework for MFT Trading System
 */

#include "logger.h"

#include <spdlog/pattern_formatter.h>
#include <spdlog/sinks/daily_file_sink.h>

#include <nlohmann/json.hpp>

#include <chrono>
#include <iomanip>
#include <sstream>
#include <ctime>
#include <thread>

namespace mft {
namespace utils {

// =============================================================================
// Static Instance
// =============================================================================

Logger& Logger::instance() {
    static Logger instance;
    return instance;
}

// =============================================================================
// Initialization
// =============================================================================

void Logger::init(const std::string& service_name, LogLevel level) {
    LoggerConfig config;
    config.service_name = service_name;
    config.log_level = level;
    init(config);
}

void Logger::initMFT(const std::string& service_name) {
    LoggerConfig config;
    config.service_name = service_name;
    config.log_level = LogLevel::INFO;
    
    // MFT-optimized settings
    config.async_logging = true;
    config.async_queue_size = MFTLoggingDefaults::ASYNC_QUEUE_SIZE;
    config.async_thread_count = MFTLoggingDefaults::ASYNC_THREAD_COUNT;
    config.max_file_size = MFTLoggingDefaults::MAX_FILE_SIZE;
    config.max_files = MFTLoggingDefaults::MAX_FILES;
    config.drop_on_overflow = false;  // Don't lose logs, but may block briefly
    config.flush_interval_ms = MFTLoggingDefaults::FLUSH_INTERVAL_MS;
    
    init(config);
}

void Logger::init(const LoggerConfig& config) {
    instance().initializeInternal(config);
}

void Logger::initializeInternal(const LoggerConfig& config) {
    std::lock_guard<std::mutex> lock(mutex_);
    
    if (initialized_) {
        spdlog::warn("Logger already initialized, reinitializing...");
        shutdown();
    }
    
    config_ = config;
    sinks_.clear();
    
    // Setup async logging with MFT-optimized settings
    if (config_.async_logging) {
        spdlog::init_thread_pool(config_.async_queue_size, config_.async_thread_count);
    }
    
    // Create sinks
    if (config_.enable_console) {
        createConsoleSink();
    }
    
    if (config_.enable_file) {
        createFileSink();
    }
    
    if (config_.enable_json) {
        createJsonSink();
    }
    
    // Create main logger
    spdlog::async_overflow_policy policy = config_.drop_on_overflow 
        ? spdlog::async_overflow_policy::overrun_oldest
        : spdlog::async_overflow_policy::block;
    
    if (config_.async_logging) {
        main_logger_ = std::make_shared<spdlog::async_logger>(
            config_.service_name,
            sinks_.begin(),
            sinks_.end(),
            spdlog::thread_pool(),
            policy
        );
    } else {
        main_logger_ = std::make_shared<spdlog::logger>(
            config_.service_name,
            sinks_.begin(),
            sinks_.end()
        );
    }
    
    // Set log level
    main_logger_->set_level(static_cast<spdlog::level::level_enum>(config_.log_level));
    
    // Set periodic flush
    if (config_.flush_interval_ms > 0) {
        spdlog::flush_every(std::chrono::milliseconds(config_.flush_interval_ms));
    }
    
    // Register as default logger
    spdlog::set_default_logger(main_logger_);
    
    // Create category loggers
    createCategoryLoggers();
    
    initialized_ = true;
    
    main_logger_->info("Logger initialized for service: {}", config_.service_name);
    main_logger_->info("Log level: {}", levelToString(config_.log_level));
    main_logger_->info("Async logging: {} (queue: {}, threads: {})", 
                       config_.async_logging ? "enabled" : "disabled",
                       config_.async_queue_size,
                       config_.async_thread_count);
}

void Logger::createConsoleSink() {
    console_sink_ = std::make_shared<spdlog::sinks::stdout_color_sink_mt>();
    console_sink_->set_pattern(config_.console_pattern);
    console_sink_->set_level(static_cast<spdlog::level::level_enum>(config_.log_level));
    sinks_.push_back(console_sink_);
}

void Logger::createFileSink() {
    // Ensure log directory exists
    if (!std::filesystem::exists(config_.log_directory)) {
        std::filesystem::create_directories(config_.log_directory);
    }
    
    auto log_path = config_.log_directory / config_.log_filename;
    
    file_sink_ = std::make_shared<spdlog::sinks::rotating_file_sink_mt>(
        log_path.string(),
        config_.max_file_size,
        config_.max_files
    );
    file_sink_->set_pattern(config_.file_pattern);
    file_sink_->set_level(static_cast<spdlog::level::level_enum>(config_.log_level));
    sinks_.push_back(file_sink_);
}

void Logger::createJsonSink() {
    // Ensure log directory exists
    if (!std::filesystem::exists(config_.log_directory)) {
        std::filesystem::create_directories(config_.log_directory);
    }
    
    auto json_path = config_.log_directory / config_.json_filename;
    
    json_sink_ = std::make_shared<spdlog::sinks::rotating_file_sink_mt>(
        json_path.string(),
        config_.max_file_size,
        config_.max_files
    );
    
    // JSON pattern
    json_sink_->set_pattern(
        R"({"timestamp":"%Y-%m-%dT%H:%M:%S.%e%z","level":"%l","logger":"%n","thread":%t,"source":"%s:%#","message":"%v"})"
    );
    json_sink_->set_level(static_cast<spdlog::level::level_enum>(config_.log_level));
    sinks_.push_back(json_sink_);
}

void Logger::createCategoryLoggers() {
    // Create a logger for each category
    auto categories = {
        LogCategory::GENERAL,
        LogCategory::TRADE,
        LogCategory::RISK,
        LogCategory::MARKET,
        LogCategory::ORDER,
        LogCategory::STRATEGY,
        LogCategory::SYSTEM,
        LogCategory::AUDIT,
        LogCategory::PERF
    };
    
    spdlog::async_overflow_policy policy = config_.drop_on_overflow 
        ? spdlog::async_overflow_policy::overrun_oldest
        : spdlog::async_overflow_policy::block;
    
    for (auto category : categories) {
        std::string name = config_.service_name + "." + categoryToString(category);
        
        std::shared_ptr<spdlog::logger> logger;
        if (config_.async_logging) {
            logger = std::make_shared<spdlog::async_logger>(
                name,
                sinks_.begin(),
                sinks_.end(),
                spdlog::thread_pool(),
                policy
            );
        } else {
            logger = std::make_shared<spdlog::logger>(
                name,
                sinks_.begin(),
                sinks_.end()
            );
        }
        
        // Check for category-specific log level override
        auto it = config_.category_levels.find(category);
        if (it != config_.category_levels.end()) {
            logger->set_level(static_cast<spdlog::level::level_enum>(it->second));
        } else {
            logger->set_level(static_cast<spdlog::level::level_enum>(config_.log_level));
        }
        
        // AUDIT category should never be filtered
        if (category == LogCategory::AUDIT) {
            logger->set_level(spdlog::level::info);
        }
        
        // PERF category can be disabled in production
        #ifdef NDEBUG
        if (category == LogCategory::PERF) {
            logger->set_level(spdlog::level::warn);
        }
        #endif
        
        spdlog::register_logger(logger);
        category_loggers_[category] = logger;
    }
}

// =============================================================================
// Shutdown
// =============================================================================

void Logger::shutdown() {
    std::lock_guard<std::mutex> lock(instance().mutex_);
    
    if (!instance().initialized_) {
        return;
    }
    
    // Flush all loggers
    spdlog::apply_all([](std::shared_ptr<spdlog::logger> logger) {
        logger->flush();
    });
    
    // Drop all loggers
    spdlog::drop_all();
    
    // Shutdown thread pool
    spdlog::shutdown();
    
    instance().initialized_ = false;
    instance().main_logger_.reset();
    instance().category_loggers_.clear();
    instance().sinks_.clear();
}

Logger::~Logger() {
    if (initialized_) {
        shutdown();
    }
}

// =============================================================================
// Logger Access
// =============================================================================

std::shared_ptr<spdlog::logger> Logger::getLogger(LogCategory category) {
    auto it = category_loggers_.find(category);
    if (it != category_loggers_.end()) {
        return it->second;
    }
    return main_logger_ ? main_logger_ : spdlog::default_logger();
}

std::shared_ptr<spdlog::logger> Logger::getLogger(const std::string& name) {
    auto logger = spdlog::get(name);
    if (logger) {
        return logger;
    }
    return createLogger(name, sinks_);
}

std::shared_ptr<spdlog::logger> Logger::createLogger(
    const std::string& name,
    const std::vector<spdlog::sink_ptr>& sinks) 
{
    std::shared_ptr<spdlog::logger> logger;
    
    spdlog::async_overflow_policy policy = config_.drop_on_overflow 
        ? spdlog::async_overflow_policy::overrun_oldest
        : spdlog::async_overflow_policy::block;
    
    if (config_.async_logging) {
        logger = std::make_shared<spdlog::async_logger>(
            name,
            sinks.begin(),
            sinks.end(),
            spdlog::thread_pool(),
            policy
        );
    } else {
        logger = std::make_shared<spdlog::logger>(
            name,
            sinks.begin(),
            sinks.end()
        );
    }
    
    logger->set_level(static_cast<spdlog::level::level_enum>(config_.log_level));
    spdlog::register_logger(logger);
    
    return logger;
}

// =============================================================================
// Log Level Control
// =============================================================================

void Logger::setLevel(LogLevel level) {
    std::lock_guard<std::mutex> lock(mutex_);
    
    config_.log_level = level;
    auto spdlog_level = static_cast<spdlog::level::level_enum>(level);
    
    // Update all sinks
    for (auto& sink : sinks_) {
        sink->set_level(spdlog_level);
    }
    
    // Update main logger
    if (main_logger_) {
        main_logger_->set_level(spdlog_level);
    }
    
    // Update category loggers (except AUDIT)
    for (auto& [cat, logger] : category_loggers_) {
        if (cat != LogCategory::AUDIT) {
            logger->set_level(spdlog_level);
        }
    }
}

void Logger::setLevel(LogCategory category, LogLevel level) {
    std::lock_guard<std::mutex> lock(mutex_);
    
    config_.category_levels[category] = level;
    
    auto it = category_loggers_.find(category);
    if (it != category_loggers_.end()) {
        it->second->set_level(static_cast<spdlog::level::level_enum>(level));
    }
}

LogLevel Logger::getLevel() const {
    return config_.log_level;
}

// =============================================================================
// Utility
// =============================================================================

void Logger::flush() {
    std::lock_guard<std::mutex> lock(mutex_);
    
    if (main_logger_) {
        main_logger_->flush();
    }
    
    for (auto& [cat, logger] : category_loggers_) {
        logger->flush();
    }
}

std::string Logger::levelToString(LogLevel level) {
    switch (level) {
        case LogLevel::TRACE:    return "TRACE";
        case LogLevel::DEBUG:    return "DEBUG";
        case LogLevel::INFO:     return "INFO";
        case LogLevel::WARN:     return "WARN";
        case LogLevel::ERROR:    return "ERROR";
        case LogLevel::CRITICAL: return "CRITICAL";
        case LogLevel::OFF:      return "OFF";
        default:                 return "UNKNOWN";
    }
}

LogLevel Logger::stringToLevel(const std::string& level_str) {
    std::string upper = level_str;
    std::transform(upper.begin(), upper.end(), upper.begin(), ::toupper);
    
    if (upper == "TRACE")    return LogLevel::TRACE;
    if (upper == "DEBUG")    return LogLevel::DEBUG;
    if (upper == "INFO")     return LogLevel::INFO;
    if (upper == "WARN" || upper == "WARNING") return LogLevel::WARN;
    if (upper == "ERROR" || upper == "ERR")    return LogLevel::ERROR;
    if (upper == "CRITICAL" || upper == "FATAL") return LogLevel::CRITICAL;
    if (upper == "OFF")      return LogLevel::OFF;
    
    return LogLevel::INFO;
}

std::string Logger::categoryToString(LogCategory category) {
    switch (category) {
        case LogCategory::GENERAL:  return "general";
        case LogCategory::TRADE:    return "trade";
        case LogCategory::RISK:     return "risk";
        case LogCategory::MARKET:   return "market";
        case LogCategory::ORDER:    return "order";
        case LogCategory::STRATEGY: return "strategy";
        case LogCategory::SYSTEM:   return "system";
        case LogCategory::AUDIT:    return "audit";
        case LogCategory::PERF:     return "perf";
        default:                    return "unknown";
    }
}

// =============================================================================
// JSON Formatter Implementation
// =============================================================================

void JsonFormatter::format(const spdlog::details::log_msg& msg, 
                           const std::tm& tm_time, 
                           spdlog::memory_buf_t& dest) 
{
    // Build JSON object
    nlohmann::json j;
    
    // Timestamp in ISO 8601 format
    std::ostringstream timestamp;
    timestamp << std::put_time(&tm_time, "%Y-%m-%dT%H:%M:%S");
    
    // Add milliseconds
    auto duration = msg.time.time_since_epoch();
    auto millis = std::chrono::duration_cast<std::chrono::milliseconds>(duration).count() % 1000;
    timestamp << "." << std::setfill('0') << std::setw(3) << millis;
    
    // Add timezone offset (IST)
    timestamp << "+0530";
    
    j["timestamp"] = timestamp.str();
    j["level"] = spdlog::level::to_string_view(msg.level).data();
    j["logger"] = std::string(msg.logger_name.data(), msg.logger_name.size());
    j["thread"] = msg.thread_id;
    
    // Source location
    if (!msg.source.empty()) {
        j["source"] = {
            {"file", msg.source.filename},
            {"line", msg.source.line},
            {"function", msg.source.funcname}
        };
    }
    
    // Message
    j["message"] = std::string(msg.payload.data(), msg.payload.size());
    
    // Serialize and append
    std::string json_str = j.dump();
    dest.append(json_str.data(), json_str.data() + json_str.size());
    dest.push_back('\n');
}

} // namespace utils
} // namespace mft
