// =============================================================================
// TimescaleDB Client Unit Tests
// MFT Trading System
// =============================================================================
// Tests for:
// - Bulk insert operations
// - Time-range queries
// - Aggregation queries
// - Hypertable operations
// =============================================================================

#include <gtest/gtest.h>
#include <thread>
#include <vector>
#include <atomic>
#include <chrono>
#include <random>

#include "database/timescale_client.h"

namespace mft {
namespace database {
namespace test {

// =============================================================================
// Test Configuration
// =============================================================================

class TimescaleTestConfig {
public:
    static DatabaseConfig getTestConfig() {
        DatabaseConfig config;
        config.host = getEnvOr("TEST_TIMESCALE_HOST", "localhost");
        config.port = std::stoi(getEnvOr("TEST_TIMESCALE_PORT", "5434"));
        config.database = getEnvOr("TEST_TIMESCALE_DB", "mft_timeseries_test");
        config.username = getEnvOr("TEST_TIMESCALE_USER", "mft_admin");
        config.password = getEnvOr("TEST_TIMESCALE_PASSWORD", "mft_secure_password");
        config.poolSize = 16;
        config.maxPoolSize = 64;
        config.connectTimeoutMs = 5000;
        config.queryTimeoutMs = 60000;  // Longer for time-series ops
        return config;
    }
    
private:
    static std::string getEnvOr(const char* name, const char* defaultVal) {
        const char* val = std::getenv(name);
        return val ? val : defaultVal;
    }
};

// =============================================================================
// TimescaleDB Client Tests
// =============================================================================

class TimescaleClientTest : public ::testing::Test {
protected:
    void SetUp() override {
        config_ = TimescaleTestConfig::getTestConfig();
        client_ = std::make_unique<TimescaleClient>(config_);
    }
    
    void TearDown() override {
        if (client_) {
            client_->disconnect();
        }
    }
    
    // Generate test OHLCV data
    std::vector<OHLCVBar> generateOHLCVBars(
        const std::string& symbol,
        int count,
        std::chrono::system_clock::time_point startTime = std::chrono::system_clock::now()) {
        
        std::vector<OHLCVBar> bars;
        bars.reserve(count);
        
        std::mt19937 gen(42);  // Fixed seed for reproducibility
        std::uniform_real_distribution<> priceDist(22000, 23000);
        std::uniform_int_distribution<> volumeDist(1000, 100000);
        
        auto time = startTime;
        double price = priceDist(gen);
        
        for (int i = 0; i < count; ++i) {
            OHLCVBar bar;
            bar.timestamp = time;
            bar.symbol = symbol;
            bar.instrumentToken = 256265 + i % 100;  // Simulate different instruments
            bar.exchange = "NFO";
            
            double change = (priceDist(gen) - 22500) * 0.01;
            bar.open = price;
            bar.high = price + std::abs(change);
            bar.low = price - std::abs(change);
            bar.close = price + change;
            bar.volume = volumeDist(gen);
            bar.oi = volumeDist(gen) * 50;
            bar.vwap = (bar.high + bar.low + bar.close) / 3.0;
            
            price = bar.close;
            bars.push_back(bar);
            
            time += std::chrono::seconds(30);  // 30-second bars
        }
        
        return bars;
    }
    
    // Generate test options chain data
    std::vector<OptionChainEntry> generateOptionsChain(
        const std::string& underlying,
        double spotPrice,
        const std::string& expiry,
        int strikeCount = 10) {
        
        std::vector<OptionChainEntry> entries;
        
        double strikeInterval = (underlying == "NIFTY") ? 50.0 : 100.0;
        double atmStrike = std::round(spotPrice / strikeInterval) * strikeInterval;
        double startStrike = atmStrike - (strikeCount / 2) * strikeInterval;
        
        auto now = std::chrono::system_clock::now();
        
        std::mt19937 gen(42);
        std::uniform_real_distribution<> ivDist(0.10, 0.30);
        
        for (int i = 0; i < strikeCount; ++i) {
            double strike = startStrike + i * strikeInterval;
            
            // CE entry
            OptionChainEntry ce;
            ce.timestamp = now;
            ce.underlying = underlying;
            ce.symbol = underlying + std::to_string(static_cast<int>(strike)) + "CE";
            ce.instrumentToken = 1000000 + i * 2;
            ce.strike = strike;
            ce.optionType = 'C';
            ce.expiry = expiry;
            ce.lastPrice = std::max(0.0, spotPrice - strike) + 50 * ivDist(gen);
            ce.bid = ce.lastPrice - 0.5;
            ce.ask = ce.lastPrice + 0.5;
            ce.volume = 10000 + i * 1000;
            ce.oi = 50000 + i * 5000;
            ce.iv = ivDist(gen);
            ce.delta = 0.5 - (strike - spotPrice) / 1000;
            ce.gamma = 0.001;
            ce.theta = -5.0;
            ce.vega = 10.0;
            ce.underlyingPrice = spotPrice;
            entries.push_back(ce);
            
            // PE entry
            OptionChainEntry pe = ce;
            pe.symbol = underlying + std::to_string(static_cast<int>(strike)) + "PE";
            pe.instrumentToken = 1000000 + i * 2 + 1;
            pe.optionType = 'P';
            pe.lastPrice = std::max(0.0, strike - spotPrice) + 50 * ivDist(gen);
            pe.bid = pe.lastPrice - 0.5;
            pe.ask = pe.lastPrice + 0.5;
            pe.delta = ce.delta - 1.0;
            entries.push_back(pe);
        }
        
        return entries;
    }
    
    DatabaseConfig config_;
    std::unique_ptr<TimescaleClient> client_;
};

TEST_F(TimescaleClientTest, ConnectDisconnect) {
    bool connected = client_->connect();
    
    if (connected) {
        EXPECT_TRUE(client_->isConnected());
        client_->disconnect();
        EXPECT_FALSE(client_->isConnected());
    } else {
        GTEST_SKIP() << "TimescaleDB not available for testing";
    }
}

TEST_F(TimescaleClientTest, CheckTimescaleDBAvailable) {
    if (!client_->connect()) {
        GTEST_SKIP() << "TimescaleDB not available for testing";
    }
    
    bool available = client_->isTimescaleDBAvailable();
    std::string version = client_->getTimescaleDBVersion();
    
    std::cout << "TimescaleDB available: " << (available ? "yes" : "no") << std::endl;
    std::cout << "TimescaleDB version: " << version << std::endl;
    
    EXPECT_TRUE(available);
    EXPECT_FALSE(version.empty());
}

// =============================================================================
// OHLCV Tests
// =============================================================================

TEST_F(TimescaleClientTest, BulkInsertOHLCV) {
    if (!client_->connect()) {
        GTEST_SKIP() << "TimescaleDB not available for testing";
    }
    
    // Check if table exists first
    auto check = client_->query(
        "SELECT EXISTS (SELECT FROM information_schema.tables "
        "WHERE table_schema = 'market_data' AND table_name = 'ohlcv_30sec')"
    );
    
    if (!check || check->rowCount() == 0 || !check->getBool(0, 0)) {
        GTEST_SKIP() << "OHLCV table not created yet";
    }
    
    // Generate test data
    auto bars = generateOHLCVBars("NIFTY", 100);
    
    auto start = std::chrono::high_resolution_clock::now();
    bool success = client_->bulkInsertOHLCV(bars);
    auto end = std::chrono::high_resolution_clock::now();
    
    auto duration = std::chrono::duration_cast<std::chrono::milliseconds>(end - start);
    
    std::cout << "Inserted " << bars.size() << " OHLCV bars in " 
              << duration.count() << "ms" << std::endl;
    
    EXPECT_TRUE(success);
}

TEST_F(TimescaleClientTest, QueryOHLCV) {
    if (!client_->connect()) {
        GTEST_SKIP() << "TimescaleDB not available for testing";
    }
    
    // Get latest bars
    auto result = client_->getLatestBars("NIFTY", 10);
    
    if (result) {
        std::cout << "Retrieved " << result->rowCount() << " OHLCV bars" << std::endl;
        EXPECT_LE(result->rowCount(), 10);
    }
}

TEST_F(TimescaleClientTest, QueryOHLCVTimeRange) {
    if (!client_->connect()) {
        GTEST_SKIP() << "TimescaleDB not available for testing";
    }
    
    auto now = std::chrono::system_clock::now();
    auto oneHourAgo = now - std::chrono::hours(1);
    
    auto result = client_->getOHLCV("NIFTY", oneHourAgo, now);
    
    if (result) {
        std::cout << "Retrieved " << result->rowCount() 
                  << " bars for last hour" << std::endl;
    }
}

// =============================================================================
// Options Chain Tests
// =============================================================================

TEST_F(TimescaleClientTest, BulkInsertOptionsChain) {
    if (!client_->connect()) {
        GTEST_SKIP() << "TimescaleDB not available for testing";
    }
    
    // Check if table exists
    auto check = client_->query(
        "SELECT EXISTS (SELECT FROM information_schema.tables "
        "WHERE table_schema = 'market_data' AND table_name = 'options_chain')"
    );
    
    if (!check || check->rowCount() == 0 || !check->getBool(0, 0)) {
        GTEST_SKIP() << "Options chain table not created yet";
    }
    
    // Generate test data
    auto entries = generateOptionsChain("NIFTY", 22500.0, "2024-01-25", 20);
    
    auto start = std::chrono::high_resolution_clock::now();
    bool success = client_->bulkInsertOptionsChain(entries);
    auto end = std::chrono::high_resolution_clock::now();
    
    auto duration = std::chrono::duration_cast<std::chrono::milliseconds>(end - start);
    
    std::cout << "Inserted " << entries.size() << " options chain entries in " 
              << duration.count() << "ms" << std::endl;
    
    EXPECT_TRUE(success);
}

TEST_F(TimescaleClientTest, QueryOptionsChain) {
    if (!client_->connect()) {
        GTEST_SKIP() << "TimescaleDB not available for testing";
    }
    
    auto result = client_->getOptionsChain("NIFTY", "2024-01-25");
    
    if (result) {
        std::cout << "Retrieved " << result->rowCount() 
                  << " options chain entries" << std::endl;
    }
}

TEST_F(TimescaleClientTest, QueryATMOptions) {
    if (!client_->connect()) {
        GTEST_SKIP() << "TimescaleDB not available for testing";
    }
    
    auto result = client_->getATMOptions("NIFTY", 22500.0, "2024-01-25", 5);
    
    if (result) {
        std::cout << "Retrieved " << result->rowCount() 
                  << " ATM options" << std::endl;
    }
}

// =============================================================================
// Aggregation Tests
// =============================================================================

TEST_F(TimescaleClientTest, AggregatedOHLCV) {
    if (!client_->connect()) {
        GTEST_SKIP() << "TimescaleDB not available for testing";
    }
    
    auto now = std::chrono::system_clock::now();
    auto oneDayAgo = now - std::chrono::hours(24);
    
    auto result = client_->getAggregatedOHLCV("NIFTY", "5 minutes", oneDayAgo, now);
    
    if (result) {
        std::cout << "Retrieved " << result->rowCount() 
                  << " aggregated 5-min bars" << std::endl;
    }
}

TEST_F(TimescaleClientTest, VWAP) {
    if (!client_->connect()) {
        GTEST_SKIP() << "TimescaleDB not available for testing";
    }
    
    auto now = std::chrono::system_clock::now();
    auto oneHourAgo = now - std::chrono::hours(1);
    
    auto result = client_->getVWAP("NIFTY", oneHourAgo, now);
    
    if (result && result->rowCount() > 0) {
        if (!result->isNull(0, 0)) {
            double vwap = result->getDouble(0, 0);
            std::cout << "VWAP: " << vwap << std::endl;
        }
    }
}

// =============================================================================
// Hypertable Management Tests
// =============================================================================

TEST_F(TimescaleClientTest, GetHypertableStats) {
    if (!client_->connect()) {
        GTEST_SKIP() << "TimescaleDB not available for testing";
    }
    
    auto result = client_->getHypertableStats();
    
    if (result) {
        std::cout << "=== Hypertable Statistics ===" << std::endl;
        for (size_t i = 0; i < result->rowCount(); ++i) {
            std::cout << "Table: " << result->getString(i, 0)
                      << ", Chunks: " << result->getString(i, 1)
                      << ", Size: " << result->getString(i, 2) << std::endl;
        }
    }
}

// =============================================================================
// Performance Tests
// =============================================================================

TEST_F(TimescaleClientTest, BulkInsertPerformance) {
    if (!client_->connect()) {
        GTEST_SKIP() << "TimescaleDB not available for testing";
    }
    
    // Check if table exists
    auto check = client_->query(
        "SELECT EXISTS (SELECT FROM information_schema.tables "
        "WHERE table_schema = 'market_data' AND table_name = 'ohlcv_30sec')"
    );
    
    if (!check || check->rowCount() == 0 || !check->getBool(0, 0)) {
        GTEST_SKIP() << "OHLCV table not created yet";
    }
    
    constexpr int BATCH_SIZE = 1000;
    constexpr int NUM_BATCHES = 10;
    
    std::vector<double> batchTimes;
    batchTimes.reserve(NUM_BATCHES);
    
    for (int batch = 0; batch < NUM_BATCHES; ++batch) {
        auto bars = generateOHLCVBars(
            "NIFTY",
            BATCH_SIZE,
            std::chrono::system_clock::now() - std::chrono::hours(batch)
        );
        
        auto start = std::chrono::high_resolution_clock::now();
        client_->bulkInsertOHLCV(bars);
        auto end = std::chrono::high_resolution_clock::now();
        
        auto duration = std::chrono::duration_cast<std::chrono::milliseconds>(end - start);
        batchTimes.push_back(duration.count());
    }
    
    double totalTime = 0;
    for (auto t : batchTimes) totalTime += t;
    double avgTime = totalTime / NUM_BATCHES;
    double rowsPerSecond = (BATCH_SIZE * 1000.0) / avgTime;
    
    std::cout << "=== Bulk Insert Performance ===" << std::endl;
    std::cout << "Batch size: " << BATCH_SIZE << std::endl;
    std::cout << "Num batches: " << NUM_BATCHES << std::endl;
    std::cout << "Avg batch time: " << avgTime << " ms" << std::endl;
    std::cout << "Rows/second: " << rowsPerSecond << std::endl;
    
    // Should achieve at least 1000 rows/sec
    EXPECT_GT(rowsPerSecond, 1000.0);
}

TEST_F(TimescaleClientTest, ConcurrentBulkInsert) {
    if (!client_->connect()) {
        GTEST_SKIP() << "TimescaleDB not available for testing";
    }
    
    // Check if table exists
    auto check = client_->query(
        "SELECT EXISTS (SELECT FROM information_schema.tables "
        "WHERE table_schema = 'market_data' AND table_name = 'ohlcv_30sec')"
    );
    
    if (!check || check->rowCount() == 0 || !check->getBool(0, 0)) {
        GTEST_SKIP() << "OHLCV table not created yet";
    }
    
    constexpr int NUM_THREADS = 4;
    constexpr int BARS_PER_THREAD = 500;
    
    std::atomic<int> successCount{0};
    std::atomic<int> failCount{0};
    
    std::vector<std::thread> threads;
    threads.reserve(NUM_THREADS);
    
    auto start = std::chrono::high_resolution_clock::now();
    
    for (int i = 0; i < NUM_THREADS; ++i) {
        threads.emplace_back([&, threadId = i]() {
            auto bars = generateOHLCVBars(
                "NIFTY" + std::to_string(threadId),
                BARS_PER_THREAD,
                std::chrono::system_clock::now() - std::chrono::hours(threadId)
            );
            
            if (client_->bulkInsertOHLCV(bars)) {
                successCount += BARS_PER_THREAD;
            } else {
                failCount++;
            }
        });
    }
    
    for (auto& t : threads) {
        t.join();
    }
    
    auto end = std::chrono::high_resolution_clock::now();
    auto duration = std::chrono::duration_cast<std::chrono::milliseconds>(end - start);
    
    double rowsPerSecond = (successCount.load() * 1000.0) / duration.count();
    
    std::cout << "=== Concurrent Bulk Insert ===" << std::endl;
    std::cout << "Threads: " << NUM_THREADS << std::endl;
    std::cout << "Bars per thread: " << BARS_PER_THREAD << std::endl;
    std::cout << "Total inserted: " << successCount.load() << std::endl;
    std::cout << "Duration: " << duration.count() << " ms" << std::endl;
    std::cout << "Rows/second: " << rowsPerSecond << std::endl;
    
    EXPECT_GT(successCount.load(), failCount.load() * BARS_PER_THREAD);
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

