// =============================================================================
// MFT Trading System - Execution Algorithms Implementation
// =============================================================================

#include "execution_algo.h"

#include <random>
#include <sstream>
#include <iomanip>
#include <algorithm>

namespace mft {
namespace oms {

// =============================================================================
// Aggressive Algorithm Implementation
// =============================================================================

double AggressiveAlgorithm::calculate_initial_price(
    const ExecutionRequest& request,
    const MarketSnapshot& market) {
    
    if (!market.is_valid()) {
        return request.target_price;
    }
    
    // For aggressive execution, hit the best available price immediately
    if (request.side == broker::TransactionType::BUY) {
        // Buy: Hit the ask (lift the offer)
        return round_to_tick(market.ask_price, market.tick_size);
    } else {
        // Sell: Hit the bid
        return round_to_tick(market.bid_price, market.tick_size);
    }
}

bool AggressiveAlgorithm::should_improve_price(
    const ExecutionRequest& /*request*/,
    const ManagedOrder& order,
    const MarketSnapshot& market,
    int64_t /*elapsed_ms*/) {
    
    // Aggressive always tries to improve if not filled quickly
    return order.is_pending() && market.is_valid();
}

double AggressiveAlgorithm::calculate_improved_price(
    const ExecutionRequest& request,
    const ManagedOrder& order,
    const MarketSnapshot& market) {
    
    // Improve by crossing deeper into the spread
    double tick = market.tick_size > 0 ? market.tick_size : 0.05;
    
    if (request.side == broker::TransactionType::BUY) {
        // Pay more (cross the spread further)
        return round_to_tick(order.price + tick * 2, tick);
    } else {
        // Accept less (cross the spread further)
        return round_to_tick(order.price - tick * 2, tick);
    }
}

bool AggressiveAlgorithm::should_cross_spread(
    const ExecutionRequest& /*request*/,
    const ManagedOrder& /*order*/,
    const MarketSnapshot& market,
    int64_t /*elapsed_ms*/) {
    
    // Always willing to cross spread if configured
    if (!config_.cross_spread) {
        return false;
    }
    
    // Check if spread is within acceptable range
    int spread_ticks = ticks_between(market.ask_price, market.bid_price, market.tick_size);
    return spread_ticks <= config_.max_spread_ticks;
}

bool AggressiveAlgorithm::should_abort(
    const ExecutionRequest& request,
    const ManagedOrder& /*order*/,
    const MarketSnapshot& /*market*/,
    double current_slippage) {
    
    // Aggressive is more tolerant of slippage but still has limits
    double max_slippage = request.max_slippage_pct * request.target_price;
    return current_slippage > max_slippage * 1.5;  // 50% more tolerance
}

// =============================================================================
// Passive Algorithm Implementation
// =============================================================================

double PassiveAlgorithm::calculate_initial_price(
    const ExecutionRequest& request,
    const MarketSnapshot& market) {
    
    if (!market.is_valid()) {
        return request.target_price;
    }
    
    double initial_price;
    
    if (config_.post_at_mid) {
        // Post at mid-price
        initial_price = market.mid_price();
    } else {
        // Post on our side of the book (join the queue)
        if (request.side == broker::TransactionType::BUY) {
            initial_price = market.bid_price;
        } else {
            initial_price = market.ask_price;
        }
    }
    
    return round_to_tick(initial_price, market.tick_size);
}

bool PassiveAlgorithm::should_improve_price(
    const ExecutionRequest& /*request*/,
    const ManagedOrder& order,
    const MarketSnapshot& market,
    int64_t elapsed_ms) {
    
    // Wait for configured time before improving
    if (elapsed_ms < config_.wait_seconds * 1000) {
        return false;
    }
    
    // Check if we've exceeded max improvements
    if (improvement_count_ >= config_.max_improvements) {
        return false;
    }
    
    // Only improve if order is still pending
    return order.is_pending() && market.is_valid();
}

double PassiveAlgorithm::calculate_improved_price(
    const ExecutionRequest& request,
    const ManagedOrder& order,
    const MarketSnapshot& market) {
    
    double tick = market.tick_size > 0 ? market.tick_size : 0.05;
    double improvement = tick * config_.improvement_ticks;
    
    double new_price;
    if (request.side == broker::TransactionType::BUY) {
        // Raise bid
        new_price = order.price + improvement;
        // But don't cross the spread yet
        new_price = std::min(new_price, market.ask_price - tick);
    } else {
        // Lower ask
        new_price = order.price - improvement;
        // But don't cross the spread yet
        new_price = std::max(new_price, market.bid_price + tick);
    }
    
    improvement_count_++;
    return round_to_tick(new_price, tick);
}

bool PassiveAlgorithm::should_cross_spread(
    const ExecutionRequest& request,
    const ManagedOrder& order,
    const MarketSnapshot& market,
    int64_t elapsed_ms) {
    
    // Check if price has moved away too much (cancel signal)
    if (request.target_price > 0) {
        double price_move = std::abs(market.mid_price() - request.target_price) / request.target_price;
        if (price_move > config_.price_move_threshold) {
            LOG_ORDER_DEBUG("Price moved {:.2f}% away, considering abort", price_move * 100);
            return false;  // Don't cross, should abort instead
        }
    }
    
    // Only cross if we've exhausted improvements and time
    int total_wait_ms = config_.wait_seconds * 1000 * (config_.max_improvements + 1);
    return elapsed_ms > total_wait_ms && order.is_pending();
}

bool PassiveAlgorithm::should_abort(
    const ExecutionRequest& request,
    const ManagedOrder& /*order*/,
    const MarketSnapshot& market,
    double current_slippage) {
    
    // Abort if price moved away too much
    if (request.target_price > 0) {
        double price_move = std::abs(market.mid_price() - request.target_price) / request.target_price;
        if (price_move > config_.price_move_threshold) {
            return true;
        }
    }
    
    // Abort if slippage exceeds max
    double max_slippage = request.max_slippage_pct * request.target_price;
    return current_slippage > max_slippage;
}

// =============================================================================
// Smart Algorithm Implementation
// =============================================================================

double SmartAlgorithm::calculate_initial_price(
    const ExecutionRequest& request,
    const MarketSnapshot& market) {
    
    // Start with passive approach for normal urgency
    if (request.urgency == ExecutionUrgency::EMERGENCY ||
        request.urgency == ExecutionUrgency::HIGH) {
        aggressive_mode_ = true;
        return aggressive_algo_.calculate_initial_price(request, market);
    }
    
    // Check market conditions
    if (market.is_valid() && market.spread_bps() > config_.smart.spread_threshold_bps) {
        // Wide spread - go aggressive to get filled
        aggressive_mode_ = true;
        return aggressive_algo_.calculate_initial_price(request, market);
    }
    
    // Default: start passive
    aggressive_mode_ = false;
    return passive_algo_.calculate_initial_price(request, market);
}

bool SmartAlgorithm::should_improve_price(
    const ExecutionRequest& request,
    const ManagedOrder& order,
    const MarketSnapshot& market,
    int64_t elapsed_ms) {
    
    // Check if we should switch to aggressive
    if (!aggressive_mode_ && should_turn_aggressive(request, order, market, elapsed_ms)) {
        aggressive_mode_ = true;
        LOG_ORDER("Smart algo switching to AGGRESSIVE mode");
    }
    
    if (aggressive_mode_) {
        return aggressive_algo_.should_improve_price(request, order, market, elapsed_ms);
    }
    return passive_algo_.should_improve_price(request, order, market, elapsed_ms);
}

double SmartAlgorithm::calculate_improved_price(
    const ExecutionRequest& request,
    const ManagedOrder& order,
    const MarketSnapshot& market) {
    
    if (aggressive_mode_) {
        return aggressive_algo_.calculate_improved_price(request, order, market);
    }
    return passive_algo_.calculate_improved_price(request, order, market);
}

bool SmartAlgorithm::should_cross_spread(
    const ExecutionRequest& request,
    const ManagedOrder& order,
    const MarketSnapshot& market,
    int64_t elapsed_ms) {
    
    // Check if time is running out
    if (request.deadline_at > 0) {
        int64_t time_left_sec = (request.deadline_at - utils::nowNanos()) / 1'000'000'000LL;
        if (time_left_sec < config_.smart.urgency_threshold_sec) {
            return true;
        }
    }
    
    if (aggressive_mode_) {
        return aggressive_algo_.should_cross_spread(request, order, market, elapsed_ms);
    }
    return passive_algo_.should_cross_spread(request, order, market, elapsed_ms);
}

bool SmartAlgorithm::should_abort(
    const ExecutionRequest& request,
    const ManagedOrder& order,
    const MarketSnapshot& market,
    double current_slippage) {
    
    if (aggressive_mode_) {
        return aggressive_algo_.should_abort(request, order, market, current_slippage);
    }
    return passive_algo_.should_abort(request, order, market, current_slippage);
}

bool SmartAlgorithm::should_turn_aggressive(
    const ExecutionRequest& request,
    const ManagedOrder& order,
    const MarketSnapshot& market,
    int64_t elapsed_ms) {
    
    // Already aggressive
    if (aggressive_mode_) return false;
    
    // Check time pressure
    if (request.deadline_at > 0) {
        int64_t time_left_sec = (request.deadline_at - utils::nowNanos()) / 1'000'000'000LL;
        if (time_left_sec < config_.smart.urgency_threshold_sec) {
            LOG_ORDER_DEBUG("Time pressure: {} seconds left", time_left_sec);
            return true;
        }
    }
    
    // Check if we've been waiting too long
    if (elapsed_ms > request.max_wait_seconds * 1000 / 2) {
        LOG_ORDER_DEBUG("Waited {}ms, turning aggressive", elapsed_ms);
        return true;
    }
    
    // Check if partial fills indicate liquidity issues
    if (config_.smart.adapt_to_fills && order.filled_quantity > 0 && order.pending_quantity > 0) {
        // Getting partial fills but not completing - liquidity issue
        double fill_rate = order.fill_rate();
        if (fill_rate > 0.3 && fill_rate < 0.8) {
            LOG_ORDER_DEBUG("Partial fill {:.1f}%, turning aggressive", fill_rate * 100);
            return true;
        }
    }
    
    // Check spread widening
    if (market.is_valid() && market.spread_bps() > config_.smart.spread_threshold_bps * 1.5) {
        LOG_ORDER_DEBUG("Spread widened to {:.1f} bps, turning aggressive", market.spread_bps());
        return true;
    }
    
    return false;
}

// =============================================================================
// Execution Engine Implementation
// =============================================================================

ExecutionEngine::ExecutionEngine(const ExecutionAlgoConfig& config)
    : config_(config) {
    LOG_INFO("ExecutionEngine created with slippage abort multiplier: {}x",
             config_.slippage.abort_multiplier);
}

ExecutionEngine::~ExecutionEngine() {
    stop();
}

void ExecutionEngine::start() {
    if (running_.exchange(true)) {
        LOG_WARN("ExecutionEngine already running");
        return;
    }
    
    LOG_INFO("Starting ExecutionEngine...");
    
    // Start monitoring thread
    monitor_thread_ = std::thread(&ExecutionEngine::execution_monitor_loop, this);
    
    // Register for order updates
    if (order_manager_) {
        order_manager_->set_order_fill_callback(
            [this](const ManagedOrder& order, uint32_t, double) {
                on_order_update(order);
            });
        order_manager_->set_order_completed_callback(
            [this](const ManagedOrder& order) {
                on_order_update(order);
            });
        order_manager_->set_order_rejected_callback(
            [this](const ManagedOrder& order) {
                on_order_update(order);
            });
        order_manager_->set_order_cancelled_callback(
            [this](const ManagedOrder& order) {
                on_order_update(order);
            });
    }
    
    LOG_INFO("ExecutionEngine started");
}

void ExecutionEngine::stop() {
    if (!running_.exchange(false)) {
        return;
    }
    
    LOG_INFO("Stopping ExecutionEngine...");
    
    monitor_cv_.notify_all();
    
    if (monitor_thread_.joinable()) {
        monitor_thread_.join();
    }
    
    LOG_INFO("ExecutionEngine stopped");
}

void ExecutionEngine::set_order_manager(std::shared_ptr<OrderManager> manager) {
    order_manager_ = std::move(manager);
}

void ExecutionEngine::set_market_data_provider(std::shared_ptr<IMarketDataProvider> provider) {
    market_data_ = std::move(provider);
}

// =============================================================================
// Execution Methods
// =============================================================================

std::string ExecutionEngine::execute(const ExecutionRequest& request) {
    ExecutionRequest req = request;
    if (req.request_id.empty()) {
        req.request_id = generate_request_id();
    }
    if (req.created_at == 0) {
        req.created_at = utils::nowNanos();
    }
    if (req.deadline_at == 0 && req.max_wait_seconds > 0) {
        req.deadline_at = req.created_at + 
            static_cast<int64_t>(req.max_wait_seconds) * 1'000'000'000LL;
    }
    
    // Initialize result
    ExecutionResult result;
    result.request_id = req.request_id;
    result.state = ExecutionState::PENDING;
    result.started_at = utils::nowNanos();
    result.target_price = req.target_price;
    
    {
        std::lock_guard lock(executions_mutex_);
        executions_[req.request_id] = result;
        requests_[req.request_id] = req;
    }
    
    stats_.total_executions++;
    
    // Track by algorithm type
    switch (req.algo) {
        case ExecutionAlgoType::AGGRESSIVE: stats_.aggressive_count++; break;
        case ExecutionAlgoType::PASSIVE: stats_.passive_count++; break;
        case ExecutionAlgoType::SMART: stats_.smart_count++; break;
    }
    
    // Run execution in background
    std::thread([this, req]() {
        run_execution(req);
    }).detach();
    
    return req.request_id;
}

std::string ExecutionEngine::execute_async(const ExecutionRequest& request,
                                            ExecutionCallback callback) {
    std::string request_id = request.request_id.empty() 
        ? generate_request_id() 
        : request.request_id;
    
    {
        std::lock_guard lock(executions_mutex_);
        callbacks_[request_id] = std::move(callback);
    }
    
    ExecutionRequest req = request;
    req.request_id = request_id;
    
    return execute(req);
}

std::optional<ExecutionResult> ExecutionEngine::get_result(const std::string& request_id) const {
    std::lock_guard lock(executions_mutex_);
    auto it = executions_.find(request_id);
    if (it != executions_.end()) {
        return it->second;
    }
    return std::nullopt;
}

bool ExecutionEngine::cancel_execution(const std::string& request_id,
                                        const std::string& reason) {
    std::lock_guard lock(executions_mutex_);
    
    auto it = executions_.find(request_id);
    if (it == executions_.end()) {
        return false;
    }
    
    if (it->second.is_complete()) {
        return false;
    }
    
    // Cancel underlying order if exists
    if (!it->second.order_id.empty() && order_manager_) {
        order_manager_->cancel_order(it->second.order_id, reason);
    }
    
    update_state(request_id, ExecutionState::CANCELLED, reason);
    
    return true;
}

// =============================================================================
// Slippage Estimation
// =============================================================================

SlippageEstimate ExecutionEngine::estimate_slippage(
    const std::string& tradingsymbol,
    broker::TransactionType side,
    uint32_t quantity,
    double target_price) {
    
    SlippageEstimate estimate;
    estimate.method = "MODEL";
    estimate.confidence = 0.7;  // Default confidence
    
    // Get market data
    MarketSnapshot market;
    if (market_data_) {
        auto snapshot = market_data_->get_snapshot(tradingsymbol);
        if (snapshot) {
            market = *snapshot;
        }
    }
    
    double reference_price = target_price > 0 ? target_price : market.mid_price();
    if (reference_price <= 0) {
        estimate.expected_slippage = 0;
        estimate.confidence = 0.1;
        return estimate;
    }
    
    // Base slippage (from config)
    estimate.expected_slippage_pct = config_.slippage.base_estimate_bps / 10000.0;
    
    // Add spread cost
    if (market.is_valid()) {
        double spread_pct = market.spread() / reference_price;
        estimate.spread_cost = spread_pct * config_.slippage.spread_factor;
        estimate.expected_slippage_pct += estimate.spread_cost;
        estimate.confidence = 0.8;  // Higher confidence with market data
    }
    
    // Add market impact estimate
    if (market_data_ && market.instrument_token > 0) {
        double avg_volume = market_data_->get_average_volume(market.instrument_token);
        if (avg_volume > 0) {
            double order_volume = quantity;  // In lots
            double volume_pct = order_volume / avg_volume;
            estimate.market_impact = volume_pct * config_.slippage.volume_impact_factor;
            estimate.expected_slippage_pct += estimate.market_impact;
        }
    }
    
    // Convert to price terms
    estimate.expected_slippage = estimate.expected_slippage_pct * reference_price;
    
    // Calculate max acceptable slippage (abort threshold)
    estimate.max_acceptable_slippage = estimate.expected_slippage * config_.slippage.abort_multiplier;
    
    LOG_ORDER_DEBUG("Slippage estimate for {}: {:.4f}% ({:.2f}), max acceptable: {:.2f}",
                    tradingsymbol, estimate.expected_slippage_pct * 100,
                    estimate.expected_slippage, estimate.max_acceptable_slippage);
    
    return estimate;
}

void ExecutionEngine::record_slippage(const std::string& request_id,
                                       double actual_slippage,
                                       double expected_slippage) {
    // Record for statistics
    int64_t slippage_bps = static_cast<int64_t>(actual_slippage * 10000 * 100);  // Store as int
    
    stats_.total_slippage_bps += slippage_bps;
    
    int64_t cur_min = stats_.min_slippage_bps.load();
    while (slippage_bps < cur_min && 
           !stats_.min_slippage_bps.compare_exchange_weak(cur_min, slippage_bps));
    
    int64_t cur_max = stats_.max_slippage_bps.load();
    while (slippage_bps > cur_max && 
           !stats_.max_slippage_bps.compare_exchange_weak(cur_max, slippage_bps));
    
    LOG_ORDER_DEBUG("Recorded slippage for {}: actual={:.4f}%, expected={:.4f}%",
                    request_id, actual_slippage * 100, expected_slippage * 100);
}

// =============================================================================
// Configuration
// =============================================================================

void ExecutionEngine::update_config(const ExecutionAlgoConfig& config) {
    config_ = config;
    LOG_INFO("ExecutionEngine config updated");
}

// =============================================================================
// Internal Methods
// =============================================================================

std::string ExecutionEngine::generate_request_id() const {
    static std::random_device rd;
    static std::mt19937_64 gen(rd());
    static std::uniform_int_distribution<uint64_t> dis;
    
    uint64_t id = dis(gen);
    std::ostringstream oss;
    oss << "EXEC-" << std::hex << std::setfill('0') << std::setw(16) << id;
    return oss.str();
}

std::unique_ptr<ExecutionAlgorithm> ExecutionEngine::create_algorithm(ExecutionAlgoType type) {
    switch (type) {
        case ExecutionAlgoType::AGGRESSIVE:
            return std::make_unique<AggressiveAlgorithm>(config_.aggressive);
        case ExecutionAlgoType::PASSIVE:
            return std::make_unique<PassiveAlgorithm>(config_.passive);
        case ExecutionAlgoType::SMART:
        default:
            return std::make_unique<SmartAlgorithm>(config_);
    }
}

void ExecutionEngine::run_execution(ExecutionRequest request) {
    LOG_ORDER("Starting execution {} for {} {} {}",
              request.request_id,
              broker::to_string(request.side),
              request.quantity,
              request.tradingsymbol);
    
    // Get market snapshot
    MarketSnapshot market;
    if (market_data_) {
        auto snapshot = market_data_->get_snapshot(request.tradingsymbol);
        if (snapshot) {
            market = *snapshot;
        }
    }
    
    // Estimate slippage
    update_state(request.request_id, ExecutionState::ESTIMATING_SLIPPAGE);
    
    double target_price = request.target_price > 0 ? request.target_price : market.mid_price();
    auto slippage_estimate = estimate_slippage(
        request.tradingsymbol, request.side, request.quantity, target_price);
    
    {
        std::lock_guard lock(executions_mutex_);
        executions_[request.request_id].pre_trade_estimate = slippage_estimate;
        executions_[request.request_id].target_price = target_price;
    }
    
    // Create algorithm
    auto algo = create_algorithm(request.algo);
    
    // Calculate initial price
    double initial_price = algo->calculate_initial_price(request, market);
    
    // Check order manager
    if (!order_manager_) {
        update_state(request.request_id, ExecutionState::FAILED, "No order manager");
        stats_.failed_executions++;
        return;
    }
    
    // Create and submit order
    update_state(request.request_id, ExecutionState::PLACING_ORDER);
    
    broker::OrderParams params;
    params.tradingsymbol = request.tradingsymbol;
    params.exchange = request.exchange;
    params.transaction_type = request.side;
    params.order_type = broker::OrderType::LIMIT;
    params.product = broker::ProductType::NRML;
    params.quantity = request.quantity;
    params.price = initial_price;
    params.tag = request.strategy_tag;
    
    std::string order_id = order_manager_->create_order(params, request.strategy_tag);
    if (order_id.empty()) {
        update_state(request.request_id, ExecutionState::FAILED, "Failed to create order");
        stats_.failed_executions++;
        return;
    }
    
    // Link order to execution
    {
        std::lock_guard lock(executions_mutex_);
        executions_[request.request_id].order_id = order_id;
        executions_[request.request_id].algo_used = request.algo;
        order_to_request_[order_id] = request.request_id;
    }
    
    // Submit order
    if (!order_manager_->submit_order(order_id)) {
        update_state(request.request_id, ExecutionState::FAILED, "Failed to submit order");
        stats_.failed_executions++;
        return;
    }
    
    update_state(request.request_id, ExecutionState::WAITING_FOR_FILL);
    
    // Monitor and manage execution
    auto start_time = utils::steadyNow();
    int improvements = 0;
    int modifications = 0;
    
    while (running_.load()) {
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
        
        // Get current order state
        auto order_opt = order_manager_->get_order(order_id);
        if (!order_opt) {
            break;
        }
        const auto& order = *order_opt;
        
        // Check if complete
        if (order.is_terminal()) {
            break;
        }
        
        int64_t elapsed_ms = static_cast<int64_t>(utils::elapsedMillis(start_time));
        
        // Update market snapshot
        if (market_data_) {
            auto snapshot = market_data_->get_snapshot(request.tradingsymbol);
            if (snapshot) {
                market = *snapshot;
            }
        }
        
        // Calculate current slippage
        double current_slippage = calculate_slippage(request.side, target_price, order.price);
        
        // Check if should abort
        if (algo->should_abort(request, order, market, current_slippage)) {
            LOG_ORDER("Aborting execution {} due to slippage: {:.2f}",
                      request.request_id, current_slippage);
            order_manager_->cancel_order(order_id, "Slippage exceeded");
            update_state(request.request_id, ExecutionState::ABORTED, "Slippage exceeded threshold");
            stats_.aborted_slippage++;
            return;
        }
        
        // Check if should cross spread
        if (algo->should_cross_spread(request, order, market, elapsed_ms)) {
            update_state(request.request_id, ExecutionState::CROSSING_SPREAD);
            
            double aggressive_price;
            if (request.side == broker::TransactionType::BUY) {
                aggressive_price = market.ask_price;
            } else {
                aggressive_price = market.bid_price;
            }
            
            if (order_manager_->modify_order_price(order_id, aggressive_price)) {
                modifications++;
                LOG_ORDER("Crossed spread for {}: new price {:.2f}",
                          request.request_id, aggressive_price);
            }
        }
        // Check if should improve price
        else if (algo->should_improve_price(request, order, market, elapsed_ms)) {
            update_state(request.request_id, ExecutionState::IMPROVING_PRICE);
            
            double new_price = algo->calculate_improved_price(request, order, market);
            if (new_price != order.price && 
                order_manager_->modify_order_price(order_id, new_price)) {
                improvements++;
                modifications++;
                LOG_ORDER("Improved price for {}: {:.2f} -> {:.2f}",
                          request.request_id, order.price, new_price);
            }
        }
        
        // Check timeout
        if (elapsed_ms > request.max_wait_seconds * 1000) {
            LOG_ORDER("Execution {} timed out after {}ms", request.request_id, elapsed_ms);
            order_manager_->cancel_order(order_id, "Execution timeout");
            update_state(request.request_id, ExecutionState::ABORTED, "Timeout");
            stats_.aborted_timeout++;
            return;
        }
    }
    
    // Final state update happens in on_order_update
    {
        std::lock_guard lock(executions_mutex_);
        executions_[request.request_id].price_improvements = improvements;
        executions_[request.request_id].order_modifications = modifications;
        stats_.total_improvements += improvements;
        stats_.total_modifications += modifications;
    }
}

void ExecutionEngine::update_state(const std::string& request_id, ExecutionState state,
                                   const std::string& message) {
    std::lock_guard lock(executions_mutex_);
    
    auto it = executions_.find(request_id);
    if (it == executions_.end()) {
        return;
    }
    
    it->second.state = state;
    if (!message.empty()) {
        it->second.error_message = message;
    }
    
    LOG_ORDER_DEBUG("Execution {} state: {} ({})", request_id, to_string(state), message);
}

void ExecutionEngine::on_order_update(const ManagedOrder& order) {
    std::string request_id;
    ExecutionCallback callback;
    
    {
        std::lock_guard lock(executions_mutex_);
        
        auto it = order_to_request_.find(order.client_order_id);
        if (it == order_to_request_.end()) {
            return;
        }
        request_id = it->second;
        
        auto exec_it = executions_.find(request_id);
        if (exec_it == executions_.end()) {
            return;
        }
        
        auto& result = exec_it->second;
        auto& request = requests_[request_id];
        
        // Update result from order
        result.filled_quantity = order.filled_quantity;
        result.pending_quantity = order.pending_quantity;
        result.average_price = order.average_price;
        
        // Calculate actual slippage
        if (order.average_price > 0 && result.target_price > 0) {
            result.actual_slippage = calculate_slippage(
                request.side, result.target_price, order.average_price);
            result.actual_slippage_pct = result.actual_slippage / result.target_price;
            
            // Check if slippage exceeded
            result.slippage_exceeded = 
                result.actual_slippage > result.pre_trade_estimate.max_acceptable_slippage;
        }
        
        // Update state based on order status
        if (order.status == InternalOrderStatus::FILLED) {
            result.state = ExecutionState::FILLED;
            result.success = true;
            result.completed_at = utils::nowNanos();
            result.execution_time_ms = (result.completed_at - result.started_at) / 1'000'000;
            
            stats_.successful_executions++;
            stats_.full_fills++;
            
            // Update timing stats
            uint64_t exec_time_us = result.execution_time_ms * 1000;
            stats_.total_execution_time_us += exec_time_us;
            
            uint64_t cur_min = stats_.min_execution_time_us.load();
            while (exec_time_us < cur_min && 
                   !stats_.min_execution_time_us.compare_exchange_weak(cur_min, exec_time_us));
            
            uint64_t cur_max = stats_.max_execution_time_us.load();
            while (exec_time_us > cur_max && 
                   !stats_.max_execution_time_us.compare_exchange_weak(cur_max, exec_time_us));
            
            // Record slippage
            record_slippage(request_id, result.actual_slippage_pct,
                           result.pre_trade_estimate.expected_slippage_pct);
            
            LOG_ORDER("Execution {} FILLED: {} @ {:.2f} (slippage: {:.2f}%)",
                      request_id, result.filled_quantity, result.average_price,
                      result.actual_slippage_pct * 100);
            
        } else if (order.status == InternalOrderStatus::CANCELLED) {
            if (result.filled_quantity > 0) {
                result.state = ExecutionState::PARTIALLY_FILLED;
                stats_.partial_fills++;
            } else {
                result.state = ExecutionState::CANCELLED;
                stats_.no_fills++;
            }
            result.completed_at = utils::nowNanos();
            result.execution_time_ms = (result.completed_at - result.started_at) / 1'000'000;
            
        } else if (order.status == InternalOrderStatus::REJECTED) {
            result.state = ExecutionState::FAILED;
            result.error_message = order.rejection_reason;
            result.completed_at = utils::nowNanos();
            stats_.failed_executions++;
            
        } else if (order.status == InternalOrderStatus::PARTIAL_FILL) {
            result.state = ExecutionState::PARTIALLY_FILLED;
        }
        
        // Get callback if registered
        auto cb_it = callbacks_.find(request_id);
        if (cb_it != callbacks_.end() && result.is_complete()) {
            callback = cb_it->second;
            callbacks_.erase(cb_it);
        }
    }
    
    // Invoke callback outside lock
    if (callback) {
        auto result = get_result(request_id);
        if (result) {
            callback(*result);
        }
    }
}

void ExecutionEngine::execution_monitor_loop() {
    LOG_INFO("Execution monitor thread started");
    
    while (running_.load()) {
        {
            std::unique_lock lock(monitor_mutex_);
            monitor_cv_.wait_for(lock, std::chrono::seconds(1));
        }
        
        if (!running_.load()) break;
        
        // Monitor active executions (handled in run_execution)
    }
    
    LOG_INFO("Execution monitor thread stopped");
}

double ExecutionEngine::calculate_slippage(broker::TransactionType side,
                                            double target_price, double fill_price) {
    if (target_price <= 0) return 0;
    
    if (side == broker::TransactionType::BUY) {
        // Buying: slippage = paid more than target
        return fill_price - target_price;
    } else {
        // Selling: slippage = received less than target
        return target_price - fill_price;
    }
}

} // namespace oms
} // namespace mft

