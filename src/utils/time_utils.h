#pragma once

/**
 * @file time_utils.h
 * @brief Time Utilities for MFT Trading System
 * 
 * Features:
 * - IST (Indian Standard Time) timezone handling
 * - Market hours checking (NSE trading hours)
 * - Time formatting for logs and display
 * - Nanosecond precision timestamps
 * - Trading session management
 */

#include <chrono>
#include <string>
#include <ctime>
#include <iomanip>
#include <sstream>
#include <optional>

namespace mft {
namespace utils {

// =============================================================================
// Constants
// =============================================================================

/**
 * @brief IST offset from UTC in seconds (UTC+5:30)
 */
constexpr int IST_OFFSET_SECONDS = 5 * 3600 + 30 * 60;  // 5 hours 30 minutes

/**
 * @brief IST offset as chrono duration
 */
constexpr auto IST_OFFSET = std::chrono::seconds(IST_OFFSET_SECONDS);

// =============================================================================
// Type Aliases
// =============================================================================

using Clock = std::chrono::system_clock;
using TimePoint = std::chrono::system_clock::time_point;
using SteadyClock = std::chrono::steady_clock;
using SteadyTimePoint = std::chrono::steady_clock::time_point;
using HighResClock = std::chrono::high_resolution_clock;
using Duration = std::chrono::nanoseconds;

// =============================================================================
// Market Hours Configuration (NSE)
// =============================================================================

struct MarketHours {
    int market_open_hour = 9;
    int market_open_minute = 15;
    int market_close_hour = 15;
    int market_close_minute = 30;
    
    // Trading window (when new entries are allowed)
    int trading_start_hour = 9;
    int trading_start_minute = 25;      // Skip first 10 minutes
    int new_entry_stop_hour = 14;
    int new_entry_stop_minute = 45;     // No new entries after 2:45 PM
    
    // Force exit time
    int force_exit_hour = 15;
    int force_exit_minute = 15;         // Force exit at 3:15 PM
};

// Global market hours configuration
inline MarketHours& getMarketHours() {
    static MarketHours hours;
    return hours;
}

// =============================================================================
// Time Utility Functions
// =============================================================================

/**
 * @brief Get current time in UTC
 */
inline TimePoint nowUtc() {
    return Clock::now();
}

/**
 * @brief Get current time adjusted for IST
 * Note: This returns UTC time point, IST conversion is for display only
 */
inline TimePoint nowIst() {
    return Clock::now();  // Same time point, IST is for formatting
}

/**
 * @brief Get current timestamp in nanoseconds since epoch
 */
inline int64_t nowNanos() {
    auto now = HighResClock::now();
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
        now.time_since_epoch()).count();
}

/**
 * @brief Get current timestamp in microseconds since epoch
 */
inline int64_t nowMicros() {
    auto now = Clock::now();
    return std::chrono::duration_cast<std::chrono::microseconds>(
        now.time_since_epoch()).count();
}

/**
 * @brief Get current timestamp in milliseconds since epoch
 */
inline int64_t nowMillis() {
    auto now = Clock::now();
    return std::chrono::duration_cast<std::chrono::milliseconds>(
        now.time_since_epoch()).count();
}

/**
 * @brief Get current timestamp in seconds since epoch
 */
inline int64_t nowSeconds() {
    auto now = Clock::now();
    return std::chrono::duration_cast<std::chrono::seconds>(
        now.time_since_epoch()).count();
}

/**
 * @brief Get monotonic timestamp for elapsed time measurements
 */
inline SteadyTimePoint steadyNow() {
    return SteadyClock::now();
}

/**
 * @brief Calculate elapsed time in nanoseconds
 */
inline int64_t elapsedNanos(SteadyTimePoint start) {
    auto end = SteadyClock::now();
    return std::chrono::duration_cast<std::chrono::nanoseconds>(end - start).count();
}

/**
 * @brief Calculate elapsed time in microseconds
 */
inline int64_t elapsedMicros(SteadyTimePoint start) {
    auto end = SteadyClock::now();
    return std::chrono::duration_cast<std::chrono::microseconds>(end - start).count();
}

/**
 * @brief Calculate elapsed time in milliseconds
 */
inline double elapsedMillis(SteadyTimePoint start) {
    auto end = SteadyClock::now();
    return std::chrono::duration<double, std::milli>(end - start).count();
}

/**
 * @brief Calculate elapsed time in seconds
 */
inline double elapsedSeconds(SteadyTimePoint start) {
    auto end = SteadyClock::now();
    return std::chrono::duration<double>(end - start).count();
}

// =============================================================================
// IST Conversion
// =============================================================================

/**
 * @brief Convert UTC time point to IST tm struct
 */
inline std::tm toIstTm(TimePoint tp) {
    auto time_t_val = Clock::to_time_t(tp);
    time_t_val += IST_OFFSET_SECONDS;  // Add IST offset
    
    std::tm tm_val;
#ifdef _WIN32
    gmtime_s(&tm_val, &time_t_val);
#else
    gmtime_r(&time_t_val, &tm_val);
#endif
    return tm_val;
}

/**
 * @brief Get current time as IST tm struct
 */
inline std::tm currentIstTm() {
    return toIstTm(Clock::now());
}

/**
 * @brief Get hour in IST (0-23)
 */
inline int currentIstHour() {
    return currentIstTm().tm_hour;
}

/**
 * @brief Get minute in IST (0-59)
 */
inline int currentIstMinute() {
    return currentIstTm().tm_min;
}

/**
 * @brief Get current IST time as minutes since midnight
 */
inline int currentIstMinutesSinceMidnight() {
    auto tm = currentIstTm();
    return tm.tm_hour * 60 + tm.tm_min;
}

/**
 * @brief Get day of week in IST (0 = Sunday, 6 = Saturday)
 */
inline int currentIstDayOfWeek() {
    return currentIstTm().tm_wday;
}

/**
 * @brief Check if current day is a weekday (Mon-Fri)
 */
inline bool isWeekday() {
    int dow = currentIstDayOfWeek();
    return dow >= 1 && dow <= 5;
}

/**
 * @brief Check if current day is a weekend (Sat-Sun)
 */
inline bool isWeekend() {
    return !isWeekday();
}

// =============================================================================
// Market Hours Checking
// =============================================================================

/**
 * @brief Convert hour:minute to minutes since midnight
 */
constexpr int toMinutes(int hour, int minute) {
    return hour * 60 + minute;
}

/**
 * @brief Check if market is currently open
 * @return true if within NSE trading hours (9:15 AM - 3:30 PM IST, weekdays)
 */
inline bool isMarketOpen() {
    if (!isWeekday()) return false;
    
    const auto& hours = getMarketHours();
    int current = currentIstMinutesSinceMidnight();
    int open = toMinutes(hours.market_open_hour, hours.market_open_minute);
    int close = toMinutes(hours.market_close_hour, hours.market_close_minute);
    
    return current >= open && current <= close;
}

/**
 * @brief Check if within trading window (when new entries are allowed)
 * @return true if within 9:25 AM - 2:45 PM IST
 */
inline bool isTradingWindow() {
    if (!isWeekday()) return false;
    
    const auto& hours = getMarketHours();
    int current = currentIstMinutesSinceMidnight();
    int start = toMinutes(hours.trading_start_hour, hours.trading_start_minute);
    int stop = toMinutes(hours.new_entry_stop_hour, hours.new_entry_stop_minute);
    
    return current >= start && current <= stop;
}

/**
 * @brief Check if within entry window (alias for isTradingWindow)
 */
inline bool isEntryWindow() {
    return isTradingWindow();
}

/**
 * @brief Check if should force exit all positions
 * @return true if past 3:15 PM IST
 */
inline bool shouldForceExit() {
    if (!isWeekday()) return false;
    
    const auto& hours = getMarketHours();
    int current = currentIstMinutesSinceMidnight();
    int force_exit = toMinutes(hours.force_exit_hour, hours.force_exit_minute);
    
    return current >= force_exit;
}

/**
 * @brief Check if market is in pre-open session
 * @return true if within 9:00 AM - 9:15 AM IST
 */
inline bool isPreOpenSession() {
    if (!isWeekday()) return false;
    
    int current = currentIstMinutesSinceMidnight();
    int pre_open_start = toMinutes(9, 0);
    int pre_open_end = toMinutes(9, 15);
    
    return current >= pre_open_start && current < pre_open_end;
}

/**
 * @brief Check if in first N minutes after market open (volatile period)
 */
inline bool isOpeningPeriod(int minutes = 10) {
    if (!isMarketOpen()) return false;
    
    const auto& hours = getMarketHours();
    int current = currentIstMinutesSinceMidnight();
    int open = toMinutes(hours.market_open_hour, hours.market_open_minute);
    
    return current >= open && current < (open + minutes);
}

/**
 * @brief Check if in last N minutes before market close (volatile period)
 */
inline bool isClosingPeriod(int minutes = 15) {
    if (!isMarketOpen()) return false;
    
    const auto& hours = getMarketHours();
    int current = currentIstMinutesSinceMidnight();
    int close = toMinutes(hours.market_close_hour, hours.market_close_minute);
    
    return current >= (close - minutes) && current <= close;
}

/**
 * @brief Get minutes until market opens (negative if already open)
 */
inline int minutesUntilMarketOpen() {
    const auto& hours = getMarketHours();
    int current = currentIstMinutesSinceMidnight();
    int open = toMinutes(hours.market_open_hour, hours.market_open_minute);
    return open - current;
}

/**
 * @brief Get minutes until market closes (negative if already closed)
 */
inline int minutesUntilMarketClose() {
    const auto& hours = getMarketHours();
    int current = currentIstMinutesSinceMidnight();
    int close = toMinutes(hours.market_close_hour, hours.market_close_minute);
    return close - current;
}

/**
 * @brief Get minutes until trading window ends
 */
inline int minutesUntilEntryStop() {
    const auto& hours = getMarketHours();
    int current = currentIstMinutesSinceMidnight();
    int stop = toMinutes(hours.new_entry_stop_hour, hours.new_entry_stop_minute);
    return stop - current;
}

/**
 * @brief Get minutes until force exit
 */
inline int minutesUntilForceExit() {
    const auto& hours = getMarketHours();
    int current = currentIstMinutesSinceMidnight();
    int force_exit = toMinutes(hours.force_exit_hour, hours.force_exit_minute);
    return force_exit - current;
}

// =============================================================================
// Time Formatting
// =============================================================================

/**
 * @brief Format time point as ISO 8601 string in IST
 * Format: "2025-01-13T14:30:45.123+05:30"
 */
inline std::string formatIso8601(TimePoint tp) {
    auto tm = toIstTm(tp);
    auto epoch = tp.time_since_epoch();
    auto millis = std::chrono::duration_cast<std::chrono::milliseconds>(epoch).count() % 1000;
    
    std::ostringstream oss;
    oss << std::put_time(&tm, "%Y-%m-%dT%H:%M:%S");
    oss << "." << std::setfill('0') << std::setw(3) << millis;
    oss << "+05:30";
    return oss.str();
}

/**
 * @brief Format current time as ISO 8601 string in IST
 */
inline std::string formatIso8601() {
    return formatIso8601(Clock::now());
}

/**
 * @brief Format time point for logging
 * Format: "2025-01-13 14:30:45.123"
 */
inline std::string formatLog(TimePoint tp) {
    auto tm = toIstTm(tp);
    auto epoch = tp.time_since_epoch();
    auto millis = std::chrono::duration_cast<std::chrono::milliseconds>(epoch).count() % 1000;
    
    std::ostringstream oss;
    oss << std::put_time(&tm, "%Y-%m-%d %H:%M:%S");
    oss << "." << std::setfill('0') << std::setw(3) << millis;
    return oss.str();
}

/**
 * @brief Format current time for logging
 */
inline std::string formatLog() {
    return formatLog(Clock::now());
}

/**
 * @brief Format time point for display (short)
 * Format: "14:30:45"
 */
inline std::string formatTime(TimePoint tp) {
    auto tm = toIstTm(tp);
    std::ostringstream oss;
    oss << std::put_time(&tm, "%H:%M:%S");
    return oss.str();
}

/**
 * @brief Format current time for display
 */
inline std::string formatTime() {
    return formatTime(Clock::now());
}

/**
 * @brief Format time point as date only
 * Format: "2025-01-13"
 */
inline std::string formatDate(TimePoint tp) {
    auto tm = toIstTm(tp);
    std::ostringstream oss;
    oss << std::put_time(&tm, "%Y-%m-%d");
    return oss.str();
}

/**
 * @brief Format current date
 */
inline std::string formatDate() {
    return formatDate(Clock::now());
}

/**
 * @brief Format duration in human-readable form
 */
template<typename Duration>
inline std::string formatDuration(Duration d) {
    auto nanos = std::chrono::duration_cast<std::chrono::nanoseconds>(d).count();
    
    if (nanos < 1000) {
        return std::to_string(nanos) + "ns";
    } else if (nanos < 1000000) {
        return std::to_string(nanos / 1000.0) + "µs";
    } else if (nanos < 1000000000) {
        return std::to_string(nanos / 1000000.0) + "ms";
    } else {
        return std::to_string(nanos / 1000000000.0) + "s";
    }
}

// =============================================================================
// Time Parsing
// =============================================================================

/**
 * @brief Parse time string in HH:MM format
 * @return Optional pair of (hour, minute)
 */
inline std::optional<std::pair<int, int>> parseTime(const std::string& time_str) {
    int hour, minute;
    char sep;
    
    std::istringstream iss(time_str);
    if (iss >> hour >> sep >> minute && sep == ':') {
        if (hour >= 0 && hour <= 23 && minute >= 0 && minute <= 59) {
            return std::make_pair(hour, minute);
        }
    }
    return std::nullopt;
}

/**
 * @brief Parse ISO 8601 date string (YYYY-MM-DD)
 * @return Optional tm struct
 */
inline std::optional<std::tm> parseDate(const std::string& date_str) {
    std::tm tm = {};
    std::istringstream iss(date_str);
    iss >> std::get_time(&tm, "%Y-%m-%d");
    
    if (!iss.fail()) {
        return tm;
    }
    return std::nullopt;
}

// =============================================================================
// Trading Date Utilities
// =============================================================================

/**
 * @brief Get today's trading date string (YYYY-MM-DD)
 */
inline std::string getTradingDate() {
    return formatDate();
}

/**
 * @brief Get expiry date format (YYMDD) for option symbol construction
 */
inline std::string getExpiryFormat(TimePoint tp) {
    auto tm = toIstTm(tp);
    std::ostringstream oss;
    oss << std::setfill('0') << std::setw(2) << (tm.tm_year % 100)
        << std::setw(1) << (tm.tm_mon >= 9 ? 'O' + (tm.tm_mon - 9) : '0' + (tm.tm_mon + 1))
        << std::setw(2) << tm.tm_mday;
    return oss.str();
}

// =============================================================================
// RAII Timer
// =============================================================================

/**
 * @brief RAII timer for measuring code execution time
 */
class ScopedTimer {
public:
    explicit ScopedTimer(const std::string& name = "")
        : name_(name), start_(SteadyClock::now()) {}
    
    ~ScopedTimer() {
        auto end = SteadyClock::now();
        auto duration = std::chrono::duration_cast<std::chrono::microseconds>(end - start_);
        // Log or store the duration as needed
    }
    
    /**
     * @brief Get elapsed time so far
     */
    int64_t elapsedMicros() const {
        auto end = SteadyClock::now();
        return std::chrono::duration_cast<std::chrono::microseconds>(end - start_).count();
    }
    
    double elapsedMillis() const {
        return elapsedMicros() / 1000.0;
    }
    
private:
    std::string name_;
    SteadyTimePoint start_;
};

// =============================================================================
// Convenience Macros
// =============================================================================

#define MFT_TIME_NOW mft::utils::nowNanos()
#define MFT_TIMESTAMP mft::utils::formatIso8601()
#define MFT_IS_MARKET_OPEN mft::utils::isMarketOpen()
#define MFT_IS_TRADING_WINDOW mft::utils::isTradingWindow()

// =============================================================================
// TimeUtils Class Wrapper (for OOP-style access)
// =============================================================================

/**
 * @brief Static utility class for time operations
 */
class TimeUtils {
public:
    TimeUtils() = delete;  // Static-only class
    
    /** @brief Get current timestamp in nanoseconds */
    static int64_t now_ns() { return nowNanos(); }
    
    /** @brief Get current timestamp in microseconds */
    static int64_t now_us() { return nowMicros(); }
    
    /** @brief Get current timestamp in milliseconds */
    static int64_t now_ms() { return nowMillis(); }
    
    /** @brief Get current timestamp in seconds */
    static int64_t now_sec() { return nowSeconds(); }
    
    /** @brief Get current UTC time point */
    static TimePoint now() { return nowUtc(); }
    
    /** @brief Check if market is currently open */
    static bool is_market_open() { return isMarketOpen(); }
    
    /** @brief Check if within trading window */
    static bool is_trading_window() { return isTradingWindow(); }
    
    /** @brief Format time point as ISO8601 string */
    static std::string format_iso8601(TimePoint tp = nowUtc()) {
        return formatIso8601(tp);
    }
    
    /** @brief Format as date string YYYY-MM-DD */
    static std::string format_date(TimePoint tp = nowUtc()) {
        return formatDate(tp);
    }
    
    /** @brief Format as time string HH:MM:SS */
    static std::string format_time(TimePoint tp = nowUtc()) {
        return formatTime(tp);
    }
    
    /** @brief Get current trading date string */
    static std::string trading_date() { return getTradingDate(); }
    
    /** @brief Calculate elapsed nanoseconds since start */
    static int64_t elapsed_ns(SteadyTimePoint start) { return elapsedNanos(start); }
    
    /** @brief Get monotonic clock time point */
    static SteadyTimePoint steady_now() { return steadyNow(); }
};

} // namespace utils
} // namespace mft

