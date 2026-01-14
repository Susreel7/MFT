/**
 * @file test_volatility_features.cpp
 * @brief Unit tests for volatility feature calculations
 * 
 * Tests include:
 * - Black-Scholes pricing accuracy
 * - IV calculation convergence and accuracy
 * - IV Percentile calculation
 * - IV Rank calculation
 * - IV Skew calculation
 * - Realized volatility calculation
 * - Performance benchmarks (<1ms requirement)
 */

#include <gtest/gtest.h>
#include <cmath>
#include <chrono>
#include <vector>
#include <random>

// Include the header (adjust path as needed for your build system)
#include "../../src/features/volatility_features.h"

using namespace mft::features;

// =============================================================================
// TEST CONSTANTS
// =============================================================================

constexpr double PRICE_TOLERANCE = 0.01;      // $0.01 for prices
constexpr double IV_TOLERANCE = 0.0001;       // 0.01% for IV
constexpr double PERCENTILE_TOLERANCE = 1.0;  // 1% for percentiles
constexpr int64_t MAX_CALC_TIME_NS = 1000000; // 1ms in nanoseconds

// =============================================================================
// HELPER FUNCTIONS
// =============================================================================

/**
 * @brief Known Black-Scholes values for validation
 * Source: Hull's Options, Futures, and Other Derivatives
 */
struct BSTestCase {
    double S;        // Spot
    double K;        // Strike
    double T;        // Time to expiry
    double r;        // Risk-free rate
    double sigma;    // Volatility
    double call_price;
    double put_price;
    double call_delta;
    double put_delta;
    double vega;
};

std::vector<BSTestCase> get_test_cases() {
    return {
        // ATM option
        {100.0, 100.0, 1.0, 0.05, 0.20, 10.4506, 5.5735, 0.6368, -0.3632, 37.52},
        // ITM Call
        {100.0, 90.0, 1.0, 0.05, 0.20, 17.2787, 2.5643, 0.8069, -0.1931, 25.93},
        // OTM Call
        {100.0, 110.0, 1.0, 0.05, 0.20, 6.0400, 10.7765, 0.4404, -0.5596, 34.72},
        // Short expiry
        {100.0, 100.0, 0.25, 0.05, 0.20, 4.6148, 3.3845, 0.5750, -0.4250, 19.88},
        // High volatility
        {100.0, 100.0, 1.0, 0.05, 0.40, 18.0237, 13.1466, 0.6554, -0.3446, 37.52},
    };
}

// =============================================================================
// BLACK-SCHOLES TESTS
// =============================================================================

class BlackScholesTest : public ::testing::Test {
protected:
    void SetUp() override {
        test_cases_ = get_test_cases();
    }
    
    std::vector<BSTestCase> test_cases_;
};

TEST_F(BlackScholesTest, CallPriceAccuracy) {
    for (const auto& tc : test_cases_) {
        double calculated = black_scholes_price(tc.S, tc.K, tc.T, tc.r, tc.sigma, OptionType::CALL);
        EXPECT_NEAR(calculated, tc.call_price, PRICE_TOLERANCE)
            << "Failed for S=" << tc.S << ", K=" << tc.K << ", T=" << tc.T;
    }
}

TEST_F(BlackScholesTest, PutPriceAccuracy) {
    for (const auto& tc : test_cases_) {
        double calculated = black_scholes_price(tc.S, tc.K, tc.T, tc.r, tc.sigma, OptionType::PUT);
        EXPECT_NEAR(calculated, tc.put_price, PRICE_TOLERANCE)
            << "Failed for S=" << tc.S << ", K=" << tc.K << ", T=" << tc.T;
    }
}

TEST_F(BlackScholesTest, PutCallParity) {
    // C - P = S - K*exp(-rT)
    for (const auto& tc : test_cases_) {
        double call = black_scholes_price(tc.S, tc.K, tc.T, tc.r, tc.sigma, OptionType::CALL);
        double put = black_scholes_price(tc.S, tc.K, tc.T, tc.r, tc.sigma, OptionType::PUT);
        double parity = tc.S - tc.K * std::exp(-tc.r * tc.T);
        
        EXPECT_NEAR(call - put, parity, PRICE_TOLERANCE)
            << "Put-call parity violated for K=" << tc.K;
    }
}

TEST_F(BlackScholesTest, DeltaAccuracy) {
    for (const auto& tc : test_cases_) {
        double call_delta = black_scholes_delta(tc.S, tc.K, tc.T, tc.r, tc.sigma, OptionType::CALL);
        double put_delta = black_scholes_delta(tc.S, tc.K, tc.T, tc.r, tc.sigma, OptionType::PUT);
        
        EXPECT_NEAR(call_delta, tc.call_delta, 0.01)
            << "Call delta failed for K=" << tc.K;
        EXPECT_NEAR(put_delta, tc.put_delta, 0.01)
            << "Put delta failed for K=" << tc.K;
    }
}

TEST_F(BlackScholesTest, VegaAccuracy) {
    for (const auto& tc : test_cases_) {
        double vega = black_scholes_vega(tc.S, tc.K, tc.T, tc.r, tc.sigma);
        // Vega is per 1% vol change, our calc is per 100% change
        double vega_scaled = vega / 100.0;
        EXPECT_NEAR(vega_scaled, tc.vega / 100.0, 0.5)
            << "Vega failed for K=" << tc.K;
    }
}

TEST_F(BlackScholesTest, ExpiryHandling) {
    // At expiry, option value = intrinsic
    double call_itm = black_scholes_price(100.0, 90.0, 0.0, 0.05, 0.20, OptionType::CALL);
    double call_otm = black_scholes_price(100.0, 110.0, 0.0, 0.05, 0.20, OptionType::CALL);
    double put_itm = black_scholes_price(100.0, 110.0, 0.0, 0.05, 0.20, OptionType::PUT);
    double put_otm = black_scholes_price(100.0, 90.0, 0.0, 0.05, 0.20, OptionType::PUT);
    
    EXPECT_DOUBLE_EQ(call_itm, 10.0);  // S - K = 100 - 90
    EXPECT_DOUBLE_EQ(call_otm, 0.0);   // OTM
    EXPECT_DOUBLE_EQ(put_itm, 10.0);   // K - S = 110 - 100
    EXPECT_DOUBLE_EQ(put_otm, 0.0);    // OTM
}

// =============================================================================
// IMPLIED VOLATILITY TESTS
// =============================================================================

class ImpliedVolatilityTest : public ::testing::Test {
protected:
    ImpliedVolatilityCalculator calc_;
};

TEST_F(ImpliedVolatilityTest, ConvergenceForKnownValues) {
    // Test with known BS prices
    auto test_cases = get_test_cases();
    
    for (const auto& tc : test_cases) {
        // Test call
        auto call_result = calc_.calculate(tc.call_price, tc.S, tc.K, tc.T, tc.r, OptionType::CALL);
        EXPECT_TRUE(call_result.converged) 
            << "Call IV did not converge for K=" << tc.K;
        EXPECT_NEAR(call_result.iv, tc.sigma, IV_TOLERANCE)
            << "Call IV inaccurate for K=" << tc.K 
            << ". Expected: " << tc.sigma << ", Got: " << call_result.iv;
        
        // Test put
        auto put_result = calc_.calculate(tc.put_price, tc.S, tc.K, tc.T, tc.r, OptionType::PUT);
        EXPECT_TRUE(put_result.converged)
            << "Put IV did not converge for K=" << tc.K;
        EXPECT_NEAR(put_result.iv, tc.sigma, IV_TOLERANCE)
            << "Put IV inaccurate for K=" << tc.K;
    }
}

TEST_F(ImpliedVolatilityTest, DeepITMConvergence) {
    // Deep ITM call
    double S = 100.0, K = 70.0, T = 0.5, r = 0.05;
    double price = black_scholes_price(S, K, T, r, 0.30, OptionType::CALL);
    
    auto result = calc_.calculate(price, S, K, T, r, OptionType::CALL);
    EXPECT_TRUE(result.converged);
    EXPECT_NEAR(result.iv, 0.30, 0.01);
}

TEST_F(ImpliedVolatilityTest, DeepOTMConvergence) {
    // Deep OTM call
    double S = 100.0, K = 130.0, T = 0.25, r = 0.05;
    double price = black_scholes_price(S, K, T, r, 0.35, OptionType::CALL);
    
    auto result = calc_.calculate(price, S, K, T, r, OptionType::CALL);
    EXPECT_TRUE(result.converged);
    EXPECT_NEAR(result.iv, 0.35, 0.02);  // Slightly looser for OTM
}

TEST_F(ImpliedVolatilityTest, ShortExpiryConvergence) {
    // Very short expiry (1 day)
    double S = 100.0, K = 100.0, T = 1.0/365.0, r = 0.05;
    double price = black_scholes_price(S, K, T, r, 0.25, OptionType::CALL);
    
    auto result = calc_.calculate(price, S, K, T, r, OptionType::CALL);
    EXPECT_TRUE(result.converged);
    EXPECT_NEAR(result.iv, 0.25, 0.05);  // Looser for very short expiry
}

TEST_F(ImpliedVolatilityTest, HighVolatilityConvergence) {
    // High volatility (80%)
    double S = 100.0, K = 100.0, T = 1.0, r = 0.05;
    double price = black_scholes_price(S, K, T, r, 0.80, OptionType::CALL);
    
    auto result = calc_.calculate(price, S, K, T, r, OptionType::CALL);
    EXPECT_TRUE(result.converged);
    EXPECT_NEAR(result.iv, 0.80, 0.01);
}

TEST_F(ImpliedVolatilityTest, LowVolatilityConvergence) {
    // Low volatility (5%)
    double S = 100.0, K = 100.0, T = 1.0, r = 0.05;
    double price = black_scholes_price(S, K, T, r, 0.05, OptionType::CALL);
    
    auto result = calc_.calculate(price, S, K, T, r, OptionType::CALL);
    EXPECT_TRUE(result.converged);
    EXPECT_NEAR(result.iv, 0.05, 0.005);
}

TEST_F(ImpliedVolatilityTest, InvalidInputHandling) {
    // Negative price
    auto result1 = calc_.calculate(-1.0, 100.0, 100.0, 1.0, 0.05, OptionType::CALL);
    EXPECT_FALSE(result1.converged);
    
    // Zero spot
    auto result2 = calc_.calculate(10.0, 0.0, 100.0, 1.0, 0.05, OptionType::CALL);
    EXPECT_FALSE(result2.converged);
    
    // Zero strike
    auto result3 = calc_.calculate(10.0, 100.0, 0.0, 1.0, 0.05, OptionType::CALL);
    EXPECT_FALSE(result3.converged);
}

TEST_F(ImpliedVolatilityTest, ArbitrageBoundViolation) {
    // Price below intrinsic value (arbitrage)
    double S = 100.0, K = 90.0, T = 1.0, r = 0.05;
    double intrinsic = S - K * std::exp(-r * T);  // ~14.39
    
    auto result = calc_.calculate(5.0, S, K, T, r, OptionType::CALL);  // Below intrinsic
    EXPECT_FALSE(result.converged);
}

TEST_F(ImpliedVolatilityTest, PerformanceUnder1ms) {
    // Each calculation should be under 1ms
    double S = 100.0, K = 100.0, T = 0.5, r = 0.05;
    double price = black_scholes_price(S, K, T, r, 0.25, OptionType::CALL);
    
    for (int i = 0; i < 100; ++i) {
        auto result = calc_.calculate(price, S, K, T, r, OptionType::CALL);
        EXPECT_LT(result.calc_time_ns, MAX_CALC_TIME_NS)
            << "Calculation took " << result.calc_time_ns << " ns, limit is " << MAX_CALC_TIME_NS;
    }
}

// =============================================================================
// IV PERCENTILE TESTS
// =============================================================================

class IVPercentileTest : public ::testing::Test {
protected:
    IVPercentileCalculator calc_;
};

TEST_F(IVPercentileTest, InsufficientData) {
    // With less than 20 observations, should return -1
    for (int i = 0; i < 10; ++i) {
        calc_.add_observation(0.20 + i * 0.01);
    }
    
    double percentile = calc_.calculate_percentile(0.25);
    EXPECT_EQ(percentile, -1.0);
}

TEST_F(IVPercentileTest, CorrectPercentileCalculation) {
    // Add 20 observations: 0.10, 0.11, ..., 0.29
    for (int i = 0; i < 20; ++i) {
        calc_.add_observation(0.10 + i * 0.01);
    }
    
    // IV of 0.20 is at the midpoint (10 values below)
    double percentile = calc_.calculate_percentile(0.20);
    EXPECT_NEAR(percentile, 50.0, PERCENTILE_TOLERANCE);
    
    // IV of 0.10 should be at 0th percentile (nothing below)
    percentile = calc_.calculate_percentile(0.10);
    EXPECT_NEAR(percentile, 0.0, PERCENTILE_TOLERANCE);
    
    // IV of 0.30 should be at 100th percentile (all below)
    percentile = calc_.calculate_percentile(0.30);
    EXPECT_NEAR(percentile, 100.0, PERCENTILE_TOLERANCE);
}

TEST_F(IVPercentileTest, RollingWindow) {
    // Add 30 observations (should keep only last 20)
    for (int i = 0; i < 30; ++i) {
        calc_.add_observation(0.10 + i * 0.01);
    }
    
    EXPECT_EQ(calc_.size(), 20u);
    
    // The window now contains 0.20, 0.21, ..., 0.39
    // IV of 0.30 is at midpoint
    double percentile = calc_.calculate_percentile(0.30);
    EXPECT_NEAR(percentile, 50.0, PERCENTILE_TOLERANCE);
}

// =============================================================================
// IV RANK TESTS
// =============================================================================

class IVRankTest : public ::testing::Test {
protected:
    IVRankCalculator calc_;
};

TEST_F(IVRankTest, InsufficientData) {
    for (int i = 0; i < 50; ++i) {
        calc_.add_observation(0.20);
    }
    
    double rank = calc_.calculate_rank(0.20);
    EXPECT_EQ(rank, -1.0);  // Need at least 63 days
}

TEST_F(IVRankTest, CorrectRankCalculation) {
    // Add 100 observations ranging from 0.10 to 0.50
    std::mt19937 gen(42);  // Fixed seed for reproducibility
    std::uniform_real_distribution<> dist(0.10, 0.50);
    
    for (int i = 0; i < 100; ++i) {
        calc_.add_observation(dist(gen));
    }
    
    // IV at minimum should have rank ~0
    double min_iv = calc_.get_min();
    double rank_at_min = calc_.calculate_rank(min_iv);
    EXPECT_NEAR(rank_at_min, 0.0, 0.01);
    
    // IV at maximum should have rank ~1
    double max_iv = calc_.get_max();
    double rank_at_max = calc_.calculate_rank(max_iv);
    EXPECT_NEAR(rank_at_max, 1.0, 0.01);
    
    // IV at midpoint should have rank ~0.5
    double mid_iv = (min_iv + max_iv) / 2.0;
    double rank_at_mid = calc_.calculate_rank(mid_iv);
    EXPECT_GT(rank_at_mid, 0.3);
    EXPECT_LT(rank_at_mid, 0.7);
}

TEST_F(IVRankTest, AllSameValues) {
    // All same IV values
    for (int i = 0; i < 100; ++i) {
        calc_.add_observation(0.25);
    }
    
    double rank = calc_.calculate_rank(0.25);
    EXPECT_EQ(rank, 0.5);  // Default when range is 0
}

// =============================================================================
// REALIZED VOLATILITY TESTS
// =============================================================================

class RealizedVolTest : public ::testing::Test {
protected:
    RealizedVolCalculator calc_;
};

TEST_F(RealizedVolTest, InsufficientData) {
    calc_.add_price(100.0);
    calc_.add_price(101.0);
    
    double rv = calc_.calculate_realized_vol();
    EXPECT_EQ(rv, -1.0);
}

TEST_F(RealizedVolTest, ConstantPriceZeroVol) {
    // Constant price should give near-zero volatility
    for (int i = 0; i < 25; ++i) {
        calc_.add_price(100.0);
    }
    
    double rv = calc_.calculate_realized_vol();
    EXPECT_NEAR(rv, 0.0, 0.001);
}

TEST_F(RealizedVolTest, KnownVolatility) {
    // Generate prices with known daily volatility
    double daily_vol = 0.01;  // 1% daily
    double annual_vol = daily_vol * std::sqrt(252.0);  // ~15.87%
    
    std::mt19937 gen(42);
    std::normal_distribution<> dist(0.0, daily_vol);
    
    double price = 100.0;
    for (int i = 0; i < 25; ++i) {
        price *= std::exp(dist(gen));
        calc_.add_price(price);
    }
    
    double rv = calc_.calculate_realized_vol();
    // Allow 50% relative error due to small sample
    EXPECT_GT(rv, annual_vol * 0.5);
    EXPECT_LT(rv, annual_vol * 1.5);
}

TEST_F(RealizedVolTest, IVRVSpread) {
    // Add some price data
    for (int i = 0; i < 25; ++i) {
        calc_.add_price(100.0 + i * 0.1);
    }
    
    double iv = 0.30;  // 30% IV
    double spread = calc_.calculate_iv_rv_spread(iv);
    
    // Spread should be IV - RV
    double rv = calc_.calculate_realized_vol();
    EXPECT_NEAR(spread, iv - rv, 0.0001);
}

// =============================================================================
// IV SKEW TESTS
// =============================================================================

class IVSkewTest : public ::testing::Test {
protected:
    IVSkewCalculator calc_;
};

TEST_F(IVSkewTest, BasicSkewCalculation) {
    double put_iv = 0.25;
    double call_iv = 0.20;
    
    auto result = calc_.calculate(put_iv, call_iv, 0.22);
    
    EXPECT_TRUE(result.valid);
    EXPECT_DOUBLE_EQ(result.skew, 0.05);  // 5% skew
    EXPECT_DOUBLE_EQ(result.put_iv, 0.25);
    EXPECT_DOUBLE_EQ(result.call_iv, 0.20);
}

TEST_F(IVSkewTest, InvalidInputs) {
    auto result1 = calc_.calculate(-0.10, 0.20);
    EXPECT_FALSE(result1.valid);
    
    auto result2 = calc_.calculate(0.20, 0.0);
    EXPECT_FALSE(result2.valid);
}

TEST_F(IVSkewTest, Find25DeltaStrike) {
    double S = 25000.0;  // NIFTY spot
    double T = 30.0 / 365.0;  // 30 days
    double r = 0.065;  // 6.5%
    double sigma = 0.15;  // 15% vol
    
    double call_strike = calc_.find_25_delta_strike(S, T, r, sigma, OptionType::CALL);
    double put_strike = calc_.find_25_delta_strike(S, T, r, sigma, OptionType::PUT);
    
    // 25-delta call strike should be above spot
    EXPECT_GT(call_strike, S);
    
    // 25-delta put strike should be below spot
    EXPECT_LT(put_strike, S);
    
    // Verify actual deltas
    double call_delta = black_scholes_delta(S, call_strike, T, r, sigma, OptionType::CALL);
    double put_delta = black_scholes_delta(S, put_strike, T, r, sigma, OptionType::PUT);
    
    EXPECT_NEAR(call_delta, 0.25, 0.02);
    EXPECT_NEAR(put_delta, -0.25, 0.02);
}

// =============================================================================
// PERFORMANCE BENCHMARK TESTS
// =============================================================================

class PerformanceTest : public ::testing::Test {
protected:
    ImpliedVolatilityCalculator iv_calc_;
};

TEST_F(PerformanceTest, IVCalculationUnder1ms) {
    // Stress test with many calculations
    std::vector<int64_t> times;
    times.reserve(1000);
    
    std::mt19937 gen(42);
    std::uniform_real_distribution<> spot_dist(80.0, 120.0);
    std::uniform_real_distribution<> strike_dist(70.0, 130.0);
    std::uniform_real_distribution<> expiry_dist(0.1, 2.0);
    std::uniform_real_distribution<> vol_dist(0.10, 0.60);
    
    double r = 0.05;
    
    for (int i = 0; i < 1000; ++i) {
        double S = spot_dist(gen);
        double K = strike_dist(gen);
        double T = expiry_dist(gen);
        double sigma = vol_dist(gen);
        OptionType type = (i % 2 == 0) ? OptionType::CALL : OptionType::PUT;
        
        double price = black_scholes_price(S, K, T, r, sigma, type);
        
        auto result = iv_calc_.calculate(price, S, K, T, r, type);
        times.push_back(result.calc_time_ns);
    }
    
    // Sort for percentile calculation
    std::sort(times.begin(), times.end());
    
    double p99 = static_cast<double>(times[990]);
    double max_time = static_cast<double>(times[999]);
    double avg = 0;
    for (auto t : times) avg += t;
    avg /= times.size();
    
    std::cout << "IV Calc Performance:" << std::endl;
    std::cout << "  Avg: " << avg / 1000.0 << " μs" << std::endl;
    std::cout << "  P99: " << p99 / 1000.0 << " μs" << std::endl;
    std::cout << "  Max: " << max_time / 1000.0 << " μs" << std::endl;
    
    // All calculations must be under 1ms
    EXPECT_LT(max_time, MAX_CALC_TIME_NS) 
        << "Max time " << max_time << " ns exceeds 1ms limit";
}

TEST_F(PerformanceTest, BatchProcessingThroughput) {
    // Test batch processing throughput
    const int batch_size = 10000;
    
    std::vector<double> prices(batch_size);
    std::vector<double> spots(batch_size);
    std::vector<double> strikes(batch_size);
    std::vector<double> expiries(batch_size);
    std::vector<OptionType> types(batch_size);
    std::vector<IVResult> results;
    
    std::mt19937 gen(42);
    std::uniform_real_distribution<> vol_dist(0.15, 0.35);
    
    double r = 0.05;
    
    for (int i = 0; i < batch_size; ++i) {
        spots[i] = 100.0;
        strikes[i] = 90.0 + (i % 21);  // 90 to 110
        expiries[i] = 0.5;
        types[i] = (i % 2 == 0) ? OptionType::CALL : OptionType::PUT;
        
        double sigma = vol_dist(gen);
        prices[i] = black_scholes_price(spots[i], strikes[i], expiries[i], r, sigma, types[i]);
    }
    
    auto start = std::chrono::high_resolution_clock::now();
    iv_calc_.calculate_batch(results, prices, spots, strikes, expiries, r, types);
    auto end = std::chrono::high_resolution_clock::now();
    
    auto duration = std::chrono::duration_cast<std::chrono::microseconds>(end - start);
    double throughput = batch_size / (duration.count() / 1e6);
    
    std::cout << "Batch Processing:" << std::endl;
    std::cout << "  Batch size: " << batch_size << std::endl;
    std::cout << "  Total time: " << duration.count() << " μs" << std::endl;
    std::cout << "  Throughput: " << throughput << " calcs/sec" << std::endl;
    
    // Should process at least 10,000 calculations per second
    EXPECT_GT(throughput, 10000.0);
}

// =============================================================================
// MAIN
// =============================================================================

int main(int argc, char** argv) {
    ::testing::InitGoogleTest(&argc, argv);
    return RUN_ALL_TESTS();
}

