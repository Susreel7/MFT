#pragma once

/**
 * @file math_utils.h
 * @brief Mathematical Utilities for MFT Trading System
 * 
 * Features:
 * - Black-Scholes option pricing
 * - Greeks calculation (Delta, Gamma, Theta, Vega, Rho)
 * - Implied Volatility calculation (Newton-Raphson)
 * - Statistical functions (mean, std, percentile, etc.)
 */

#include <cmath>
#include <vector>
#include <algorithm>
#include <numeric>
#include <stdexcept>
#include <optional>

namespace mft {
namespace utils {
namespace math {

// =============================================================================
// Constants
// =============================================================================

constexpr double PI = 3.14159265358979323846;
constexpr double SQRT_2PI = 2.5066282746310002;
constexpr double INV_SQRT_2PI = 0.3989422804014327;

// Trading days per year (for annualization)
constexpr double TRADING_DAYS_PER_YEAR = 252.0;

// =============================================================================
// Basic Math Functions
// =============================================================================

/**
 * @brief Standard normal cumulative distribution function (CDF)
 * Approximation using Abramowitz and Stegun formula 7.1.26
 */
inline double normalCdf(double x) {
    // Constants for approximation
    constexpr double a1 =  0.254829592;
    constexpr double a2 = -0.284496736;
    constexpr double a3 =  1.421413741;
    constexpr double a4 = -1.453152027;
    constexpr double a5 =  1.061405429;
    constexpr double p  =  0.3275911;
    
    int sign = (x >= 0) ? 1 : -1;
    x = std::abs(x) / std::sqrt(2.0);
    
    double t = 1.0 / (1.0 + p * x);
    double y = 1.0 - (((((a5 * t + a4) * t) + a3) * t + a2) * t + a1) * t * std::exp(-x * x);
    
    return 0.5 * (1.0 + sign * y);
}

/**
 * @brief Standard normal probability density function (PDF)
 */
inline double normalPdf(double x) {
    return INV_SQRT_2PI * std::exp(-0.5 * x * x);
}

/**
 * @brief Clamp value between min and max
 */
template<typename T>
inline T clamp(T value, T min_val, T max_val) {
    return std::max(min_val, std::min(value, max_val));
}

/**
 * @brief Round to N decimal places
 */
inline double roundTo(double value, int decimals) {
    double factor = std::pow(10.0, decimals);
    return std::round(value * factor) / factor;
}

/**
 * @brief Round to nearest tick size
 */
inline double roundToTick(double price, double tick_size) {
    return std::round(price / tick_size) * tick_size;
}

// =============================================================================
// Option Type Enum
// =============================================================================

enum class OptionType {
    CALL,
    PUT
};

// =============================================================================
// Black-Scholes Option Pricing
// =============================================================================

/**
 * @brief Calculate d1 parameter for Black-Scholes
 * @param S Current stock price
 * @param K Strike price
 * @param T Time to expiry in years
 * @param r Risk-free interest rate (annualized)
 * @param sigma Volatility (annualized)
 */
inline double blackScholesD1(double S, double K, double T, double r, double sigma) {
    if (T <= 0 || sigma <= 0) return 0;
    return (std::log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * std::sqrt(T));
}

/**
 * @brief Calculate d2 parameter for Black-Scholes
 */
inline double blackScholesD2(double S, double K, double T, double r, double sigma) {
    return blackScholesD1(S, K, T, r, sigma) - sigma * std::sqrt(T);
}

/**
 * @brief Black-Scholes option price
 * @param type Option type (CALL or PUT)
 * @param S Current stock price (spot)
 * @param K Strike price
 * @param T Time to expiry in years
 * @param r Risk-free interest rate (annualized, e.g., 0.07 for 7%)
 * @param sigma Volatility (annualized, e.g., 0.20 for 20%)
 * @return Option price
 */
inline double blackScholesPrice(OptionType type, double S, double K, double T, 
                                double r, double sigma) {
    if (T <= 0) {
        // At expiry, return intrinsic value
        if (type == OptionType::CALL) {
            return std::max(S - K, 0.0);
        } else {
            return std::max(K - S, 0.0);
        }
    }
    
    double d1 = blackScholesD1(S, K, T, r, sigma);
    double d2 = blackScholesD2(S, K, T, r, sigma);
    
    if (type == OptionType::CALL) {
        return S * normalCdf(d1) - K * std::exp(-r * T) * normalCdf(d2);
    } else {
        return K * std::exp(-r * T) * normalCdf(-d2) - S * normalCdf(-d1);
    }
}

/**
 * @brief Overload with string option type ("CE" or "PE")
 */
inline double blackScholesPrice(const std::string& type_str, double S, double K, 
                                double T, double r, double sigma) {
    OptionType type = (type_str == "CE" || type_str == "CALL" || type_str == "C") 
                      ? OptionType::CALL : OptionType::PUT;
    return blackScholesPrice(type, S, K, T, r, sigma);
}

// =============================================================================
// Greeks Calculation
// =============================================================================

/**
 * @brief Calculate Delta - sensitivity to underlying price
 * @return Delta value (-1 to 1 for puts, 0 to 1 for calls)
 */
inline double delta(OptionType type, double S, double K, double T, double r, double sigma) {
    if (T <= 0) {
        if (type == OptionType::CALL) {
            return S > K ? 1.0 : 0.0;
        } else {
            return S < K ? -1.0 : 0.0;
        }
    }
    
    double d1 = blackScholesD1(S, K, T, r, sigma);
    
    if (type == OptionType::CALL) {
        return normalCdf(d1);
    } else {
        return normalCdf(d1) - 1.0;
    }
}

/**
 * @brief Calculate Gamma - sensitivity of delta to underlying price
 * Same for both calls and puts
 */
inline double gamma(double S, double K, double T, double r, double sigma) {
    if (T <= 0 || sigma <= 0) return 0;
    
    double d1 = blackScholesD1(S, K, T, r, sigma);
    return normalPdf(d1) / (S * sigma * std::sqrt(T));
}

/**
 * @brief Calculate Theta - time decay (per day)
 * @return Theta value (negative for long options)
 */
inline double theta(OptionType type, double S, double K, double T, double r, double sigma) {
    if (T <= 0) return 0;
    
    double d1 = blackScholesD1(S, K, T, r, sigma);
    double d2 = blackScholesD2(S, K, T, r, sigma);
    
    double first_term = -(S * normalPdf(d1) * sigma) / (2 * std::sqrt(T));
    
    if (type == OptionType::CALL) {
        double second_term = -r * K * std::exp(-r * T) * normalCdf(d2);
        return (first_term + second_term) / TRADING_DAYS_PER_YEAR;  // Per day
    } else {
        double second_term = r * K * std::exp(-r * T) * normalCdf(-d2);
        return (first_term + second_term) / TRADING_DAYS_PER_YEAR;  // Per day
    }
}

/**
 * @brief Calculate Vega - sensitivity to volatility
 * Same for both calls and puts
 * @return Vega value (per 1% change in volatility)
 */
inline double vega(double S, double K, double T, double r, double sigma) {
    if (T <= 0) return 0;
    
    double d1 = blackScholesD1(S, K, T, r, sigma);
    return S * normalPdf(d1) * std::sqrt(T) / 100.0;  // Per 1% vol change
}

/**
 * @brief Calculate Rho - sensitivity to interest rate
 * @return Rho value (per 1% change in rate)
 */
inline double rho(OptionType type, double S, double K, double T, double r, double sigma) {
    if (T <= 0) return 0;
    
    double d2 = blackScholesD2(S, K, T, r, sigma);
    
    if (type == OptionType::CALL) {
        return K * T * std::exp(-r * T) * normalCdf(d2) / 100.0;
    } else {
        return -K * T * std::exp(-r * T) * normalCdf(-d2) / 100.0;
    }
}

/**
 * @brief Calculate all Greeks at once
 */
struct Greeks {
    double delta{0};
    double gamma{0};
    double theta{0};
    double vega{0};
    double rho{0};
};

inline Greeks calculateGreeks(OptionType type, double S, double K, double T, 
                              double r, double sigma) {
    Greeks g;
    g.delta = delta(type, S, K, T, r, sigma);
    g.gamma = gamma(S, K, T, r, sigma);
    g.theta = theta(type, S, K, T, r, sigma);
    g.vega = vega(S, K, T, r, sigma);
    g.rho = rho(type, S, K, T, r, sigma);
    return g;
}

// =============================================================================
// Implied Volatility Calculation
// =============================================================================

/**
 * @brief Calculate Implied Volatility using Newton-Raphson method
 * @param type Option type
 * @param market_price Observed market price
 * @param S Spot price
 * @param K Strike price
 * @param T Time to expiry in years
 * @param r Risk-free rate
 * @param initial_guess Initial IV guess (default 0.30 = 30%)
 * @param tolerance Convergence tolerance
 * @param max_iterations Maximum iterations
 * @return Optional IV (nullopt if doesn't converge)
 */
inline std::optional<double> impliedVolatility(
    OptionType type, 
    double market_price, 
    double S, double K, double T, double r,
    double initial_guess = 0.30,
    double tolerance = 1e-6,
    int max_iterations = 100) 
{
    // Handle edge cases
    if (T <= 0) return std::nullopt;
    
    // Check if price is within valid bounds
    double intrinsic = (type == OptionType::CALL) 
                       ? std::max(S - K * std::exp(-r * T), 0.0)
                       : std::max(K * std::exp(-r * T) - S, 0.0);
    
    if (market_price < intrinsic - tolerance) {
        return std::nullopt;  // Price below intrinsic value
    }
    
    // Newton-Raphson iteration
    double sigma = initial_guess;
    
    for (int i = 0; i < max_iterations; ++i) {
        double price = blackScholesPrice(type, S, K, T, r, sigma);
        double diff = market_price - price;
        
        if (std::abs(diff) < tolerance) {
            return sigma;
        }
        
        // Vega for Newton-Raphson step (not scaled)
        double d1 = blackScholesD1(S, K, T, r, sigma);
        double vega_raw = S * normalPdf(d1) * std::sqrt(T);
        
        if (vega_raw < 1e-10) {
            // Vega too small, can't continue
            return std::nullopt;
        }
        
        sigma = sigma + diff / vega_raw;
        
        // Keep sigma in reasonable bounds
        sigma = clamp(sigma, 0.001, 5.0);
    }
    
    return std::nullopt;  // Didn't converge
}

/**
 * @brief Calculate IV with Brent's method (more robust)
 * Falls back to Newton-Raphson
 */
inline std::optional<double> impliedVolatilityBrent(
    OptionType type,
    double market_price,
    double S, double K, double T, double r,
    double tolerance = 1e-6,
    int max_iterations = 100)
{
    // Try Newton-Raphson first (faster)
    auto result = impliedVolatility(type, market_price, S, K, T, r, 0.30, tolerance, max_iterations);
    if (result) return result;
    
    // Try with different initial guesses
    for (double guess : {0.15, 0.50, 0.80, 0.10, 1.0}) {
        result = impliedVolatility(type, market_price, S, K, T, r, guess, tolerance, max_iterations);
        if (result) return result;
    }
    
    return std::nullopt;
}

// =============================================================================
// Statistical Functions
// =============================================================================

/**
 * @brief Calculate mean of a vector
 */
template<typename T>
inline double mean(const std::vector<T>& data) {
    if (data.empty()) return 0.0;
    return std::accumulate(data.begin(), data.end(), 0.0) / data.size();
}

/**
 * @brief Calculate variance of a vector
 * @param sample If true, use N-1 denominator (sample variance)
 */
template<typename T>
inline double variance(const std::vector<T>& data, bool sample = true) {
    if (data.size() < 2) return 0.0;
    
    double m = mean(data);
    double sum_sq = 0.0;
    
    for (const auto& x : data) {
        double diff = x - m;
        sum_sq += diff * diff;
    }
    
    return sum_sq / (sample ? (data.size() - 1) : data.size());
}

/**
 * @brief Calculate standard deviation
 */
template<typename T>
inline double stddev(const std::vector<T>& data, bool sample = true) {
    return std::sqrt(variance(data, sample));
}

/**
 * @brief Calculate percentile of a vector
 * @param percentile Value between 0 and 100
 */
template<typename T>
inline double percentile(std::vector<T> data, double percentile) {
    if (data.empty()) return 0.0;
    if (percentile <= 0) return *std::min_element(data.begin(), data.end());
    if (percentile >= 100) return *std::max_element(data.begin(), data.end());
    
    std::sort(data.begin(), data.end());
    
    double index = (percentile / 100.0) * (data.size() - 1);
    size_t lower = static_cast<size_t>(std::floor(index));
    size_t upper = static_cast<size_t>(std::ceil(index));
    
    if (lower == upper) {
        return data[lower];
    }
    
    double weight = index - lower;
    return data[lower] * (1 - weight) + data[upper] * weight;
}

/**
 * @brief Calculate median
 */
template<typename T>
inline double median(const std::vector<T>& data) {
    return percentile(data, 50.0);
}

/**
 * @brief Calculate minimum value
 */
template<typename T>
inline T minimum(const std::vector<T>& data) {
    if (data.empty()) return T{};
    return *std::min_element(data.begin(), data.end());
}

/**
 * @brief Calculate maximum value
 */
template<typename T>
inline T maximum(const std::vector<T>& data) {
    if (data.empty()) return T{};
    return *std::max_element(data.begin(), data.end());
}

/**
 * @brief Calculate sum of vector elements
 */
template<typename T>
inline T sum(const std::vector<T>& data) {
    return std::accumulate(data.begin(), data.end(), T{});
}

/**
 * @brief Calculate exponential moving average
 * @param data Input data (oldest first)
 * @param alpha Smoothing factor (0-1)
 */
template<typename T>
inline std::vector<double> ema(const std::vector<T>& data, double alpha) {
    if (data.empty()) return {};
    
    std::vector<double> result;
    result.reserve(data.size());
    
    result.push_back(data[0]);
    for (size_t i = 1; i < data.size(); ++i) {
        result.push_back(alpha * data[i] + (1 - alpha) * result.back());
    }
    
    return result;
}

/**
 * @brief Calculate simple moving average
 * @param data Input data
 * @param period Window size
 */
template<typename T>
inline std::vector<double> sma(const std::vector<T>& data, size_t period) {
    if (data.size() < period) return {};
    
    std::vector<double> result;
    result.reserve(data.size() - period + 1);
    
    double sum = std::accumulate(data.begin(), data.begin() + period, 0.0);
    result.push_back(sum / period);
    
    for (size_t i = period; i < data.size(); ++i) {
        sum = sum - data[i - period] + data[i];
        result.push_back(sum / period);
    }
    
    return result;
}

/**
 * @brief Calculate returns from prices
 * @param prices Price series
 * @param log_returns If true, calculate log returns
 */
template<typename T>
inline std::vector<double> returns(const std::vector<T>& prices, bool log_returns = false) {
    if (prices.size() < 2) return {};
    
    std::vector<double> result;
    result.reserve(prices.size() - 1);
    
    for (size_t i = 1; i < prices.size(); ++i) {
        if (log_returns) {
            result.push_back(std::log(static_cast<double>(prices[i]) / prices[i - 1]));
        } else {
            result.push_back((static_cast<double>(prices[i]) - prices[i - 1]) / prices[i - 1]);
        }
    }
    
    return result;
}

/**
 * @brief Calculate realized volatility from returns
 * @param returns Return series
 * @param annualize If true, annualize the volatility
 */
inline double realizedVolatility(const std::vector<double>& returns, bool annualize = true) {
    double vol = stddev(returns);
    if (annualize) {
        vol *= std::sqrt(TRADING_DAYS_PER_YEAR);
    }
    return vol;
}

/**
 * @brief Calculate Sharpe ratio
 * @param returns Return series
 * @param risk_free_rate Annual risk-free rate
 */
inline double sharpeRatio(const std::vector<double>& returns, double risk_free_rate = 0.05) {
    if (returns.empty()) return 0.0;
    
    double mean_return = mean(returns);
    double std_return = stddev(returns);
    
    if (std_return == 0) return 0.0;
    
    // Annualize
    double ann_return = mean_return * TRADING_DAYS_PER_YEAR;
    double ann_std = std_return * std::sqrt(TRADING_DAYS_PER_YEAR);
    
    return (ann_return - risk_free_rate) / ann_std;
}

/**
 * @brief Calculate maximum drawdown
 * @param equity Equity curve
 * @return Maximum drawdown as a fraction (0-1)
 */
template<typename T>
inline double maxDrawdown(const std::vector<T>& equity) {
    if (equity.empty()) return 0.0;
    
    double max_dd = 0.0;
    double peak = equity[0];
    
    for (const auto& value : equity) {
        if (value > peak) {
            peak = value;
        }
        double dd = (peak - value) / peak;
        max_dd = std::max(max_dd, dd);
    }
    
    return max_dd;
}

// =============================================================================
// Moneyness and Strike Selection
// =============================================================================

/**
 * @brief Calculate moneyness (S/K)
 */
inline double moneyness(double S, double K) {
    return S / K;
}

/**
 * @brief Calculate log moneyness
 */
inline double logMoneyness(double S, double K) {
    return std::log(S / K);
}

/**
 * @brief Find ATM strike given spot price and strike interval
 */
inline double findAtmStrike(double spot, double strike_interval) {
    return std::round(spot / strike_interval) * strike_interval;
}

/**
 * @brief Check if strike is ITM
 */
inline bool isItm(OptionType type, double spot, double strike) {
    if (type == OptionType::CALL) {
        return spot > strike;
    } else {
        return spot < strike;
    }
}

/**
 * @brief Check if strike is OTM
 */
inline bool isOtm(OptionType type, double spot, double strike) {
    return !isItm(type, spot, strike) && std::abs(spot - strike) > 0.01;
}

/**
 * @brief Check if strike is ATM (within tolerance)
 */
inline bool isAtm(double spot, double strike, double tolerance = 0.5) {
    return std::abs(spot - strike) / spot <= tolerance / 100.0;
}

} // namespace math
} // namespace utils
} // namespace mft

