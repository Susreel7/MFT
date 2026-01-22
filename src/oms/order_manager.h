// =============================================================================
// MFT Trading System - Order Lifecycle Manager
// =============================================================================
// High-performance order management with:
// - Order creation and state tracking
// - Broker update handling
// - Database persistence
// - Spread order sequencing (HEDGE first, PRIMARY after)
// - Partial fill handling (60% threshold)
// - 30-second timeout handling
// =============================================================================

#pragma once

#include "../broker/kite_types.h"
#include "../database/db_manager.h"
#include "../utils/time_utils.h"
#include "../utils/logger.h"

#include <string>
#include <memory>
#include <mutex>
#include <shared_mutex>
#include <atomic>
#include <functional>
#include <unordered_map>
#include <unordered_set>
#include <vector>
#include <queue>
#include <optional>
#include <chrono>
#include <condition_variable>
#include <thread>

namespace mft {
namespace oms {

// =============================================================================
// Forward Declarations
// =============================================================================

class OrderManager;
class SpreadOrderExecutor;

// =============================================================================
// Configuration - Values loaded from config/oms_config.yaml
// Default values shown here are fallbacks if config file is unavailable
// =============================================================================

struct OrderManagerConfig {
    // Order timeout - config: order_manager.order_timeout_seconds
    int order_timeout_seconds{30};
    
    // Partial fill handling - config: order_manager.partial_fill_threshold
    double partial_fill_threshold{0.60};  // 60% fill required to proceed
    
    // Retry settings - config: order_manager.max_order_retries, etc.
    int max_order_retries{3};
    int retry_delay_ms{500};
    int price_improvement_ticks{2};  // Improve price by 2 ticks on retry
    
    // Spread order settings - config: order_manager.hedge_first, etc.
    bool hedge_first{true};  // Always place hedge leg first
    int leg_wait_timeout_ms{5000};  // Wait for leg confirmation
    
    // Validation - config: order_manager.max_price_deviation_pct, etc.
    double max_price_deviation_pct{0.10};  // 10% max deviation from LTP
    int max_lot_multiple{100};  // Maximum lots per order
    
    // Database persistence - config: order_manager.persist_to_db
    bool persist_to_db{true};
    int db_flush_interval_ms{100};
};

// =============================================================================
// Internal Order Status (more granular than broker status)
// =============================================================================

enum class InternalOrderStatus : uint8_t {
    // Initial states
    CREATED = 0,
    VALIDATING = 1,
    VALIDATED = 2,
    
    // Submission states
    QUEUED = 3,
    SUBMITTING = 4,
    SUBMITTED = 5,
    ACKNOWLEDGED = 6,
    
    // Execution states
    PARTIAL_FILL = 7,
    FILLED = 8,
    
    // Terminal states
    CANCELLED = 9,
    REJECTED = 10,
    EXPIRED = 11,
    FAILED = 12,
    
    // Modification states
    MODIFY_PENDING = 13,
    CANCEL_PENDING = 14
};

constexpr const char* to_string(InternalOrderStatus s) {
    switch (s) {
        case InternalOrderStatus::CREATED: return "CREATED";
        case InternalOrderStatus::VALIDATING: return "VALIDATING";
        case InternalOrderStatus::VALIDATED: return "VALIDATED";
        case InternalOrderStatus::QUEUED: return "QUEUED";
        case InternalOrderStatus::SUBMITTING: return "SUBMITTING";
        case InternalOrderStatus::SUBMITTED: return "SUBMITTED";
        case InternalOrderStatus::ACKNOWLEDGED: return "ACKNOWLEDGED";
        case InternalOrderStatus::PARTIAL_FILL: return "PARTIAL_FILL";
        case InternalOrderStatus::FILLED: return "FILLED";
        case InternalOrderStatus::CANCELLED: return "CANCELLED";
        case InternalOrderStatus::REJECTED: return "REJECTED";
        case InternalOrderStatus::EXPIRED: return "EXPIRED";
        case InternalOrderStatus::FAILED: return "FAILED";
        case InternalOrderStatus::MODIFY_PENDING: return "MODIFY_PENDING";
        case InternalOrderStatus::CANCEL_PENDING: return "CANCEL_PENDING";
        default: return "UNKNOWN";
    }
}

// =============================================================================
// Leg Type for Spread Orders
// =============================================================================

enum class LegType : uint8_t {
    SINGLE = 0,   // Not part of a spread
    PRIMARY = 1,  // Main leg (higher risk)
    HEDGE = 2     // Protective leg (placed first)
};

constexpr const char* to_string(LegType t) {
    switch (t) {
        case LegType::SINGLE: return "SINGLE";
        case LegType::PRIMARY: return "PRIMARY";
        case LegType::HEDGE: return "HEDGE";
        default: return "UNKNOWN";
    }
}

// =============================================================================
// Spread Order Status
// =============================================================================

enum class SpreadOrderStatus : uint8_t {
    PENDING = 0,
    PLACING_HEDGE = 1,
    HEDGE_PLACED = 2,
    HEDGE_FILLED = 3,
    PLACING_PRIMARY = 4,
    PRIMARY_PLACED = 5,
    FILLED = 6,
    PARTIAL = 7,
    FAILED = 8,
    UNWINDING = 9,
    UNWOUND = 10,
    CANCELLED = 11
};

constexpr const char* to_string(SpreadOrderStatus s) {
    switch (s) {
        case SpreadOrderStatus::PENDING: return "PENDING";
        case SpreadOrderStatus::PLACING_HEDGE: return "PLACING_HEDGE";
        case SpreadOrderStatus::HEDGE_PLACED: return "HEDGE_PLACED";
        case SpreadOrderStatus::HEDGE_FILLED: return "HEDGE_FILLED";
        case SpreadOrderStatus::PLACING_PRIMARY: return "PLACING_PRIMARY";
        case SpreadOrderStatus::PRIMARY_PLACED: return "PRIMARY_PLACED";
        case SpreadOrderStatus::FILLED: return "FILLED";
        case SpreadOrderStatus::PARTIAL: return "PARTIAL";
        case SpreadOrderStatus::FAILED: return "FAILED";
        case SpreadOrderStatus::UNWINDING: return "UNWINDING";
        case SpreadOrderStatus::UNWOUND: return "UNWOUND";
        case SpreadOrderStatus::CANCELLED: return "CANCELLED";
        default: return "UNKNOWN";
    }
}

// =============================================================================
// Validation Error Codes
// =============================================================================

enum class ValidationError : uint8_t {
    NONE = 0,
    INSTRUMENT_NOT_FOUND = 1,
    INVALID_EXCHANGE = 2,
    INVALID_QUANTITY = 3,
    NOT_LOT_SIZE_MULTIPLE = 4,
    QUANTITY_TOO_LARGE = 5,
    INVALID_PRICE = 6,
    PRICE_TOO_FAR_FROM_LTP = 7,
    PRICE_BELOW_TICK = 8,
    MARKET_CLOSED = 9,
    KILL_SWITCH_ACTIVE = 10,
    INSUFFICIENT_MARGIN = 11,
    POSITION_LIMIT_EXCEEDED = 12,
    DAILY_LOSS_LIMIT_EXCEEDED = 13
};

constexpr const char* to_string(ValidationError e) {
    switch (e) {
        case ValidationError::NONE: return "NONE";
        case ValidationError::INSTRUMENT_NOT_FOUND: return "INSTRUMENT_NOT_FOUND";
        case ValidationError::INVALID_EXCHANGE: return "INVALID_EXCHANGE";
        case ValidationError::INVALID_QUANTITY: return "INVALID_QUANTITY";
        case ValidationError::NOT_LOT_SIZE_MULTIPLE: return "NOT_LOT_SIZE_MULTIPLE";
        case ValidationError::QUANTITY_TOO_LARGE: return "QUANTITY_TOO_LARGE";
        case ValidationError::INVALID_PRICE: return "INVALID_PRICE";
        case ValidationError::PRICE_TOO_FAR_FROM_LTP: return "PRICE_TOO_FAR_FROM_LTP";
        case ValidationError::PRICE_BELOW_TICK: return "PRICE_BELOW_TICK";
        case ValidationError::MARKET_CLOSED: return "MARKET_CLOSED";
        case ValidationError::KILL_SWITCH_ACTIVE: return "KILL_SWITCH_ACTIVE";
        case ValidationError::INSUFFICIENT_MARGIN: return "INSUFFICIENT_MARGIN";
        case ValidationError::POSITION_LIMIT_EXCEEDED: return "POSITION_LIMIT_EXCEEDED";
        case ValidationError::DAILY_LOSS_LIMIT_EXCEEDED: return "DAILY_LOSS_LIMIT_EXCEEDED";
        default: return "UNKNOWN";
    }
}

// =============================================================================
// Internal Order Structure (enhanced tracking)
// =============================================================================

struct ManagedOrder {
    // Identity
    std::string client_order_id;      // Our internal ID (UUID)
    std::string broker_order_id;      // Broker's order ID
    std::string exchange_order_id;    // Exchange order ID
    std::string parent_spread_id;     // Parent spread order ID (if part of spread)
    
    // Instrument
    uint32_t instrument_token{0};
    std::string tradingsymbol;
    broker::Exchange exchange{broker::Exchange::NFO};
    broker::InstrumentType instrument_type{broker::InstrumentType::CE};
    uint32_t lot_size{1};
    double tick_size{0.05};
    
    // Order parameters
    broker::TransactionType side{broker::TransactionType::BUY};
    broker::OrderType order_type{broker::OrderType::LIMIT};
    broker::ProductType product{broker::ProductType::NRML};
    broker::Validity validity{broker::Validity::DAY};
    uint32_t quantity{0};              // In lots
    double price{0.0};
    double trigger_price{0.0};
    
    // Execution tracking
    uint32_t filled_quantity{0};       // In lots
    uint32_t pending_quantity{0};      // In lots
    uint32_t cancelled_quantity{0};    // In lots
    double average_price{0.0};
    double last_fill_price{0.0};
    
    // Status
    InternalOrderStatus status{InternalOrderStatus::CREATED};
    broker::OrderStatus broker_status{broker::OrderStatus::PENDING};
    std::string status_message;
    std::string rejection_reason;
    ValidationError validation_error{ValidationError::NONE};
    
    // Spread order tracking
    LegType leg_type{LegType::SINGLE};
    int leg_sequence{0};  // 0 = first leg, 1 = second leg, etc.
    
    // Timestamps (nanoseconds since epoch)
    int64_t created_at{0};
    int64_t validated_at{0};
    int64_t submitted_at{0};
    int64_t acknowledged_at{0};
    int64_t first_fill_at{0};
    int64_t last_fill_at{0};
    int64_t completed_at{0};
    int64_t updated_at{0};
    int64_t timeout_at{0};  // When this order will timeout
    
    // Retry tracking
    int retry_count{0};
    double original_price{0.0};
    
    // Slippage tracking
    double expected_slippage{0.0};
    double actual_slippage{0.0};
    
    // Tags
    std::string strategy_tag;
    std::string user_tag;
    
    // ==========================================================================
    // Convenience Methods
    // ==========================================================================
    
    bool is_terminal() const {
        return status == InternalOrderStatus::FILLED ||
               status == InternalOrderStatus::CANCELLED ||
               status == InternalOrderStatus::REJECTED ||
               status == InternalOrderStatus::EXPIRED ||
               status == InternalOrderStatus::FAILED;
    }
    
    bool is_active() const {
        return !is_terminal() && status != InternalOrderStatus::CREATED;
    }
    
    bool is_pending() const {
        return status == InternalOrderStatus::SUBMITTED ||
               status == InternalOrderStatus::ACKNOWLEDGED ||
               status == InternalOrderStatus::PARTIAL_FILL;
    }
    
    double fill_rate() const {
        return quantity > 0 ? static_cast<double>(filled_quantity) / quantity : 0.0;
    }
    
    double notional_value() const {
        return quantity * lot_size * price;
    }
    
    double filled_value() const {
        return filled_quantity * lot_size * average_price;
    }
    
    int64_t latency_to_ack_us() const {
        if (acknowledged_at > 0 && submitted_at > 0) {
            return (acknowledged_at - submitted_at) / 1000;
        }
        return 0;
    }
    
    int64_t latency_to_fill_us() const {
        if (first_fill_at > 0 && submitted_at > 0) {
            return (first_fill_at - submitted_at) / 1000;
        }
        return 0;
    }
    
    // Calculate actual slippage
    void calculate_slippage() {
        if (average_price == 0 || price == 0) {
            actual_slippage = 0;
            return;
        }
        if (side == broker::TransactionType::BUY) {
            actual_slippage = average_price - price;
        } else {
            actual_slippage = price - average_price;
        }
    }
    
    // Check if order has timed out
    bool is_timed_out() const {
        if (timeout_at == 0) return false;
        return utils::nowNanos() > timeout_at;
    }
};

// =============================================================================
// Spread Leg Definition
// =============================================================================

struct SpreadLeg {
    std::string leg_id;
    LegType leg_type{LegType::PRIMARY};
    int sequence{0};
    
    // Instrument details
    uint32_t instrument_token{0};
    std::string tradingsymbol;
    broker::Exchange exchange{broker::Exchange::NFO};
    broker::InstrumentType option_type{broker::InstrumentType::CE};
    double strike{0.0};
    std::string expiry;
    
    // Order details
    broker::TransactionType side{broker::TransactionType::BUY};
    uint32_t quantity{1};  // In lots
    double target_price{0.0};
    
    // Execution
    std::string order_id;  // ManagedOrder client_order_id
    bool is_filled{false};
    double fill_price{0.0};
};

// =============================================================================
// Spread Order Structure
// =============================================================================

struct SpreadOrder {
    std::string spread_id;
    std::string client_id;
    std::string strategy_name;
    std::string underlying;  // e.g., "NIFTY", "BANKNIFTY"
    
    // Legs
    std::vector<SpreadLeg> legs;
    
    // Status
    SpreadOrderStatus status{SpreadOrderStatus::PENDING};
    std::string status_message;
    
    // Timestamps
    int64_t created_at{0};
    int64_t started_at{0};
    int64_t completed_at{0};
    int64_t updated_at{0};
    
    // P&L calculations
    double net_premium{0.0};     // Net premium paid/received
    double max_profit{0.0};
    double max_loss{0.0};
    double breakeven_upper{0.0};
    double breakeven_lower{0.0};
    
    // Execution settings
    int timeout_seconds{30};
    double max_slippage_pct{0.10};
    
    // ==========================================================================
    // Convenience Methods
    // ==========================================================================
    
    std::vector<SpreadLeg*> get_hedge_legs() {
        std::vector<SpreadLeg*> result;
        for (auto& leg : legs) {
            if (leg.leg_type == LegType::HEDGE) {
                result.push_back(&leg);
            }
        }
        return result;
    }
    
    std::vector<SpreadLeg*> get_primary_legs() {
        std::vector<SpreadLeg*> result;
        for (auto& leg : legs) {
            if (leg.leg_type == LegType::PRIMARY) {
                result.push_back(&leg);
            }
        }
        return result;
    }
    
    std::vector<const SpreadLeg*> get_hedge_legs() const {
        std::vector<const SpreadLeg*> result;
        for (const auto& leg : legs) {
            if (leg.leg_type == LegType::HEDGE) {
                result.push_back(&leg);
            }
        }
        return result;
    }
    
    std::vector<const SpreadLeg*> get_primary_legs() const {
        std::vector<const SpreadLeg*> result;
        for (const auto& leg : legs) {
            if (leg.leg_type == LegType::PRIMARY) {
                result.push_back(&leg);
            }
        }
        return result;
    }
    
    bool all_hedge_filled() const {
        for (const auto& leg : legs) {
            if (leg.leg_type == LegType::HEDGE && !leg.is_filled) {
                return false;
            }
        }
        return true;
    }
    
    bool all_primary_filled() const {
        for (const auto& leg : legs) {
            if (leg.leg_type == LegType::PRIMARY && !leg.is_filled) {
                return false;
            }
        }
        return true;
    }
    
    bool all_legs_filled() const {
        return all_hedge_filled() && all_primary_filled();
    }
    
    int filled_leg_count() const {
        int count = 0;
        for (const auto& leg : legs) {
            if (leg.is_filled) count++;
        }
        return count;
    }
    
    bool is_terminal() const {
        return status == SpreadOrderStatus::FILLED ||
               status == SpreadOrderStatus::FAILED ||
               status == SpreadOrderStatus::UNWOUND ||
               status == SpreadOrderStatus::CANCELLED;
    }
    
    // Get legs to execute next based on sequence
    std::vector<SpreadLeg*> get_next_legs_to_execute() {
        std::vector<SpreadLeg*> unfilled;
        for (auto& leg : legs) {
            if (!leg.is_filled) {
                unfilled.push_back(&leg);
            }
        }
        
        if (unfilled.empty()) return {};
        
        int min_seq = unfilled[0]->sequence;
        for (auto* leg : unfilled) {
            if (leg->sequence < min_seq) min_seq = leg->sequence;
        }
        
        std::vector<SpreadLeg*> result;
        for (auto* leg : unfilled) {
            if (leg->sequence == min_seq) {
                result.push_back(leg);
            }
        }
        return result;
    }
};

// =============================================================================
// Validation Result
// =============================================================================

struct ValidationResult {
    bool is_valid{false};
    ValidationError error{ValidationError::NONE};
    std::string message;
    
    explicit operator bool() const { return is_valid; }
    
    static ValidationResult success() {
        return {true, ValidationError::NONE, "OK"};
    }
    
    static ValidationResult failure(ValidationError err, const std::string& msg) {
        return {false, err, msg};
    }
};

// =============================================================================
// Order Callbacks
// =============================================================================

using OrderCallback = std::function<void(const ManagedOrder&)>;
using SpreadOrderCallback = std::function<void(const SpreadOrder&)>;
using OrderFillCallback = std::function<void(const ManagedOrder&, uint32_t fill_qty, double fill_price)>;

// =============================================================================
// Instrument Lookup Interface
// =============================================================================

class IInstrumentLookup {
public:
    virtual ~IInstrumentLookup() = default;
    
    virtual std::optional<broker::Instrument> get_instrument(uint32_t token) const = 0;
    virtual std::optional<broker::Instrument> get_instrument(const std::string& symbol) const = 0;
    virtual std::optional<double> get_ltp(uint32_t token) const = 0;
    virtual bool instrument_exists(const std::string& symbol) const = 0;
};

// =============================================================================
// Order Execution Interface (broker adapter)
// =============================================================================

class IOrderExecutor {
public:
    virtual ~IOrderExecutor() = default;
    
    // Place a new order
    virtual broker::ApiResponse<std::string> place_order(const broker::OrderParams& params) = 0;
    
    // Modify existing order
    virtual broker::ApiResponse<std::string> modify_order(
        const std::string& order_id,
        const broker::ModifyOrderParams& params) = 0;
    
    // Cancel order
    virtual broker::ApiResponse<std::string> cancel_order(const std::string& order_id) = 0;
    
    // Get order status
    virtual broker::ApiResponse<broker::Order> get_order(const std::string& order_id) = 0;
};

// =============================================================================
// Order Manager Statistics
// =============================================================================

struct OrderManagerStats {
    std::atomic<uint64_t> orders_created{0};
    std::atomic<uint64_t> orders_submitted{0};
    std::atomic<uint64_t> orders_filled{0};
    std::atomic<uint64_t> orders_partial{0};
    std::atomic<uint64_t> orders_cancelled{0};
    std::atomic<uint64_t> orders_rejected{0};
    std::atomic<uint64_t> orders_timed_out{0};
    std::atomic<uint64_t> orders_failed{0};
    
    std::atomic<uint64_t> spreads_created{0};
    std::atomic<uint64_t> spreads_filled{0};
    std::atomic<uint64_t> spreads_unwound{0};
    std::atomic<uint64_t> spreads_failed{0};
    
    std::atomic<uint64_t> validation_failures{0};
    std::atomic<uint64_t> retry_count{0};
    
    // Latency tracking (microseconds)
    std::atomic<uint64_t> total_submit_to_ack_us{0};
    std::atomic<uint64_t> total_submit_to_fill_us{0};
    std::atomic<uint64_t> min_ack_latency_us{UINT64_MAX};
    std::atomic<uint64_t> max_ack_latency_us{0};
    
    void reset() {
        orders_created = 0;
        orders_submitted = 0;
        orders_filled = 0;
        orders_partial = 0;
        orders_cancelled = 0;
        orders_rejected = 0;
        orders_timed_out = 0;
        orders_failed = 0;
        spreads_created = 0;
        spreads_filled = 0;
        spreads_unwound = 0;
        spreads_failed = 0;
        validation_failures = 0;
        retry_count = 0;
        total_submit_to_ack_us = 0;
        total_submit_to_fill_us = 0;
        min_ack_latency_us = UINT64_MAX;
        max_ack_latency_us = 0;
    }
    
    double avg_ack_latency_us() const {
        return orders_filled > 0 
            ? static_cast<double>(total_submit_to_ack_us) / orders_filled 
            : 0.0;
    }
    
    double avg_fill_latency_us() const {
        return orders_filled > 0 
            ? static_cast<double>(total_submit_to_fill_us) / orders_filled 
            : 0.0;
    }
    
    double fill_rate() const {
        return orders_submitted > 0
            ? static_cast<double>(orders_filled) / orders_submitted * 100.0
            : 0.0;
    }
};

// =============================================================================
// Order Manager Class
// =============================================================================

class OrderManager {
public:
    // =========================================================================
    // Lifecycle
    // =========================================================================
    
    explicit OrderManager(const OrderManagerConfig& config = {});
    ~OrderManager();
    
    // Non-copyable
    OrderManager(const OrderManager&) = delete;
    OrderManager& operator=(const OrderManager&) = delete;
    
    // Start/stop processing
    void start();
    void stop();
    bool is_running() const { return running_.load(); }
    
    // =========================================================================
    // Dependencies
    // =========================================================================
    
    void set_instrument_lookup(std::shared_ptr<IInstrumentLookup> lookup);
    void set_order_executor(std::shared_ptr<IOrderExecutor> executor);
    void set_database_client(std::shared_ptr<database::IDatabaseClient> db);
    
    // =========================================================================
    // Order Creation
    // =========================================================================
    
    // Create a single order
    std::string create_order(const broker::OrderParams& params, 
                             const std::string& strategy_tag = "");
    
    // Create a spread order
    std::string create_spread_order(SpreadOrder spread);
    
    // =========================================================================
    // Order Validation
    // =========================================================================
    
    // Validate order parameters
    ValidationResult validate_order(const broker::OrderParams& params) const;
    
    // Validate instrument exists
    ValidationResult validate_instrument(const std::string& tradingsymbol) const;
    
    // Validate quantity (lot size multiples)
    ValidationResult validate_quantity(const std::string& tradingsymbol, 
                                       uint32_t quantity) const;
    
    // Validate price (within reasonable range)
    ValidationResult validate_price(const std::string& tradingsymbol,
                                    broker::TransactionType side,
                                    double price) const;
    
    // =========================================================================
    // Order Submission
    // =========================================================================
    
    // Submit order to broker
    bool submit_order(const std::string& client_order_id);
    
    // Submit spread order (handles sequencing)
    bool submit_spread_order(const std::string& spread_id);
    
    // =========================================================================
    // Order Modification
    // =========================================================================
    
    // Modify order price
    bool modify_order_price(const std::string& client_order_id, double new_price);
    
    // Modify order quantity
    bool modify_order_quantity(const std::string& client_order_id, uint32_t new_quantity);
    
    // =========================================================================
    // Order Cancellation
    // =========================================================================
    
    // Cancel a single order
    bool cancel_order(const std::string& client_order_id, const std::string& reason = "");
    
    // Cancel a spread order (cancels unfilled legs, unwinds filled legs)
    bool cancel_spread_order(const std::string& spread_id, const std::string& reason = "");
    
    // Cancel all active orders
    void cancel_all_orders(const std::string& reason = "");
    
    // =========================================================================
    // Broker Update Handling
    // =========================================================================
    
    // Called when broker sends order update
    void on_broker_order_update(const broker::Order& broker_order);
    
    // Called when broker sends trade/fill
    void on_broker_trade(const broker::Trade& trade);
    
    // =========================================================================
    // Order Queries
    // =========================================================================
    
    // Get order by client ID
    std::optional<ManagedOrder> get_order(const std::string& client_order_id) const;
    
    // Get order by broker ID
    std::optional<ManagedOrder> get_order_by_broker_id(const std::string& broker_order_id) const;
    
    // Get spread order
    std::optional<SpreadOrder> get_spread_order(const std::string& spread_id) const;
    
    // Get all active orders
    std::vector<ManagedOrder> get_active_orders() const;
    
    // Get all orders
    std::vector<ManagedOrder> get_all_orders() const;
    
    // Get all spread orders
    std::vector<SpreadOrder> get_all_spread_orders() const;
    
    // Get orders by status
    std::vector<ManagedOrder> get_orders_by_status(InternalOrderStatus status) const;
    
    // =========================================================================
    // Callbacks
    // =========================================================================
    
    void set_order_created_callback(OrderCallback cb);
    void set_order_submitted_callback(OrderCallback cb);
    void set_order_acknowledged_callback(OrderCallback cb);
    void set_order_fill_callback(OrderFillCallback cb);
    void set_order_completed_callback(OrderCallback cb);
    void set_order_rejected_callback(OrderCallback cb);
    void set_order_cancelled_callback(OrderCallback cb);
    void set_order_timeout_callback(OrderCallback cb);
    
    void set_spread_status_callback(SpreadOrderCallback cb);
    void set_spread_completed_callback(SpreadOrderCallback cb);
    void set_spread_failed_callback(SpreadOrderCallback cb);
    
    // =========================================================================
    // Statistics
    // =========================================================================
    
    const OrderManagerStats& get_stats() const { return stats_; }
    void reset_stats() { stats_.reset(); }
    
    // =========================================================================
    // Configuration
    // =========================================================================
    
    const OrderManagerConfig& get_config() const { return config_; }
    void update_config(const OrderManagerConfig& config);
    
private:
    // =========================================================================
    // Internal Methods
    // =========================================================================
    
    // Generate unique order ID
    std::string generate_order_id() const;
    
    // Generate unique spread ID
    std::string generate_spread_id() const;
    
    // Update order status
    void update_order_status(ManagedOrder& order, InternalOrderStatus new_status,
                             const std::string& message = "");
    
    // Update spread status
    void update_spread_status(SpreadOrder& spread, SpreadOrderStatus new_status,
                              const std::string& message = "");
    
    // Process order fill
    void process_fill(ManagedOrder& order, uint32_t fill_qty, double fill_price);
    
    // Handle partial fill
    void handle_partial_fill(ManagedOrder& order);
    
    // Handle order timeout
    void handle_timeout(ManagedOrder& order);
    
    // Spread order sequencing
    void process_spread_order(SpreadOrder& spread);
    void execute_spread_leg(SpreadOrder& spread, SpreadLeg& leg);
    void unwind_spread(SpreadOrder& spread, const std::string& reason);
    
    // Timeout monitoring thread
    void timeout_monitor_loop();
    
    // Database persistence
    void persist_order(const ManagedOrder& order);
    void persist_spread_order(const SpreadOrder& spread);
    void db_persistence_loop();
    
    // Find order helpers
    ManagedOrder* find_order(const std::string& client_order_id);
    ManagedOrder* find_order_by_broker_id(const std::string& broker_order_id);
    SpreadOrder* find_spread_order(const std::string& spread_id);
    
private:
    OrderManagerConfig config_;
    OrderManagerStats stats_;
    std::atomic<bool> running_{false};
    
    // Dependencies
    std::shared_ptr<IInstrumentLookup> instrument_lookup_;
    std::shared_ptr<IOrderExecutor> order_executor_;
    std::shared_ptr<database::IDatabaseClient> db_client_;
    
    // Order storage
    mutable std::shared_mutex orders_mutex_;
    std::unordered_map<std::string, ManagedOrder> orders_;           // client_order_id -> order
    std::unordered_map<std::string, std::string> broker_to_client_;  // broker_order_id -> client_order_id
    
    // Spread order storage
    mutable std::shared_mutex spreads_mutex_;
    std::unordered_map<std::string, SpreadOrder> spread_orders_;     // spread_id -> spread
    
    // Active orders for timeout monitoring
    std::mutex active_mutex_;
    std::unordered_set<std::string> active_order_ids_;
    
    // Callbacks
    OrderCallback on_order_created_;
    OrderCallback on_order_submitted_;
    OrderCallback on_order_acknowledged_;
    OrderFillCallback on_order_fill_;
    OrderCallback on_order_completed_;
    OrderCallback on_order_rejected_;
    OrderCallback on_order_cancelled_;
    OrderCallback on_order_timeout_;
    SpreadOrderCallback on_spread_status_;
    SpreadOrderCallback on_spread_completed_;
    SpreadOrderCallback on_spread_failed_;
    
    // Background threads
    std::thread timeout_thread_;
    std::thread db_thread_;
    std::condition_variable timeout_cv_;
    std::mutex timeout_mutex_;
    
    // Database persistence queue
    std::mutex db_queue_mutex_;
    std::queue<ManagedOrder> db_order_queue_;
    std::queue<SpreadOrder> db_spread_queue_;
    std::condition_variable db_cv_;
};

// =============================================================================
// UUID Generator (simple implementation)
// =============================================================================

std::string generate_uuid();

} // namespace oms
} // namespace mft

