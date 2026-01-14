/**
 * @file price_features.cpp
 * @brief Implementation of price feature calculations
 */

#include "price_features.h"
#include <iostream>
#include <iomanip>

namespace mft {
namespace features {

// Most functions are inline in the header for maximum performance.
// This file contains utility functions for debugging/logging.

/**
 * @brief Print VWAP result
 */
void print_vwap_result(const VWAPResult& result) {
    std::cout << std::fixed << std::setprecision(2);
    std::cout << "VWAP Result:" << std::endl;
    std::cout << "  VWAP: " << result.vwap << std::endl;
    std::cout << "  Deviation: " << result.deviation << " (" << result.deviation_pct << "%)" << std::endl;
    std::cout << "  Cumulative Volume: " << result.cumulative_volume << std::endl;
}

/**
 * @brief Print ATR result
 */
void print_atr_result(const ATRResult& result) {
    std::cout << std::fixed << std::setprecision(4);
    std::cout << "ATR Result:" << std::endl;
    std::cout << "  ATR: " << result.atr << " (" << result.atr_pct << "%)" << std::endl;
    std::cout << "  Current TR: " << result.current_tr << std::endl;
    std::cout << "  Compression Ratio: " << result.compression_ratio << std::endl;
}

/**
 * @brief Print ROC result
 */
void print_roc_result(const ROCResult& result) {
    std::cout << std::fixed << std::setprecision(4);
    std::cout << "ROC Result:" << std::endl;
    std::cout << "  ROC(5): " << result.roc_5 << "%" << std::endl;
    std::cout << "  ROC(10): " << result.roc_10 << "%" << std::endl;
    std::cout << "  ROC(20): " << result.roc_20 << "%" << std::endl;
    std::cout << "  Direction: " << result.direction << std::endl;
}

/**
 * @brief Print range result
 */
void print_range_result(const RangeResult& result) {
    std::cout << std::fixed << std::setprecision(2);
    std::cout << "Range Result:" << std::endl;
    std::cout << "  Day High: " << result.day_high << std::endl;
    std::cout << "  Day Low: " << result.day_low << std::endl;
    std::cout << "  Range: " << result.range << " (" << result.range_pct << "%)" << std::endl;
    std::cout << "  Position: " << (result.position_in_range * 100.0) << "%" << std::endl;
}

/**
 * @brief Print gap result
 */
void print_gap_result(const GapResult& result) {
    std::cout << std::fixed << std::setprecision(4);
    std::cout << "Gap Result:" << std::endl;
    std::cout << "  Gap: " << result.gap << " (" << result.gap_pct << "%)" << std::endl;
    std::cout << "  Gap Up: " << (result.is_gap_up ? "Yes" : "No") << std::endl;
    std::cout << "  Gap Down: " << (result.is_gap_down ? "Yes" : "No") << std::endl;
    std::cout << "  Gap Fill: " << (result.gap_fill_pct * 100.0) << "%" << std::endl;
    std::cout << "  Fill Probability: " << (result.fill_probability * 100.0) << "%" << std::endl;
}

/**
 * @brief Print complete price features
 */
void print_price_features(const PriceFeatures& features) {
    std::cout << std::fixed << std::setprecision(4);
    std::cout << "Price Features:" << std::endl;
    std::cout << "  VWAP: " << features.vwap << ", Dev: " << features.vwap_deviation_pct << "%" << std::endl;
    std::cout << "  ATR: " << features.atr << " (" << features.atr_pct << "%)" << std::endl;
    std::cout << "  ROC: 5=" << features.roc_5 << "%, 10=" << features.roc_10 
              << "%, 20=" << features.roc_20 << "%" << std::endl;
    std::cout << "  Range: H=" << features.day_high << ", L=" << features.day_low 
              << " (" << features.day_range_pct << "%)" << std::endl;
    std::cout << "  Gap: " << features.gap_pct << "%, Fill Prob: " 
              << (features.gap_fill_probability * 100.0) << "%" << std::endl;
}

}  // namespace features
}  // namespace mft

