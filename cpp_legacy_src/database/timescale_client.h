#pragma once
// =============================================================================
// TimescaleDB Client
// MFT Trading System
// =============================================================================
// Specialized client for TimescaleDB time-series operations with:
// - Bulk insert optimizations
// - Time-range query helpers
// - Hypertable-aware operations
// - Compression/retention utilities
// =============================================================================

#include "postgres_client.h"
#include <sstream>
#include <iomanip>
#include <chrono>

namespace mft {
namespace database {

// =============================================================================
// Time-Series Data Structures
// =============================================================================

struct OHLCVBar {
    std::chrono::system_clock::time_point timestamp;
    std::string symbol;
    int64_t instrumentToken{0};
    std::string exchange{"NFO"};
    double open{0.0};
    double high{0.0};
    double low{0.0};
    double close{0.0};
    int64_t volume{0};
    int64_t oi{0};
    double vwap{0.0};
};

struct OptionChainEntry {
    std::chrono::system_clock::time_point timestamp;
    std::string underlying;
    std::string symbol;
    int64_t instrumentToken{0};
    double strike{0.0};
    char optionType{'C'};  // 'C' for CE, 'P' for PE
    std::string expiry;    // YYYY-MM-DD
    double lastPrice{0.0};
    double bid{0.0};
    double ask{0.0};
    int64_t volume{0};
    int64_t oi{0};
    double iv{0.0};
    double delta{0.0};
    double gamma{0.0};
    double theta{0.0};
    double vega{0.0};
    double underlyingPrice{0.0};
};

struct FeatureVector {
    std::chrono::system_clock::time_point timestamp;
    std::string featureSet{"default"};
    std::string modelVersion;
    std::string featuresJson;  // JSON blob
    double niftyPrice{0.0};
    double bankniftyPrice{0.0};
    double vix{0.0};
    double pcr{0.0};
    double ivRank{0.0};
    std::string regime;
};

// =============================================================================
// TimescaleDB Client
// =============================================================================

class TimescaleClient : public PostgresClient {
public:
    explicit TimescaleClient(const DatabaseConfig& config)
        : PostgresClient(config)
    {}
    
    // ==========================================================================
    // Bulk Insert Operations
    // ==========================================================================
    
    // Bulk insert OHLCV bars
    bool bulkInsertOHLCV(const std::vector<OHLCVBar>& bars,
                        const std::string& table = "market_data.ohlcv_30sec") {
        if (bars.empty()) return true;
        
        std::ostringstream sql;
        sql << "INSERT INTO " << table 
            << " (time, symbol, instrument_token, exchange, open, high, low, close, volume, oi, vwap) VALUES ";
        
        bool first = true;
        for (const auto& bar : bars) {
            if (!first) sql << ",";
            first = false;
            
            sql << "('" << formatTimestamp(bar.timestamp) << "',"
                << "'" << bar.symbol << "',"
                << bar.instrumentToken << ","
                << "'" << bar.exchange << "',"
                << std::fixed << std::setprecision(2)
                << bar.open << ","
                << bar.high << ","
                << bar.low << ","
                << bar.close << ","
                << bar.volume << ","
                << bar.oi << ","
                << std::setprecision(4) << bar.vwap << ")";
        }
        
        sql << " ON CONFLICT (time, instrument_token) DO UPDATE SET "
            << "open = EXCLUDED.open, high = EXCLUDED.high, "
            << "low = EXCLUDED.low, close = EXCLUDED.close, "
            << "volume = EXCLUDED.volume, oi = EXCLUDED.oi, vwap = EXCLUDED.vwap";
        
        return execute(sql.str());
    }
    
    // Bulk insert options chain
    bool bulkInsertOptionsChain(const std::vector<OptionChainEntry>& entries) {
        if (entries.empty()) return true;
        
        std::ostringstream sql;
        sql << "INSERT INTO market_data.options_chain "
            << "(time, underlying, symbol, instrument_token, strike, option_type, expiry, "
            << "last_price, bid, ask, volume, oi, iv, delta, gamma, theta, vega, underlying_price) VALUES ";
        
        bool first = true;
        for (const auto& entry : entries) {
            if (!first) sql << ",";
            first = false;
            
            sql << "('" << formatTimestamp(entry.timestamp) << "',"
                << "'" << entry.underlying << "',"
                << "'" << entry.symbol << "',"
                << entry.instrumentToken << ","
                << std::fixed << std::setprecision(2) << entry.strike << ","
                << "'" << (entry.optionType == 'C' ? "CE" : "PE") << "',"
                << "'" << entry.expiry << "',"
                << entry.lastPrice << ","
                << entry.bid << ","
                << entry.ask << ","
                << entry.volume << ","
                << entry.oi << ","
                << std::setprecision(4) << entry.iv << ","
                << std::setprecision(6) << entry.delta << ","
                << std::setprecision(8) << entry.gamma << ","
                << std::setprecision(4) << entry.theta << ","
                << entry.vega << ","
                << std::setprecision(2) << entry.underlyingPrice << ")";
        }
        
        sql << " ON CONFLICT (time, instrument_token) DO UPDATE SET "
            << "last_price = EXCLUDED.last_price, bid = EXCLUDED.bid, ask = EXCLUDED.ask, "
            << "volume = EXCLUDED.volume, oi = EXCLUDED.oi, iv = EXCLUDED.iv, "
            << "delta = EXCLUDED.delta, gamma = EXCLUDED.gamma, "
            << "theta = EXCLUDED.theta, vega = EXCLUDED.vega";
        
        return execute(sql.str());
    }
    
    // Bulk insert features
    bool bulkInsertFeatures(const std::vector<FeatureVector>& features) {
        if (features.empty()) return true;
        
        std::ostringstream sql;
        sql << "INSERT INTO market_data.features "
            << "(time, feature_set, model_version, feature_vector, "
            << "nifty_price, banknifty_price, vix, pcr, iv_rank, regime) VALUES ";
        
        bool first = true;
        for (const auto& f : features) {
            if (!first) sql << ",";
            first = false;
            
            sql << "('" << formatTimestamp(f.timestamp) << "',"
                << "'" << f.featureSet << "',"
                << "'" << f.modelVersion << "',"
                << "'" << escapeJson(f.featuresJson) << "'::jsonb,"
                << std::fixed << std::setprecision(2)
                << f.niftyPrice << ","
                << f.bankniftyPrice << ","
                << std::setprecision(4) << f.vix << ","
                << f.pcr << ","
                << f.ivRank << ","
                << "'" << f.regime << "')";
        }
        
        sql << " ON CONFLICT (time, feature_set) DO UPDATE SET "
            << "feature_vector = EXCLUDED.feature_vector, "
            << "nifty_price = EXCLUDED.nifty_price, regime = EXCLUDED.regime";
        
        return execute(sql.str());
    }
    
    // ==========================================================================
    // Time-Range Query Helpers
    // ==========================================================================
    
    // Get OHLCV data for time range
    std::unique_ptr<QueryResult> getOHLCV(
        const std::string& symbol,
        const std::chrono::system_clock::time_point& start,
        const std::chrono::system_clock::time_point& end,
        const std::string& table = "market_data.ohlcv_30sec") {
        
        std::ostringstream sql;
        sql << "SELECT time, symbol, instrument_token, open, high, low, close, volume, oi, vwap "
            << "FROM " << table << " "
            << "WHERE symbol = '" << symbol << "' "
            << "AND time >= '" << formatTimestamp(start) << "' "
            << "AND time <= '" << formatTimestamp(end) << "' "
            << "ORDER BY time ASC";
        
        return query(sql.str());
    }
    
    // Get latest N bars
    std::unique_ptr<QueryResult> getLatestBars(
        const std::string& symbol,
        int count,
        const std::string& table = "market_data.ohlcv_30sec") {
        
        std::ostringstream sql;
        sql << "SELECT time, symbol, instrument_token, open, high, low, close, volume, oi, vwap "
            << "FROM " << table << " "
            << "WHERE symbol = '" << symbol << "' "
            << "ORDER BY time DESC "
            << "LIMIT " << count;
        
        return query(sql.str());
    }
    
    // Get options chain for underlying
    std::unique_ptr<QueryResult> getOptionsChain(
        const std::string& underlying,
        const std::string& expiry = "") {
        
        std::ostringstream sql;
        sql << "SELECT DISTINCT ON (strike, option_type) "
            << "time, symbol, strike, option_type, expiry, last_price, bid, ask, "
            << "volume, oi, iv, delta, gamma, theta, vega, underlying_price "
            << "FROM market_data.options_chain "
            << "WHERE underlying = '" << underlying << "' ";
        
        if (!expiry.empty()) {
            sql << "AND expiry = '" << expiry << "' ";
        }
        
        sql << "ORDER BY strike, option_type, time DESC";
        
        return query(sql.str());
    }
    
    // Get ATM options
    std::unique_ptr<QueryResult> getATMOptions(
        const std::string& underlying,
        double spotPrice,
        const std::string& expiry,
        int strikeRange = 5) {
        
        // Round spot to nearest strike
        double strikeInterval = underlying == "NIFTY" ? 50.0 : 100.0;
        double atmStrike = std::round(spotPrice / strikeInterval) * strikeInterval;
        double minStrike = atmStrike - (strikeRange * strikeInterval);
        double maxStrike = atmStrike + (strikeRange * strikeInterval);
        
        std::ostringstream sql;
        sql << "SELECT DISTINCT ON (strike, option_type) "
            << "time, symbol, strike, option_type, last_price, iv, delta, gamma, theta, vega, oi "
            << "FROM market_data.options_chain "
            << "WHERE underlying = '" << underlying << "' "
            << "AND expiry = '" << expiry << "' "
            << "AND strike >= " << std::fixed << std::setprecision(2) << minStrike << " "
            << "AND strike <= " << maxStrike << " "
            << "ORDER BY strike, option_type, time DESC";
        
        return query(sql.str());
    }
    
    // Get IV history
    std::unique_ptr<QueryResult> getIVHistory(
        const std::string& underlying,
        const std::string& expiry,
        const std::chrono::system_clock::time_point& start,
        const std::chrono::system_clock::time_point& end) {
        
        std::ostringstream sql;
        sql << "SELECT time, strike, option_type, iv, atm_iv, iv_rank, iv_percentile, underlying_price "
            << "FROM market_data.iv_history "
            << "WHERE underlying = '" << underlying << "' "
            << "AND expiry = '" << expiry << "' "
            << "AND time >= '" << formatTimestamp(start) << "' "
            << "AND time <= '" << formatTimestamp(end) << "' "
            << "ORDER BY time ASC, strike ASC";
        
        return query(sql.str());
    }
    
    // Get features for time range
    std::unique_ptr<QueryResult> getFeatures(
        const std::chrono::system_clock::time_point& start,
        const std::chrono::system_clock::time_point& end,
        const std::string& featureSet = "default") {
        
        std::ostringstream sql;
        sql << "SELECT time, feature_set, feature_vector, nifty_price, vix, pcr, iv_rank, regime "
            << "FROM market_data.features "
            << "WHERE feature_set = '" << featureSet << "' "
            << "AND time >= '" << formatTimestamp(start) << "' "
            << "AND time <= '" << formatTimestamp(end) << "' "
            << "ORDER BY time ASC";
        
        return query(sql.str());
    }
    
    // ==========================================================================
    // Aggregation Queries
    // ==========================================================================
    
    // Get time-bucketed aggregates
    std::unique_ptr<QueryResult> getAggregatedOHLCV(
        const std::string& symbol,
        const std::string& interval,  // '1 minute', '5 minutes', '1 hour', etc.
        const std::chrono::system_clock::time_point& start,
        const std::chrono::system_clock::time_point& end) {
        
        std::ostringstream sql;
        sql << "SELECT time_bucket('" << interval << "', time) AS bucket, "
            << "first(open, time) AS open, "
            << "max(high) AS high, "
            << "min(low) AS low, "
            << "last(close, time) AS close, "
            << "sum(volume) AS volume, "
            << "last(oi, time) AS oi "
            << "FROM market_data.ohlcv_30sec "
            << "WHERE symbol = '" << symbol << "' "
            << "AND time >= '" << formatTimestamp(start) << "' "
            << "AND time <= '" << formatTimestamp(end) << "' "
            << "GROUP BY bucket "
            << "ORDER BY bucket ASC";
        
        return query(sql.str());
    }
    
    // Get VWAP for period
    std::unique_ptr<QueryResult> getVWAP(
        const std::string& symbol,
        const std::chrono::system_clock::time_point& start,
        const std::chrono::system_clock::time_point& end) {
        
        std::ostringstream sql;
        sql << "SELECT "
            << "SUM(close * volume) / NULLIF(SUM(volume), 0) AS vwap, "
            << "SUM(volume) AS total_volume, "
            << "COUNT(*) AS bar_count "
            << "FROM market_data.ohlcv_30sec "
            << "WHERE symbol = '" << symbol << "' "
            << "AND time >= '" << formatTimestamp(start) << "' "
            << "AND time <= '" << formatTimestamp(end) << "'";
        
        return query(sql.str());
    }
    
    // ==========================================================================
    // Hypertable Management
    // ==========================================================================
    
    // Get chunk information
    std::unique_ptr<QueryResult> getChunkInfo(const std::string& table) {
        std::ostringstream sql;
        sql << "SELECT chunk_name, range_start, range_end, "
            << "pg_size_pretty(total_bytes) AS chunk_size, "
            << "is_compressed "
            << "FROM timescaledb_information.chunks "
            << "WHERE hypertable_name = '" << table << "' "
            << "ORDER BY range_start DESC "
            << "LIMIT 10";
        
        return query(sql.str());
    }
    
    // Get hypertable statistics
    std::unique_ptr<QueryResult> getHypertableStats() {
        return query(
            "SELECT hypertable_name, "
            "num_chunks, "
            "pg_size_pretty(total_bytes) AS total_size, "
            "pg_size_pretty(table_bytes) AS table_size, "
            "pg_size_pretty(index_bytes) AS index_size "
            "FROM timescaledb_information.hypertables "
            "ORDER BY total_bytes DESC"
        );
    }
    
    // Manually compress chunks older than interval
    bool compressChunks(const std::string& table, const std::string& interval) {
        std::ostringstream sql;
        sql << "SELECT compress_chunk(c.chunk_name) "
            << "FROM timescaledb_information.chunks c "
            << "WHERE c.hypertable_name = '" << table << "' "
            << "AND c.range_end < NOW() - INTERVAL '" << interval << "' "
            << "AND NOT c.is_compressed";
        
        return execute(sql.str());
    }
    
    // ==========================================================================
    // Utility Functions
    // ==========================================================================
    
    // Check if TimescaleDB is available
    bool isTimescaleDBAvailable() {
        auto result = query(
            "SELECT extversion FROM pg_extension WHERE extname = 'timescaledb'"
        );
        return result && result->rowCount() > 0;
    }
    
    // Get TimescaleDB version
    std::string getTimescaleDBVersion() {
        auto result = query(
            "SELECT extversion FROM pg_extension WHERE extname = 'timescaledb'"
        );
        if (result && result->rowCount() > 0) {
            return result->getString(0, 0);
        }
        return "";
    }
    
private:
    // Format timestamp for SQL
    static std::string formatTimestamp(const std::chrono::system_clock::time_point& tp) {
        auto time_t = std::chrono::system_clock::to_time_t(tp);
        auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(
            tp.time_since_epoch()) % 1000;
        
        std::ostringstream ss;
        ss << std::put_time(std::gmtime(&time_t), "%Y-%m-%d %H:%M:%S");
        ss << '.' << std::setfill('0') << std::setw(3) << ms.count();
        ss << "+00";  // UTC
        
        return ss.str();
    }
    
    // Escape JSON for SQL
    static std::string escapeJson(const std::string& json) {
        std::string escaped;
        escaped.reserve(json.size() * 2);
        
        for (char c : json) {
            if (c == '\'') {
                escaped += "''";
            } else {
                escaped += c;
            }
        }
        
        return escaped;
    }
};

// =============================================================================
// Helper: Create TimescaleDB Client
// =============================================================================

inline std::unique_ptr<TimescaleClient> createTimescaleClient(
    const std::string& host,
    int port,
    const std::string& database,
    const std::string& username,
    const std::string& password,
    int poolSize = 10) {
    
    DatabaseConfig config;
    config.host = host;
    config.port = port;
    config.database = database;
    config.username = username;
    config.password = password;
    config.poolSize = poolSize;
    
    return std::make_unique<TimescaleClient>(config);
}

} // namespace database
} // namespace mft

