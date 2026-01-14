// =============================================================================
// MFT Trading System - Order Book Implementation
// =============================================================================
// Ultra-low latency L2 order book with thread-safe updates and real-time
// metrics calculation. Designed for MFT-grade performance requirements.
// =============================================================================

#pragma once

#include "price_level.h"
#include "../utils/logger.h"

#include <shared_mutex>
#include <mutex>
#include <atomic>
#include <functional>
#include <string>
#include <chrono>
#include <optional>
#include <memory>

namespace mft::orderbook {

// =============================================================================
// ORDER BOOK UPDATE TYPE
// =============================================================================

enum class UpdateType : uint8_t {
    SNAPSHOT,           // Full book snapshot
    INCREMENTAL,        // Incremental update
    TRADE,              // Trade execution
    OI_UPDATE,          // Open interest update
    CLEAR               // Clear book
};

// =============================================================================
// ORDER BOOK UPDATE MESSAGE
// =============================================================================
// Message structure for incoming order book updates.

struct alignas(CACHE_LINE_SIZE) OrderBookUpdate {
    uint32_t instrument_token{0};
    UpdateType type{UpdateType::SNAPSHOT};
    int64_t timestamp_ns{0};
    int64_t exchange_timestamp_ns{0};
    uint64_t sequence_number{0};
    
    // For SNAPSHOT/INCREMENTAL updates
    std::array<PriceLevel, L2_DEPTH> bids{};
    std::array<PriceLevel, L2_DEPTH> asks{};
    
    // For TRADE updates
    double trade_price{0.0};
    int64_t trade_quantity{0};
    bool is_buy{false};             // Trade direction (if available)
    
    // For OI updates
    int64_t open_interest{0};
    
    // Validity
    [[nodiscard]] bool is_valid() const noexcept {
        return instrument_token > 0 && timestamp_ns > 0;
    }
};

// =============================================================================
// ORDER BOOK CALLBACKS
// =============================================================================

using OnSnapshotCallback = std::function<void(const L2Snapshot&)>;
using OnTradeCallback = std::function<void(uint32_t instrument, double price, 
                                           int64_t qty, bool is_buy, int64_t timestamp_ns)>;
using OnOIChangeCallback = std::function<void(uint32_t instrument, int64_t oi, 
                                              int64_t change, int64_t timestamp_ns)>;
using OnSpreadAlertCallback = std::function<void(uint32_t instrument, double spread, 
                                                 double spread_bps, int64_t timestamp_ns)>;

// =============================================================================
// ORDER BOOK CLASS
// =============================================================================
// Thread-safe L2 order book with integrated metrics calculation.

class alignas(CACHE_LINE_SIZE) OrderBook {
public:
    // ==========================================================================
    // CONSTRUCTOR / DESTRUCTOR
    // ==========================================================================
    
    explicit OrderBook(uint32_t instrument_token, 
                       const std::string& symbol = "",
                       int64_t vwap_window_ns = 300'000'000'000LL)  // 5 minutes default
        : instrument_token_(instrument_token)
        , symbol_(symbol)
        , vwap_window_ns_(vwap_window_ns)
    {
        reset();
    }
    
    ~OrderBook() = default;
    
    // Non-copyable, movable
    OrderBook(const OrderBook&) = delete;
    OrderBook& operator=(const OrderBook&) = delete;
    OrderBook(OrderBook&&) noexcept = default;
    OrderBook& operator=(OrderBook&&) noexcept = default;
    
    // ==========================================================================
    // ACCESSORS
    // ==========================================================================
    
    [[nodiscard]] uint32_t instrument_token() const noexcept { 
        return instrument_token_; 
    }
    
    [[nodiscard]] const std::string& symbol() const noexcept { 
        return symbol_; 
    }
    
    [[nodiscard]] uint64_t sequence_number() const noexcept { 
        return sequence_number_.load(std::memory_order_acquire); 
    }
    
    [[nodiscard]] uint64_t update_count() const noexcept { 
        return update_count_.load(std::memory_order_relaxed); 
    }
    
    // ==========================================================================
    // UPDATE OPERATIONS
    // ==========================================================================
    
    // Apply a book update (thread-safe)
    bool apply_update(const OrderBookUpdate& update) {
        if (update.instrument_token != instrument_token_) {
            return false;
        }
        
        // Record processing start time for latency tracking
        const auto start_time = std::chrono::steady_clock::now();
        
        std::unique_lock lock(mutex_);
        
        switch (update.type) {
            case UpdateType::SNAPSHOT:
                apply_snapshot_locked(update);
                break;
                
            case UpdateType::INCREMENTAL:
                apply_incremental_locked(update);
                break;
                
            case UpdateType::TRADE:
                apply_trade_locked(update);
                break;
                
            case UpdateType::OI_UPDATE:
                apply_oi_update_locked(update);
                break;
                
            case UpdateType::CLEAR:
                reset_locked();
                break;
        }
        
        // Update sequence and count
        sequence_number_.store(update.sequence_number, std::memory_order_release);
        update_count_.fetch_add(1, std::memory_order_relaxed);
        last_update_ns_.store(update.timestamp_ns, std::memory_order_release);
        
        lock.unlock();
        
        // Record latency
        const auto end_time = std::chrono::steady_clock::now();
        const auto latency_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
            end_time - start_time).count();
        latency_tracker_.record(latency_ns);
        
        return true;
    }
    
    // ==========================================================================
    // SNAPSHOT ACCESS (Thread-Safe)
    // ==========================================================================
    
    // Get a copy of the current L2 snapshot
    [[nodiscard]] L2Snapshot get_snapshot() const {
        std::shared_lock lock(mutex_);
        return snapshot_;
    }
    
    // Execute a function with read access to the snapshot
    template<typename Func>
    auto with_snapshot(Func&& func) const {
        std::shared_lock lock(mutex_);
        return func(snapshot_);
    }
    
    // ==========================================================================
    // METRICS ACCESS (Thread-Safe)
    // ==========================================================================
    
    // Get current VWAP
    [[nodiscard]] double get_vwap() const {
        std::shared_lock lock(mutex_);
        return vwap_data_.vwap;
    }
    
    // Get VWAP data structure
    [[nodiscard]] VWAPData get_vwap_data() const {
        std::shared_lock lock(mutex_);
        return vwap_data_;
    }
    
    // Get current open interest
    [[nodiscard]] int64_t get_open_interest() const {
        std::shared_lock lock(mutex_);
        return oi_data_.current_oi;
    }
    
    // Get open interest data
    [[nodiscard]] OpenInterestData get_oi_data() const {
        std::shared_lock lock(mutex_);
        return oi_data_;
    }
    
    // Get bid-ask spread
    [[nodiscard]] double get_spread() const {
        std::shared_lock lock(mutex_);
        return snapshot_.spread;
    }
    
    // Get spread in basis points
    [[nodiscard]] double get_spread_bps() const {
        std::shared_lock lock(mutex_);
        return snapshot_.spread_bps;
    }
    
    // Get order flow imbalance
    [[nodiscard]] double get_imbalance() const {
        std::shared_lock lock(mutex_);
        return snapshot_.imbalance();
    }
    
    // Get order flow data
    [[nodiscard]] OrderFlowData get_order_flow_data() const {
        std::shared_lock lock(mutex_);
        return order_flow_;
    }
    
    // Get instrument statistics
    [[nodiscard]] InstrumentStats get_stats() const {
        std::shared_lock lock(mutex_);
        return stats_;
    }
    
    // Get latency tracker (read-only reference)
    [[nodiscard]] const LatencyTracker& get_latency_tracker() const noexcept {
        return latency_tracker_;
    }
    
    // ==========================================================================
    // QUICK ACCESS (Lock-Free for Hot Path)
    // ==========================================================================
    // These methods provide approximate values without locking for
    // low-latency access in hot paths.
    
    [[nodiscard]] double best_bid_approx() const noexcept {
        return best_bid_.load(std::memory_order_relaxed);
    }
    
    [[nodiscard]] double best_ask_approx() const noexcept {
        return best_ask_.load(std::memory_order_relaxed);
    }
    
    [[nodiscard]] double mid_price_approx() const noexcept {
        return mid_price_.load(std::memory_order_relaxed);
    }
    
    [[nodiscard]] double last_price_approx() const noexcept {
        return last_price_.load(std::memory_order_relaxed);
    }
    
    [[nodiscard]] int64_t last_update_ns_approx() const noexcept {
        return last_update_ns_.load(std::memory_order_relaxed);
    }
    
    // ==========================================================================
    // CALLBACKS
    // ==========================================================================
    
    void set_on_snapshot_callback(OnSnapshotCallback callback) {
        std::unique_lock lock(mutex_);
        on_snapshot_ = std::move(callback);
    }
    
    void set_on_trade_callback(OnTradeCallback callback) {
        std::unique_lock lock(mutex_);
        on_trade_ = std::move(callback);
    }
    
    void set_on_oi_change_callback(OnOIChangeCallback callback) {
        std::unique_lock lock(mutex_);
        on_oi_change_ = std::move(callback);
    }
    
    void set_on_spread_alert_callback(OnSpreadAlertCallback callback, 
                                      double alert_threshold_bps = 50.0) {
        std::unique_lock lock(mutex_);
        on_spread_alert_ = std::move(callback);
        spread_alert_threshold_bps_ = alert_threshold_bps;
    }
    
    // ==========================================================================
    // CONTROL OPERATIONS
    // ==========================================================================
    
    void reset() {
        std::unique_lock lock(mutex_);
        reset_locked();
    }
    
    void start_new_session(int64_t timestamp_ns) {
        std::unique_lock lock(mutex_);
        vwap_data_.reset();
        order_flow_.reset();
        stats_.start_new_session(timestamp_ns);
    }
    
    void set_previous_close(double close) {
        std::unique_lock lock(mutex_);
        stats_.set_previous_close(close);
    }
    
private:
    // ==========================================================================
    // PRIVATE UPDATE METHODS (Caller must hold mutex_)
    // ==========================================================================
    
    void apply_snapshot_locked(const OrderBookUpdate& update) {
        // Copy bid/ask levels
        snapshot_.bids = update.bids;
        snapshot_.asks = update.asks;
        snapshot_.instrument_token = update.instrument_token;
        snapshot_.sequence_number = update.sequence_number;
        snapshot_.timestamp_ns = update.timestamp_ns;
        snapshot_.exchange_timestamp_ns = update.exchange_timestamp_ns;
        
        // Calculate summary metrics
        snapshot_.calculate_summary();
        
        // Update atomic quick-access values
        update_atomic_prices_locked();
        
        // Invoke callback
        if (on_snapshot_) {
            on_snapshot_(snapshot_);
        }
        
        // Check spread alert
        check_spread_alert_locked();
    }
    
    void apply_incremental_locked(const OrderBookUpdate& update) {
        // For incremental updates, we replace only non-empty levels
        for (size_t i = 0; i < L2_DEPTH; ++i) {
            if (update.bids[i].is_valid()) {
                snapshot_.bids[i] = update.bids[i];
            }
            if (update.asks[i].is_valid()) {
                snapshot_.asks[i] = update.asks[i];
            }
        }
        
        snapshot_.sequence_number = update.sequence_number;
        snapshot_.timestamp_ns = update.timestamp_ns;
        snapshot_.exchange_timestamp_ns = update.exchange_timestamp_ns;
        
        // Recalculate summary
        snapshot_.calculate_summary();
        
        // Update atomic values
        update_atomic_prices_locked();
        
        // Invoke callback
        if (on_snapshot_) {
            on_snapshot_(snapshot_);
        }
        
        // Check spread alert
        check_spread_alert_locked();
    }
    
    void apply_trade_locked(const OrderBookUpdate& update) {
        const double price = update.trade_price;
        const int64_t qty = update.trade_quantity;
        const bool is_buy = update.is_buy;
        const int64_t timestamp_ns = update.timestamp_ns;
        
        // Update VWAP
        vwap_data_.add_trade(price, qty, timestamp_ns, vwap_window_ns_);
        
        // Update order flow
        order_flow_.add_trade(is_buy, qty, timestamp_ns);
        
        // Update instrument stats
        stats_.update_price(price, qty, timestamp_ns);
        stats_.vwap = vwap_data_.vwap;
        
        // Update last price atomic
        last_price_.store(price, std::memory_order_release);
        
        // Invoke callback
        if (on_trade_) {
            on_trade_(instrument_token_, price, qty, is_buy, timestamp_ns);
        }
    }
    
    void apply_oi_update_locked(const OrderBookUpdate& update) {
        const int64_t prev_oi = oi_data_.current_oi;
        
        oi_data_.update(update.open_interest, update.timestamp_ns);
        stats_.open_interest = update.open_interest;
        stats_.oi_change_pct = oi_data_.day_change_pct;
        
        // Invoke callback if OI changed
        if (on_oi_change_ && update.open_interest != prev_oi) {
            on_oi_change_(instrument_token_, update.open_interest, 
                         update.open_interest - prev_oi, update.timestamp_ns);
        }
    }
    
    void reset_locked() {
        snapshot_.clear();
        vwap_data_.reset();
        oi_data_.reset();
        order_flow_.reset();
        stats_.reset();
        
        stats_.instrument_token = instrument_token_;
        snapshot_.instrument_token = instrument_token_;
        
        // Reset atomics
        best_bid_.store(0.0, std::memory_order_release);
        best_ask_.store(0.0, std::memory_order_release);
        mid_price_.store(0.0, std::memory_order_release);
        last_price_.store(0.0, std::memory_order_release);
        sequence_number_.store(0, std::memory_order_release);
    }
    
    void update_atomic_prices_locked() {
        best_bid_.store(snapshot_.best_bid, std::memory_order_release);
        best_ask_.store(snapshot_.best_ask, std::memory_order_release);
        mid_price_.store(snapshot_.mid_price, std::memory_order_release);
    }
    
    void check_spread_alert_locked() {
        if (on_spread_alert_ && snapshot_.spread_bps > spread_alert_threshold_bps_) {
            on_spread_alert_(instrument_token_, snapshot_.spread, 
                            snapshot_.spread_bps, snapshot_.timestamp_ns);
        }
    }
    
    // ==========================================================================
    // MEMBER VARIABLES
    // ==========================================================================
    
    // Identity
    const uint32_t instrument_token_;
    const std::string symbol_;
    
    // Configuration
    int64_t vwap_window_ns_;
    double spread_alert_threshold_bps_{50.0};
    
    // Synchronization (mutable for const methods)
    mutable std::shared_mutex mutex_;
    
    // Core data (protected by mutex_)
    L2Snapshot snapshot_{};
    VWAPData vwap_data_{};
    OpenInterestData oi_data_{};
    OrderFlowData order_flow_{};
    InstrumentStats stats_{};
    
    // Atomic quick-access values (for lock-free hot path)
    std::atomic<double> best_bid_{0.0};
    std::atomic<double> best_ask_{0.0};
    std::atomic<double> mid_price_{0.0};
    std::atomic<double> last_price_{0.0};
    std::atomic<uint64_t> sequence_number_{0};
    std::atomic<int64_t> last_update_ns_{0};
    std::atomic<uint64_t> update_count_{0};
    
    // Latency tracking (thread-safe internally)
    LatencyTracker latency_tracker_{};
    
    // Callbacks (protected by mutex_)
    OnSnapshotCallback on_snapshot_;
    OnTradeCallback on_trade_;
    OnOIChangeCallback on_oi_change_;
    OnSpreadAlertCallback on_spread_alert_;
};

// =============================================================================
// ORDER BOOK FACTORY
// =============================================================================

class OrderBookFactory {
public:
    static std::unique_ptr<OrderBook> create(uint32_t instrument_token,
                                             const std::string& symbol = "",
                                             int64_t vwap_window_ns = 300'000'000'000LL) {
        return std::make_unique<OrderBook>(instrument_token, symbol, vwap_window_ns);
    }
};

} // namespace mft::orderbook

