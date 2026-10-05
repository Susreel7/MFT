// =============================================================================
// MFT Trading System - Order Lifecycle Manager Implementation
// =============================================================================

#include "order_manager.h"

#include <random>
#include <sstream>
#include <iomanip>
#include <algorithm>
#include <cmath>

namespace mft {
namespace oms {

// =============================================================================
// UUID Generator
// =============================================================================

std::string generate_uuid() {
    static std::random_device rd;
    static std::mt19937_64 gen(rd());
    static std::uniform_int_distribution<uint64_t> dis;
    
    uint64_t part1 = dis(gen);
    uint64_t part2 = dis(gen);
    
    std::ostringstream oss;
    oss << std::hex << std::setfill('0')
        << std::setw(8) << ((part1 >> 32) & 0xFFFFFFFF) << "-"
        << std::setw(4) << ((part1 >> 16) & 0xFFFF) << "-"
        << std::setw(4) << (0x4000 | ((part1) & 0x0FFF)) << "-"  // Version 4
        << std::setw(4) << (0x8000 | ((part2 >> 48) & 0x3FFF)) << "-"  // Variant
        << std::setw(12) << (part2 & 0xFFFFFFFFFFFF);
    
    return oss.str();
}

// =============================================================================
// OrderManager Implementation
// =============================================================================

OrderManager::OrderManager(const OrderManagerConfig& config)
    : config_(config) {
    LOG_INFO("OrderManager created with timeout={}s, partial_fill_threshold={}%",
             config_.order_timeout_seconds, config_.partial_fill_threshold * 100);
}

OrderManager::~OrderManager() {
    stop();
}

void OrderManager::start() {
    if (running_.exchange(true)) {
        LOG_WARN("OrderManager already running");
        return;
    }
    
    LOG_INFO("Starting OrderManager...");
    
    // Start timeout monitoring thread
    timeout_thread_ = std::thread(&OrderManager::timeout_monitor_loop, this);
    
    // Start database persistence thread if enabled
    if (config_.persist_to_db && db_client_) {
        db_thread_ = std::thread(&OrderManager::db_persistence_loop, this);
    }
    
    LOG_INFO("OrderManager started successfully");
}

void OrderManager::stop() {
    if (!running_.exchange(false)) {
        return;
    }
    
    LOG_INFO("Stopping OrderManager...");
    
    // Wake up threads
    timeout_cv_.notify_all();
    db_cv_.notify_all();
    
    // Join threads
    if (timeout_thread_.joinable()) {
        timeout_thread_.join();
    }
    if (db_thread_.joinable()) {
        db_thread_.join();
    }
    
    LOG_INFO("OrderManager stopped");
}

void OrderManager::set_instrument_lookup(std::shared_ptr<IInstrumentLookup> lookup) {
    instrument_lookup_ = std::move(lookup);
}

void OrderManager::set_order_executor(std::shared_ptr<IOrderExecutor> executor) {
    order_executor_ = std::move(executor);
}

void OrderManager::set_database_client(std::shared_ptr<database::IDatabaseClient> db) {
    db_client_ = std::move(db);
}

// =============================================================================
// Order Creation
// =============================================================================

std::string OrderManager::create_order(const broker::OrderParams& params,
                                       const std::string& strategy_tag) {
    // Validate first
    auto validation = validate_order(params);
    if (!validation) {
        LOG_ERROR("Order validation failed: {} - {}", 
                  to_string(validation.error), validation.message);
        stats_.validation_failures++;
        return "";
    }
    
    // Create managed order
    ManagedOrder order;
    order.client_order_id = generate_order_id();
    order.tradingsymbol = params.tradingsymbol;
    order.exchange = params.exchange;
    order.side = params.transaction_type;
    order.order_type = params.order_type;
    order.product = params.product;
    order.validity = params.validity;
    order.quantity = params.quantity;
    order.price = params.price;
    order.original_price = params.price;
    order.trigger_price = params.trigger_price;
    order.pending_quantity = params.quantity;
    order.strategy_tag = strategy_tag;
    order.user_tag = params.tag;
    order.created_at = utils::nowNanos();
    order.updated_at = order.created_at;
    
    // Set timeout
    order.timeout_at = order.created_at + 
        static_cast<int64_t>(config_.order_timeout_seconds) * 1'000'000'000LL;
    
    // Get instrument details if lookup available
    if (instrument_lookup_) {
        auto inst = instrument_lookup_->get_instrument(params.tradingsymbol);
        if (inst) {
            order.instrument_token = inst->instrument_token;
            order.instrument_type = inst->instrument_type;
            order.lot_size = inst->lot_size;
            order.tick_size = inst->tick_size;
        }
    }
    
    // Update status
    order.status = InternalOrderStatus::VALIDATED;
    order.validated_at = utils::nowNanos();
    
    // Store order
    {
        std::unique_lock lock(orders_mutex_);
        orders_[order.client_order_id] = order;
    }
    
    stats_.orders_created++;
    
    LOG_ORDER("Created order: {} {} {} {} @ {:.2f} (ID: {})",
              broker::to_string(order.side),
              order.quantity,
              order.tradingsymbol,
              broker::to_string(order.order_type),
              order.price,
              order.client_order_id);
    
    // Notify callback
    if (on_order_created_) {
        on_order_created_(order);
    }
    
    return order.client_order_id;
}

std::string OrderManager::create_spread_order(SpreadOrder spread) {
    if (spread.legs.empty()) {
        LOG_ERROR("Cannot create spread order with no legs");
        return "";
    }
    
    // Generate spread ID if not provided
    if (spread.spread_id.empty()) {
        spread.spread_id = generate_spread_id();
    }
    
    spread.created_at = utils::nowNanos();
    spread.updated_at = spread.created_at;
    spread.status = SpreadOrderStatus::PENDING;
    
    // Validate and setup leg sequencing
    // Hedge legs get sequence 0, primary legs get sequence 1
    for (auto& leg : spread.legs) {
        if (leg.leg_id.empty()) {
            leg.leg_id = generate_uuid();
        }
        
        if (config_.hedge_first) {
            leg.sequence = (leg.leg_type == LegType::HEDGE) ? 0 : 1;
        }
        
        // Validate each leg
        broker::OrderParams leg_params;
        leg_params.tradingsymbol = leg.tradingsymbol;
        leg_params.exchange = leg.exchange;
        leg_params.transaction_type = leg.side;
        leg_params.quantity = leg.quantity;
        leg_params.price = leg.target_price;
        leg_params.order_type = broker::OrderType::LIMIT;
        
        auto validation = validate_order(leg_params);
        if (!validation) {
            LOG_ERROR("Spread leg validation failed: {} - {} for {}",
                      to_string(validation.error), validation.message, leg.tradingsymbol);
            stats_.validation_failures++;
            return "";
        }
    }
    
    // Store spread order
    {
        std::unique_lock lock(spreads_mutex_);
        spread_orders_[spread.spread_id] = spread;
    }
    
    stats_.spreads_created++;
    
    LOG_ORDER("Created spread order: {} with {} legs (ID: {})",
              spread.strategy_name, spread.legs.size(), spread.spread_id);
    
    // Notify callback
    if (on_spread_status_) {
        on_spread_status_(spread);
    }
    
    return spread.spread_id;
}

// =============================================================================
// Order Validation
// =============================================================================

ValidationResult OrderManager::validate_order(const broker::OrderParams& params) const {
    // Validate instrument
    auto inst_result = validate_instrument(params.tradingsymbol);
    if (!inst_result) {
        return inst_result;
    }
    
    // Validate quantity
    auto qty_result = validate_quantity(params.tradingsymbol, params.quantity);
    if (!qty_result) {
        return qty_result;
    }
    
    // Validate price (for limit orders)
    if (params.order_type == broker::OrderType::LIMIT && params.price > 0) {
        auto price_result = validate_price(params.tradingsymbol, 
                                           params.transaction_type, 
                                           params.price);
        if (!price_result) {
            return price_result;
        }
    }
    
    // Check if market is open
    if (!utils::isMarketOpen()) {
        return ValidationResult::failure(ValidationError::MARKET_CLOSED,
                                         "Market is currently closed");
    }
    
    return ValidationResult::success();
}

ValidationResult OrderManager::validate_instrument(const std::string& tradingsymbol) const {
    if (tradingsymbol.empty()) {
        return ValidationResult::failure(ValidationError::INSTRUMENT_NOT_FOUND,
                                         "Trading symbol cannot be empty");
    }
    
    if (instrument_lookup_ && !instrument_lookup_->instrument_exists(tradingsymbol)) {
        return ValidationResult::failure(ValidationError::INSTRUMENT_NOT_FOUND,
                                         "Instrument not found: " + tradingsymbol);
    }
    
    return ValidationResult::success();
}

ValidationResult OrderManager::validate_quantity(const std::string& tradingsymbol,
                                                  uint32_t quantity) const {
    if (quantity == 0) {
        return ValidationResult::failure(ValidationError::INVALID_QUANTITY,
                                         "Quantity cannot be zero");
    }
    
    if (quantity > config_.max_lot_multiple) {
        return ValidationResult::failure(ValidationError::QUANTITY_TOO_LARGE,
                                         "Quantity exceeds maximum allowed: " + 
                                         std::to_string(config_.max_lot_multiple));
    }
    
    // Get lot size and validate multiple
    if (instrument_lookup_) {
        auto inst = instrument_lookup_->get_instrument(tradingsymbol);
        if (inst && inst->lot_size > 1) {
            // For options/futures, quantity should be in lots
            // The actual quantity sent to broker = quantity * lot_size
            // Validation here is that quantity (in lots) is reasonable
        }
    }
    
    return ValidationResult::success();
}

ValidationResult OrderManager::validate_price(const std::string& tradingsymbol,
                                              broker::TransactionType side,
                                              double price) const {
    if (price <= 0) {
        return ValidationResult::failure(ValidationError::INVALID_PRICE,
                                         "Price must be positive");
    }
    
    if (!instrument_lookup_) {
        return ValidationResult::success();
    }
    
    auto inst = instrument_lookup_->get_instrument(tradingsymbol);
    if (!inst) {
        return ValidationResult::success();  // Can't validate without instrument data
    }
    
    // Check tick size
    double tick = inst->tick_size;
    if (tick > 0) {
        double remainder = std::fmod(price, tick);
        if (std::abs(remainder) > 1e-6 && std::abs(remainder - tick) > 1e-6) {
            return ValidationResult::failure(ValidationError::PRICE_BELOW_TICK,
                                             "Price " + std::to_string(price) + 
                                             " is not a valid tick multiple of " + 
                                             std::to_string(tick));
        }
    }
    
    // Check price deviation from LTP
    auto ltp = instrument_lookup_->get_ltp(inst->instrument_token);
    if (ltp && *ltp > 0) {
        double deviation = std::abs(price - *ltp) / *ltp;
        if (deviation > config_.max_price_deviation_pct) {
            return ValidationResult::failure(ValidationError::PRICE_TOO_FAR_FROM_LTP,
                                             "Price deviates " + 
                                             std::to_string(deviation * 100) + 
                                             "% from LTP, max allowed: " +
                                             std::to_string(config_.max_price_deviation_pct * 100) + "%");
        }
    }
    
    return ValidationResult::success();
}

// =============================================================================
// Order Submission
// =============================================================================

bool OrderManager::submit_order(const std::string& client_order_id) {
    ManagedOrder* order = find_order(client_order_id);
    if (!order) {
        LOG_ERROR("Cannot submit order: not found {}", client_order_id);
        return false;
    }
    
    if (order->status != InternalOrderStatus::VALIDATED &&
        order->status != InternalOrderStatus::CREATED) {
        LOG_ERROR("Cannot submit order {} in status {}", 
                  client_order_id, to_string(order->status));
        return false;
    }
    
    if (!order_executor_) {
        LOG_ERROR("Cannot submit order: no order executor configured");
        return false;
    }
    
    // Build broker order params
    broker::OrderParams params;
    params.tradingsymbol = order->tradingsymbol;
    params.exchange = order->exchange;
    params.transaction_type = order->side;
    params.order_type = order->order_type;
    params.product = order->product;
    params.validity = order->validity;
    params.quantity = order->quantity;
    params.price = order->price;
    params.trigger_price = order->trigger_price;
    params.tag = order->strategy_tag.empty() ? order->user_tag : order->strategy_tag;
    
    // Update status to submitting
    update_order_status(*order, InternalOrderStatus::SUBMITTING, "Submitting to broker");
    order->submitted_at = utils::nowNanos();
    
    // Place order with broker
    auto response = order_executor_->place_order(params);
    
    if (!response) {
        LOG_ERROR("Order submission failed: {} - {}", 
                  response.error_type, response.message);
        update_order_status(*order, InternalOrderStatus::FAILED, response.message);
        stats_.orders_failed++;
        return false;
    }
    
    // Update with broker order ID
    order->broker_order_id = response.data;
    update_order_status(*order, InternalOrderStatus::SUBMITTED, "Submitted to broker");
    
    // Add to broker ID mapping
    {
        std::unique_lock lock(orders_mutex_);
        broker_to_client_[order->broker_order_id] = client_order_id;
    }
    
    // Add to active orders for timeout monitoring
    {
        std::lock_guard lock(active_mutex_);
        active_order_ids_.insert(client_order_id);
    }
    
    stats_.orders_submitted++;
    
    LOG_ORDER("Submitted order {} -> broker ID: {}", 
              client_order_id, order->broker_order_id);
    
    // Notify callback
    if (on_order_submitted_) {
        on_order_submitted_(*order);
    }
    
    return true;
}

bool OrderManager::submit_spread_order(const std::string& spread_id) {
    SpreadOrder* spread = find_spread_order(spread_id);
    if (!spread) {
        LOG_ERROR("Cannot submit spread order: not found {}", spread_id);
        return false;
    }
    
    if (spread->status != SpreadOrderStatus::PENDING) {
        LOG_ERROR("Cannot submit spread {} in status {}",
                  spread_id, to_string(spread->status));
        return false;
    }
    
    spread->started_at = utils::nowNanos();
    process_spread_order(*spread);
    
    return true;
}

// =============================================================================
// Order Modification
// =============================================================================

bool OrderManager::modify_order_price(const std::string& client_order_id, double new_price) {
    ManagedOrder* order = find_order(client_order_id);
    if (!order) {
        LOG_ERROR("Cannot modify order: not found {}", client_order_id);
        return false;
    }
    
    if (!order->is_pending()) {
        LOG_ERROR("Cannot modify order {} in status {}",
                  client_order_id, to_string(order->status));
        return false;
    }
    
    if (!order_executor_) {
        LOG_ERROR("Cannot modify order: no order executor configured");
        return false;
    }
    
    broker::ModifyOrderParams mod_params;
    mod_params.order_id = order->broker_order_id;
    mod_params.price = new_price;
    
    update_order_status(*order, InternalOrderStatus::MODIFY_PENDING, 
                        "Modifying price to " + std::to_string(new_price));
    
    auto response = order_executor_->modify_order(order->broker_order_id, mod_params);
    
    if (!response) {
        LOG_ERROR("Order modification failed: {} - {}",
                  response.error_type, response.message);
        // Revert status
        update_order_status(*order, InternalOrderStatus::ACKNOWLEDGED, 
                            "Modification failed: " + response.message);
        return false;
    }
    
    order->price = new_price;
    update_order_status(*order, InternalOrderStatus::ACKNOWLEDGED,
                        "Price modified to " + std::to_string(new_price));
    
    LOG_ORDER("Modified order {} price: {:.2f} -> {:.2f}",
              client_order_id, order->original_price, new_price);
    
    return true;
}

bool OrderManager::modify_order_quantity(const std::string& client_order_id, 
                                          uint32_t new_quantity) {
    ManagedOrder* order = find_order(client_order_id);
    if (!order) {
        LOG_ERROR("Cannot modify order: not found {}", client_order_id);
        return false;
    }
    
    if (!order->is_pending()) {
        LOG_ERROR("Cannot modify order {} in status {}",
                  client_order_id, to_string(order->status));
        return false;
    }
    
    if (new_quantity <= order->filled_quantity) {
        LOG_ERROR("Cannot reduce quantity below filled amount");
        return false;
    }
    
    if (!order_executor_) {
        LOG_ERROR("Cannot modify order: no order executor configured");
        return false;
    }
    
    broker::ModifyOrderParams mod_params;
    mod_params.order_id = order->broker_order_id;
    mod_params.quantity = new_quantity;
    
    update_order_status(*order, InternalOrderStatus::MODIFY_PENDING,
                        "Modifying quantity to " + std::to_string(new_quantity));
    
    auto response = order_executor_->modify_order(order->broker_order_id, mod_params);
    
    if (!response) {
        LOG_ERROR("Order modification failed: {} - {}",
                  response.error_type, response.message);
        update_order_status(*order, InternalOrderStatus::ACKNOWLEDGED,
                            "Modification failed: " + response.message);
        return false;
    }
    
    order->quantity = new_quantity;
    order->pending_quantity = new_quantity - order->filled_quantity;
    update_order_status(*order, InternalOrderStatus::ACKNOWLEDGED,
                        "Quantity modified to " + std::to_string(new_quantity));
    
    LOG_ORDER("Modified order {} quantity: {} -> {}",
              client_order_id, order->quantity, new_quantity);
    
    return true;
}

// =============================================================================
// Order Cancellation
// =============================================================================

bool OrderManager::cancel_order(const std::string& client_order_id,
                                const std::string& reason) {
    ManagedOrder* order = find_order(client_order_id);
    if (!order) {
        LOG_ERROR("Cannot cancel order: not found {}", client_order_id);
        return false;
    }
    
    if (order->is_terminal()) {
        LOG_WARN("Order {} already in terminal state: {}",
                 client_order_id, to_string(order->status));
        return false;
    }
    
    if (!order_executor_) {
        LOG_ERROR("Cannot cancel order: no order executor configured");
        return false;
    }
    
    update_order_status(*order, InternalOrderStatus::CANCEL_PENDING,
                        "Cancelling: " + reason);
    
    auto response = order_executor_->cancel_order(order->broker_order_id);
    
    if (!response) {
        LOG_ERROR("Order cancellation failed: {} - {}",
                  response.error_type, response.message);
        // Don't revert status - the cancel may still process
        return false;
    }
    
    // Note: Final cancellation confirmed via broker update
    LOG_ORDER("Cancel request sent for order {} (reason: {})",
              client_order_id, reason);
    
    return true;
}

bool OrderManager::cancel_spread_order(const std::string& spread_id,
                                       const std::string& reason) {
    SpreadOrder* spread = find_spread_order(spread_id);
    if (!spread) {
        LOG_ERROR("Cannot cancel spread order: not found {}", spread_id);
        return false;
    }
    
    if (spread->is_terminal()) {
        LOG_WARN("Spread {} already in terminal state: {}",
                 spread_id, to_string(spread->status));
        return false;
    }
    
    LOG_ORDER("Cancelling spread order {} (reason: {})", spread_id, reason);
    
    // Cancel unfilled legs
    for (auto& leg : spread->legs) {
        if (!leg.is_filled && !leg.order_id.empty()) {
            cancel_order(leg.order_id, "Spread cancelled: " + reason);
        }
    }
    
    // If any legs were filled, we need to unwind
    if (spread->filled_leg_count() > 0) {
        unwind_spread(*spread, reason);
    } else {
        update_spread_status(*spread, SpreadOrderStatus::CANCELLED, reason);
    }
    
    return true;
}

void OrderManager::cancel_all_orders(const std::string& reason) {
    std::vector<std::string> to_cancel;
    
    {
        std::shared_lock lock(orders_mutex_);
        for (const auto& [id, order] : orders_) {
            if (order.is_active()) {
                to_cancel.push_back(id);
            }
        }
    }
    
    LOG_ORDER("Cancelling {} active orders (reason: {})", to_cancel.size(), reason);
    
    for (const auto& id : to_cancel) {
        cancel_order(id, reason);
    }
}

// =============================================================================
// Broker Update Handling
// =============================================================================

void OrderManager::on_broker_order_update(const broker::Order& broker_order) {
    ManagedOrder* order = find_order_by_broker_id(broker_order.order_id);
    if (!order) {
        LOG_WARN("Received update for unknown broker order: {}", broker_order.order_id);
        return;
    }
    
    // Update broker status
    order->broker_status = broker_order.status;
    order->exchange_order_id = broker_order.exchange_order_id;
    order->status_message = broker_order.status_message;
    order->updated_at = utils::nowNanos();
    
    // Map broker status to internal status
    switch (broker_order.status) {
        case broker::OrderStatus::PENDING:
            // No change
            break;
            
        case broker::OrderStatus::OPEN:
            if (order->status == InternalOrderStatus::SUBMITTED) {
                order->acknowledged_at = utils::nowNanos();
                update_order_status(*order, InternalOrderStatus::ACKNOWLEDGED, 
                                    "Acknowledged by exchange");
                
                // Track latency
                int64_t latency = order->latency_to_ack_us();
                stats_.total_submit_to_ack_us += latency;
                uint64_t cur_min = stats_.min_ack_latency_us.load();
                while (latency < static_cast<int64_t>(cur_min) && 
                       !stats_.min_ack_latency_us.compare_exchange_weak(cur_min, latency));
                uint64_t cur_max = stats_.max_ack_latency_us.load();
                while (latency > static_cast<int64_t>(cur_max) && 
                       !stats_.max_ack_latency_us.compare_exchange_weak(cur_max, latency));
                
                if (on_order_acknowledged_) {
                    on_order_acknowledged_(*order);
                }
            }
            break;
            
        case broker::OrderStatus::COMPLETE:
            if (broker_order.filled_quantity > 0) {
                process_fill(*order, broker_order.filled_quantity, broker_order.average_price);
            }
            break;
            
        case broker::OrderStatus::CANCELLED:
            order->cancelled_quantity = broker_order.cancelled_quantity;
            update_order_status(*order, InternalOrderStatus::CANCELLED,
                                broker_order.status_message);
            stats_.orders_cancelled++;
            
            // Remove from active orders
            {
                std::lock_guard lock(active_mutex_);
                active_order_ids_.erase(order->client_order_id);
            }
            
            if (on_order_cancelled_) {
                on_order_cancelled_(*order);
            }
            
            // Persist final state
            persist_order(*order);
            break;
            
        case broker::OrderStatus::REJECTED:
            order->rejection_reason = broker_order.status_message;
            update_order_status(*order, InternalOrderStatus::REJECTED,
                                broker_order.status_message);
            stats_.orders_rejected++;
            
            // Remove from active orders
            {
                std::lock_guard lock(active_mutex_);
                active_order_ids_.erase(order->client_order_id);
            }
            
            if (on_order_rejected_) {
                on_order_rejected_(*order);
            }
            
            // Persist final state
            persist_order(*order);
            break;
            
        default:
            break;
    }
}

void OrderManager::on_broker_trade(const broker::Trade& trade) {
    ManagedOrder* order = find_order_by_broker_id(trade.order_id);
    if (!order) {
        LOG_WARN("Received trade for unknown broker order: {}", trade.order_id);
        return;
    }
    
    // Process the fill
    process_fill(*order, trade.quantity / order->lot_size, trade.price);
}

// =============================================================================
// Order Queries
// =============================================================================

std::optional<ManagedOrder> OrderManager::get_order(const std::string& client_order_id) const {
    std::shared_lock lock(orders_mutex_);
    auto it = orders_.find(client_order_id);
    if (it != orders_.end()) {
        return it->second;
    }
    return std::nullopt;
}

std::optional<ManagedOrder> OrderManager::get_order_by_broker_id(
    const std::string& broker_order_id) const {
    std::shared_lock lock(orders_mutex_);
    auto it = broker_to_client_.find(broker_order_id);
    if (it != broker_to_client_.end()) {
        auto order_it = orders_.find(it->second);
        if (order_it != orders_.end()) {
            return order_it->second;
        }
    }
    return std::nullopt;
}

std::optional<SpreadOrder> OrderManager::get_spread_order(const std::string& spread_id) const {
    std::shared_lock lock(spreads_mutex_);
    auto it = spread_orders_.find(spread_id);
    if (it != spread_orders_.end()) {
        return it->second;
    }
    return std::nullopt;
}

std::vector<ManagedOrder> OrderManager::get_active_orders() const {
    std::vector<ManagedOrder> result;
    std::shared_lock lock(orders_mutex_);
    for (const auto& [id, order] : orders_) {
        if (order.is_active()) {
            result.push_back(order);
        }
    }
    return result;
}

std::vector<ManagedOrder> OrderManager::get_all_orders() const {
    std::vector<ManagedOrder> result;
    std::shared_lock lock(orders_mutex_);
    result.reserve(orders_.size());
    for (const auto& [id, order] : orders_) {
        result.push_back(order);
    }
    return result;
}

std::vector<SpreadOrder> OrderManager::get_all_spread_orders() const {
    std::vector<SpreadOrder> result;
    std::shared_lock lock(spreads_mutex_);
    result.reserve(spread_orders_.size());
    for (const auto& [id, spread] : spread_orders_) {
        result.push_back(spread);
    }
    return result;
}

std::vector<ManagedOrder> OrderManager::get_orders_by_status(InternalOrderStatus status) const {
    std::vector<ManagedOrder> result;
    std::shared_lock lock(orders_mutex_);
    for (const auto& [id, order] : orders_) {
        if (order.status == status) {
            result.push_back(order);
        }
    }
    return result;
}

// =============================================================================
// Callbacks
// =============================================================================

void OrderManager::set_order_created_callback(OrderCallback cb) {
    on_order_created_ = std::move(cb);
}

void OrderManager::set_order_submitted_callback(OrderCallback cb) {
    on_order_submitted_ = std::move(cb);
}

void OrderManager::set_order_acknowledged_callback(OrderCallback cb) {
    on_order_acknowledged_ = std::move(cb);
}

void OrderManager::set_order_fill_callback(OrderFillCallback cb) {
    on_order_fill_ = std::move(cb);
}

void OrderManager::set_order_completed_callback(OrderCallback cb) {
    on_order_completed_ = std::move(cb);
}

void OrderManager::set_order_rejected_callback(OrderCallback cb) {
    on_order_rejected_ = std::move(cb);
}

void OrderManager::set_order_cancelled_callback(OrderCallback cb) {
    on_order_cancelled_ = std::move(cb);
}

void OrderManager::set_order_timeout_callback(OrderCallback cb) {
    on_order_timeout_ = std::move(cb);
}

void OrderManager::set_spread_status_callback(SpreadOrderCallback cb) {
    on_spread_status_ = std::move(cb);
}

void OrderManager::set_spread_completed_callback(SpreadOrderCallback cb) {
    on_spread_completed_ = std::move(cb);
}

void OrderManager::set_spread_failed_callback(SpreadOrderCallback cb) {
    on_spread_failed_ = std::move(cb);
}

// =============================================================================
// Configuration
// =============================================================================

void OrderManager::update_config(const OrderManagerConfig& config) {
    config_ = config;
    LOG_INFO("OrderManager config updated: timeout={}s, partial_fill_threshold={}%",
             config_.order_timeout_seconds, config_.partial_fill_threshold * 100);
}

// =============================================================================
// Internal Methods
// =============================================================================

std::string OrderManager::generate_order_id() const {
    return "ORD-" + generate_uuid();
}

std::string OrderManager::generate_spread_id() const {
    return "SPR-" + generate_uuid();
}

void OrderManager::update_order_status(ManagedOrder& order, InternalOrderStatus new_status,
                                       const std::string& message) {
    auto old_status = order.status;
    order.status = new_status;
    order.status_message = message;
    order.updated_at = utils::nowNanos();
    
    if (new_status == InternalOrderStatus::FILLED ||
        new_status == InternalOrderStatus::CANCELLED ||
        new_status == InternalOrderStatus::REJECTED ||
        new_status == InternalOrderStatus::EXPIRED ||
        new_status == InternalOrderStatus::FAILED) {
        order.completed_at = order.updated_at;
    }
    
    LOG_ORDER_DEBUG("Order {} status: {} -> {} ({})",
                    order.client_order_id, to_string(old_status), 
                    to_string(new_status), message);
}

void OrderManager::update_spread_status(SpreadOrder& spread, SpreadOrderStatus new_status,
                                        const std::string& message) {
    auto old_status = spread.status;
    spread.status = new_status;
    spread.status_message = message;
    spread.updated_at = utils::nowNanos();
    
    if (spread.is_terminal()) {
        spread.completed_at = spread.updated_at;
    }
    
    LOG_ORDER("Spread {} status: {} -> {} ({})",
              spread.spread_id, to_string(old_status),
              to_string(new_status), message);
    
    if (on_spread_status_) {
        on_spread_status_(spread);
    }
}

void OrderManager::process_fill(ManagedOrder& order, uint32_t fill_qty, double fill_price) {
    bool first_fill = (order.filled_quantity == 0);
    
    // Update fill tracking
    uint32_t old_filled = order.filled_quantity;
    order.filled_quantity = fill_qty;
    order.pending_quantity = order.quantity - fill_qty;
    
    // Calculate weighted average price
    if (order.average_price == 0) {
        order.average_price = fill_price;
    } else {
        uint32_t new_fills = fill_qty - old_filled;
        order.average_price = (order.average_price * old_filled + fill_price * new_fills) / fill_qty;
    }
    order.last_fill_price = fill_price;
    
    // Update timestamps
    if (first_fill) {
        order.first_fill_at = utils::nowNanos();
        stats_.total_submit_to_fill_us += order.latency_to_fill_us();
    }
    order.last_fill_at = utils::nowNanos();
    order.updated_at = order.last_fill_at;
    
    // Calculate slippage
    order.calculate_slippage();
    
    // Notify fill callback
    if (on_order_fill_) {
        on_order_fill_(order, fill_qty - old_filled, fill_price);
    }
    
    // Check if complete or partial
    if (order.pending_quantity == 0) {
        // Fully filled
        update_order_status(order, InternalOrderStatus::FILLED,
                            "Filled at avg price " + std::to_string(order.average_price));
        stats_.orders_filled++;
        
        // Remove from active orders
        {
            std::lock_guard lock(active_mutex_);
            active_order_ids_.erase(order.client_order_id);
        }
        
        if (on_order_completed_) {
            on_order_completed_(order);
        }
        
        // Update spread order if this is a leg
        if (!order.parent_spread_id.empty()) {
            SpreadOrder* spread = find_spread_order(order.parent_spread_id);
            if (spread) {
                // Find and update the leg
                for (auto& leg : spread->legs) {
                    if (leg.order_id == order.client_order_id) {
                        leg.is_filled = true;
                        leg.fill_price = order.average_price;
                        break;
                    }
                }
                
                // Continue spread execution
                process_spread_order(*spread);
            }
        }
        
        // Persist final state
        persist_order(order);
        
    } else {
        // Partial fill
        update_order_status(order, InternalOrderStatus::PARTIAL_FILL,
                            "Partial fill: " + std::to_string(fill_qty) + "/" + 
                            std::to_string(order.quantity));
        stats_.orders_partial++;
        
        // Handle partial fill logic
        handle_partial_fill(order);
    }
}

void OrderManager::handle_partial_fill(ManagedOrder& order) {
    double fill_rate = order.fill_rate();
    
    LOG_ORDER("Partial fill for {}: {:.1f}% ({}/{})",
              order.client_order_id, fill_rate * 100,
              order.filled_quantity, order.quantity);
    
    // Check if fill rate exceeds threshold
    if (fill_rate >= config_.partial_fill_threshold) {
        // > 60% filled - let it complete naturally
        LOG_ORDER("Partial fill {:.1f}% exceeds threshold, waiting for completion",
                  fill_rate * 100);
    } else {
        // < 60% filled - check for timeout
        if (order.is_timed_out()) {
            LOG_ORDER("Partial fill {:.1f}% with timeout - cancelling remaining",
                      fill_rate * 100);
            cancel_order(order.client_order_id, "Partial fill timeout");
        }
    }
}

void OrderManager::handle_timeout(ManagedOrder& order) {
    if (!order.is_pending()) {
        return;
    }
    
    double fill_rate = order.fill_rate();
    
    LOG_ORDER("Order {} timed out (fill rate: {:.1f}%)",
              order.client_order_id, fill_rate * 100);
    
    stats_.orders_timed_out++;
    
    if (fill_rate >= config_.partial_fill_threshold) {
        // > 60% filled - try to complete the remaining
        // Consider improving price
        if (order.retry_count < config_.max_order_retries) {
            double tick = order.tick_size > 0 ? order.tick_size : 0.05;
            double new_price = order.price;
            
            if (order.side == broker::TransactionType::BUY) {
                new_price += tick * config_.price_improvement_ticks;
            } else {
                new_price -= tick * config_.price_improvement_ticks;
            }
            
            order.retry_count++;
            stats_.retry_count++;
            
            LOG_ORDER("Improving price for {} from {:.2f} to {:.2f} (retry {})",
                      order.client_order_id, order.price, new_price, order.retry_count);
            
            modify_order_price(order.client_order_id, new_price);
            
            // Reset timeout
            order.timeout_at = utils::nowNanos() + 
                static_cast<int64_t>(config_.order_timeout_seconds) * 1'000'000'000LL;
        } else {
            // Max retries reached - force cancel
            cancel_order(order.client_order_id, "Timeout with max retries");
        }
    } else {
        // < 60% filled - cancel all
        cancel_order(order.client_order_id, "Timeout with insufficient fill");
    }
    
    if (on_order_timeout_) {
        on_order_timeout_(order);
    }
    
    // Update spread order if this is a leg
    if (!order.parent_spread_id.empty()) {
        SpreadOrder* spread = find_spread_order(order.parent_spread_id);
        if (spread && !spread->is_terminal()) {
            // Check if we need to unwind
            if (spread->filled_leg_count() > 0 && fill_rate < config_.partial_fill_threshold) {
                unwind_spread(*spread, "Leg timeout with insufficient fill");
            }
        }
    }
}

// =============================================================================
// Spread Order Processing
// =============================================================================

void OrderManager::process_spread_order(SpreadOrder& spread) {
    if (spread.is_terminal()) {
        return;
    }
    
    // Check if all legs are filled
    if (spread.all_legs_filled()) {
        // Calculate net premium
        spread.net_premium = 0;
        for (const auto& leg : spread.legs) {
            double leg_value = leg.fill_price * leg.quantity;
            if (leg.side == broker::TransactionType::BUY) {
                spread.net_premium -= leg_value;  // Paid premium
            } else {
                spread.net_premium += leg_value;  // Received premium
            }
        }
        
        update_spread_status(spread, SpreadOrderStatus::FILLED,
                             "All legs filled, net premium: " + std::to_string(spread.net_premium));
        stats_.spreads_filled++;
        
        if (on_spread_completed_) {
            on_spread_completed_(spread);
        }
        
        persist_spread_order(spread);
        return;
    }
    
    // Get next legs to execute
    auto next_legs = spread.get_next_legs_to_execute();
    if (next_legs.empty()) {
        return;
    }
    
    // Determine current phase
    bool executing_hedge = (next_legs[0]->leg_type == LegType::HEDGE);
    
    if (executing_hedge) {
        update_spread_status(spread, SpreadOrderStatus::PLACING_HEDGE,
                             "Placing hedge legs");
    } else {
        // Check if all hedge legs are filled before placing primary
        if (!spread.all_hedge_filled()) {
            LOG_WARN("Cannot place primary legs - hedge not complete for {}",
                     spread.spread_id);
            return;
        }
        update_spread_status(spread, SpreadOrderStatus::PLACING_PRIMARY,
                             "Placing primary legs");
    }
    
    // Execute the legs
    for (auto* leg : next_legs) {
        execute_spread_leg(spread, *leg);
    }
}

void OrderManager::execute_spread_leg(SpreadOrder& spread, SpreadLeg& leg) {
    // Create order params
    broker::OrderParams params;
    params.tradingsymbol = leg.tradingsymbol;
    params.exchange = leg.exchange;
    params.transaction_type = leg.side;
    params.order_type = broker::OrderType::LIMIT;
    params.product = broker::ProductType::NRML;
    params.quantity = leg.quantity;
    params.price = leg.target_price;
    params.tag = spread.strategy_name;
    
    // Create and submit the order
    std::string order_id = create_order(params, spread.strategy_name);
    if (order_id.empty()) {
        LOG_ERROR("Failed to create order for spread leg {}", leg.leg_id);
        update_spread_status(spread, SpreadOrderStatus::FAILED,
                             "Failed to create order for leg: " + leg.tradingsymbol);
        stats_.spreads_failed++;
        
        if (spread.filled_leg_count() > 0) {
            unwind_spread(spread, "Leg order creation failed");
        }
        
        if (on_spread_failed_) {
            on_spread_failed_(spread);
        }
        return;
    }
    
    leg.order_id = order_id;
    
    // Link order to spread
    ManagedOrder* order = find_order(order_id);
    if (order) {
        order->parent_spread_id = spread.spread_id;
        order->leg_type = leg.leg_type;
        order->leg_sequence = leg.sequence;
    }
    
    // Submit the order
    if (!submit_order(order_id)) {
        LOG_ERROR("Failed to submit order for spread leg {}", leg.leg_id);
        update_spread_status(spread, SpreadOrderStatus::FAILED,
                             "Failed to submit order for leg: " + leg.tradingsymbol);
        stats_.spreads_failed++;
        
        if (spread.filled_leg_count() > 0) {
            unwind_spread(spread, "Leg order submission failed");
        }
        
        if (on_spread_failed_) {
            on_spread_failed_(spread);
        }
    }
    
    LOG_ORDER("Spread leg submitted: {} {} {} @ {:.2f}",
              broker::to_string(leg.side), leg.quantity, leg.tradingsymbol, leg.target_price);
}

void OrderManager::unwind_spread(SpreadOrder& spread, const std::string& reason) {
    update_spread_status(spread, SpreadOrderStatus::UNWINDING,
                         "Unwinding: " + reason);
    
    LOG_ORDER("Unwinding spread {} - {} filled legs to unwind",
              spread.spread_id, spread.filled_leg_count());
    
    // Cancel any pending orders first
    for (auto& leg : spread.legs) {
        if (!leg.is_filled && !leg.order_id.empty()) {
            cancel_order(leg.order_id, "Spread unwind");
        }
    }
    
    // Create reverse orders for filled legs
    for (auto& leg : spread.legs) {
        if (leg.is_filled) {
            broker::OrderParams unwind_params;
            unwind_params.tradingsymbol = leg.tradingsymbol;
            unwind_params.exchange = leg.exchange;
            // Reverse the side
            unwind_params.transaction_type = (leg.side == broker::TransactionType::BUY) 
                ? broker::TransactionType::SELL 
                : broker::TransactionType::BUY;
            unwind_params.order_type = broker::OrderType::MARKET;  // Use market for faster unwind
            unwind_params.product = broker::ProductType::NRML;
            unwind_params.quantity = leg.quantity;
            unwind_params.tag = "UNWIND-" + spread.spread_id.substr(0, 10);
            
            std::string unwind_order_id = create_order(unwind_params, "UNWIND");
            if (!unwind_order_id.empty()) {
                submit_order(unwind_order_id);
                LOG_ORDER("Unwind order placed for {}: {} {}",
                          leg.tradingsymbol, 
                          broker::to_string(unwind_params.transaction_type),
                          leg.quantity);
            }
        }
    }
    
    update_spread_status(spread, SpreadOrderStatus::UNWOUND,
                         "Unwind orders placed: " + reason);
    stats_.spreads_unwound++;
    
    persist_spread_order(spread);
}

// =============================================================================
// Timeout Monitor Thread
// =============================================================================

void OrderManager::timeout_monitor_loop() {
    LOG_INFO("Timeout monitor thread started");
    
    while (running_.load()) {
        {
            std::unique_lock lock(timeout_mutex_);
            timeout_cv_.wait_for(lock, std::chrono::seconds(1));
        }
        
        if (!running_.load()) break;
        
        // Check for timed out orders
        std::vector<std::string> timed_out;
        
        {
            std::lock_guard lock(active_mutex_);
            for (const auto& id : active_order_ids_) {
                ManagedOrder* order = find_order(id);
                if (order && order->is_timed_out()) {
                    timed_out.push_back(id);
                }
            }
        }
        
        // Process timeouts
        for (const auto& id : timed_out) {
            ManagedOrder* order = find_order(id);
            if (order) {
                handle_timeout(*order);
            }
        }
    }
    
    LOG_INFO("Timeout monitor thread stopped");
}

// =============================================================================
// Database Persistence
// =============================================================================

void OrderManager::persist_order(const ManagedOrder& order) {
    if (!config_.persist_to_db || !db_client_) {
        return;
    }
    
    {
        std::lock_guard lock(db_queue_mutex_);
        db_order_queue_.push(order);
    }
    db_cv_.notify_one();
}

void OrderManager::persist_spread_order(const SpreadOrder& spread) {
    if (!config_.persist_to_db || !db_client_) {
        return;
    }
    
    {
        std::lock_guard lock(db_queue_mutex_);
        db_spread_queue_.push(spread);
    }
    db_cv_.notify_one();
}

void OrderManager::db_persistence_loop() {
    LOG_INFO("Database persistence thread started");
    
    while (running_.load()) {
        std::vector<ManagedOrder> orders_to_persist;
        std::vector<SpreadOrder> spreads_to_persist;
        
        {
            std::unique_lock lock(db_queue_mutex_);
            db_cv_.wait_for(lock, std::chrono::milliseconds(config_.db_flush_interval_ms));
            
            while (!db_order_queue_.empty()) {
                orders_to_persist.push_back(std::move(db_order_queue_.front()));
                db_order_queue_.pop();
            }
            
            while (!db_spread_queue_.empty()) {
                spreads_to_persist.push_back(std::move(db_spread_queue_.front()));
                db_spread_queue_.pop();
            }
        }
        
        if (!running_.load()) break;
        
        // Persist orders
        for (const auto& order : orders_to_persist) {
            try {
                std::string sql = R"(
                    INSERT INTO orders (
                        client_order_id, broker_order_id, exchange_order_id,
                        tradingsymbol, exchange, side, order_type, product,
                        quantity, filled_quantity, price, average_price,
                        status, status_message, leg_type, parent_spread_id,
                        strategy_tag, created_at, submitted_at, completed_at
                    ) VALUES (
                        $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, 
                        $11, $12, $13, $14, $15, $16, $17, 
                        to_timestamp($18::bigint / 1000000000.0),
                        to_timestamp($19::bigint / 1000000000.0),
                        to_timestamp($20::bigint / 1000000000.0)
                    ) ON CONFLICT (client_order_id) DO UPDATE SET
                        broker_order_id = EXCLUDED.broker_order_id,
                        exchange_order_id = EXCLUDED.exchange_order_id,
                        filled_quantity = EXCLUDED.filled_quantity,
                        average_price = EXCLUDED.average_price,
                        status = EXCLUDED.status,
                        status_message = EXCLUDED.status_message,
                        completed_at = EXCLUDED.completed_at
                )";
                
                std::vector<std::string> params = {
                    order.client_order_id,
                    order.broker_order_id,
                    order.exchange_order_id,
                    order.tradingsymbol,
                    broker::to_string(order.exchange),
                    broker::to_string(order.side),
                    broker::to_string(order.order_type),
                    broker::to_string(order.product),
                    std::to_string(order.quantity),
                    std::to_string(order.filled_quantity),
                    std::to_string(order.price),
                    std::to_string(order.average_price),
                    to_string(order.status),
                    order.status_message,
                    to_string(order.leg_type),
                    order.parent_spread_id,
                    order.strategy_tag,
                    std::to_string(order.created_at),
                    std::to_string(order.submitted_at),
                    std::to_string(order.completed_at)
                };
                
                db_client_->execute(sql, params);
                
            } catch (const std::exception& e) {
                LOG_ERROR("Failed to persist order {}: {}", order.client_order_id, e.what());
            }
        }
        
        // Persist spread orders
        for (const auto& spread : spreads_to_persist) {
            try {
                std::string sql = R"(
                    INSERT INTO spread_orders (
                        spread_id, client_id, strategy_name, underlying,
                        status, status_message, net_premium, leg_count,
                        created_at, completed_at
                    ) VALUES (
                        $1, $2, $3, $4, $5, $6, $7, $8,
                        to_timestamp($9::bigint / 1000000000.0),
                        to_timestamp($10::bigint / 1000000000.0)
                    ) ON CONFLICT (spread_id) DO UPDATE SET
                        status = EXCLUDED.status,
                        status_message = EXCLUDED.status_message,
                        net_premium = EXCLUDED.net_premium,
                        completed_at = EXCLUDED.completed_at
                )";
                
                std::vector<std::string> params = {
                    spread.spread_id,
                    spread.client_id,
                    spread.strategy_name,
                    spread.underlying,
                    to_string(spread.status),
                    spread.status_message,
                    std::to_string(spread.net_premium),
                    std::to_string(spread.legs.size()),
                    std::to_string(spread.created_at),
                    std::to_string(spread.completed_at)
                };
                
                db_client_->execute(sql, params);
                
            } catch (const std::exception& e) {
                LOG_ERROR("Failed to persist spread order {}: {}", spread.spread_id, e.what());
            }
        }
    }
    
    LOG_INFO("Database persistence thread stopped");
}

// =============================================================================
// Find Order Helpers
// =============================================================================

ManagedOrder* OrderManager::find_order(const std::string& client_order_id) {
    std::shared_lock lock(orders_mutex_);
    auto it = orders_.find(client_order_id);
    if (it != orders_.end()) {
        return &it->second;
    }
    return nullptr;
}

ManagedOrder* OrderManager::find_order_by_broker_id(const std::string& broker_order_id) {
    std::shared_lock lock(orders_mutex_);
    auto it = broker_to_client_.find(broker_order_id);
    if (it != broker_to_client_.end()) {
        auto order_it = orders_.find(it->second);
        if (order_it != orders_.end()) {
            return &order_it->second;
        }
    }
    return nullptr;
}

SpreadOrder* OrderManager::find_spread_order(const std::string& spread_id) {
    std::shared_lock lock(spreads_mutex_);
    auto it = spread_orders_.find(spread_id);
    if (it != spread_orders_.end()) {
        return &it->second;
    }
    return nullptr;
}

} // namespace oms
} // namespace mft

