// =============================================================================
// MFT Trading System - Virtual Portfolio
// =============================================================================
// Track virtual positions and P&L for paper trading
// =============================================================================

#pragma once

#include <string>
#include <vector>
#include <memory>
#include <atomic>
#include <chrono>
#include <mutex>
#include <unordered_map>
#include <functional>

namespace mft::testing {

// =============================================================================
// Position
// =============================================================================

struct VirtualPosition {
    uint32_t instrument_token{0};
    std::string symbol;
    
    int quantity{0};           // Net quantity (+ = long, - = short)
    double average_price{0};   // Average entry price
    double current_price{0};   // Last market price
    
    // P&L
    double unrealized_pnl{0};
    double realized_pnl{0};
    
    // Greeks (for options)
    double delta{0};
    double gamma{0};
    double theta{0};
    double vega{0};
    
    // Timestamps
    std::chrono::system_clock::time_point opened_at;
    std::chrono::system_clock::time_point last_updated;
    
    double market_value() const { return quantity * current_price; }
    double cost_basis() const { return quantity * average_price; }
};

// =============================================================================
// Trade Record
// =============================================================================

struct VirtualTrade {
    std::string trade_id;
    std::string order_id;
    uint32_t instrument_token{0};
    std::string symbol;
    
    enum class Side { BUY, SELL } side{Side::BUY};
    int quantity{0};
    double price{0};
    double fees{0};
    
    std::chrono::system_clock::time_point timestamp;
    
    // P&L for closing trades
    double pnl{0};
    bool is_closing{false};
};

// =============================================================================
// Portfolio Snapshot
// =============================================================================

struct PortfolioSnapshot {
    std::chrono::system_clock::time_point timestamp;
    
    double total_value{0};
    double cash{0};
    double positions_value{0};
    
    double unrealized_pnl{0};
    double realized_pnl{0};
    double total_pnl{0};
    
    double day_pnl{0};
    double day_pnl_percent{0};
    
    int num_positions{0};
    int num_trades{0};
};

// =============================================================================
// Portfolio Configuration
// =============================================================================

struct PortfolioConfig {
    double initial_capital{1000000.0};  // Starting capital
    
    // Fees & costs
    double brokerage_per_trade{20.0};   // Flat brokerage
    double brokerage_percent{0.0003};   // 0.03% of turnover
    double stt_percent{0.001};          // Securities Transaction Tax
    double gst_percent{0.18};           // GST on brokerage
    double stamp_duty_percent{0.00015}; // Stamp duty
    
    // Margin
    double margin_required{0.20};       // 20% margin for F&O
    bool use_margin{true};
};

// =============================================================================
// Virtual Portfolio
// =============================================================================

class VirtualPortfolio {
public:
    using PriceUpdateCallback = std::function<void(const PortfolioSnapshot&)>;
    
    explicit VirtualPortfolio(const PortfolioConfig& config = PortfolioConfig{});
    ~VirtualPortfolio();
    
    // Non-copyable
    VirtualPortfolio(const VirtualPortfolio&) = delete;
    VirtualPortfolio& operator=(const VirtualPortfolio&) = delete;
    
    // =========================================================================
    // Position Management
    // =========================================================================
    
    // Add a trade (updates position)
    void add_trade(const VirtualTrade& trade);
    
    // Update price for mark-to-market
    void update_price(uint32_t instrument_token, double price);
    
    // Bulk price update
    void update_prices(const std::unordered_map<uint32_t, double>& prices);
    
    // Close position
    void close_position(uint32_t instrument_token, double price);
    
    // =========================================================================
    // Query
    // =========================================================================
    
    VirtualPosition get_position(uint32_t instrument_token) const;
    std::vector<VirtualPosition> get_positions() const;
    std::vector<VirtualPosition> get_open_positions() const;
    
    std::vector<VirtualTrade> get_trades() const;
    std::vector<VirtualTrade> get_trades(uint32_t instrument_token) const;
    
    PortfolioSnapshot get_snapshot() const;
    
    // =========================================================================
    // Metrics
    // =========================================================================
    
    double cash() const { return cash_; }
    double total_value() const;
    double unrealized_pnl() const;
    double realized_pnl() const { return realized_pnl_; }
    double total_pnl() const { return unrealized_pnl() + realized_pnl_; }
    
    double margin_used() const;
    double margin_available() const;
    
    // =========================================================================
    // Risk Metrics
    // =========================================================================
    
    struct RiskMetrics {
        double portfolio_delta{0};
        double portfolio_gamma{0};
        double portfolio_theta{0};
        double portfolio_vega{0};
        double var_95{0};              // Value at Risk 95%
        double max_drawdown{0};
        double current_drawdown{0};
    };
    
    RiskMetrics calculate_risk() const;
    
    // =========================================================================
    // Day Session
    // =========================================================================
    
    void start_new_day();
    double day_pnl() const { return total_value() - day_start_value_; }
    
    // =========================================================================
    // Callbacks
    // =========================================================================
    
    void on_update(PriceUpdateCallback callback);
    
    // =========================================================================
    // Reset
    // =========================================================================
    
    void reset();
    
private:
    double calculate_fees(double turnover, VirtualTrade::Side side) const;
    void update_snapshot();
    std::string generate_trade_id();
    
    PortfolioConfig config_;
    
    // State
    double cash_;
    double realized_pnl_{0};
    double day_start_value_{0};
    double peak_value_{0};
    
    // Positions
    std::unordered_map<uint32_t, VirtualPosition> positions_;
    mutable std::mutex positions_mutex_;
    
    // Trades
    std::vector<VirtualTrade> trades_;
    mutable std::mutex trades_mutex_;
    
    // Snapshots
    std::vector<PortfolioSnapshot> snapshots_;
    
    // Callback
    PriceUpdateCallback update_callback_;
    std::mutex callback_mutex_;
    
    std::atomic<uint64_t> trade_counter_{0};
};

// =============================================================================
// Performance Calculator
// =============================================================================

class PerformanceCalculator {
public:
    struct Metrics {
        // Returns
        double total_return{0};
        double total_return_percent{0};
        double annualized_return{0};
        
        // Risk-adjusted
        double sharpe_ratio{0};
        double sortino_ratio{0};
        double calmar_ratio{0};
        
        // Drawdown
        double max_drawdown{0};
        double max_drawdown_duration_days{0};
        double current_drawdown{0};
        
        // Win/Loss
        double win_rate{0};
        double profit_factor{0};
        double avg_win{0};
        double avg_loss{0};
        double largest_win{0};
        double largest_loss{0};
        
        // Activity
        int total_trades{0};
        int winning_trades{0};
        int losing_trades{0};
        double avg_trade_duration_hours{0};
    };
    
    static Metrics calculate(
        const std::vector<VirtualTrade>& trades,
        const std::vector<PortfolioSnapshot>& snapshots,
        double initial_capital,
        double risk_free_rate = 0.05
    );
    
    static double calculate_sharpe(
        const std::vector<double>& returns,
        double risk_free_rate = 0.05
    );
    
    static double calculate_sortino(
        const std::vector<double>& returns,
        double risk_free_rate = 0.05
    );
    
    static double calculate_max_drawdown(
        const std::vector<double>& equity_curve
    );
};

} // namespace mft::testing

