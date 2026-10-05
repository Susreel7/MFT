// =============================================================================
// MFT Trading System - Virtual Portfolio Implementation
// =============================================================================

#include "virtual_portfolio.h"

#include <spdlog/spdlog.h>

#include <algorithm>
#include <numeric>
#include <cmath>
#include <iomanip>
#include <sstream>

namespace mft::testing {

// =============================================================================
// VirtualPortfolio Implementation
// =============================================================================

VirtualPortfolio::VirtualPortfolio(const PortfolioConfig& config)
    : config_(config)
    , cash_(config.initial_capital)
    , day_start_value_(config.initial_capital)
    , peak_value_(config.initial_capital) {}

VirtualPortfolio::~VirtualPortfolio() = default;

void VirtualPortfolio::add_trade(const VirtualTrade& trade) {
    VirtualTrade t = trade;
    t.trade_id = generate_trade_id();
    t.timestamp = std::chrono::system_clock::now();
    
    // Calculate fees
    double turnover = trade.quantity * trade.price;
    t.fees = calculate_fees(turnover, trade.side);
    
    // Update cash
    if (t.side == VirtualTrade::Side::BUY) {
        cash_ -= (turnover + t.fees);
    } else {
        cash_ += (turnover - t.fees);
    }
    
    // Update position
    {
        std::lock_guard lock(positions_mutex_);
        auto& pos = positions_[trade.instrument_token];
        
        if (pos.instrument_token == 0) {
            // New position
            pos.instrument_token = trade.instrument_token;
            pos.symbol = trade.symbol;
            pos.opened_at = t.timestamp;
        }
        
        int prev_qty = pos.quantity;
        double prev_avg = pos.average_price;
        
        if (t.side == VirtualTrade::Side::BUY) {
            if (pos.quantity >= 0) {
                // Adding to long or new long
                double total_cost = pos.quantity * pos.average_price + trade.quantity * trade.price;
                pos.quantity += trade.quantity;
                pos.average_price = total_cost / pos.quantity;
            } else {
                // Covering short
                int cover_qty = std::min(trade.quantity, -pos.quantity);
                double pnl = cover_qty * (pos.average_price - trade.price);
                t.pnl = pnl;
                t.is_closing = true;
                realized_pnl_ += pnl;
                
                pos.realized_pnl += pnl;
                pos.quantity += trade.quantity;
                
                if (pos.quantity > 0) {
                    pos.average_price = trade.price;
                }
            }
        } else {
            if (pos.quantity <= 0) {
                // Adding to short or new short
                double total_cost = std::abs(pos.quantity) * pos.average_price + trade.quantity * trade.price;
                pos.quantity -= trade.quantity;
                pos.average_price = total_cost / std::abs(pos.quantity);
            } else {
                // Closing long
                int close_qty = std::min(trade.quantity, pos.quantity);
                double pnl = close_qty * (trade.price - pos.average_price);
                t.pnl = pnl;
                t.is_closing = true;
                realized_pnl_ += pnl;
                
                pos.realized_pnl += pnl;
                pos.quantity -= trade.quantity;
                
                if (pos.quantity < 0) {
                    pos.average_price = trade.price;
                }
            }
        }
        
        pos.current_price = trade.price;
        pos.last_updated = t.timestamp;
        
        // Update unrealized P&L
        if (pos.quantity != 0) {
            pos.unrealized_pnl = pos.quantity * (pos.current_price - pos.average_price);
        } else {
            pos.unrealized_pnl = 0;
        }
        
        // Remove closed positions
        if (pos.quantity == 0) {
            positions_.erase(trade.instrument_token);
        }
    }
    
    // Store trade
    {
        std::lock_guard lock(trades_mutex_);
        trades_.push_back(t);
    }
    
    // Update peak value
    double current = total_value();
    peak_value_ = std::max(peak_value_, current);
    
    // Callback
    {
        std::lock_guard lock(callback_mutex_);
        if (update_callback_) {
            update_callback_(get_snapshot());
        }
    }
    
    spdlog::info("[Portfolio] Trade: {} {} {} @ {:.2f}, PnL: {:.2f}, Cash: {:.2f}",
                t.trade_id,
                t.side == VirtualTrade::Side::BUY ? "BUY" : "SELL",
                t.quantity,
                t.price,
                t.pnl,
                cash_);
}

void VirtualPortfolio::update_price(uint32_t instrument_token, double price) {
    std::lock_guard lock(positions_mutex_);
    
    auto it = positions_.find(instrument_token);
    if (it != positions_.end()) {
        auto& pos = it->second;
        pos.current_price = price;
        pos.last_updated = std::chrono::system_clock::now();
        pos.unrealized_pnl = pos.quantity * (price - pos.average_price);
    }
    
    // Update peak
    double current = total_value();
    peak_value_ = std::max(peak_value_, current);
}

void VirtualPortfolio::update_prices(const std::unordered_map<uint32_t, double>& prices) {
    std::lock_guard lock(positions_mutex_);
    
    for (const auto& [token, price] : prices) {
        auto it = positions_.find(token);
        if (it != positions_.end()) {
            auto& pos = it->second;
            pos.current_price = price;
            pos.last_updated = std::chrono::system_clock::now();
            pos.unrealized_pnl = pos.quantity * (price - pos.average_price);
        }
    }
    
    peak_value_ = std::max(peak_value_, total_value());
}

void VirtualPortfolio::close_position(uint32_t instrument_token, double price) {
    VirtualPosition pos;
    {
        std::lock_guard lock(positions_mutex_);
        auto it = positions_.find(instrument_token);
        if (it == positions_.end()) return;
        pos = it->second;
    }
    
    VirtualTrade trade;
    trade.instrument_token = instrument_token;
    trade.symbol = pos.symbol;
    trade.side = pos.quantity > 0 ? VirtualTrade::Side::SELL : VirtualTrade::Side::BUY;
    trade.quantity = std::abs(pos.quantity);
    trade.price = price;
    
    add_trade(trade);
}

VirtualPosition VirtualPortfolio::get_position(uint32_t instrument_token) const {
    std::lock_guard lock(positions_mutex_);
    auto it = positions_.find(instrument_token);
    if (it != positions_.end()) {
        return it->second;
    }
    return VirtualPosition{};
}

std::vector<VirtualPosition> VirtualPortfolio::get_positions() const {
    std::lock_guard lock(positions_mutex_);
    std::vector<VirtualPosition> result;
    result.reserve(positions_.size());
    for (const auto& [token, pos] : positions_) {
        result.push_back(pos);
    }
    return result;
}

std::vector<VirtualPosition> VirtualPortfolio::get_open_positions() const {
    std::lock_guard lock(positions_mutex_);
    std::vector<VirtualPosition> result;
    for (const auto& [token, pos] : positions_) {
        if (pos.quantity != 0) {
            result.push_back(pos);
        }
    }
    return result;
}

std::vector<VirtualTrade> VirtualPortfolio::get_trades() const {
    std::lock_guard lock(trades_mutex_);
    return trades_;
}

std::vector<VirtualTrade> VirtualPortfolio::get_trades(uint32_t instrument_token) const {
    std::lock_guard lock(trades_mutex_);
    std::vector<VirtualTrade> result;
    for (const auto& trade : trades_) {
        if (trade.instrument_token == instrument_token) {
            result.push_back(trade);
        }
    }
    return result;
}

PortfolioSnapshot VirtualPortfolio::get_snapshot() const {
    PortfolioSnapshot snap;
    snap.timestamp = std::chrono::system_clock::now();
    snap.cash = cash_;
    
    {
        std::lock_guard lock(positions_mutex_);
        for (const auto& [token, pos] : positions_) {
            snap.positions_value += pos.quantity * pos.current_price;
            snap.unrealized_pnl += pos.unrealized_pnl;
            if (pos.quantity != 0) {
                ++snap.num_positions;
            }
        }
    }
    
    snap.total_value = snap.cash + snap.positions_value;
    snap.realized_pnl = realized_pnl_;
    snap.total_pnl = snap.unrealized_pnl + snap.realized_pnl;
    
    snap.day_pnl = snap.total_value - day_start_value_;
    snap.day_pnl_percent = day_start_value_ > 0 
        ? (snap.day_pnl / day_start_value_) * 100 : 0;
    
    {
        std::lock_guard lock(trades_mutex_);
        snap.num_trades = static_cast<int>(trades_.size());
    }
    
    return snap;
}

double VirtualPortfolio::total_value() const {
    double value = cash_;
    
    std::lock_guard lock(positions_mutex_);
    for (const auto& [token, pos] : positions_) {
        value += pos.quantity * pos.current_price;
    }
    
    return value;
}

double VirtualPortfolio::unrealized_pnl() const {
    double pnl = 0;
    
    std::lock_guard lock(positions_mutex_);
    for (const auto& [token, pos] : positions_) {
        pnl += pos.unrealized_pnl;
    }
    
    return pnl;
}

double VirtualPortfolio::margin_used() const {
    if (!config_.use_margin) return 0;
    
    double margin = 0;
    
    std::lock_guard lock(positions_mutex_);
    for (const auto& [token, pos] : positions_) {
        margin += std::abs(pos.quantity * pos.current_price) * config_.margin_required;
    }
    
    return margin;
}

double VirtualPortfolio::margin_available() const {
    return cash_ - margin_used();
}

VirtualPortfolio::RiskMetrics VirtualPortfolio::calculate_risk() const {
    RiskMetrics metrics;
    
    std::lock_guard lock(positions_mutex_);
    for (const auto& [token, pos] : positions_) {
        metrics.portfolio_delta += pos.delta * pos.quantity;
        metrics.portfolio_gamma += pos.gamma * pos.quantity;
        metrics.portfolio_theta += pos.theta * pos.quantity;
        metrics.portfolio_vega += pos.vega * pos.quantity;
    }
    
    double current = total_value();
    if (peak_value_ > 0) {
        metrics.current_drawdown = (peak_value_ - current) / peak_value_;
        metrics.max_drawdown = metrics.current_drawdown;  // Simplified
    }
    
    return metrics;
}

void VirtualPortfolio::start_new_day() {
    day_start_value_ = total_value();
}

void VirtualPortfolio::on_update(PriceUpdateCallback callback) {
    std::lock_guard lock(callback_mutex_);
    update_callback_ = std::move(callback);
}

void VirtualPortfolio::reset() {
    std::lock_guard lock1(positions_mutex_);
    std::lock_guard lock2(trades_mutex_);
    
    positions_.clear();
    trades_.clear();
    snapshots_.clear();
    
    cash_ = config_.initial_capital;
    realized_pnl_ = 0;
    day_start_value_ = config_.initial_capital;
    peak_value_ = config_.initial_capital;
}

double VirtualPortfolio::calculate_fees(double turnover, VirtualTrade::Side side) const {
    // Brokerage
    double brokerage = std::max(config_.brokerage_per_trade, turnover * config_.brokerage_percent);
    
    // STT (only on sell for equity, both sides for F&O)
    double stt = turnover * config_.stt_percent;
    
    // GST on brokerage
    double gst = brokerage * config_.gst_percent;
    
    // Stamp duty (only on buy)
    double stamp = (side == VirtualTrade::Side::BUY) ? turnover * config_.stamp_duty_percent : 0;
    
    return brokerage + stt + gst + stamp;
}

std::string VirtualPortfolio::generate_trade_id() {
    uint64_t counter = ++trade_counter_;
    auto now = std::chrono::system_clock::now();
    auto time = std::chrono::duration_cast<std::chrono::milliseconds>(
        now.time_since_epoch()).count();
    
    std::stringstream ss;
    ss << "T" << time << std::setw(6) << std::setfill('0') << counter;
    return ss.str();
}

// =============================================================================
// PerformanceCalculator Implementation
// =============================================================================

PerformanceCalculator::Metrics PerformanceCalculator::calculate(
    const std::vector<VirtualTrade>& trades,
    const std::vector<PortfolioSnapshot>& snapshots,
    double initial_capital,
    double risk_free_rate) {
    
    Metrics m;
    
    if (trades.empty()) return m;
    
    // Separate winning and losing trades
    std::vector<double> wins, losses;
    for (const auto& trade : trades) {
        if (trade.is_closing) {
            if (trade.pnl > 0) {
                wins.push_back(trade.pnl);
                ++m.winning_trades;
            } else if (trade.pnl < 0) {
                losses.push_back(trade.pnl);
                ++m.losing_trades;
            }
        }
    }
    
    m.total_trades = static_cast<int>(trades.size());
    
    // Win rate
    int total_closing = m.winning_trades + m.losing_trades;
    m.win_rate = total_closing > 0 
        ? static_cast<double>(m.winning_trades) / total_closing : 0;
    
    // Average win/loss
    if (!wins.empty()) {
        m.avg_win = std::accumulate(wins.begin(), wins.end(), 0.0) / wins.size();
        m.largest_win = *std::max_element(wins.begin(), wins.end());
    }
    if (!losses.empty()) {
        m.avg_loss = std::accumulate(losses.begin(), losses.end(), 0.0) / losses.size();
        m.largest_loss = *std::min_element(losses.begin(), losses.end());
    }
    
    // Profit factor
    double gross_profit = std::accumulate(wins.begin(), wins.end(), 0.0);
    double gross_loss = std::abs(std::accumulate(losses.begin(), losses.end(), 0.0));
    m.profit_factor = gross_loss > 0 ? gross_profit / gross_loss : 0;
    
    // Returns from snapshots
    if (!snapshots.empty()) {
        double final_value = snapshots.back().total_value;
        m.total_return = final_value - initial_capital;
        m.total_return_percent = (m.total_return / initial_capital) * 100;
        
        // Build equity curve
        std::vector<double> equity;
        equity.reserve(snapshots.size());
        for (const auto& snap : snapshots) {
            equity.push_back(snap.total_value);
        }
        
        // Max drawdown
        m.max_drawdown = calculate_max_drawdown(equity);
        
        // Daily returns
        std::vector<double> returns;
        for (size_t i = 1; i < equity.size(); ++i) {
            if (equity[i-1] > 0) {
                returns.push_back((equity[i] - equity[i-1]) / equity[i-1]);
            }
        }
        
        if (!returns.empty()) {
            m.sharpe_ratio = calculate_sharpe(returns, risk_free_rate);
            m.sortino_ratio = calculate_sortino(returns, risk_free_rate);
        }
        
        // Calmar ratio
        if (m.max_drawdown > 0) {
            m.calmar_ratio = m.annualized_return / m.max_drawdown;
        }
    }
    
    return m;
}

double PerformanceCalculator::calculate_sharpe(
    const std::vector<double>& returns,
    double risk_free_rate) {
    
    if (returns.empty()) return 0;
    
    double mean = std::accumulate(returns.begin(), returns.end(), 0.0) / returns.size();
    
    double sq_sum = 0;
    for (double r : returns) {
        sq_sum += (r - mean) * (r - mean);
    }
    double std_dev = std::sqrt(sq_sum / returns.size());
    
    if (std_dev == 0) return 0;
    
    double daily_rf = risk_free_rate / 252;
    return (mean - daily_rf) / std_dev * std::sqrt(252);
}

double PerformanceCalculator::calculate_sortino(
    const std::vector<double>& returns,
    double risk_free_rate) {
    
    if (returns.empty()) return 0;
    
    double mean = std::accumulate(returns.begin(), returns.end(), 0.0) / returns.size();
    
    // Downside deviation
    double sq_sum = 0;
    int count = 0;
    for (double r : returns) {
        if (r < 0) {
            sq_sum += r * r;
            ++count;
        }
    }
    
    if (count == 0) return 0;
    
    double downside_dev = std::sqrt(sq_sum / count);
    if (downside_dev == 0) return 0;
    
    double daily_rf = risk_free_rate / 252;
    return (mean - daily_rf) / downside_dev * std::sqrt(252);
}

double PerformanceCalculator::calculate_max_drawdown(
    const std::vector<double>& equity_curve) {
    
    if (equity_curve.empty()) return 0;
    
    double max_dd = 0;
    double peak = equity_curve[0];
    
    for (double value : equity_curve) {
        if (value > peak) {
            peak = value;
        }
        double dd = (peak - value) / peak;
        max_dd = std::max(max_dd, dd);
    }
    
    return max_dd;
}

} // namespace mft::testing

