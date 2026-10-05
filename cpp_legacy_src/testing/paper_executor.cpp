// =============================================================================
// MFT Trading System - Paper Trading Executor Implementation
// =============================================================================

#include "paper_executor.h"

#include <spdlog/spdlog.h>

#include <algorithm>
#include <iomanip>
#include <sstream>

namespace mft::testing {

// =============================================================================
// PaperExecutor Implementation
// =============================================================================

PaperExecutor::PaperExecutor(const ExecutionConfig& config)
    : config_(config)
    , rng_(std::random_device{}()) {}

PaperExecutor::~PaperExecutor() = default;

std::string PaperExecutor::place_order(const PaperOrder& order) {
    // Generate order ID
    std::string order_id = generate_order_id();
    
    // Create order copy
    PaperOrder new_order = order;
    new_order.order_id = order_id;
    new_order.placed_at = std::chrono::system_clock::now();
    new_order.status = PaperOrderStatus::PENDING;
    
    // Validate
    if (new_order.quantity <= 0) {
        new_order.status = PaperOrderStatus::REJECTED;
        new_order.rejection_reason = "Invalid quantity";
        
        std::lock_guard lock(orders_mutex_);
        orders_[order_id] = new_order;
        ++stats_.orders_rejected;
        
        return order_id;
    }
    
    // Check trading hours
    if (config_.reject_outside_hours && !is_trading_hours()) {
        new_order.status = PaperOrderStatus::REJECTED;
        new_order.rejection_reason = "Market closed";
        
        std::lock_guard lock(orders_mutex_);
        orders_[order_id] = new_order;
        ++stats_.orders_rejected;
        
        return order_id;
    }
    
    // Random rejection
    std::uniform_real_distribution<double> dist(0, 1);
    if (dist(rng_) < config_.reject_probability) {
        new_order.status = PaperOrderStatus::REJECTED;
        new_order.rejection_reason = "Order rejected by exchange";
        
        std::lock_guard lock(orders_mutex_);
        orders_[order_id] = new_order;
        ++stats_.orders_rejected;
        
        return order_id;
    }
    
    // Store order
    {
        std::lock_guard lock(orders_mutex_);
        orders_[order_id] = new_order;
        pending_by_instrument_[new_order.instrument_token].push_back(order_id);
    }
    
    ++stats_.orders_placed;
    
    // Try immediate execution for market orders
    if (new_order.type == PaperOrderType::MARKET) {
        // Get current price
        double price = 0;
        double bid = 0, ask = 0;
        
        {
            std::lock_guard lock(prices_mutex_);
            auto it = prices_.find(new_order.instrument_token);
            if (it != prices_.end()) {
                std::tie(price, bid, ask) = it->second;
            }
        }
        
        if (price > 0) {
            std::lock_guard lock(orders_mutex_);
            process_order(orders_[order_id]);
        }
    }
    
    spdlog::debug("[Paper] Order placed: {} {} {} @ {}", 
                 order_id, 
                 new_order.side == PaperOrderSide::BUY ? "BUY" : "SELL",
                 new_order.quantity,
                 new_order.price);
    
    return order_id;
}

bool PaperExecutor::modify_order(const std::string& order_id, double new_price, int new_quantity) {
    std::lock_guard lock(orders_mutex_);
    
    auto it = orders_.find(order_id);
    if (it == orders_.end()) {
        return false;
    }
    
    auto& order = it->second;
    
    // Can only modify open orders
    if (order.status != PaperOrderStatus::OPEN && 
        order.status != PaperOrderStatus::PENDING) {
        return false;
    }
    
    if (new_price > 0) {
        order.price = new_price;
    }
    if (new_quantity > 0) {
        order.quantity = new_quantity;
    }
    
    return true;
}

bool PaperExecutor::cancel_order(const std::string& order_id) {
    std::lock_guard lock(orders_mutex_);
    
    auto it = orders_.find(order_id);
    if (it == orders_.end()) {
        return false;
    }
    
    auto& order = it->second;
    
    // Can only cancel open/pending orders
    if (order.status != PaperOrderStatus::OPEN && 
        order.status != PaperOrderStatus::PENDING &&
        order.status != PaperOrderStatus::PARTIAL) {
        return false;
    }
    
    order.status = PaperOrderStatus::CANCELLED;
    ++stats_.orders_cancelled;
    
    // Remove from pending
    auto& pending = pending_by_instrument_[order.instrument_token];
    pending.erase(
        std::remove(pending.begin(), pending.end(), order_id),
        pending.end()
    );
    
    return true;
}

void PaperExecutor::on_price_update(uint32_t instrument_token, double price, double bid, double ask) {
    // Update prices
    {
        std::lock_guard lock(prices_mutex_);
        prices_[instrument_token] = {price, bid, ask};
    }
    
    // Process pending orders
    std::vector<std::string> pending_orders;
    {
        std::lock_guard lock(orders_mutex_);
        auto it = pending_by_instrument_.find(instrument_token);
        if (it != pending_by_instrument_.end()) {
            pending_orders = it->second;
        }
    }
    
    for (const auto& order_id : pending_orders) {
        std::lock_guard lock(orders_mutex_);
        auto it = orders_.find(order_id);
        if (it != orders_.end()) {
            process_order(it->second);
        }
    }
}

void PaperExecutor::set_price_provider(PriceProvider provider) {
    price_provider_ = std::move(provider);
}

PaperOrder PaperExecutor::get_order(const std::string& order_id) const {
    std::lock_guard lock(orders_mutex_);
    auto it = orders_.find(order_id);
    if (it != orders_.end()) {
        return it->second;
    }
    return PaperOrder{};
}

std::vector<PaperOrder> PaperExecutor::get_orders() const {
    std::lock_guard lock(orders_mutex_);
    std::vector<PaperOrder> result;
    result.reserve(orders_.size());
    for (const auto& [id, order] : orders_) {
        result.push_back(order);
    }
    return result;
}

std::vector<PaperOrder> PaperExecutor::get_pending_orders() const {
    std::lock_guard lock(orders_mutex_);
    std::vector<PaperOrder> result;
    for (const auto& [id, order] : orders_) {
        if (order.status == PaperOrderStatus::PENDING || 
            order.status == PaperOrderStatus::OPEN ||
            order.status == PaperOrderStatus::PARTIAL) {
            result.push_back(order);
        }
    }
    return result;
}

std::vector<PaperOrder> PaperExecutor::get_filled_orders() const {
    std::lock_guard lock(orders_mutex_);
    std::vector<PaperOrder> result;
    for (const auto& [id, order] : orders_) {
        if (order.status == PaperOrderStatus::FILLED) {
            result.push_back(order);
        }
    }
    return result;
}

void PaperExecutor::on_fill(FillCallback callback) {
    std::lock_guard lock(callback_mutex_);
    fill_callback_ = std::move(callback);
}

void PaperExecutor::reset_stats() {
    stats_.orders_placed = 0;
    stats_.orders_filled = 0;
    stats_.orders_partial = 0;
    stats_.orders_cancelled = 0;
    stats_.orders_rejected = 0;
    stats_.total_slippage = 0;
    stats_.avg_fill_time_ms = 0;
}

void PaperExecutor::process_order(PaperOrder& order) {
    if (order.status == PaperOrderStatus::FILLED || 
        order.status == PaperOrderStatus::CANCELLED ||
        order.status == PaperOrderStatus::REJECTED) {
        return;
    }
    
    // Get current price
    double market_price = 0, bid = 0, ask = 0;
    {
        std::lock_guard lock(prices_mutex_);
        auto it = prices_.find(order.instrument_token);
        if (it != prices_.end()) {
            std::tie(market_price, bid, ask) = it->second;
        }
    }
    
    if (market_price <= 0) {
        return;  // No price available
    }
    
    FillSimulator sim(config_);
    FillSimulator::FillResult result;
    
    int remaining = order.quantity - order.filled_quantity;
    
    switch (order.type) {
        case PaperOrderType::MARKET:
            result = sim.simulate_market_fill(remaining, market_price, bid, ask, order.side);
            break;
            
        case PaperOrderType::LIMIT:
            result = sim.simulate_limit_fill(remaining, order.price, market_price, bid, ask, order.side);
            break;
            
        case PaperOrderType::STOP_LOSS:
        case PaperOrderType::STOP_LOSS_MARKET:
            // Check trigger
            if (order.side == PaperOrderSide::BUY && market_price >= order.trigger_price) {
                result = sim.simulate_market_fill(remaining, market_price, bid, ask, order.side);
            } else if (order.side == PaperOrderSide::SELL && market_price <= order.trigger_price) {
                result = sim.simulate_market_fill(remaining, market_price, bid, ask, order.side);
            }
            break;
    }
    
    if (result.filled && result.filled_qty > 0) {
        // Record fill
        order.fills.push_back({result.filled_qty, result.fill_price});
        order.filled_quantity += result.filled_qty;
        
        // Update average price
        double total_value = 0;
        int total_qty = 0;
        for (const auto& [qty, price] : order.fills) {
            total_value += qty * price;
            total_qty += qty;
        }
        order.average_price = total_value / total_qty;
        
        // Update status
        if (order.filled_quantity >= order.quantity) {
            order.status = PaperOrderStatus::FILLED;
            order.filled_at = std::chrono::system_clock::now();
            ++stats_.orders_filled;
            
            // Calculate slippage
            double expected = order.type == PaperOrderType::LIMIT ? order.price : market_price;
            double slippage = std::abs(order.average_price - expected) / expected * 10000;
            stats_.total_slippage = stats_.total_slippage.load() + slippage;
            
            // Fill time
            auto fill_time = std::chrono::duration_cast<std::chrono::milliseconds>(
                order.filled_at - order.placed_at).count();
            double avg = stats_.avg_fill_time_ms.load();
            uint64_t n = stats_.orders_filled.load();
            stats_.avg_fill_time_ms = (avg * (n - 1) + fill_time) / n;
            
            // Remove from pending
            auto& pending = pending_by_instrument_[order.instrument_token];
            pending.erase(
                std::remove(pending.begin(), pending.end(), order.order_id),
                pending.end()
            );
            
            spdlog::info("[Paper] Order filled: {} qty={} avg_price={:.2f}", 
                        order.order_id, order.filled_quantity, order.average_price);
        } else {
            order.status = PaperOrderStatus::PARTIAL;
            ++stats_.orders_partial;
        }
        
        // Callback
        {
            std::lock_guard lock(callback_mutex_);
            if (fill_callback_) {
                fill_callback_(order);
            }
        }
    } else {
        order.status = PaperOrderStatus::OPEN;
    }
}

double PaperExecutor::calculate_fill_price(const PaperOrder& order, double market_price) {
    FillSimulator sim(config_);
    double slippage = sim.calculate_slippage(order.quantity, order.side);
    
    if (order.side == PaperOrderSide::BUY) {
        return market_price * (1 + slippage);
    } else {
        return market_price * (1 - slippage);
    }
}

bool PaperExecutor::is_trading_hours() const {
    auto now = std::chrono::system_clock::now();
    auto time = std::chrono::system_clock::to_time_t(now);
    auto tm = *std::localtime(&time);
    
    int current_minutes = tm.tm_hour * 60 + tm.tm_min;
    int open_minutes = config_.market_open_hour * 60 + config_.market_open_minute;
    int close_minutes = config_.market_close_hour * 60 + config_.market_close_minute;
    
    return current_minutes >= open_minutes && current_minutes <= close_minutes;
}

std::string PaperExecutor::generate_order_id() {
    uint64_t counter = ++order_counter_;
    auto now = std::chrono::system_clock::now();
    auto time = std::chrono::duration_cast<std::chrono::milliseconds>(
        now.time_since_epoch()).count();
    
    std::stringstream ss;
    ss << "PAPER" << time << std::setw(6) << std::setfill('0') << counter;
    return ss.str();
}

// =============================================================================
// FillSimulator Implementation
// =============================================================================

FillSimulator::FillSimulator(const ExecutionConfig& config)
    : config_(config)
    , rng_(std::random_device{}()) {}

FillSimulator::FillResult FillSimulator::simulate_market_fill(
    int quantity,
    double market_price,
    double bid,
    double ask,
    PaperOrderSide side) {
    
    FillResult result;
    
    // Fill probability
    std::uniform_real_distribution<double> dist(0, 1);
    if (dist(rng_) > config_.fill_rate) {
        result.remaining_qty = quantity;
        return result;
    }
    
    // Partial fill probability
    int fill_qty = quantity;
    if (dist(rng_) < config_.partial_fill_prob) {
        std::uniform_int_distribution<int> qty_dist(1, quantity);
        fill_qty = qty_dist(rng_);
    }
    
    // Calculate fill price
    double base_price = (side == PaperOrderSide::BUY) ? ask : bid;
    if (base_price <= 0) {
        base_price = market_price;
    }
    
    double slippage = calculate_slippage(fill_qty, side);
    double fill_price = (side == PaperOrderSide::BUY) 
        ? base_price * (1 + slippage)
        : base_price * (1 - slippage);
    
    result.filled = true;
    result.filled_qty = fill_qty;
    result.fill_price = fill_price;
    result.remaining_qty = quantity - fill_qty;
    
    return result;
}

FillSimulator::FillResult FillSimulator::simulate_limit_fill(
    int quantity,
    double limit_price,
    double market_price,
    double bid,
    double ask,
    PaperOrderSide side) {
    
    FillResult result;
    
    // Check if limit can be filled
    bool can_fill = false;
    if (side == PaperOrderSide::BUY) {
        can_fill = (ask > 0 && ask <= limit_price) || market_price <= limit_price;
    } else {
        can_fill = (bid > 0 && bid >= limit_price) || market_price >= limit_price;
    }
    
    if (!can_fill) {
        result.remaining_qty = quantity;
        return result;
    }
    
    // Fill probability (higher for limit orders at favorable prices)
    std::uniform_real_distribution<double> dist(0, 1);
    double fill_prob = config_.fill_rate;
    
    // Better price = higher fill prob
    if (side == PaperOrderSide::BUY && limit_price > market_price) {
        fill_prob = std::min(1.0, fill_prob * 1.2);
    } else if (side == PaperOrderSide::SELL && limit_price < market_price) {
        fill_prob = std::min(1.0, fill_prob * 1.2);
    }
    
    if (dist(rng_) > fill_prob) {
        result.remaining_qty = quantity;
        return result;
    }
    
    // Partial fill
    int fill_qty = quantity;
    if (dist(rng_) < config_.partial_fill_prob) {
        std::uniform_int_distribution<int> qty_dist(1, quantity);
        fill_qty = qty_dist(rng_);
    }
    
    // Fill at limit price (or better)
    double fill_price = limit_price;
    if (side == PaperOrderSide::BUY && market_price < limit_price) {
        fill_price = market_price;
    } else if (side == PaperOrderSide::SELL && market_price > limit_price) {
        fill_price = market_price;
    }
    
    result.filled = true;
    result.filled_qty = fill_qty;
    result.fill_price = fill_price;
    result.remaining_qty = quantity - fill_qty;
    
    return result;
}

double FillSimulator::calculate_slippage(int quantity, PaperOrderSide side) {
    // Base slippage
    std::normal_distribution<double> dist(config_.slippage_mean_bps, config_.slippage_std_bps);
    double slippage_bps = dist(rng_);
    
    // Market impact for large orders
    if (quantity > config_.market_impact_threshold) {
        double excess = quantity - config_.market_impact_threshold;
        slippage_bps += excess * config_.market_impact_factor * 10000;
    }
    
    // Clamp
    slippage_bps = std::clamp(slippage_bps, 0.0, config_.max_slippage_bps);
    
    return slippage_bps / 10000.0;
}

} // namespace mft::testing

