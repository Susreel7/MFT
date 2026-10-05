// =============================================================================
// MFT Trading System - Kite Connect API Types
// =============================================================================
// High-performance data structures for Zerodha Kite Connect API
// Optimized for MFT-grade throughput with minimal allocations
// =============================================================================

#pragma once

#include <string>
#include <vector>
#include <unordered_map>
#include <optional>
#include <chrono>
#include <cstdint>
#include <array>

namespace mft::broker {

// =============================================================================
// ENUMS
// =============================================================================

enum class Exchange : uint8_t {
    NSE = 0,
    BSE = 1,
    NFO = 2,    // NSE F&O
    BFO = 3,    // BSE F&O
    CDS = 4,    // Currency
    BCD = 5,    // BSE Currency
    MCX = 6,    // Commodity
    INDICES = 7
};

enum class OrderType : uint8_t {
    MARKET = 0,
    LIMIT = 1,
    SL = 2,      // Stop-Loss
    SL_M = 3     // Stop-Loss Market
};

enum class TransactionType : uint8_t {
    BUY = 0,
    SELL = 1
};

enum class ProductType : uint8_t {
    CNC = 0,     // Cash and Carry (delivery)
    MIS = 1,     // Intraday
    NRML = 2     // Normal (F&O)
};

enum class Validity : uint8_t {
    DAY = 0,
    IOC = 1,     // Immediate or Cancel
    TTL = 2      // Time to Live (GTT)
};

enum class OrderStatus : uint8_t {
    PENDING = 0,
    OPEN = 1,
    COMPLETE = 2,
    CANCELLED = 3,
    REJECTED = 4,
    TRIGGER_PENDING = 5,
    AMO_SUBMITTED = 6,
    MODIFIED = 7
};

enum class PositionType : uint8_t {
    DAY = 0,
    OVERNIGHT = 1
};

enum class InstrumentType : uint8_t {
    EQ = 0,      // Equity
    FUT = 1,     // Futures
    CE = 2,      // Call Option
    PE = 3       // Put Option
};

// =============================================================================
// STRING CONVERSION HELPERS (constexpr for compile-time)
// =============================================================================

constexpr const char* to_string(Exchange e) {
    switch (e) {
        case Exchange::NSE: return "NSE";
        case Exchange::BSE: return "BSE";
        case Exchange::NFO: return "NFO";
        case Exchange::BFO: return "BFO";
        case Exchange::CDS: return "CDS";
        case Exchange::BCD: return "BCD";
        case Exchange::MCX: return "MCX";
        case Exchange::INDICES: return "INDICES";
        default: return "UNKNOWN";
    }
}

constexpr const char* to_string(OrderType t) {
    switch (t) {
        case OrderType::MARKET: return "MARKET";
        case OrderType::LIMIT: return "LIMIT";
        case OrderType::SL: return "SL";
        case OrderType::SL_M: return "SL-M";
        default: return "UNKNOWN";
    }
}

constexpr const char* to_string(TransactionType t) {
    switch (t) {
        case TransactionType::BUY: return "BUY";
        case TransactionType::SELL: return "SELL";
        default: return "UNKNOWN";
    }
}

constexpr const char* to_string(ProductType t) {
    switch (t) {
        case ProductType::CNC: return "CNC";
        case ProductType::MIS: return "MIS";
        case ProductType::NRML: return "NRML";
        default: return "UNKNOWN";
    }
}

constexpr const char* to_string(Validity v) {
    switch (v) {
        case Validity::DAY: return "DAY";
        case Validity::IOC: return "IOC";
        case Validity::TTL: return "TTL";
        default: return "UNKNOWN";
    }
}

constexpr const char* to_string(OrderStatus s) {
    switch (s) {
        case OrderStatus::PENDING: return "PENDING";
        case OrderStatus::OPEN: return "OPEN";
        case OrderStatus::COMPLETE: return "COMPLETE";
        case OrderStatus::CANCELLED: return "CANCELLED";
        case OrderStatus::REJECTED: return "REJECTED";
        case OrderStatus::TRIGGER_PENDING: return "TRIGGER PENDING";
        case OrderStatus::AMO_SUBMITTED: return "AMO REQ RECEIVED";
        case OrderStatus::MODIFIED: return "MODIFIED";
        default: return "UNKNOWN";
    }
}

// =============================================================================
// PARSE HELPERS
// =============================================================================

inline Exchange parse_exchange(const std::string& s) {
    if (s == "NSE") return Exchange::NSE;
    if (s == "BSE") return Exchange::BSE;
    if (s == "NFO") return Exchange::NFO;
    if (s == "BFO") return Exchange::BFO;
    if (s == "CDS") return Exchange::CDS;
    if (s == "BCD") return Exchange::BCD;
    if (s == "MCX") return Exchange::MCX;
    return Exchange::INDICES;
}

inline OrderStatus parse_order_status(const std::string& s) {
    if (s == "PENDING" || s == "VALIDATION PENDING" || s == "PUT ORDER REQ RECEIVED") 
        return OrderStatus::PENDING;
    if (s == "OPEN") return OrderStatus::OPEN;
    if (s == "COMPLETE") return OrderStatus::COMPLETE;
    if (s == "CANCELLED") return OrderStatus::CANCELLED;
    if (s == "REJECTED") return OrderStatus::REJECTED;
    if (s == "TRIGGER PENDING") return OrderStatus::TRIGGER_PENDING;
    if (s == "AMO REQ RECEIVED") return OrderStatus::AMO_SUBMITTED;
    if (s == "MODIFIED") return OrderStatus::MODIFIED;
    return OrderStatus::PENDING;
}

inline InstrumentType parse_instrument_type(const std::string& s) {
    if (s == "EQ") return InstrumentType::EQ;
    if (s == "FUT") return InstrumentType::FUT;
    if (s == "CE") return InstrumentType::CE;
    if (s == "PE") return InstrumentType::PE;
    return InstrumentType::EQ;
}

// =============================================================================
// DATA STRUCTURES - Optimized for cache efficiency
// =============================================================================

// Instrument definition (from instruments API)
struct Instrument {
    uint32_t instrument_token{0};
    uint32_t exchange_token{0};
    std::string tradingsymbol;
    std::string name;
    Exchange exchange{Exchange::NSE};
    InstrumentType instrument_type{InstrumentType::EQ};
    double tick_size{0.0};
    uint32_t lot_size{1};
    double strike{0.0};
    std::string expiry;  // YYYY-MM-DD format
    
    // For quick lookup
    bool is_option() const { 
        return instrument_type == InstrumentType::CE || 
               instrument_type == InstrumentType::PE; 
    }
    bool is_future() const { return instrument_type == InstrumentType::FUT; }
    bool is_call() const { return instrument_type == InstrumentType::CE; }
    bool is_put() const { return instrument_type == InstrumentType::PE; }
};

// OHLC data
struct OHLC {
    double open{0.0};
    double high{0.0};
    double low{0.0};
    double close{0.0};
};

// Market depth entry
struct DepthEntry {
    double price{0.0};
    uint32_t quantity{0};
    uint32_t orders{0};
};

// Full market quote
struct Quote {
    uint32_t instrument_token{0};
    std::string tradingsymbol;
    double last_price{0.0};
    double last_quantity{0.0};
    double average_price{0.0};
    uint64_t volume{0};
    uint64_t buy_quantity{0};
    uint64_t sell_quantity{0};
    double change{0.0};
    double change_percent{0.0};
    OHLC ohlc;
    uint64_t oi{0};           // Open interest
    uint64_t oi_day_high{0};
    uint64_t oi_day_low{0};
    std::array<DepthEntry, 5> buy_depth;
    std::array<DepthEntry, 5> sell_depth;
    std::chrono::system_clock::time_point last_trade_time;
    std::chrono::system_clock::time_point timestamp;
    
    // Derived calculations
    double bid() const { return buy_depth[0].price; }
    double ask() const { return sell_depth[0].price; }
    double spread() const { return ask() - bid(); }
    double mid_price() const { return (bid() + ask()) / 2.0; }
};

// LTP (Last Traded Price) - lightweight
struct LTP {
    uint32_t instrument_token{0};
    double last_price{0.0};
};

// Order request parameters
struct OrderParams {
    std::string tradingsymbol;
    Exchange exchange{Exchange::NFO};
    TransactionType transaction_type{TransactionType::BUY};
    OrderType order_type{OrderType::LIMIT};
    ProductType product{ProductType::NRML};
    Validity validity{Validity::DAY};
    uint32_t quantity{0};
    double price{0.0};
    double trigger_price{0.0};  // For SL orders
    uint32_t disclosed_quantity{0};
    std::string tag;  // Optional order tag (max 20 chars)
    bool is_amo{false};  // After Market Order
    
    // Convenience constructors
    static OrderParams market_order(const std::string& symbol, Exchange ex, 
                                    TransactionType side, uint32_t qty) {
        OrderParams p;
        p.tradingsymbol = symbol;
        p.exchange = ex;
        p.transaction_type = side;
        p.order_type = OrderType::MARKET;
        p.quantity = qty;
        return p;
    }
    
    static OrderParams limit_order(const std::string& symbol, Exchange ex,
                                   TransactionType side, uint32_t qty, double price) {
        OrderParams p;
        p.tradingsymbol = symbol;
        p.exchange = ex;
        p.transaction_type = side;
        p.order_type = OrderType::LIMIT;
        p.quantity = qty;
        p.price = price;
        return p;
    }
    
    static OrderParams sl_order(const std::string& symbol, Exchange ex,
                                TransactionType side, uint32_t qty, 
                                double price, double trigger) {
        OrderParams p;
        p.tradingsymbol = symbol;
        p.exchange = ex;
        p.transaction_type = side;
        p.order_type = OrderType::SL;
        p.quantity = qty;
        p.price = price;
        p.trigger_price = trigger;
        return p;
    }
};

// Order modification parameters
struct ModifyOrderParams {
    std::string order_id;
    std::optional<OrderType> order_type;
    std::optional<uint32_t> quantity;
    std::optional<double> price;
    std::optional<double> trigger_price;
    std::optional<uint32_t> disclosed_quantity;
    std::optional<Validity> validity;
};

// Order response
struct Order {
    std::string order_id;
    std::string exchange_order_id;
    std::string parent_order_id;
    std::string tradingsymbol;
    Exchange exchange{Exchange::NFO};
    TransactionType transaction_type{TransactionType::BUY};
    OrderType order_type{OrderType::LIMIT};
    ProductType product{ProductType::NRML};
    Validity validity{Validity::DAY};
    OrderStatus status{OrderStatus::PENDING};
    uint32_t quantity{0};
    uint32_t filled_quantity{0};
    uint32_t pending_quantity{0};
    uint32_t cancelled_quantity{0};
    double price{0.0};
    double trigger_price{0.0};
    double average_price{0.0};
    uint32_t disclosed_quantity{0};
    std::string status_message;
    std::string tag;
    std::chrono::system_clock::time_point order_timestamp;
    std::chrono::system_clock::time_point exchange_timestamp;
    std::chrono::system_clock::time_point exchange_update_timestamp;
    
    // Convenience methods
    bool is_complete() const { return status == OrderStatus::COMPLETE; }
    bool is_open() const { return status == OrderStatus::OPEN || status == OrderStatus::TRIGGER_PENDING; }
    bool is_rejected() const { return status == OrderStatus::REJECTED; }
    bool is_cancelled() const { return status == OrderStatus::CANCELLED; }
    bool is_pending() const { return status == OrderStatus::PENDING; }
    double get_fill_ratio() const { 
        return quantity > 0 ? static_cast<double>(filled_quantity) / quantity : 0.0; 
    }
};

// Trade (execution)
struct Trade {
    std::string trade_id;
    std::string order_id;
    std::string exchange_order_id;
    std::string tradingsymbol;
    Exchange exchange{Exchange::NFO};
    TransactionType transaction_type{TransactionType::BUY};
    ProductType product{ProductType::NRML};
    uint32_t quantity{0};
    double price{0.0};
    std::chrono::system_clock::time_point fill_timestamp;
};

// Position
struct Position {
    std::string tradingsymbol;
    Exchange exchange{Exchange::NFO};
    ProductType product{ProductType::NRML};
    int32_t quantity{0};         // Net quantity (can be negative for short)
    int32_t overnight_quantity{0};
    int32_t day_buy_quantity{0};
    int32_t day_sell_quantity{0};
    double buy_price{0.0};
    double sell_price{0.0};
    double average_price{0.0};
    double last_price{0.0};
    double pnl{0.0};             // Realized P&L
    double unrealized_pnl{0.0};  // Unrealized P&L
    double m2m{0.0};             // Mark-to-market
    double multiplier{1.0};      // Lot size multiplier
    double close_price{0.0};     // Previous day close
    double value{0.0};           // Position value
    uint32_t instrument_token{0};
    
    // Convenience methods
    bool is_long() const { return quantity > 0; }
    bool is_short() const { return quantity < 0; }
    bool is_flat() const { return quantity == 0; }
    int32_t abs_quantity() const { return quantity >= 0 ? quantity : -quantity; }
    double total_pnl() const { return pnl + unrealized_pnl; }
};

// Holdings (for equity delivery)
struct Holding {
    std::string tradingsymbol;
    Exchange exchange{Exchange::NSE};
    std::string isin;
    uint32_t quantity{0};
    uint32_t t1_quantity{0};     // T+1 quantity
    uint32_t realised_quantity{0};
    double average_price{0.0};
    double last_price{0.0};
    double close_price{0.0};
    double pnl{0.0};
    double day_change{0.0};
    double day_change_percent{0.0};
    uint32_t instrument_token{0};
};

// Margin details
struct Margin {
    double available_cash{0.0};
    double available_collateral{0.0};
    double available_intraday{0.0};
    double available_live_balance{0.0};
    double utilised_debits{0.0};
    double utilised_exposure{0.0};
    double utilised_m2m{0.0};
    double utilised_option_premium{0.0};
    double utilised_payout{0.0};
    double utilised_span{0.0};
    double utilised_holding_sales{0.0};
    double utilised_turnover{0.0};
    double net{0.0};
    
    double total_available() const {
        return available_cash + available_collateral + available_intraday;
    }
    
    double total_utilised() const {
        return utilised_debits + utilised_exposure + utilised_span + 
               utilised_option_premium + utilised_m2m;
    }
};

// Full margin response (equity + commodity)
struct Margins {
    Margin equity;
    Margin commodity;
};

// User profile
struct UserProfile {
    std::string user_id;
    std::string user_name;
    std::string user_shortname;
    std::string email;
    std::string user_type;
    std::string broker;
    std::vector<std::string> exchanges;
    std::vector<std::string> products;
    std::vector<std::string> order_types;
};

// API session/token info
struct Session {
    std::string user_id;
    std::string access_token;
    std::string public_token;
    std::string refresh_token;
    std::string enctoken;
    std::string login_time;
    std::chrono::system_clock::time_point token_expiry;
    
    bool is_valid() const {
        return !access_token.empty() && 
               std::chrono::system_clock::now() < token_expiry;
    }
};

// =============================================================================
// INSTRUMENT LOOKUP STRUCTURES (for fast O(1) access)
// =============================================================================

// Token to instrument mapping
using InstrumentMap = std::unordered_map<uint32_t, Instrument>;

// Symbol to token mapping (e.g., "NIFTY24JAN22000CE" -> 12345678)
using SymbolToTokenMap = std::unordered_map<std::string, uint32_t>;

// Strike-wise option chain
struct OptionChainEntry {
    std::optional<Instrument> call;
    std::optional<Instrument> put;
    double strike{0.0};
};

using OptionChain = std::unordered_map<double, OptionChainEntry>;  // strike -> entry

// =============================================================================
// API RESPONSE WRAPPER
// =============================================================================

template<typename T>
struct ApiResponse {
    bool success{false};
    std::string status;
    std::string error_type;
    std::string message;
    T data;
    std::chrono::microseconds latency{0};
    
    explicit operator bool() const { return success; }
};

// =============================================================================
// RATE LIMIT TRACKING
// =============================================================================

struct RateLimitInfo {
    uint32_t requests_per_second{3};
    uint32_t requests_per_minute{180};
    std::chrono::steady_clock::time_point last_request;
    uint32_t requests_this_second{0};
    uint32_t requests_this_minute{0};
};

} // namespace mft::broker


