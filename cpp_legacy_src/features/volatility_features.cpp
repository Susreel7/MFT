/**
 * @file volatility_features.cpp
 * @brief Implementation of volatility feature calculations
 */

#include "volatility_features.h"
#include <iostream>
#include <iomanip>

namespace mft {
namespace features {

// Most functions are inline in the header for maximum performance.
// This file contains any non-inline implementations and utility functions.

// =============================================================================
// UTILITY FUNCTIONS FOR DEBUGGING/LOGGING
// =============================================================================

/**
 * @brief Print IV calculation result
 */
void print_iv_result(const IVResult& result) {
    std::cout << std::fixed << std::setprecision(6);
    std::cout << "IV Result:" << std::endl;
    std::cout << "  IV: " << (result.iv * 100.0) << "%" << std::endl;
    std::cout << "  Converged: " << (result.converged ? "Yes" : "No") << std::endl;
    std::cout << "  Iterations: " << result.iterations << std::endl;
    std::cout << "  Error: " << result.error << std::endl;
    std::cout << "  Calc Time: " << result.calc_time_ns << " ns" << std::endl;
}

/**
 * @brief Print volatility features
 */
void print_volatility_features(const VolatilityFeatures& features) {
    std::cout << std::fixed << std::setprecision(4);
    std::cout << "Volatility Features:" << std::endl;
    std::cout << "  Implied Vol: " << (features.implied_vol * 100.0) << "%" << std::endl;
    std::cout << "  Realized Vol: " << (features.realized_vol * 100.0) << "%" << std::endl;
    std::cout << "  IV-RV Spread: " << (features.iv_rv_spread * 100.0) << "%" << std::endl;
    std::cout << "  IV Percentile: " << features.iv_percentile << std::endl;
    std::cout << "  IV Rank: " << features.iv_rank << std::endl;
    std::cout << "  IV 252d Range: [" << (features.iv_min_252d * 100.0) << "%, " 
              << (features.iv_max_252d * 100.0) << "%]" << std::endl;
    std::cout << "  IV Skew: " << (features.iv_skew * 100.0) << "%" << std::endl;
    std::cout << "  25d Put IV: " << (features.put_25d_iv * 100.0) << "%" << std::endl;
    std::cout << "  25d Call IV: " << (features.call_25d_iv * 100.0) << "%" << std::endl;
}

// =============================================================================
// BENCHMARK UTILITIES
// =============================================================================

/**
 * @brief Benchmark IV calculation performance
 */
struct BenchmarkResult {
    double avg_time_ns;
    double min_time_ns;
    double max_time_ns;
    double p99_time_ns;
    int num_iterations;
    double success_rate;
};

BenchmarkResult benchmark_iv_calculation(int num_iterations = 10000) {
    ImpliedVolatilityCalculator calc;
    std::vector<int64_t> times;
    times.reserve(num_iterations);
    
    int successes = 0;
    
    // Generate test cases
    std::vector<double> spots = {100.0, 150.0, 200.0, 250.0, 300.0};
    std::vector<double> strikes = {90.0, 100.0, 110.0, 120.0};
    std::vector<double> expiries = {0.1, 0.25, 0.5, 1.0};
    std::vector<OptionType> types = {OptionType::CALL, OptionType::PUT};
    
    double r = 0.05;  // 5% risk-free rate
    
    for (int i = 0; i < num_iterations; ++i) {
        // Cycle through test cases
        double S = spots[i % spots.size()];
        double K = strikes[i % strikes.size()];
        double T = expiries[i % expiries.size()];
        OptionType type = types[i % types.size()];
        
        // Calculate a reference price
        double sigma = 0.2 + 0.1 * (i % 5);  // 20-60% vol
        double price = black_scholes_price(S, K, T, r, sigma, type);
        
        // Add some noise to price
        price *= (1.0 + 0.001 * ((i % 21) - 10));
        
        // Calculate IV
        auto result = calc.calculate(price, S, K, T, r, type);
        
        times.push_back(result.calc_time_ns);
        if (result.converged) ++successes;
    }
    
    // Calculate statistics
    std::sort(times.begin(), times.end());
    
    BenchmarkResult result;
    result.num_iterations = num_iterations;
    result.success_rate = static_cast<double>(successes) / num_iterations;
    result.min_time_ns = static_cast<double>(times.front());
    result.max_time_ns = static_cast<double>(times.back());
    result.p99_time_ns = static_cast<double>(times[static_cast<size_t>(num_iterations * 0.99)]);
    
    double sum = 0;
    for (auto t : times) sum += t;
    result.avg_time_ns = sum / num_iterations;
    
    return result;
}

void print_benchmark_result(const BenchmarkResult& result) {
    std::cout << std::fixed << std::setprecision(2);
    std::cout << "IV Calculation Benchmark:" << std::endl;
    std::cout << "  Iterations: " << result.num_iterations << std::endl;
    std::cout << "  Success Rate: " << (result.success_rate * 100.0) << "%" << std::endl;
    std::cout << "  Avg Time: " << result.avg_time_ns << " ns (" 
              << (result.avg_time_ns / 1000.0) << " μs)" << std::endl;
    std::cout << "  Min Time: " << result.min_time_ns << " ns" << std::endl;
    std::cout << "  Max Time: " << result.max_time_ns << " ns" << std::endl;
    std::cout << "  P99 Time: " << result.p99_time_ns << " ns (" 
              << (result.p99_time_ns / 1000.0) << " μs)" << std::endl;
    
    // Check if meets <1ms requirement
    bool meets_requirement = result.p99_time_ns < 1000000;  // 1ms = 1,000,000 ns
    std::cout << "  Meets <1ms requirement: " << (meets_requirement ? "YES" : "NO") << std::endl;
}

}  // namespace features
}  // namespace mft

