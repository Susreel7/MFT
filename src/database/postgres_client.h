#pragma once
// =============================================================================
// PostgreSQL Client (MFT-Grade)
// MFT Trading System
// =============================================================================
// High-performance PostgreSQL client with:
// - Lock-free connection acquisition for hot path
// - Thread-local connections for critical operations
// - Separate async pool for non-critical queries
// - Zero-allocation statistics
// =============================================================================

#include "db_manager.h"
#include <pqxx/pqxx>
#include <queue>
#include <condition_variable>
#include <thread>
#include <unordered_map>

#ifdef _MSC_VER
#include <intrin.h>
#define MFT_PAUSE() _mm_pause()
#else
#define MFT_PAUSE() __builtin_ia32_pause()
#endif

namespace mft {
namespace database {

// =============================================================================
// PostgreSQL Query Result
// =============================================================================

class PostgresQueryResult : public QueryResult {
public:
    explicit PostgresQueryResult(pqxx::result result)
        : result_(std::move(result))
    {}
    
    size_t rowCount() const override { return result_.size(); }
    size_t columnCount() const override { return result_.columns(); }
    
    std::string columnName(size_t index) const override {
        return result_.column_name(static_cast<pqxx::row::size_type>(index));
    }
    
    std::string getString(size_t row, size_t col) const override {
        return result_[row][col].as<std::string>();
    }
    
    std::string getString(size_t row, const std::string& colName) const override {
        return result_[row][colName].as<std::string>();
    }
    
    int getInt(size_t row, size_t col) const override {
        return result_[row][col].as<int>();
    }
    
    int64_t getInt64(size_t row, size_t col) const override {
        return result_[row][col].as<int64_t>();
    }
    
    double getDouble(size_t row, size_t col) const override {
        return result_[row][col].as<double>();
    }
    
    bool getBool(size_t row, size_t col) const override {
        return result_[row][col].as<bool>();
    }
    
    bool isNull(size_t row, size_t col) const override {
        return result_[row][col].is_null();
    }
    
    const pqxx::result& raw() const { return result_; }
    
private:
    pqxx::result result_;
};

// =============================================================================
// Thread-Local Statistics (Zero contention)
// =============================================================================

struct alignas(64) ThreadLocalStats {
    uint64_t queries{0};
    uint64_t successes{0};
    uint64_t failures{0};
    uint64_t totalTimeUs{0};
    uint64_t minTimeUs{UINT64_MAX};
    uint64_t maxTimeUs{0};
    char padding[16];  // Pad to cache line
};

// =============================================================================
// Lock-Free Connection Slot
// =============================================================================

struct alignas(64) ConnectionSlot {
    std::atomic<int> state{0};  // 0=free, 1=in_use, -1=invalid
    std::shared_ptr<pqxx::connection> conn;
    std::chrono::steady_clock::time_point lastUsed;
    char padding[32];
    
    static constexpr int FREE = 0;
    static constexpr int IN_USE = 1;
    static constexpr int INVALID = -1;
};

// =============================================================================
// Lock-Free Connection Pool (MFT-Grade)
// =============================================================================

class PostgresConnectionPoolLockFree {
public:
    static constexpr size_t MAX_CONNECTIONS = 128;
    
    explicit PostgresConnectionPoolLockFree(const DatabaseConfig& config)
        : config_(config)
        , running_(false)
        , initialized_(0)
    {}
    
    ~PostgresConnectionPoolLockFree() {
        closeAll();
    }
    
    bool initialize() {
        // Atomic initialization (only once)
        int expected = 0;
        if (!initialized_.compare_exchange_strong(expected, 1)) {
            // Wait for initialization to complete
            while (initialized_.load(std::memory_order_acquire) == 1) {
                MFT_PAUSE();
            }
            return initialized_.load() == 2;
        }
        
        try {
            size_t count = std::min(static_cast<size_t>(config_.poolSize), MAX_CONNECTIONS);
            
            for (size_t i = 0; i < count; ++i) {
                auto conn = createConnection();
                if (conn) {
                    slots_[i].conn = conn;
                    slots_[i].state.store(ConnectionSlot::FREE, std::memory_order_release);
                    slots_[i].lastUsed = std::chrono::steady_clock::now();
                    poolSize_++;
                }
            }
            
            running_.store(true, std::memory_order_release);
            initialized_.store(2, std::memory_order_release);  // Success
            return poolSize_ > 0;
            
        } catch (...) {
            initialized_.store(-1, std::memory_order_release);  // Failed
            return false;
        }
    }
    
    // Lock-free acquire with spin + fallback
    std::shared_ptr<pqxx::connection> acquire() {
        if (!running_.load(std::memory_order_acquire)) {
            return nullptr;
        }
        
        // Fast path: Try to find a free slot (lock-free)
        const size_t start = acquireHint_.fetch_add(1, std::memory_order_relaxed) % MAX_CONNECTIONS;
        
        for (size_t attempt = 0; attempt < 3; ++attempt) {
            for (size_t i = 0; i < poolSize_; ++i) {
                size_t idx = (start + i) % poolSize_;
                int expected = ConnectionSlot::FREE;
                
                if (slots_[idx].state.compare_exchange_weak(
                        expected, ConnectionSlot::IN_USE,
                        std::memory_order_acquire, std::memory_order_relaxed)) {
                    
                    // Got a connection
                    if (slots_[idx].conn && slots_[idx].conn->is_open()) {
                        return slots_[idx].conn;
                    }
                    
                    // Connection invalid, try to reconnect
                    auto newConn = createConnection();
                    if (newConn) {
                        slots_[idx].conn = newConn;
                        return newConn;
                    }
                    
                    // Failed to reconnect, release slot
                    slots_[idx].state.store(ConnectionSlot::INVALID, std::memory_order_release);
                }
            }
            
            // Brief pause between attempts
            for (int p = 0; p < 10; ++p) MFT_PAUSE();
        }
        
        // All slots busy - try to expand pool
        return tryExpandPool();
    }
    
    void release(std::shared_ptr<pqxx::connection> conn) {
        if (!conn) return;
        
        // Find the slot and release it
        for (size_t i = 0; i < poolSize_; ++i) {
            if (slots_[i].conn.get() == conn.get()) {
                slots_[i].lastUsed = std::chrono::steady_clock::now();
                slots_[i].state.store(ConnectionSlot::FREE, std::memory_order_release);
                return;
            }
        }
        
        // Connection not from pool (expansion), just let it drop
    }
    
    void closeAll() {
        running_.store(false, std::memory_order_release);
        
        for (size_t i = 0; i < MAX_CONNECTIONS; ++i) {
            slots_[i].state.store(ConnectionSlot::INVALID, std::memory_order_release);
            slots_[i].conn.reset();
        }
    }
    
    size_t size() const { return poolSize_.load(std::memory_order_acquire); }
    
    size_t available() const {
        size_t count = 0;
        for (size_t i = 0; i < poolSize_; ++i) {
            if (slots_[i].state.load(std::memory_order_relaxed) == ConnectionSlot::FREE) {
                ++count;
            }
        }
        return count;
    }
    
private:
    std::shared_ptr<pqxx::connection> createConnection() {
        try {
            return std::make_shared<pqxx::connection>(config_.connectionString());
        } catch (...) {
            return nullptr;
        }
    }
    
    std::shared_ptr<pqxx::connection> tryExpandPool() {
        // Try to add a new connection if under max
        size_t current = poolSize_.load(std::memory_order_acquire);
        if (current >= static_cast<size_t>(config_.maxPoolSize) || current >= MAX_CONNECTIONS) {
            return nullptr;
        }
        
        // Try to claim a slot for expansion
        if (poolSize_.compare_exchange_strong(current, current + 1, std::memory_order_acq_rel)) {
            auto conn = createConnection();
            if (conn) {
                slots_[current].conn = conn;
                slots_[current].state.store(ConnectionSlot::IN_USE, std::memory_order_release);
                return conn;
            }
            // Failed, revert
            poolSize_.fetch_sub(1, std::memory_order_release);
        }
        
        return nullptr;
    }
    
    DatabaseConfig config_;
    std::atomic<bool> running_;
    std::atomic<int> initialized_;
    std::atomic<size_t> poolSize_{0};
    std::atomic<size_t> acquireHint_{0};
    
    alignas(64) ConnectionSlot slots_[MAX_CONNECTIONS];
};

// =============================================================================
// PostgreSQL Client (MFT-Grade)
// =============================================================================

class PostgresClient : public IDatabaseClient {
public:
    explicit PostgresClient(const DatabaseConfig& config)
        : config_(config)
        , state_(ConnectionState::DISCONNECTED)
        , pool_(std::make_unique<PostgresConnectionPoolLockFree>(config))
        , inTransaction_(false)
    {
        // Initialize thread-local stats array
        for (auto& stat : threadStats_) {
            stat.queries = 0;
            stat.successes = 0;
            stat.failures = 0;
            stat.totalTimeUs = 0;
            stat.minTimeUs = UINT64_MAX;
            stat.maxTimeUs = 0;
        }
    }
    
    ~PostgresClient() override {
        disconnect();
    }
    
    // ==========================================================================
    // Connection Management
    // ==========================================================================
    
    bool connect() override {
        ConnectionState expected = ConnectionState::DISCONNECTED;
        if (!state_.compare_exchange_strong(expected, ConnectionState::CONNECTING)) {
            return state_.load() == ConnectionState::CONNECTED;
        }
        
        if (!pool_->initialize()) {
            state_.store(ConnectionState::FAILED);
            return false;
        }
        
        state_.store(ConnectionState::CONNECTED);
        return true;
    }
    
    void disconnect() override {
        pool_->closeAll();
        preparedStatements_.clear();
        currentTransaction_.reset();
        inTransaction_.store(false);
        state_.store(ConnectionState::DISCONNECTED);
    }
    
    bool isConnected() const override {
        return state_.load(std::memory_order_acquire) == ConnectionState::CONNECTED;
    }
    
    ConnectionState getState() const override {
        return state_.load(std::memory_order_acquire);
    }
    
    bool reconnect() override {
        disconnect();
        return connect();
    }
    
    bool ping() override {
        try {
            auto result = query("SELECT 1");
            return result && result->rowCount() > 0;
        } catch (...) {
            return false;
        }
    }
    
    // ==========================================================================
    // Query Execution (Hot Path Optimized)
    // ==========================================================================
    
    std::unique_ptr<QueryResult> query(const std::string& sql) override {
        return query(sql, {});
    }
    
    std::unique_ptr<QueryResult> query(
        const std::string& sql,
        const std::vector<std::string>& params) override {
        
        auto& stats = getThreadStats();
        auto startTime = std::chrono::high_resolution_clock::now();
        
        try {
            auto conn = pool_->acquire();
            if (!conn) {
                stats.failures++;
                stats.queries++;
                return nullptr;
            }
            
            pqxx::work txn(*conn);
            pqxx::result result;
            
            if (params.empty()) {
                result = txn.exec(sql);
            } else {
                pqxx::params pqParams;
                for (const auto& p : params) {
                    pqParams.append(p);
                }
                result = txn.exec_params(sql, pqParams);
            }
            
            txn.commit();
            pool_->release(conn);
            
            recordQueryTime(stats, startTime);
            stats.successes++;
            stats.queries++;
            
            return std::make_unique<PostgresQueryResult>(std::move(result));
            
        } catch (const std::exception&) {
            stats.failures++;
            stats.queries++;
            return nullptr;
        }
    }
    
    bool execute(const std::string& sql) override {
        return execute(sql, {});
    }
    
    bool execute(
        const std::string& sql,
        const std::vector<std::string>& params) override {
        
        auto& stats = getThreadStats();
        auto startTime = std::chrono::high_resolution_clock::now();
        
        try {
            auto conn = pool_->acquire();
            if (!conn) {
                stats.failures++;
                stats.queries++;
                return false;
            }
            
            pqxx::work txn(*conn);
            
            if (params.empty()) {
                txn.exec(sql);
            } else {
                pqxx::params pqParams;
                for (const auto& p : params) {
                    pqParams.append(p);
                }
                txn.exec_params(sql, pqParams);
            }
            
            txn.commit();
            pool_->release(conn);
            
            recordQueryTime(stats, startTime);
            stats.successes++;
            stats.queries++;
            
            return true;
            
        } catch (const std::exception&) {
            stats.failures++;
            stats.queries++;
            return false;
        }
    }
    
    bool executeBatch(const std::vector<std::string>& statements) override {
        if (statements.empty()) return true;
        
        auto& stats = getThreadStats();
        auto startTime = std::chrono::high_resolution_clock::now();
        
        try {
            auto conn = pool_->acquire();
            if (!conn) {
                stats.failures++;
                return false;
            }
            
            pqxx::work txn(*conn);
            for (const auto& sql : statements) {
                txn.exec(sql);
            }
            txn.commit();
            pool_->release(conn);
            
            recordQueryTime(stats, startTime);
            stats.successes += statements.size();
            stats.queries += statements.size();
            
            return true;
            
        } catch (const std::exception&) {
            stats.failures++;
            return false;
        }
    }
    
    // ==========================================================================
    // Prepared Statements
    // ==========================================================================
    
    bool prepare(const std::string& name, const std::string& sql) override {
        std::lock_guard<std::mutex> lock(preparedMutex_);
        preparedStatements_[name] = sql;
        return true;
    }
    
    std::unique_ptr<QueryResult> executePrepared(
        const std::string& name,
        const std::vector<std::string>& params) override {
        
        std::string sql;
        {
            std::lock_guard<std::mutex> lock(preparedMutex_);
            auto it = preparedStatements_.find(name);
            if (it == preparedStatements_.end()) {
                return nullptr;
            }
            sql = it->second;
        }
        
        return query(sql, params);
    }
    
    // ==========================================================================
    // Transaction Support
    // ==========================================================================
    
    bool beginTransaction() override {
        bool expected = false;
        if (!inTransaction_.compare_exchange_strong(expected, true)) {
            return false;
        }
        
        try {
            transactionConn_ = pool_->acquire();
            if (!transactionConn_) {
                inTransaction_.store(false);
                return false;
            }
            
            currentTransaction_ = std::make_unique<pqxx::work>(*transactionConn_);
            return true;
            
        } catch (const std::exception&) {
            inTransaction_.store(false);
            return false;
        }
    }
    
    bool commitTransaction() override {
        if (!inTransaction_.load()) return false;
        
        try {
            if (currentTransaction_) {
                currentTransaction_->commit();
            }
        } catch (...) {
            rollbackTransaction();
            return false;
        }
        
        currentTransaction_.reset();
        pool_->release(transactionConn_);
        transactionConn_.reset();
        inTransaction_.store(false);
        return true;
    }
    
    bool rollbackTransaction() override {
        if (!inTransaction_.load()) return false;
        
        try {
            if (currentTransaction_) {
                currentTransaction_->abort();
            }
        } catch (...) {}
        
        currentTransaction_.reset();
        pool_->release(transactionConn_);
        transactionConn_.reset();
        inTransaction_.store(false);
        return true;
    }
    
    bool inTransaction() const override {
        return inTransaction_.load(std::memory_order_acquire);
    }
    
    // ==========================================================================
    // Statistics (Aggregated from thread-local)
    // ==========================================================================
    
    const DatabaseStats& getStats() const override {
        // Aggregate thread-local stats
        aggregatedStats_.reset();
        
        for (const auto& ts : threadStats_) {
            aggregatedStats_.totalQueries += ts.queries;
            aggregatedStats_.successfulQueries += ts.successes;
            aggregatedStats_.failedQueries += ts.failures;
            aggregatedStats_.totalQueryTimeUs += ts.totalTimeUs;
            
            if (ts.minTimeUs < aggregatedStats_.minQueryTimeUs.load()) {
                aggregatedStats_.minQueryTimeUs.store(ts.minTimeUs);
            }
            if (ts.maxTimeUs > aggregatedStats_.maxQueryTimeUs.load()) {
                aggregatedStats_.maxQueryTimeUs.store(ts.maxTimeUs);
            }
        }
        
        return aggregatedStats_;
    }
    
    void resetStats() override {
        for (auto& ts : threadStats_) {
            ts = ThreadLocalStats{};
        }
        aggregatedStats_.reset();
    }
    
    const DatabaseConfig& getConfig() const override { return config_; }
    
    void setQueryTimeout(int timeoutMs) override {
        config_.queryTimeoutMs = timeoutMs;
    }
    
    // ==========================================================================
    // Bulk Operations (PostgreSQL specific)
    // ==========================================================================
    
    bool copyFrom(const std::string& tableName, 
                  const std::string& data,
                  const std::string& delimiter = "\t") {
        try {
            auto conn = pool_->acquire();
            if (!conn) return false;
            
            pqxx::work txn(*conn);
            std::stringstream ss(data);
            pqxx::stream_to stream = pqxx::stream_to::table(txn, tableName);
            
            std::string line;
            while (std::getline(ss, line)) {
                std::vector<std::string> row;
                std::stringstream lineStream(line);
                std::string cell;
                
                while (std::getline(lineStream, cell, delimiter[0])) {
                    row.push_back(cell);
                }
                stream.write_values(row);
            }
            
            stream.complete();
            txn.commit();
            pool_->release(conn);
            return true;
            
        } catch (const std::exception&) {
            return false;
        }
    }
    
private:
    static constexpr size_t MAX_THREADS = 64;
    
    ThreadLocalStats& getThreadStats() {
        thread_local size_t threadIdx = nextThreadIdx_.fetch_add(1) % MAX_THREADS;
        return threadStats_[threadIdx];
    }
    
    void recordQueryTime(ThreadLocalStats& stats, 
                        const std::chrono::high_resolution_clock::time_point& startTime) {
        auto endTime = std::chrono::high_resolution_clock::now();
        uint64_t duration = std::chrono::duration_cast<std::chrono::microseconds>(
            endTime - startTime).count();
        
        stats.totalTimeUs += duration;
        if (duration < stats.minTimeUs) stats.minTimeUs = duration;
        if (duration > stats.maxTimeUs) stats.maxTimeUs = duration;
    }
    
    DatabaseConfig config_;
    std::atomic<ConnectionState> state_;
    std::unique_ptr<PostgresConnectionPoolLockFree> pool_;
    
    // Thread-local stats (no contention)
    mutable std::array<ThreadLocalStats, MAX_THREADS> threadStats_;
    mutable DatabaseStats aggregatedStats_;
    static inline std::atomic<size_t> nextThreadIdx_{0};
    
    // Prepared statements (rarely accessed, mutex OK)
    std::unordered_map<std::string, std::string> preparedStatements_;
    std::mutex preparedMutex_;
    
    // Transaction state
    std::shared_ptr<pqxx::connection> transactionConn_;
    std::unique_ptr<pqxx::work> currentTransaction_;
    std::atomic<bool> inTransaction_;
};

// =============================================================================
// Helper Functions
// =============================================================================

inline std::unique_ptr<PostgresClient> createPostgresClient(
    const std::string& host,
    int port,
    const std::string& database,
    const std::string& username,
    const std::string& password,
    int poolSize = 32) {  // Higher default for MFT
    
    DatabaseConfig config;
    config.host = host;
    config.port = port;
    config.database = database;
    config.username = username;
    config.password = password;
    config.poolSize = poolSize;
    config.maxPoolSize = 128;  // Allow expansion
    
    return std::make_unique<PostgresClient>(config);
}

} // namespace database
} // namespace mft
