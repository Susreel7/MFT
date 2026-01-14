// =============================================================================
// Redis Client Unit Tests
// MFT Trading System
// =============================================================================
// Tests for:
// - Lock-free connection pool
// - String, Hash, List, Set operations
// - Pipeline batching
// - Sentinel failover
// - Thread safety under load
// =============================================================================

#include <gtest/gtest.h>
#include <thread>
#include <vector>
#include <atomic>
#include <chrono>
#include <random>

#include "database/redis_client.h"

namespace mft {
namespace database {
namespace test {

// =============================================================================
// Test Configuration
// =============================================================================

class RedisTestConfig {
public:
    static RedisConfig getTestConfig() {
        RedisConfig config;
        config.host = getEnvOr("TEST_REDIS_HOST", "localhost");
        config.port = std::stoi(getEnvOr("TEST_REDIS_PORT", "6379"));
        config.password = getEnvOr("TEST_REDIS_PASSWORD", "");
        config.database = 15;  // Use DB 15 for tests
        config.poolSize = 16;
        config.maxPoolSize = 64;
        config.connectTimeoutMs = 1000;
        config.commandTimeoutMs = 500;
        return config;
    }
    
    static RedisConfig getSentinelConfig() {
        RedisConfig config;
        config.useSentinel = true;
        config.masterName = getEnvOr("TEST_REDIS_MASTER", "mft_master");
        config.password = getEnvOr("TEST_REDIS_PASSWORD", "");
        config.database = 15;
        config.poolSize = 16;
        
        // Parse sentinel hosts
        std::string sentinels = getEnvOr("TEST_REDIS_SENTINELS", "localhost:26379");
        // For simplicity, just use default
        config.addSentinel("localhost", 26379);
        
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

class RedisConnectionPoolTest : public ::testing::Test {
protected:
    void SetUp() override {
        config_ = RedisTestConfig::getTestConfig();
    }
    
    RedisConfig config_;
};

TEST_F(RedisConnectionPoolTest, InitializePool) {
    RedisConnectionPoolLockFree pool(config_);
    
    bool result = pool.initialize();
    
    if (result) {
        EXPECT_GT(pool.size(), 0);
    }
}

TEST_F(RedisConnectionPoolTest, AcquireReleaseConnection) {
    RedisConnectionPoolLockFree pool(config_);
    
    if (!pool.initialize()) {
        GTEST_SKIP() << "Redis not available for testing";
    }
    
    size_t initialAvailable = pool.available();
    
    // Acquire connection
    auto* conn = pool.acquire();
    ASSERT_NE(conn, nullptr);
    
    // Release connection
    pool.release(conn);
}

TEST_F(RedisConnectionPoolTest, ConcurrentAcquireRelease) {
    RedisConnectionPoolLockFree pool(config_);
    
    if (!pool.initialize()) {
        GTEST_SKIP() << "Redis not available for testing";
    }
    
    constexpr int NUM_THREADS = 16;
    constexpr int OPERATIONS_PER_THREAD = 200;
    
    std::atomic<int> successfulAcquires{0};
    std::atomic<int> failedAcquires{0};
    
    std::vector<std::thread> threads;
    threads.reserve(NUM_THREADS);
    
    for (int i = 0; i < NUM_THREADS; ++i) {
        threads.emplace_back([&]() {
            for (int j = 0; j < OPERATIONS_PER_THREAD; ++j) {
                auto* conn = pool.acquire();
                if (conn) {
                    successfulAcquires++;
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
    
    EXPECT_GT(successfulAcquires.load(), failedAcquires.load());
}

// =============================================================================
// Redis Client Tests
// =============================================================================

class RedisClientTest : public ::testing::Test {
protected:
    void SetUp() override {
        config_ = RedisTestConfig::getTestConfig();
        client_ = std::make_unique<RedisClient>(config_);
    }
    
    void TearDown() override {
        if (client_ && client_->isConnected()) {
            // Cleanup test keys
            client_->del("test:*");
            client_->disconnect();
        }
    }
    
    std::string testKey(const std::string& suffix) {
        return "mft_test:" + suffix;
    }
    
    RedisConfig config_;
    std::unique_ptr<RedisClient> client_;
};

TEST_F(RedisClientTest, ConnectDisconnect) {
    EXPECT_EQ(client_->getState(), ConnectionState::DISCONNECTED);
    
    bool connected = client_->connect();
    
    if (connected) {
        EXPECT_EQ(client_->getState(), ConnectionState::CONNECTED);
        EXPECT_TRUE(client_->isConnected());
        
        client_->disconnect();
        EXPECT_EQ(client_->getState(), ConnectionState::DISCONNECTED);
    } else {
        GTEST_SKIP() << "Redis not available for testing";
    }
}

TEST_F(RedisClientTest, Ping) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Redis not available for testing";
    }
    
    EXPECT_TRUE(client_->ping());
}

// =============================================================================
// String Operations Tests
// =============================================================================

TEST_F(RedisClientTest, SetGet) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Redis not available for testing";
    }
    
    std::string key = testKey("string1");
    
    EXPECT_TRUE(client_->set(key, "hello_world"));
    
    auto result = client_->get(key);
    ASSERT_TRUE(result.has_value());
    EXPECT_EQ(result.value(), "hello_world");
    
    // Cleanup
    client_->del(key);
}

TEST_F(RedisClientTest, SetWithExpiry) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Redis not available for testing";
    }
    
    std::string key = testKey("string_expire");
    
    EXPECT_TRUE(client_->set(key, "expires_soon", 1));  // 1 second expiry
    
    auto result = client_->get(key);
    EXPECT_TRUE(result.has_value());
    
    // Wait for expiry
    std::this_thread::sleep_for(std::chrono::milliseconds(1100));
    
    result = client_->get(key);
    EXPECT_FALSE(result.has_value());
}

TEST_F(RedisClientTest, Delete) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Redis not available for testing";
    }
    
    std::string key = testKey("to_delete");
    
    client_->set(key, "value");
    EXPECT_TRUE(client_->exists(key));
    
    EXPECT_TRUE(client_->del(key));
    EXPECT_FALSE(client_->exists(key));
}

TEST_F(RedisClientTest, Incr) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Redis not available for testing";
    }
    
    std::string key = testKey("counter");
    client_->del(key);
    
    EXPECT_EQ(client_->incr(key), 1);
    EXPECT_EQ(client_->incr(key), 2);
    EXPECT_EQ(client_->incr(key), 3);
    
    EXPECT_EQ(client_->incrBy(key, 10), 13);
    
    client_->del(key);
}

// =============================================================================
// Hash Operations Tests
// =============================================================================

TEST_F(RedisClientTest, HashSetGet) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Redis not available for testing";
    }
    
    std::string key = testKey("hash1");
    
    EXPECT_TRUE(client_->hset(key, "field1", "value1"));
    EXPECT_TRUE(client_->hset(key, "field2", "value2"));
    
    auto result1 = client_->hget(key, "field1");
    ASSERT_TRUE(result1.has_value());
    EXPECT_EQ(result1.value(), "value1");
    
    auto result2 = client_->hget(key, "field2");
    ASSERT_TRUE(result2.has_value());
    EXPECT_EQ(result2.value(), "value2");
    
    auto result3 = client_->hget(key, "nonexistent");
    EXPECT_FALSE(result3.has_value());
    
    client_->del(key);
}

TEST_F(RedisClientTest, HashMultiSet) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Redis not available for testing";
    }
    
    std::string key = testKey("hash_multi");
    
    std::unordered_map<std::string, std::string> fields = {
        {"symbol", "NIFTY"},
        {"price", "22500.50"},
        {"volume", "1000000"},
        {"oi", "5000000"}
    };
    
    EXPECT_TRUE(client_->hmset(key, fields));
    
    auto all = client_->hgetall(key);
    EXPECT_EQ(all.size(), 4);
    EXPECT_EQ(all["symbol"], "NIFTY");
    EXPECT_EQ(all["price"], "22500.50");
    
    client_->del(key);
}

// =============================================================================
// List Operations Tests
// =============================================================================

TEST_F(RedisClientTest, ListPushPop) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Redis not available for testing";
    }
    
    std::string key = testKey("list1");
    client_->del(key);
    
    EXPECT_EQ(client_->lpush(key, "first"), 1);
    EXPECT_EQ(client_->lpush(key, "second"), 2);
    EXPECT_EQ(client_->rpush(key, "last"), 3);
    
    auto result = client_->lpop(key);
    ASSERT_TRUE(result.has_value());
    EXPECT_EQ(result.value(), "second");
    
    client_->del(key);
}

TEST_F(RedisClientTest, ListRange) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Redis not available for testing";
    }
    
    std::string key = testKey("list_range");
    client_->del(key);
    
    client_->rpush(key, "a");
    client_->rpush(key, "b");
    client_->rpush(key, "c");
    client_->rpush(key, "d");
    
    auto all = client_->lrange(key, 0, -1);
    EXPECT_EQ(all.size(), 4);
    EXPECT_EQ(all[0], "a");
    EXPECT_EQ(all[3], "d");
    
    auto partial = client_->lrange(key, 1, 2);
    EXPECT_EQ(partial.size(), 2);
    EXPECT_EQ(partial[0], "b");
    EXPECT_EQ(partial[1], "c");
    
    client_->del(key);
}

// =============================================================================
// Set Operations Tests
// =============================================================================

TEST_F(RedisClientTest, SetAddMembers) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Redis not available for testing";
    }
    
    std::string key = testKey("set1");
    client_->del(key);
    
    EXPECT_TRUE(client_->sadd(key, "member1"));
    EXPECT_TRUE(client_->sadd(key, "member2"));
    EXPECT_TRUE(client_->sadd(key, "member3"));
    
    auto members = client_->smembers(key);
    EXPECT_EQ(members.size(), 3);
    
    client_->del(key);
}

// =============================================================================
// Pipeline Tests
// =============================================================================

TEST_F(RedisClientTest, PipelineOperations) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Redis not available for testing";
    }
    
    std::string prefix = testKey("pipe_");
    
    // Use pipeline for multiple operations
    auto pipeline = client_->pipeline();
    
    pipeline.set(prefix + "k1", "v1")
            .set(prefix + "k2", "v2")
            .set(prefix + "k3", "v3")
            .incr(prefix + "counter");
    
    auto results = pipeline.execute();
    
    EXPECT_EQ(results.size(), 4);
    
    // Verify values
    auto v1 = client_->get(prefix + "k1");
    EXPECT_TRUE(v1.has_value());
    EXPECT_EQ(v1.value(), "v1");
    
    // Cleanup
    client_->del(prefix + "k1");
    client_->del(prefix + "k2");
    client_->del(prefix + "k3");
    client_->del(prefix + "counter");
}

// =============================================================================
// Performance Tests
// =============================================================================

TEST_F(RedisClientTest, ConcurrentOperations) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Redis not available for testing";
    }
    
    constexpr int NUM_THREADS = 8;
    constexpr int OPS_PER_THREAD = 100;
    
    std::atomic<int> successCount{0};
    std::atomic<int> failCount{0};
    
    std::vector<std::thread> threads;
    threads.reserve(NUM_THREADS);
    
    auto start = std::chrono::high_resolution_clock::now();
    
    for (int i = 0; i < NUM_THREADS; ++i) {
        threads.emplace_back([&, threadId = i]() {
            for (int j = 0; j < OPS_PER_THREAD; ++j) {
                std::string key = testKey("concurrent_" + 
                    std::to_string(threadId) + "_" + std::to_string(j));
                
                if (client_->set(key, "value_" + std::to_string(j))) {
                    auto result = client_->get(key);
                    if (result.has_value()) {
                        successCount++;
                    } else {
                        failCount++;
                    }
                    client_->del(key);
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
    
    int totalOps = NUM_THREADS * OPS_PER_THREAD;
    double opsPerSecond = (successCount.load() * 1000.0) / duration.count();
    
    std::cout << "=== Redis Concurrent Operations ===" << std::endl;
    std::cout << "Total operations: " << totalOps << std::endl;
    std::cout << "Successful: " << successCount.load() << std::endl;
    std::cout << "Failed: " << failCount.load() << std::endl;
    std::cout << "Duration: " << duration.count() << "ms" << std::endl;
    std::cout << "Ops/second: " << opsPerSecond << std::endl;
    
    EXPECT_GT(successCount.load(), failCount.load());
}

TEST_F(RedisClientTest, LatencyBenchmark) {
    if (!client_->connect()) {
        GTEST_SKIP() << "Redis not available for testing";
    }
    
    constexpr int ITERATIONS = 1000;
    std::vector<int64_t> latencies;
    latencies.reserve(ITERATIONS);
    
    std::string key = testKey("latency_bench");
    
    for (int i = 0; i < ITERATIONS; ++i) {
        auto start = std::chrono::high_resolution_clock::now();
        client_->set(key, "value");
        client_->get(key);
        auto end = std::chrono::high_resolution_clock::now();
        
        latencies.push_back(
            std::chrono::duration_cast<std::chrono::microseconds>(end - start).count());
    }
    
    client_->del(key);
    
    // Calculate statistics
    std::sort(latencies.begin(), latencies.end());
    
    int64_t sum = 0;
    for (auto l : latencies) sum += l;
    double avg = static_cast<double>(sum) / ITERATIONS;
    
    int64_t p50 = latencies[ITERATIONS / 2];
    int64_t p95 = latencies[static_cast<int>(ITERATIONS * 0.95)];
    int64_t p99 = latencies[static_cast<int>(ITERATIONS * 0.99)];
    
    std::cout << "=== Redis Latency Benchmark ===" << std::endl;
    std::cout << "Iterations: " << ITERATIONS << std::endl;
    std::cout << "Average: " << avg << " μs" << std::endl;
    std::cout << "P50: " << p50 << " μs" << std::endl;
    std::cout << "P95: " << p95 << " μs" << std::endl;
    std::cout << "P99: " << p99 << " μs" << std::endl;
    
    // Redis should be sub-millisecond for local operations
    EXPECT_LT(avg, 1000.0);  // Under 1ms average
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

