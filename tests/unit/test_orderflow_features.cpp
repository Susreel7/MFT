/**
 * @file test_orderflow_features.cpp
 * @brief Unit tests for order flow features
 */

#include <gtest/gtest.h>
#include <cmath>
#include <chrono>
#include <vector>
#include <random>

#include "../../src/features/orderflow_features.h"

using namespace mft::features;

// =============================================================================
// TEST CONSTANTS
// =============================================================================

constexpr double TOLERANCE = 0.01;
constexpr int64_t MAX_CALC_TIME_NS = 1000000;  // 1ms

// =============================================================================
// OI BUILDUP TESTS
// =============================================================================

class OIBuildupTest : public ::testing::Test {
protected:
    OIBuildupCalculator calc_;
};

TEST_F(OIBuildupTest, InitialUpdate) {
    calc_.update(100000, 100.0);
    auto result = calc_.analyze();
    
    EXPECT_EQ(result.current_oi, 100000);
    EXPECT_FALSE(result.is_valid);  // Need at least 2 observations
}

TEST_F(OIBuildupTest, OIIncrease) {
    calc_.update(100000, 100.0);
    calc_.update(110000, 102.0);  // OI up, price up
    
    auto result = calc_.analyze();
    EXPECT_TRUE(result.is_valid);
    EXPECT_EQ(result.direction, 1);  // Buildup
    EXPECT_EQ(result.oi_change, 10000);
    EXPECT_NEAR(result.oi_change_pct, 10.0, TOLERANCE);
}

TEST_F(OIBuildupTest, OIDecrease) {
    calc_.update(100000, 100.0);
    calc_.update(90000, 102.0);  // OI down, price up
    
    auto result = calc_.analyze();
    EXPECT_EQ(result.direction, -1);  // Unwinding
}

TEST_F(OIBuildupTest, LongBuildup) {
    calc_.update(100000, 100.0);
    calc_.update(110000, 105.0);  // OI up + Price up = Long buildup
    
    auto result = calc_.analyze();
    EXPECT_TRUE(result.long_buildup);
    EXPECT_FALSE(result.short_buildup);
    EXPECT_FALSE(result.long_unwinding);
    EXPECT_FALSE(result.short_covering);
}

TEST_F(OIBuildupTest, ShortBuildup) {
    calc_.update(100000, 100.0);
    calc_.update(110000, 95.0);  // OI up + Price down = Short buildup
    
    auto result = calc_.analyze();
    EXPECT_FALSE(result.long_buildup);
    EXPECT_TRUE(result.short_buildup);
}

TEST_F(OIBuildupTest, LongUnwinding) {
    calc_.update(100000, 100.0);
    calc_.update(90000, 95.0);  // OI down + Price down = Long unwinding
    
    auto result = calc_.analyze();
    EXPECT_TRUE(result.long_unwinding);
    EXPECT_FALSE(result.short_covering);
}

TEST_F(OIBuildupTest, ShortCovering) {
    calc_.update(100000, 100.0);
    calc_.update(90000, 105.0);  // OI down + Price up = Short covering
    
    auto result = calc_.analyze();
    EXPECT_FALSE(result.long_unwinding);
    EXPECT_TRUE(result.short_covering);
}

TEST_F(OIBuildupTest, ChangeRate) {
    // Add multiple observations
    for (int i = 0; i < 10; ++i) {
        calc_.update(100000 + i * 1000, 100.0 + i * 0.5);
    }
    
    auto result = calc_.analyze();
    EXPECT_GT(result.change_rate, 0.0);  // Positive rate
}

// =============================================================================
// PCR TESTS
// =============================================================================

class PCRTest : public ::testing::Test {
protected:
    PCRCalculator calc_;
};

TEST_F(PCRTest, BasicPCR) {
    calc_.update(100000, 100000);  // PCR = 1.0
    
    auto result = calc_.get_result();
    EXPECT_NEAR(result.pcr_oi, 1.0, TOLERANCE);
    EXPECT_TRUE(result.is_valid);
}

TEST_F(PCRTest, HighPCR_Bullish) {
    calc_.update(150000, 100000);  // PCR = 1.5 (bearish put buying = contrarian bullish)
    
    auto result = calc_.get_result();
    EXPECT_NEAR(result.pcr_oi, 1.5, TOLERANCE);
    EXPECT_EQ(result.sentiment, 1);  // Bullish
}

TEST_F(PCRTest, LowPCR_Bearish) {
    calc_.update(50000, 100000);  // PCR = 0.5 (excessive call buying = contrarian bearish)
    
    auto result = calc_.get_result();
    EXPECT_NEAR(result.pcr_oi, 0.5, TOLERANCE);
    EXPECT_EQ(result.sentiment, -1);  // Bearish
}

TEST_F(PCRTest, NeutralPCR) {
    calc_.update(90000, 100000);  // PCR = 0.9 (neutral range)
    
    auto result = calc_.get_result();
    EXPECT_EQ(result.sentiment, 0);  // Neutral
}

TEST_F(PCRTest, PCRChange) {
    calc_.update(100000, 100000);  // PCR = 1.0
    calc_.update(120000, 100000);  // PCR = 1.2
    
    auto result = calc_.get_result();
    EXPECT_NEAR(result.pcr_oi_change, 0.2, TOLERANCE);
}

TEST_F(PCRTest, VolumePCR) {
    calc_.update(100000, 100000, 50000, 75000);  // Vol PCR = 50000/75000 = 0.67
    
    auto result = calc_.get_result();
    EXPECT_NEAR(result.pcr_volume, 0.67, TOLERANCE);
}

TEST_F(PCRTest, AveragePCR) {
    // Add multiple PCR values
    for (int i = 0; i < 10; ++i) {
        calc_.update(100000 + i * 5000, 100000);
    }
    
    double avg = calc_.get_average_pcr();
    EXPECT_GT(avg, 1.0);  // Average should be > 1 due to increasing put OI
}

TEST_F(PCRTest, PCRPercentile) {
    // Add 10 observations
    for (int i = 0; i < 10; ++i) {
        calc_.update(80000 + i * 5000, 100000);  // PCR from 0.8 to 1.25
    }
    
    double percentile = calc_.get_pcr_percentile();
    EXPECT_GE(percentile, 0.0);
    EXPECT_LE(percentile, 100.0);
}

// =============================================================================
// CUMULATIVE DELTA TESTS
// =============================================================================

class CumulativeDeltaTest : public ::testing::Test {
protected:
    CumulativeDeltaCalculator calc_;
};

TEST_F(CumulativeDeltaTest, BuyTrade) {
    calc_.add_trade(1000, true);  // Buy 1000
    
    auto result = calc_.get_result();
    EXPECT_EQ(result.buy_volume, 1000);
    EXPECT_EQ(result.sell_volume, 0);
    EXPECT_DOUBLE_EQ(result.cumulative_delta, 1000.0);
}

TEST_F(CumulativeDeltaTest, SellTrade) {
    calc_.add_trade(1000, false);  // Sell 1000
    
    auto result = calc_.get_result();
    EXPECT_EQ(result.buy_volume, 0);
    EXPECT_EQ(result.sell_volume, 1000);
    EXPECT_DOUBLE_EQ(result.cumulative_delta, -1000.0);
}

TEST_F(CumulativeDeltaTest, MixedTrades) {
    calc_.add_trade(1000, true);   // Buy
    calc_.add_trade(500, false);   // Sell
    calc_.add_trade(750, true);    // Buy
    
    auto result = calc_.get_result();
    EXPECT_EQ(result.buy_volume, 1750);
    EXPECT_EQ(result.sell_volume, 500);
    EXPECT_DOUBLE_EQ(result.cumulative_delta, 1250.0);
}

TEST_F(CumulativeDeltaTest, BuyRatio) {
    calc_.add_trade(800, true);   // 80% buy
    calc_.add_trade(200, false);  // 20% sell
    
    auto result = calc_.get_result();
    EXPECT_NEAR(result.buy_ratio, 0.80, TOLERANCE);
    EXPECT_NEAR(result.sell_ratio, 0.20, TOLERANCE);
}

TEST_F(CumulativeDeltaTest, BuyPressure) {
    calc_.add_trade(700, true);   // 70% buy
    calc_.add_trade(300, false);  // 30% sell
    
    auto result = calc_.get_result();
    EXPECT_EQ(result.pressure, 1);  // Buy pressure
    EXPECT_GT(result.pressure_strength, 0.0);
}

TEST_F(CumulativeDeltaTest, SellPressure) {
    calc_.add_trade(300, true);   // 30% buy
    calc_.add_trade(700, false);  // 70% sell
    
    auto result = calc_.get_result();
    EXPECT_EQ(result.pressure, -1);  // Sell pressure
    EXPECT_GT(result.pressure_strength, 0.0);
}

TEST_F(CumulativeDeltaTest, NeutralPressure) {
    calc_.add_trade(500, true);   // 50% buy
    calc_.add_trade(500, false);  // 50% sell
    
    auto result = calc_.get_result();
    EXPECT_EQ(result.pressure, 0);  // Neutral
}

TEST_F(CumulativeDeltaTest, TickRule) {
    // Price going up = buy
    calc_.add_trade_tick_rule(100, 100.0);
    calc_.add_trade_tick_rule(100, 101.0);  // Up tick = buy
    calc_.add_trade_tick_rule(100, 100.5);  // Down tick = sell
    
    auto result = calc_.get_result();
    EXPECT_EQ(result.buy_volume, 200);   // First + up tick
    EXPECT_EQ(result.sell_volume, 100);  // Down tick
}

TEST_F(CumulativeDeltaTest, QuoteRule) {
    // Trade at/above mid = buy
    calc_.add_trade_quote_rule(100, 100.5, 100.0, 101.0);  // Above mid = buy
    calc_.add_trade_quote_rule(100, 100.2, 100.0, 101.0);  // Below mid = sell
    
    auto result = calc_.get_result();
    EXPECT_EQ(result.buy_volume, 100);
    EXPECT_EQ(result.sell_volume, 100);
}

TEST_F(CumulativeDeltaTest, EMA) {
    // Add multiple trades to test EMA
    for (int i = 0; i < 20; ++i) {
        calc_.add_trade(100, (i % 2 == 0));
    }
    
    auto result = calc_.get_result();
    // EMA should be near 0 with alternating buys/sells
    EXPECT_NEAR(result.delta_ema, 0.0, 50.0);
}

TEST_F(CumulativeDeltaTest, PeriodReset) {
    calc_.add_trade(1000, true);
    calc_.reset_period();
    calc_.add_trade(500, false);
    
    auto result = calc_.get_result();
    // Cumulative should be net of both periods
    EXPECT_DOUBLE_EQ(result.cumulative_delta, 500.0);  // 1000 - 500
    // But period values only include post-reset
    EXPECT_EQ(calc_.get_period_delta(), -500);
}

// =============================================================================
// ORDER FLOW FEATURE ENGINE TESTS
// =============================================================================

class OrderFlowFeatureEngineTest : public ::testing::Test {
protected:
    OrderFlowFeatureEngine engine_{12345};
};

TEST_F(OrderFlowFeatureEngineTest, InstrumentToken) {
    EXPECT_EQ(engine_.instrument_token(), 12345u);
}

TEST_F(OrderFlowFeatureEngineTest, CompleteFeatures) {
    // Add OI data
    engine_.update_oi(100000, 100.0);
    engine_.update_oi(110000, 105.0);
    
    // Add PCR data
    engine_.update_pcr(100000, 90000, 50000, 45000);
    
    // Add trades
    for (int i = 0; i < 10; ++i) {
        engine_.add_trade(1000, 100.0 + i * 0.5);
    }
    
    auto features = engine_.get_features();
    EXPECT_TRUE(features.is_valid);
    EXPECT_GT(features.current_oi, 0);
    EXPECT_GT(features.pcr_oi, 0.0);
}

TEST_F(OrderFlowFeatureEngineTest, DayReset) {
    engine_.update_oi(100000, 100.0);
    engine_.reset_day();
    
    auto features = engine_.get_features();
    EXPECT_EQ(features.current_oi, 0);
}

// =============================================================================
// PERFORMANCE TESTS
// =============================================================================

class OrderFlowPerformanceTest : public ::testing::Test {};

TEST_F(OrderFlowPerformanceTest, OIBuildupPerformance) {
    OIBuildupCalculator calc;
    
    // Pre-populate
    for (int i = 0; i < 20; ++i) {
        calc.update(100000 + i * 1000, 100.0 + i * 0.5);
    }
    
    auto start = std::chrono::high_resolution_clock::now();
    for (int i = 0; i < 10000; ++i) {
        calc.update(150000 + (i % 1000), 120.0 + (i % 10) * 0.1);
        calc.analyze();
    }
    auto end = std::chrono::high_resolution_clock::now();
    
    auto duration = std::chrono::duration_cast<std::chrono::nanoseconds>(end - start);
    double avg_time = duration.count() / 10000.0;
    
    std::cout << "OI Buildup avg time: " << avg_time << " ns" << std::endl;
    EXPECT_LT(avg_time, MAX_CALC_TIME_NS);
}

TEST_F(OrderFlowPerformanceTest, PCRPerformance) {
    PCRCalculator calc;
    
    auto start = std::chrono::high_resolution_clock::now();
    for (int i = 0; i < 10000; ++i) {
        calc.update(100000 + (i % 50000), 100000 + (i % 30000), 
                   50000 + (i % 20000), 60000 + (i % 25000));
        calc.get_result();
    }
    auto end = std::chrono::high_resolution_clock::now();
    
    auto duration = std::chrono::duration_cast<std::chrono::nanoseconds>(end - start);
    double avg_time = duration.count() / 10000.0;
    
    std::cout << "PCR avg time: " << avg_time << " ns" << std::endl;
    EXPECT_LT(avg_time, MAX_CALC_TIME_NS);
}

TEST_F(OrderFlowPerformanceTest, DeltaPerformance) {
    CumulativeDeltaCalculator calc;
    
    auto start = std::chrono::high_resolution_clock::now();
    for (int i = 0; i < 10000; ++i) {
        calc.add_trade_tick_rule(100 + (i % 500), 100.0 + (i % 100) * 0.01);
        calc.get_result();
    }
    auto end = std::chrono::high_resolution_clock::now();
    
    auto duration = std::chrono::duration_cast<std::chrono::nanoseconds>(end - start);
    double avg_time = duration.count() / 10000.0;
    
    std::cout << "Delta avg time: " << avg_time << " ns" << std::endl;
    EXPECT_LT(avg_time, MAX_CALC_TIME_NS);
}

TEST_F(OrderFlowPerformanceTest, AllFeaturesPerformance) {
    OrderFlowFeatureEngine engine(12345);
    
    // Pre-populate
    for (int i = 0; i < 20; ++i) {
        engine.update_oi(100000 + i * 1000, 100.0 + i * 0.5);
        engine.update_pcr(100000, 90000);
        engine.add_trade(1000, 100.0);
    }
    
    auto start = std::chrono::high_resolution_clock::now();
    for (int i = 0; i < 10000; ++i) {
        auto features = engine.get_features();
    }
    auto end = std::chrono::high_resolution_clock::now();
    
    auto duration = std::chrono::duration_cast<std::chrono::nanoseconds>(end - start);
    double avg_time = duration.count() / 10000.0;
    
    std::cout << "All order flow features avg time: " << avg_time << " ns" << std::endl;
    EXPECT_LT(avg_time, MAX_CALC_TIME_NS);
}

// =============================================================================
// MAIN
// =============================================================================

int main(int argc, char** argv) {
    ::testing::InitGoogleTest(&argc, argv);
    return RUN_ALL_TESTS();
}

