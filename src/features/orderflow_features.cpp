/**
 * @file orderflow_features.cpp
 * @brief Implementation of order flow feature calculations
 */

#include "orderflow_features.h"
#include <iostream>
#include <iomanip>

namespace mft {
namespace features {

// Most functions are inline in the header for maximum performance.
// This file contains utility functions for debugging/logging.

/**
 * @brief Print OI buildup result
 */
void print_oi_buildup(const OIBuildupResult& result) {
    std::cout << std::fixed << std::setprecision(4);
    std::cout << "OI Buildup Result:" << std::endl;
    std::cout << "  Current OI: " << result.current_oi << std::endl;
    std::cout << "  OI Change: " << result.oi_change << " (" << result.oi_change_pct << "%)" << std::endl;
    std::cout << "  Direction: " << (result.direction > 0 ? "Buildup" : 
                                     result.direction < 0 ? "Unwinding" : "Stable") << std::endl;
    std::cout << "  Analysis:" << std::endl;
    if (result.long_buildup) std::cout << "    - Long Buildup" << std::endl;
    if (result.short_buildup) std::cout << "    - Short Buildup" << std::endl;
    if (result.long_unwinding) std::cout << "    - Long Unwinding" << std::endl;
    if (result.short_covering) std::cout << "    - Short Covering" << std::endl;
}

/**
 * @brief Print PCR result
 */
void print_pcr_result(const PCRResult& result) {
    std::cout << std::fixed << std::setprecision(4);
    std::cout << "PCR Result:" << std::endl;
    std::cout << "  PCR (OI): " << result.pcr_oi << std::endl;
    std::cout << "  PCR (Vol): " << result.pcr_volume << std::endl;
    std::cout << "  Put OI: " << result.put_oi << ", Call OI: " << result.call_oi << std::endl;
    std::cout << "  Sentiment: " << (result.sentiment > 0 ? "Bullish" :
                                     result.sentiment < 0 ? "Bearish" : "Neutral") << std::endl;
}

/**
 * @brief Print cumulative delta result
 */
void print_delta_result(const CumulativeDeltaResult& result) {
    std::cout << std::fixed << std::setprecision(2);
    std::cout << "Cumulative Delta Result:" << std::endl;
    std::cout << "  Cumulative Delta: " << result.cumulative_delta << std::endl;
    std::cout << "  Buy Volume: " << result.buy_volume << " (" << (result.buy_ratio * 100) << "%)" << std::endl;
    std::cout << "  Sell Volume: " << result.sell_volume << " (" << (result.sell_ratio * 100) << "%)" << std::endl;
    std::cout << "  Pressure: " << (result.pressure > 0 ? "Buy" : 
                                   result.pressure < 0 ? "Sell" : "Neutral")
              << " (Strength: " << (result.pressure_strength * 100) << "%)" << std::endl;
}

/**
 * @brief Print complete order flow features
 */
void print_orderflow_features(const OrderFlowFeatures& features) {
    std::cout << std::fixed << std::setprecision(4);
    std::cout << "Order Flow Features:" << std::endl;
    std::cout << "  OI: " << features.current_oi << " (Change: " << features.oi_change_pct << "%)" << std::endl;
    std::cout << "  PCR: " << features.pcr_oi << " (Sentiment: " 
              << (features.pcr_sentiment > 0 ? "Bullish" : features.pcr_sentiment < 0 ? "Bearish" : "Neutral")
              << ")" << std::endl;
    std::cout << "  Delta: " << features.cumulative_delta 
              << " (Buy: " << (features.buy_ratio * 100) << "%, Sell: " << (features.sell_ratio * 100) << "%)" << std::endl;
    std::cout << "  Pressure: " << (features.pressure > 0 ? "Buy" : features.pressure < 0 ? "Sell" : "Neutral")
              << " (Strength: " << (features.pressure_strength * 100) << "%)" << std::endl;
    
    // OI Analysis
    std::cout << "  OI Analysis: ";
    if (features.long_buildup) std::cout << "Long Buildup ";
    if (features.short_buildup) std::cout << "Short Buildup ";
    if (features.long_unwinding) std::cout << "Long Unwinding ";
    if (features.short_covering) std::cout << "Short Covering ";
    if (!features.long_buildup && !features.short_buildup && 
        !features.long_unwinding && !features.short_covering) {
        std::cout << "Neutral";
    }
    std::cout << std::endl;
}

}  // namespace features
}  // namespace mft

