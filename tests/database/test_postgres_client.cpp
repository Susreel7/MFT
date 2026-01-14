// =============================================================================
// PostgreSQL Client Unit Tests
// MFT Trading System
// =============================================================================
// Tests for:
// - Connection pool lock-free operations
// - Query execution
// - Transaction management
// - Bulk operations
// - Thread safety under load
// =============================================================================

#include <gtest/gtest.h>
#include <thread>
#include <vector>
#include <atomic>
#include <chrono>
#include <random>

#include "database/postgres_client.h"

namespace mft {
namespace database {
namespace test {

// =============================================================================
// Test Configuration
// =============================================================================

class PostgresTestConfig {
public:
    static DatabaseConfig getTestConfig() {
        DatabaseConfig config;
        config.host = getEnvOr("TEST_POSTGRES_HOST", "localhost");
        config.port = std::stoi(getEnvOr("TEST_POSTGRES_PORT", "5432"));
        config.database = getEnvOr("TEST_POSTGRES_DB", "mft_test");
        config.username = getEnvOr("TEST_POSTGRES_USER", "mft_admin");
        config.password = getEnvOr("TEST_POSTGRES_PASSWORD", "mft_secure_password");
        config.poolSize = 16;
        config.maxPoolSize = 64;
        config.connectTimeoutMs = 5000;
        config.queryTimeoutMs = 30000;
        return config;
    }
    
private:
    static std::string getEnvOr(const char* name, const char* defaultVal) {
        const char* val = std::getenv(name);
        return val ? val : defaultVal;
    }
};

// =============================================================================
// Connection Pool Tests
// =============================================================================

class PostgresConnectionPoolTest : public ::testing::Test {
protected:
    void SetUp() override {
        config_ = PostgresTestConfig::getTestConfig();
    }
    
    DatabaseConfig config_;
};

TEST_F(PostgresConnectionPoolTest, InitializePool) {
    PostgresConnectionPoolLockFree pool(config_);
    
    // Should initialize successfully
    bool result = pool.initialize();
    
    // Note: This might fail if DB is not running, which is OK for unit tests
    // Integration tests will verify actual connectivity
    if (result) {
        EXPECT_GT(pool.size(), 0);
    }
}

TEST_F(PostgresConnectionPoolTest, AcquireReleaseConnection) {
    PostgresConnectionPoolLockFree pool(config_);
    
    if (!pool.initialize()) {
        GTEST_SKIP() << "Database not available for testing";
    }
    
    size_t initialAvailable = pool.available();
    
    // Acquire connection
    auto conn = pool.acquire();
    ASSERT_NE(conn, nullptr);
    
    // Available should decrease
    EXPECT_LT(pool.available(), initialAvailable);
    
    // Release connection
    pool.release(conn);
    
    // Available should be restored
    EXPECT_EQ(pool.available(), initialAvailable);
}

TEST_F(PostgresConnectionPoolTest, ConcurrentAcquireRelease) {
    PostgresConnectionPoolLockFree pool(config_);
    
    if (!pool.initialize()) {
        GTEST_SKIP() << "Database not available for testing";
    }
    
    constexpr int NUM_THREADS = 16;
    constexpr int OPERATIONS_PER_THREAD = 100;
    
    std::atomic<int> successfulAcquires{0};
    std::atomic<int> failedAcquires{0};
    
    std::vector<std::thread> threads;
    threads.reserve(NUM_THREADS);
    
    for (int i = 0; i < NUM_THREADS; ++i) {
        threads.emplace_back([&]() {
            for (int j = 0; j < OPERATIONS_PER_THREAD; ++j) {
                auto conn = pool.acquire();
                if (conn) {
                    successfulAcquires++;
                    // Simulate some work
                    std::this_thread::yield();
                    pool.release(conn);
                } else {
                    failedAcquires++;
                }
            }
        });
    }
    
    for (auto& t : threads) {
        t.join();
    }
    
    // Most acquires should succeed
    EXPECT_GT(successfulAcquires.load(), failedAcquires.load());
    
    // Pool should be in consistent state
    EXPECT_EQ(pool.available(), pool.size());
}

// =============================================================================
// PostgreSQL Client Tests
// =============================================================================

class PostgresClientTest : public ::testing::Test {
protected:
    void SetUp() override {
        config_ = PostgresTestConfig::getTestConfig();
        client_ = std::make_unique<PostgresClient>(config_);
    }
    
    void TearDown() override {
        if (client_) {
            client_->disconnect();
        }
    }
    
    DatabaseConfig config_;
    std::unique_ptr<PostgresClient> client_;
};

TEST_F(PostgresClientTest, ConnectDisconnect) {
    EXPECT_EQ(client_->getState(), ConnectionState::DISCONNECTED);
    
    bool connected = client_->connect();
    
    if (connected) {
        EXPECT_EQ(client_->getState(), ConnectionState::CONNECTED);
        EXPECT_TRUE(client_->isConnected());
        
        client_->disconnect();
        EXPECT_EQ(client_->getState(), ConnectionState::DISCONNECTED);
    } else {
        GTEST_SKIP() << "Database not available for testing";
    }
}

TEST_F(PostgresClientTest, Ping) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Database not available for testing";
    }
    
    EXPECT_TRUE(client_->ping());
}

TEST_F(PostgresClientTest, SimpleQuery) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Database not available for testing";
    }
    
    auto result = client_->query("SELECT 1 AS value, 'hello' AS message");
    
    ASSERT_NE(result, nullptr);
    EXPECT_EQ(result->rowCount(), 1);
    EXPECT_EQ(result->columnCount(), 2);
    EXPECT_EQ(result->getInt(0, 0), 1);
    EXPECT_EQ(result->getString(0, 1), "hello");
}

TEST_F(PostgresClientTest, ParameterizedQuery) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Database not available for testing";
    }
    
    auto result = client_->query(
        "SELECT $1::int + $2::int AS sum",
        {"10", "20"}
    );
    
    ASSERT_NE(result, nullptr);
    EXPECT_EQ(result->rowCount(), 1);
    EXPECT_EQ(result->getInt(0, 0), 30);
}

TEST_F(PostgresClientTest, ExecuteStatement) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Database not available for testing";
    }
    
    // Create temp table
    bool created = client_->execute(
        "CREATE TEMP TABLE test_exec (id INT, name VARCHAR(50))"
    );
    EXPECT_TRUE(created);
    
    // Insert data
    bool inserted = client_->execute(
        "INSERT INTO test_exec VALUES (1, 'test')"
    );
    EXPECT_TRUE(inserted);
    
    // Verify
    auto result = client_->query("SELECT COUNT(*) FROM test_exec");
    ASSERT_NE(result, nullptr);
    EXPECT_EQ(result->getInt(0, 0), 1);
}

TEST_F(PostgresClientTest, Transaction) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Database not available for testing";
    }
    
    // Create temp table
    client_->execute("CREATE TEMP TABLE test_txn (id INT)");
    
    // Begin transaction
    EXPECT_TRUE(client_->beginTransaction());
    EXPECT_TRUE(client_->inTransaction());
    
    // This test is simplified since transaction queries need special handling
    // In real code, you'd execute within the transaction context
    
    // Rollback
    EXPECT_TRUE(client_->rollbackTransaction());
    EXPECT_FALSE(client_->inTransaction());
}

TEST_F(PostgresClientTest, PreparedStatement) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Database not available for testing";
    }
    
    // Prepare statement
    EXPECT_TRUE(client_->prepare("get_sum", "SELECT $1::int + $2::int AS result"));
    
    // Execute prepared
    auto result = client_->executePrepared("get_sum", {"5", "7"});
    
    ASSERT_NE(result, nullptr);
    EXPECT_EQ(result->getInt(0, 0), 12);
}

TEST_F(PostgresClientTest, BatchExecute) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Database not available for testing";
    }
    
    // Create temp table
    client_->execute("CREATE TEMP TABLE test_batch (id INT)");
    
    // Batch insert
    std::vector<std::string> statements = {
        "INSERT INTO test_batch VALUES (1)",
        "INSERT INTO test_batch VALUES (2)",
        "INSERT INTO test_batch VALUES (3)"
    };
    
    EXPECT_TRUE(client_->executeBatch(statements));
    
    // Verify
    auto result = client_->query("SELECT COUNT(*) FROM test_batch");
    ASSERT_NE(result, nullptr);
    EXPECT_EQ(result->getInt(0, 0), 3);
}

TEST_F(PostgresClientTest, Statistics) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Database not available for testing";
    }
    
    client_->resetStats();
    
    // Execute some queries
    for (int i = 0; i < 10; ++i) {
        client_->query("SELECT 1");
    }
    
    const auto& stats = client_->getStats();
    EXPECT_GE(stats.totalQueries.load(), 10);
    EXPECT_GE(stats.successfulQueries.load(), 10);
}

// =============================================================================
// Concurrent Client Tests
// =============================================================================

TEST_F(PostgresClientTest, ConcurrentQueries) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Database not available for testing";
    }
    
    constexpr int NUM_THREADS = 8;
    constexpr int QUERIES_PER_THREAD = 50;
    
    std::atomic<int> successCount{0};
    std::atomic<int> failCount{0};
    
    std::vector<std::thread> threads;
    threads.reserve(NUM_THREADS);
    
    auto start = std::chrono::high_resolution_clock::now();
    
    for (int i = 0; i < NUM_THREADS; ++i) {
        threads.emplace_back([&, threadId = i]() {
            for (int j = 0; j < QUERIES_PER_THREAD; ++j) {
                auto result = client_->query(
                    "SELECT $1::int * $2::int AS result",
                    {std::to_string(threadId), std::to_string(j)}
                );
                
                if (result && result->rowCount() > 0) {
                    successCount++;
                } else {
                    failCount++;
                }
            }
        });
    }
    
    for (auto& t : threads) {
        t.join();
    }
    
    auto end = std::chrono::high_resolution_clock::now();
    auto duration = std::chrono::duration_cast<std::chrono::milliseconds>(end - start);
    
    int totalQueries = NUM_THREADS * QUERIES_PER_THREAD;
    double queriesPerSecond = (successCount.load() * 1000.0) / duration.count();
    
    std::cout << "=== Concurrent Query Performance ===" << std::endl;
    std::cout << "Total queries: " << totalQueries << std::endl;
    std::cout << "Successful: " << successCount.load() << std::endl;
    std::cout << "Failed: " << failCount.load() << std::endl;
    std::cout << "Duration: " << duration.count() << "ms" << std::endl;
    std::cout << "Queries/second: " << queriesPerSecond << std::endl;
    
    // Most queries should succeed
    EXPECT_GT(successCount.load(), failCount.load());
}

// =============================================================================
// Lock-Free Pool Stress Test
// =============================================================================

TEST_F(PostgresClientTest, StressTestLockFreePool) {
    PostgresConnectionPoolLockFree pool(config_);
    
    if (!pool.initialize()) {
        GTEST_SKIP() << "Database not available for testing";
    }
    
    constexpr int NUM_THREADS = 32;
    constexpr int ITERATIONS = 1000;
    
    std::atomic<uint64_t> totalAcquireTimeNs{0};
    std::atomic<uint64_t> totalReleaseTimeNs{0};
    std::atomic<int> acquireCount{0};
    
    std::vector<std::thread> threads;
    threads.reserve(NUM_THREADS);
    
    for (int i = 0; i < NUM_THREADS; ++i) {
        threads.emplace_back([&]() {
            for (int j = 0; j < ITERATIONS; ++j) {
                auto t1 = std::chrono::high_resolution_clock::now();
                auto conn = pool.acquire();
                auto t2 = std::chrono::high_resolution_clock::now();
                
                if (conn) {
                    acquireCount++;
                    totalAcquireTimeNs += std::chrono::duration_cast<std::chrono::nanoseconds>(t2 - t1).count();
                    
                    // Brief work
                    std::this_thread::yield();
                    
                    auto t3 = std::chrono::high_resolution_clock::now();
                    pool.release(conn);
                    auto t4 = std::chrono::high_resolution_clock::now();
                    
                    totalReleaseTimeNs += std::chrono::duration_cast<std::chrono::nanoseconds>(t4 - t3).count();
                }
            }
        });
    }
    
    for (auto& t : threads) {
        t.join();
    }
    
    double avgAcquireNs = static_cast<double>(totalAcquireTimeNs) / acquireCount;
    double avgReleaseNs = static_cast<double>(totalReleaseTimeNs) / acquireCount;
    
    std::cout << "=== Lock-Free Pool Stress Test ===" << std::endl;
    std::cout << "Threads: " << NUM_THREADS << std::endl;
    std::cout << "Iterations per thread: " << ITERATIONS << std::endl;
    std::cout << "Successful acquires: " << acquireCount.load() << std::endl;
    std::cout << "Avg acquire time: " << avgAcquireNs << " ns" << std::endl;
    std::cout << "Avg release time: " << avgReleaseNs << " ns" << std::endl;
    
    // Avg acquire should be under 10 microseconds for lock-free
    EXPECT_LT(avgAcquireNs, 10000.0);  // 10 microseconds
}

} // namespace test
} // namespace database
} // namespace mft

// =============================================================================
// Main
// =============================================================================

int main(int argc, char** argv) {
    ::testing::InitGoogleTest(&argc, argv);
    return RUN_ALL_TESTS();
}

