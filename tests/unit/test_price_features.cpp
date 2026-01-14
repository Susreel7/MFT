/**
 * @file test_price_features.cpp
 * @brief Unit tests for price and technical indicator features
 */

#include <gtest/gtest.h>
#include <cmath>
#include <chrono>
#include <vector>
#include <random>

#include "../../src/features/price_features.h"

using namespace mft::features;

// =============================================================================
// TEST CONSTANTS
// =============================================================================

constexpr double TOLERANCE = 0.01;
constexpr int64_t MAX_CALC_TIME_NS = 1000000;  // 1ms

// =============================================================================
// OHLCV BAR TESTS
// =============================================================================

class OHLCVBarTest : public ::testing::Test {};

TEST_F(OHLCVBarTest, TrueRange_Basic) {
    OHLCVBar bar{100.0, 105.0, 95.0, 102.0, 1000, 0};
    
    // TR = max(H-L, |H-PC|, |L-PC|)
    // With prev_close = 100: max(10, 5, 5) = 10
    EXPECT_DOUBLE_EQ(bar.true_range(100.0), 10.0);
}

TEST_F(OHLCVBarTest, TrueRange_GapUp) {
    OHLCVBar bar{110.0, 115.0, 108.0, 112.0, 1000, 0};
    
    // With prev_close = 100: max(7, 15, 8) = 15
    EXPECT_DOUBLE_EQ(bar.true_range(100.0), 15.0);
}

TEST_F(OHLCVBarTest, TrueRange_GapDown) {
    OHLCVBar bar{90.0, 92.0, 85.0, 88.0, 1000, 0};
    
    // With prev_close = 100: max(7, 8, 15) = 15
    EXPECT_DOUBLE_EQ(bar.true_range(100.0), 15.0);
}

TEST_F(OHLCVBarTest, RangePct) {
    OHLCVBar bar{100.0, 105.0, 95.0, 100.0, 1000, 0};
    
    // Range = 10, Close = 100, Pct = 10%
    EXPECT_NEAR(bar.range_pct(), 10.0, TOLERANCE);
}

TEST_F(OHLCVBarTest, IsValid) {
    OHLCVBar valid{100.0, 105.0, 95.0, 102.0, 1000, 0};
    EXPECT_TRUE(valid.is_valid());
    
    OHLCVBar invalid_high{100.0, 90.0, 95.0, 102.0, 1000, 0};  // high < low
    EXPECT_FALSE(invalid_high.is_valid());
    
    OHLCVBar invalid_zero{0.0, 105.0, 95.0, 102.0, 1000, 0};
    EXPECT_FALSE(invalid_zero.is_valid());
}

// =============================================================================
// VWAP TESTS
// =============================================================================

class VWAPTest : public ::testing::Test {
protected:
    VWAPCalculator calc_;
};

TEST_F(VWAPTest, SingleTrade) {
    calc_.update(100.0, 1000);
    auto result = calc_.get_result(100.0);
    
    EXPECT_DOUBLE_EQ(result.vwap, 100.0);
    EXPECT_DOUBLE_EQ(result.deviation, 0.0);
    EXPECT_TRUE(result.is_valid);
}

TEST_F(VWAPTest, MultipleTrades) {
    // Trade 1: 100 @ 1000
    // Trade 2: 102 @ 2000
    // VWAP = (100*1000 + 102*2000) / 3000 = 304000/3000 = 101.33
    calc_.update(100.0, 1000);
    calc_.update(102.0, 2000);
    
    auto result = calc_.get_result(102.0);
    EXPECT_NEAR(result.vwap, 101.333, TOLERANCE);
}

TEST_F(VWAPTest, Deviation) {
    calc_.update(100.0, 1000);
    
    auto result = calc_.get_result(105.0);  // Current price above VWAP
    EXPECT_DOUBLE_EQ(result.deviation, 5.0);
    EXPECT_NEAR(result.deviation_pct, 5.0, TOLERANCE);
}

TEST_F(VWAPTest, Reset) {
    calc_.update(100.0, 1000);
    calc_.reset();
    
    auto result = calc_.get_result(100.0);
    EXPECT_DOUBLE_EQ(result.vwap, 0.0);
    EXPECT_FALSE(result.is_valid);
}

TEST_F(VWAPTest, OHLCVBarUpdate) {
    OHLCVBar bar{100.0, 105.0, 95.0, 102.0, 1000, 0};
    calc_.update(bar);
    
    // Typical price = (105 + 95 + 102) / 3 = 100.67
    auto result = calc_.get_result(102.0);
    EXPECT_NEAR(result.vwap, 100.67, TOLERANCE);
}

// =============================================================================
// ATR TESTS
// =============================================================================

class ATRTest : public ::testing::Test {
protected:
    ATRCalculator calc_;
    
    void add_bars(int count, double base_price = 100.0) {
        for (int i = 0; i < count; ++i) {
            OHLCVBar bar{
                base_price,
                base_price + 1.0,  // High
                base_price - 1.0,  // Low
                base_price,        // Close
                1000,
                0
            };
            calc_.update(bar);
        }
    }
};

TEST_F(ATRTest, InitialBars) {
    // Need 14 bars to calculate ATR
    add_bars(10);
    auto result = calc_.get_result(100.0);
    EXPECT_FALSE(result.is_valid);
}

TEST_F(ATRTest, AfterPeriod) {
    add_bars(14);
    auto result = calc_.get_result(100.0);
    
    // With H-L = 2.0 for all bars, ATR should be ~2.0
    EXPECT_NEAR(result.atr, 2.0, 0.1);
    EXPECT_TRUE(result.is_valid);
}

TEST_F(ATRTest, WildersSmoothing) {
    // First 14 bars with TR = 2
    add_bars(14);
    
    // Add bar with higher TR
    OHLCVBar high_tr_bar{100.0, 108.0, 92.0, 100.0, 1000, 0};  // TR ~= 16
    calc_.update(high_tr_bar);
    
    auto result = calc_.get_result(100.0);
    // ATR should be between 2 and 16, closer to 2 due to smoothing
    EXPECT_GT(result.atr, 2.0);
    EXPECT_LT(result.atr, 16.0);
}

TEST_F(ATRTest, CompressionRatio) {
    add_bars(14);
    
    // Current bar with TR = 1 (compression)
    OHLCVBar compressed{100.0, 100.5, 99.5, 100.0, 1000, 0};
    calc_.update(compressed);
    
    auto result = calc_.get_result(100.0);
    EXPECT_LT(result.compression_ratio, 1.0);  // Compressed
}

// =============================================================================
// ROC TESTS
// =============================================================================

class ROCTest : public ::testing::Test {
protected:
    ROCCalculator calc_;
};

TEST_F(ROCTest, InsufficientData) {
    calc_.update(100.0);
    calc_.update(105.0);
    
    auto result = calc_.get_result();
    EXPECT_FALSE(result.is_valid);
}

TEST_F(ROCTest, ROC5) {
    // Add 7 prices: need more than 5 for ROC5
    for (int i = 0; i < 7; ++i) {
        calc_.update(100.0 + i);  // 100, 101, ..., 106
    }
    
    auto result = calc_.get_result();
    // ROC5 = ((106 - 101) / 101) * 100 = 4.95%
    EXPECT_NEAR(result.roc_5, 4.95, 0.1);
}

TEST_F(ROCTest, AllPeriods) {
    // Add enough prices for all ROC periods
    for (int i = 0; i < 25; ++i) {
        calc_.update(100.0 + i * 0.5);  // Gradual increase
    }
    
    auto result = calc_.get_result();
    EXPECT_TRUE(result.is_valid);
    EXPECT_GT(result.roc_5, 0.0);
    EXPECT_GT(result.roc_10, 0.0);
    EXPECT_GT(result.roc_20, 0.0);
}

TEST_F(ROCTest, DirectionUp) {
    for (int i = 0; i < 10; ++i) {
        calc_.update(100.0 + i * 2);  // Strong uptrend
    }
    
    auto result = calc_.get_result();
    EXPECT_EQ(result.direction, 1);
}

TEST_F(ROCTest, DirectionDown) {
    for (int i = 0; i < 10; ++i) {
        calc_.update(120.0 - i * 2);  // Strong downtrend
    }
    
    auto result = calc_.get_result();
    EXPECT_EQ(result.direction, -1);
}

// =============================================================================
// RANGE ANALYZER TESTS
// =============================================================================

class RangeAnalyzerTest : public ::testing::Test {
protected:
    RangeAnalyzer analyzer_;
};

TEST_F(RangeAnalyzerTest, InitialPrice) {
    analyzer_.update(100.0);
    auto result = analyzer_.get_result(100.0);
    
    EXPECT_DOUBLE_EQ(result.day_high, 100.0);
    EXPECT_DOUBLE_EQ(result.day_low, 100.0);
    EXPECT_DOUBLE_EQ(result.range, 0.0);
}

TEST_F(RangeAnalyzerTest, ExpandingRange) {
    analyzer_.update(100.0);
    analyzer_.update(105.0);  // New high
    analyzer_.update(95.0);   // New low
    
    auto result = analyzer_.get_result(100.0);
    EXPECT_DOUBLE_EQ(result.day_high, 105.0);
    EXPECT_DOUBLE_EQ(result.day_low, 95.0);
    EXPECT_DOUBLE_EQ(result.range, 10.0);
}

TEST_F(RangeAnalyzerTest, PositionInRange) {
    analyzer_.update(100.0);
    analyzer_.update(110.0);
    analyzer_.update(90.0);
    
    // At low: position = 0
    auto at_low = analyzer_.get_result(90.0);
    EXPECT_NEAR(at_low.position_in_range, 0.0, TOLERANCE);
    
    // At high: position = 1
    auto at_high = analyzer_.get_result(110.0);
    EXPECT_NEAR(at_high.position_in_range, 1.0, TOLERANCE);
    
    // At mid: position = 0.5
    auto at_mid = analyzer_.get_result(100.0);
    EXPECT_NEAR(at_mid.position_in_range, 0.5, TOLERANCE);
}

TEST_F(RangeAnalyzerTest, RangePct) {
    analyzer_.update(100.0);
    analyzer_.update(110.0);
    analyzer_.update(90.0);
    
    auto result = analyzer_.get_result(100.0);
    // Range = 20, Low = 90, Pct = 20/90 * 100 = 22.22%
    EXPECT_NEAR(result.range_pct, 22.22, 0.1);
}

// =============================================================================
// GAP ANALYZER TESTS
// =============================================================================

class GapAnalyzerTest : public ::testing::Test {
protected:
    GapAnalyzer analyzer_;
};

TEST_F(GapAnalyzerTest, GapUp) {
    analyzer_.set_prev_close(100.0);
    analyzer_.set_open(102.0);  // 2% gap up
    
    auto result = analyzer_.analyze(102.0);
    EXPECT_TRUE(result.is_gap_up);
    EXPECT_FALSE(result.is_gap_down);
    EXPECT_NEAR(result.gap_pct, 2.0, TOLERANCE);
}

TEST_F(GapAnalyzerTest, GapDown) {
    analyzer_.set_prev_close(100.0);
    analyzer_.set_open(98.0);  // 2% gap down
    
    auto result = analyzer_.analyze(98.0);
    EXPECT_FALSE(result.is_gap_up);
    EXPECT_TRUE(result.is_gap_down);
    EXPECT_NEAR(result.gap_pct, -2.0, TOLERANCE);
}

TEST_F(GapAnalyzerTest, GapFillUp) {
    analyzer_.set_prev_close(100.0);
    analyzer_.set_open(105.0);  // 5% gap up
    
    // Price moved back to 100 (filled)
    auto result = analyzer_.analyze(100.0);
    EXPECT_TRUE(result.gap_filled);
    EXPECT_NEAR(result.gap_fill_pct, 1.0, TOLERANCE);
}

TEST_F(GapAnalyzerTest, PartialGapFill) {
    analyzer_.set_prev_close(100.0);
    analyzer_.set_open(105.0);  // 5-point gap up
    
    // Price at 102.5 (half filled)
    auto result = analyzer_.analyze(102.5);
    EXPECT_FALSE(result.gap_filled);
    EXPECT_NEAR(result.gap_fill_pct, 0.5, TOLERANCE);
}

TEST_F(GapAnalyzerTest, FillProbability) {
    // Small gap has higher fill probability
    analyzer_.set_prev_close(100.0);
    analyzer_.set_open(100.2);  // 0.2% gap
    
    auto small_gap = analyzer_.analyze(100.2);
    
    // Large gap has lower fill probability
    analyzer_.reset();
    analyzer_.set_prev_close(100.0);
    analyzer_.set_open(102.0);  // 2% gap
    
    auto large_gap = analyzer_.analyze(102.0);
    
    EXPECT_GT(small_gap.fill_probability, large_gap.fill_probability);
}

// =============================================================================
// PRICE FEATURE ENGINE TESTS
// =============================================================================

class PriceFeatureEngineTest : public ::testing::Test {
protected:
    PriceFeatureEngine engine_{12345};
};

TEST_F(PriceFeatureEngineTest, InstrumentToken) {
    EXPECT_EQ(engine_.instrument_token(), 12345u);
}

TEST_F(PriceFeatureEngineTest, CompleteFeatures) {
    // Set up gap
    engine_.set_prev_close(100.0);
    engine_.set_open(101.0);
    
    // Add bars
    for (int i = 0; i < 20; ++i) {
        OHLCVBar bar{
            100.0 + i * 0.1,
            101.0 + i * 0.1,
            99.0 + i * 0.1,
            100.5 + i * 0.1,
            1000 + i * 100,
            0
        };
        engine_.update_bar(bar);
    }
    
    auto features = engine_.get_features();
    EXPECT_TRUE(features.is_valid);
    EXPECT_GT(features.vwap, 0.0);
    EXPECT_GT(features.day_high, 0.0);
}

// =============================================================================
// PERFORMANCE TESTS
// =============================================================================

class PricePerformanceTest : public ::testing::Test {};

TEST_F(PricePerformanceTest, VWAPPerformance) {
    VWAPCalculator calc;
    
    auto start = std::chrono::high_resolution_clock::now();
    for (int i = 0; i < 10000; ++i) {
        calc.update(100.0 + (i % 10), 1000 + i);
        calc.get_result(100.0);
    }
    auto end = std::chrono::high_resolution_clock::now();
    
    auto duration = std::chrono::duration_cast<std::chrono::nanoseconds>(end - start);
    double avg_time = duration.count() / 10000.0;
    
    std::cout << "VWAP avg time: " << avg_time << " ns" << std::endl;
    EXPECT_LT(avg_time, MAX_CALC_TIME_NS);
}

TEST_F(PricePerformanceTest, ATRPerformance) {
    ATRCalculator calc;
    
    auto start = std::chrono::high_resolution_clock::now();
    for (int i = 0; i < 10000; ++i) {
        OHLCVBar bar{100.0, 101.0, 99.0, 100.0, 1000, 0};
        calc.update(bar);
        calc.get_result(100.0);
    }
    auto end = std::chrono::high_resolution_clock::now();
    
    auto duration = std::chrono::duration_cast<std::chrono::nanoseconds>(end - start);
    double avg_time = duration.count() / 10000.0;
    
    std::cout << "ATR avg time: " << avg_time << " ns" << std::endl;
    EXPECT_LT(avg_time, MAX_CALC_TIME_NS);
}

TEST_F(PricePerformanceTest, AllFeaturesPerformance) {
    PriceFeatureEngine engine(12345);
    
    // Pre-populate with some data
    for (int i = 0; i < 25; ++i) {
        OHLCVBar bar{100.0, 101.0, 99.0, 100.0, 1000, 0};
        engine.update_bar(bar);
    }
    
    auto start = std::chrono::high_resolution_clock::now();
    for (int i = 0; i < 10000; ++i) {
        auto features = engine.get_features();
    }
    auto end = std::chrono::high_resolution_clock::now();
    
    auto duration = std::chrono::duration_cast<std::chrono::nanoseconds>(end - start);
    double avg_time = duration.count() / 10000.0;
    
    std::cout << "All features avg time: " << avg_time << " ns" << std::endl;
    EXPECT_LT(avg_time, MAX_CALC_TIME_NS);
}

// =============================================================================
// MAIN
// =============================================================================

int main(int argc, char** argv) {
    ::testing::InitGoogleTest(&argc, argv);
    return RUN_ALL_TESTS();
}

