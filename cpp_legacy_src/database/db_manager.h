#pragma once
// =============================================================================
// Database Manager Interface
// MFT Trading System
// =============================================================================
// Abstract interface for all database operations with:
// - Connection state management
// - Health monitoring
// - Automatic reconnection
// - Transaction support
// =============================================================================

#include <string>
#include <memory>
#include <functional>
#include <chrono>
#include <optional>
#include <vector>
#include <atomic>
#include <mutex>

namespace mft {
namespace database {

// =============================================================================
// Connection State
// =============================================================================

enum class ConnectionState {
    DISCONNECTED,
    CONNECTING,
    CONNECTED,
    RECONNECTING,
    FAILED
};

inline const char* connectionStateToString(ConnectionState state) {
    switch (state) {
        case ConnectionState::DISCONNECTED: return "DISCONNECTED";
        case ConnectionState::CONNECTING: return "CONNECTING";
        case ConnectionState::CONNECTED: return "CONNECTED";
        case ConnectionState::RECONNECTING: return "RECONNECTING";
        case ConnectionState::FAILED: return "FAILED";
        default: return "UNKNOWN";
    }
}

// =============================================================================
// Database Configuration
// =============================================================================

struct DatabaseConfig {
    std::string host;
    int port{5432};
    std::string database;
    std::string username;
    std::string password;
    
    // Connection pool settings
    int poolSize{10};
    int maxPoolSize{50};
    
    // Timeouts (milliseconds)
    int connectTimeoutMs{5000};
    int queryTimeoutMs{30000};
    int idleTimeoutMs{300000};  // 5 minutes
    
    // Reconnection settings
    bool autoReconnect{true};
    int reconnectDelayMs{1000};
    int maxReconnectAttempts{10};
    
    // SSL settings
    bool useSSL{false};
    std::string sslCertPath;
    std::string sslKeyPath;
    std::string sslCAPath;
    
    // Build connection string
    std::string connectionString() const {
        std::string conn = "host=" + host +
                          " port=" + std::to_string(port) +
                          " dbname=" + database +
                          " user=" + username +
                          " password=" + password +
                          " connect_timeout=" + std::to_string(connectTimeoutMs / 1000);
        
        if (useSSL) {
            conn += " sslmode=require";
            if (!sslCertPath.empty()) {
                conn += " sslcert=" + sslCertPath;
            }
        }
        
        return conn;
    }
};

// =============================================================================
// Query Result
// =============================================================================

class QueryResult {
public:
    virtual ~QueryResult() = default;
    
    // Row count
    virtual size_t rowCount() const = 0;
    virtual size_t columnCount() const = 0;
    
    // Check if result is empty
    virtual bool empty() const { return rowCount() == 0; }
    
    // Get column name
    virtual std::string columnName(size_t index) const = 0;
    
    // Get value as string
    virtual std::string getString(size_t row, size_t col) const = 0;
    virtual std::string getString(size_t row, const std::string& colName) const = 0;
    
    // Get value with type conversion
    virtual int getInt(size_t row, size_t col) const = 0;
    virtual int64_t getInt64(size_t row, size_t col) const = 0;
    virtual double getDouble(size_t row, size_t col) const = 0;
    virtual bool getBool(size_t row, size_t col) const = 0;
    
    // Check for NULL
    virtual bool isNull(size_t row, size_t col) const = 0;
    
    // Get value with default (returns default if NULL)
    template<typename T>
    T getOr(size_t row, size_t col, const T& defaultValue) const;
};

// Template specializations
template<>
inline int QueryResult::getOr<int>(size_t row, size_t col, const int& defaultValue) const {
    return isNull(row, col) ? defaultValue : getInt(row, col);
}

template<>
inline int64_t QueryResult::getOr<int64_t>(size_t row, size_t col, const int64_t& defaultValue) const {
    return isNull(row, col) ? defaultValue : getInt64(row, col);
}

template<>
inline double QueryResult::getOr<double>(size_t row, size_t col, const double& defaultValue) const {
    return isNull(row, col) ? defaultValue : getDouble(row, col);
}

template<>
inline std::string QueryResult::getOr<std::string>(size_t row, size_t col, const std::string& defaultValue) const {
    return isNull(row, col) ? defaultValue : getString(row, col);
}

// =============================================================================
// Database Statistics
// =============================================================================

struct DatabaseStats {
    // Connection stats
    std::atomic<uint64_t> totalConnections{0};
    std::atomic<uint64_t> activeConnections{0};
    std::atomic<uint64_t> failedConnections{0};
    std::atomic<uint64_t> reconnections{0};
    
    // Query stats
    std::atomic<uint64_t> totalQueries{0};
    std::atomic<uint64_t> successfulQueries{0};
    std::atomic<uint64_t> failedQueries{0};
    std::atomic<uint64_t> slowQueries{0};  // > queryTimeoutMs
    
    // Timing stats (microseconds)
    std::atomic<uint64_t> totalQueryTimeUs{0};
    std::atomic<uint64_t> minQueryTimeUs{UINT64_MAX};
    std::atomic<uint64_t> maxQueryTimeUs{0};
    
    // Calculate average query time
    double avgQueryTimeUs() const {
        return totalQueries > 0 
            ? static_cast<double>(totalQueryTimeUs) / totalQueries 
            : 0.0;
    }
    
    // Reset stats
    void reset() {
        totalConnections = 0;
        activeConnections = 0;
        failedConnections = 0;
        reconnections = 0;
        totalQueries = 0;
        successfulQueries = 0;
        failedQueries = 0;
        slowQueries = 0;
        totalQueryTimeUs = 0;
        minQueryTimeUs = UINT64_MAX;
        maxQueryTimeUs = 0;
    }
};

// =============================================================================
// Database Client Interface
// =============================================================================

class IDatabaseClient {
public:
    virtual ~IDatabaseClient() = default;
    
    // ==========================================================================
    // Connection Management
    // ==========================================================================
    
    // Connect to database
    virtual bool connect() = 0;
    
    // Disconnect from database
    virtual void disconnect() = 0;
    
    // Check if connected
    virtual bool isConnected() const = 0;
    
    // Get connection state
    virtual ConnectionState getState() const = 0;
    
    // Reconnect (if auto-reconnect is enabled)
    virtual bool reconnect() = 0;
    
    // Health check (ping)
    virtual bool ping() = 0;
    
    // ==========================================================================
    // Query Execution
    // ==========================================================================
    
    // Execute query returning results
    virtual std::unique_ptr<QueryResult> query(const std::string& sql) = 0;
    
    // Execute query with parameters
    virtual std::unique_ptr<QueryResult> query(
        const std::string& sql,
        const std::vector<std::string>& params) = 0;
    
    // Execute statement (no results expected)
    virtual bool execute(const std::string& sql) = 0;
    
    // Execute with parameters
    virtual bool execute(
        const std::string& sql,
        const std::vector<std::string>& params) = 0;
    
    // Execute multiple statements in one call
    virtual bool executeBatch(const std::vector<std::string>& statements) = 0;
    
    // ==========================================================================
    // Prepared Statements
    // ==========================================================================
    
    // Prepare a statement
    virtual bool prepare(const std::string& name, const std::string& sql) = 0;
    
    // Execute prepared statement
    virtual std::unique_ptr<QueryResult> executePrepared(
        const std::string& name,
        const std::vector<std::string>& params = {}) = 0;
    
    // ==========================================================================
    // Transaction Support
    // ==========================================================================
    
    // Begin transaction
    virtual bool beginTransaction() = 0;
    
    // Commit transaction
    virtual bool commitTransaction() = 0;
    
    // Rollback transaction
    virtual bool rollbackTransaction() = 0;
    
    // Check if in transaction
    virtual bool inTransaction() const = 0;
    
    // Execute in transaction (RAII-style)
    template<typename Func>
    bool executeInTransaction(Func&& func) {
        if (!beginTransaction()) {
            return false;
        }
        
        try {
            if (func()) {
                return commitTransaction();
            } else {
                rollbackTransaction();
                return false;
            }
        } catch (...) {
            rollbackTransaction();
            throw;
        }
    }
    
    // ==========================================================================
    // Statistics
    // ==========================================================================
    
    // Get statistics
    virtual const DatabaseStats& getStats() const = 0;
    
    // Reset statistics
    virtual void resetStats() = 0;
    
    // ==========================================================================
    // Configuration
    // ==========================================================================
    
    // Get configuration
    virtual const DatabaseConfig& getConfig() const = 0;
    
    // Set query timeout
    virtual void setQueryTimeout(int timeoutMs) = 0;
};

// =============================================================================
// Connection Pool Interface
// =============================================================================

template<typename ConnectionType>
class IConnectionPool {
public:
    virtual ~IConnectionPool() = default;
    
    // Acquire a connection from the pool
    virtual std::shared_ptr<ConnectionType> acquire() = 0;
    
    // Release a connection back to the pool
    virtual void release(std::shared_ptr<ConnectionType> conn) = 0;
    
    // Get pool size
    virtual size_t size() const = 0;
    
    // Get available connections
    virtual size_t available() const = 0;
    
    // Get active connections
    virtual size_t active() const = 0;
    
    // Close all connections
    virtual void closeAll() = 0;
};

// =============================================================================
// RAII Connection Guard
// =============================================================================

template<typename ConnectionType, typename PoolType>
class ConnectionGuard {
public:
    ConnectionGuard(PoolType& pool)
        : pool_(pool)
        , conn_(pool.acquire())
    {}
    
    ~ConnectionGuard() {
        if (conn_) {
            pool_.release(conn_);
        }
    }
    
    // Non-copyable
    ConnectionGuard(const ConnectionGuard&) = delete;
    ConnectionGuard& operator=(const ConnectionGuard&) = delete;
    
    // Movable
    ConnectionGuard(ConnectionGuard&& other) noexcept
        : pool_(other.pool_)
        , conn_(std::move(other.conn_))
    {
        other.conn_ = nullptr;
    }
    
    // Access connection
    ConnectionType* get() { return conn_.get(); }
    ConnectionType* operator->() { return conn_.get(); }
    ConnectionType& operator*() { return *conn_; }
    
    // Check if valid
    explicit operator bool() const { return conn_ != nullptr; }
    
private:
    PoolType& pool_;
    std::shared_ptr<ConnectionType> conn_;
};

// =============================================================================
// State Change Callback
// =============================================================================

using StateChangeCallback = std::function<void(ConnectionState oldState, ConnectionState newState)>;

} // namespace database
} // namespace mft

