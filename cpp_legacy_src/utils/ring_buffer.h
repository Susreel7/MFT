#pragma once

/**
 * @file ring_buffer.h
 * @brief High-Performance Lock-Free Ring Buffers for MFT Trading System
 * 
 * Designed for ultra-low latency with:
 * - Lock-free SPSC (Single-Producer Single-Consumer)
 * - Lock-free MPMC (Multi-Producer Multi-Consumer)
 * - Cache-line padding to prevent false sharing
 * - Optimized batch operations for throughput
 * - Large default sizes for high-frequency data
 */

#include <atomic>
#include <array>
#include <cstddef>
#include <optional>
#include <memory>
#include <new>
#include <type_traits>
#include <cstring>

namespace mft {
namespace utils {

// =============================================================================
// MFT Performance Constants
// =============================================================================

/**
 * @brief Cache line size for padding
 */
#ifdef __cpp_lib_hardware_interference_size
    constexpr size_t CACHE_LINE_SIZE = std::hardware_destructive_interference_size;
#else
    constexpr size_t CACHE_LINE_SIZE = 64;
#endif

/**
 * @brief MFT Buffer Size Recommendations
 * Sized for handling 1000s of operations per millisecond
 */
struct MFTBufferSizes {
    // Market data ticks (highest volume)
    static constexpr size_t TICK_BUFFER = 1 << 20;      // 1M entries (~1 million ticks)
    
    // Order book updates
    static constexpr size_t ORDERBOOK_BUFFER = 1 << 18; // 256K entries
    
    // Orders and trades
    static constexpr size_t ORDER_BUFFER = 1 << 16;     // 64K entries
    
    // Signals and events
    static constexpr size_t EVENT_BUFFER = 1 << 14;     // 16K entries
    
    // Feature vectors
    static constexpr size_t FEATURE_BUFFER = 1 << 12;   // 4K entries
    
    // Default for general use
    static constexpr size_t DEFAULT = 1 << 16;          // 64K entries
    
    // Rolling window sizes
    static constexpr size_t ROLLING_TICKS = 1 << 14;    // 16K ticks
    static constexpr size_t ROLLING_BARS = 1 << 10;     // 1K bars
};

// =============================================================================
// Lock-Free SPSC Ring Buffer (Optimized)
// =============================================================================

/**
 * @brief Ultra-low latency SPSC ring buffer
 * 
 * Optimized for:
 * - Single producer, single consumer (market data pipeline)
 * - Zero-copy batch operations
 * - Minimal memory barriers
 * 
 * @tparam T Element type
 * @tparam Capacity Buffer capacity (must be power of 2)
 */
template<typename T, size_t Capacity = MFTBufferSizes::DEFAULT>
class SPSCRingBuffer {
    static_assert((Capacity & (Capacity - 1)) == 0, "Capacity must be a power of 2");
    static_assert(Capacity >= 64, "Capacity must be at least 64 for MFT workloads");
    
public:
    SPSCRingBuffer() : head_(0), cached_tail_(0), tail_(0), cached_head_(0) {
        // Pre-fault memory for predictable latency
        std::memset(buffer_.data(), 0, sizeof(buffer_));
    }
    
    ~SPSCRingBuffer() = default;
    
    SPSCRingBuffer(const SPSCRingBuffer&) = delete;
    SPSCRingBuffer& operator=(const SPSCRingBuffer&) = delete;
    SPSCRingBuffer(SPSCRingBuffer&&) = delete;
    SPSCRingBuffer& operator=(SPSCRingBuffer&&) = delete;
    
    // =========================================================================
    // Producer Operations (called from producer thread only)
    // =========================================================================
    
    /**
     * @brief Try to push an element
     * @return true if pushed, false if full
     */
    bool tryPush(const T& value) noexcept {
        const size_t current_head = head_.load(std::memory_order_relaxed);
        const size_t next_head = increment(current_head);
        
        // Check cached tail first (avoid atomic load)
        if (next_head == cached_tail_) {
            cached_tail_ = tail_.load(std::memory_order_acquire);
            if (next_head == cached_tail_) {
                return false;  // Buffer full
            }
        }
        
        buffer_[current_head] = value;
        head_.store(next_head, std::memory_order_release);
        return true;
    }
    
    /**
     * @brief Try to push (move version)
     */
    bool tryPush(T&& value) noexcept {
        const size_t current_head = head_.load(std::memory_order_relaxed);
        const size_t next_head = increment(current_head);
        
        if (next_head == cached_tail_) {
            cached_tail_ = tail_.load(std::memory_order_acquire);
            if (next_head == cached_tail_) {
                return false;
            }
        }
        
        buffer_[current_head] = std::move(value);
        head_.store(next_head, std::memory_order_release);
        return true;
    }
    
    /**
     * @brief Push with spin-wait (use with caution)
     */
    void push(const T& value) noexcept {
        while (!tryPush(value)) {
            _mm_pause();  // CPU hint for spin-wait
        }
    }
    
    /**
     * @brief Batch push for high throughput
     * @return Number of elements pushed
     */
    size_t tryPushBatch(const T* data, size_t count) noexcept {
        const size_t current_head = head_.load(std::memory_order_relaxed);
        
        // Calculate available space
        cached_tail_ = tail_.load(std::memory_order_acquire);
        const size_t available = (cached_tail_ - current_head - 1) & kMask;
        const size_t to_push = std::min(count, available);
        
        if (to_push == 0) return 0;
        
        // Copy data (may wrap around)
        const size_t first_chunk = std::min(to_push, Capacity - current_head);
        std::memcpy(&buffer_[current_head], data, first_chunk * sizeof(T));
        
        if (to_push > first_chunk) {
            std::memcpy(&buffer_[0], data + first_chunk, (to_push - first_chunk) * sizeof(T));
        }
        
        head_.store((current_head + to_push) & kMask, std::memory_order_release);
        return to_push;
    }
    
    /**
     * @brief Reserve space for direct write (zero-copy)
     * @return Pointer to write location, or nullptr if no space
     */
    T* reserve() noexcept {
        const size_t current_head = head_.load(std::memory_order_relaxed);
        const size_t next_head = increment(current_head);
        
        if (next_head == cached_tail_) {
            cached_tail_ = tail_.load(std::memory_order_acquire);
            if (next_head == cached_tail_) {
                return nullptr;
            }
        }
        
        return &buffer_[current_head];
    }
    
    /**
     * @brief Commit after reserve()
     */
    void commit() noexcept {
        const size_t current_head = head_.load(std::memory_order_relaxed);
        head_.store(increment(current_head), std::memory_order_release);
    }
    
    // =========================================================================
    // Consumer Operations (called from consumer thread only)
    // =========================================================================
    
    /**
     * @brief Try to pop an element
     * @return true if popped, false if empty
     */
    bool tryPop(T& value) noexcept {
        const size_t current_tail = tail_.load(std::memory_order_relaxed);
        
        // Check cached head first
        if (current_tail == cached_head_) {
            cached_head_ = head_.load(std::memory_order_acquire);
            if (current_tail == cached_head_) {
                return false;  // Buffer empty
            }
        }
        
        value = std::move(buffer_[current_tail]);
        tail_.store(increment(current_tail), std::memory_order_release);
        return true;
    }
    
    /**
     * @brief Try to pop as optional
     */
    std::optional<T> tryPop() noexcept {
        T value;
        if (tryPop(value)) {
            return std::move(value);
        }
        return std::nullopt;
    }
    
    /**
     * @brief Pop with spin-wait
     */
    T pop() noexcept {
        T value;
        while (!tryPop(value)) {
            _mm_pause();
        }
        return value;
    }
    
    /**
     * @brief Batch pop for high throughput
     * @return Number of elements popped
     */
    size_t tryPopBatch(T* data, size_t max_count) noexcept {
        const size_t current_tail = tail_.load(std::memory_order_relaxed);
        
        cached_head_ = head_.load(std::memory_order_acquire);
        const size_t available = (cached_head_ - current_tail) & kMask;
        const size_t to_pop = std::min(max_count, available);
        
        if (to_pop == 0) return 0;
        
        // Copy data (may wrap around)
        const size_t first_chunk = std::min(to_pop, Capacity - current_tail);
        std::memcpy(data, &buffer_[current_tail], first_chunk * sizeof(T));
        
        if (to_pop > first_chunk) {
            std::memcpy(data + first_chunk, &buffer_[0], (to_pop - first_chunk) * sizeof(T));
        }
        
        tail_.store((current_tail + to_pop) & kMask, std::memory_order_release);
        return to_pop;
    }
    
    /**
     * @brief Peek without consuming
     */
    const T* peek() const noexcept {
        const size_t current_tail = tail_.load(std::memory_order_relaxed);
        const size_t current_head = head_.load(std::memory_order_acquire);
        
        if (current_tail == current_head) {
            return nullptr;
        }
        
        return &buffer_[current_tail];
    }
    
    /**
     * @brief Peek multiple elements
     * @return Number of elements available to peek
     */
    size_t peekBatch(const T** data, size_t* contiguous_count) const noexcept {
        const size_t current_tail = tail_.load(std::memory_order_relaxed);
        const size_t current_head = head_.load(std::memory_order_acquire);
        
        const size_t available = (current_head - current_tail) & kMask;
        if (available == 0) {
            *data = nullptr;
            *contiguous_count = 0;
            return 0;
        }
        
        *data = &buffer_[current_tail];
        *contiguous_count = std::min(available, Capacity - current_tail);
        return available;
    }
    
    // =========================================================================
    // Status (can be called from any thread, approximate)
    // =========================================================================
    
    bool empty() const noexcept {
        return head_.load(std::memory_order_acquire) == tail_.load(std::memory_order_acquire);
    }
    
    bool full() const noexcept {
        return increment(head_.load(std::memory_order_acquire)) == 
               tail_.load(std::memory_order_acquire);
    }
    
    size_t size() const noexcept {
        return (head_.load(std::memory_order_acquire) - 
                tail_.load(std::memory_order_acquire)) & kMask;
    }
    
    constexpr size_t capacity() const noexcept { return Capacity - 1; }
    
    size_t available() const noexcept { return capacity() - size(); }
    
    void clear() noexcept {
        head_.store(0, std::memory_order_release);
        tail_.store(0, std::memory_order_release);
        cached_head_ = 0;
        cached_tail_ = 0;
    }
    
private:
    static constexpr size_t kMask = Capacity - 1;
    
    static size_t increment(size_t index) noexcept {
        return (index + 1) & kMask;
    }
    
    // Cache-line aligned for minimal false sharing
    alignas(CACHE_LINE_SIZE) std::atomic<size_t> head_;
    alignas(CACHE_LINE_SIZE) size_t cached_tail_;  // Producer's cached view of tail
    alignas(CACHE_LINE_SIZE) std::atomic<size_t> tail_;
    alignas(CACHE_LINE_SIZE) size_t cached_head_;  // Consumer's cached view of head
    alignas(CACHE_LINE_SIZE) std::array<T, Capacity> buffer_;
};

// =============================================================================
// Lock-Free MPMC Ring Buffer
// =============================================================================

/**
 * @brief Multi-Producer Multi-Consumer lock-free ring buffer
 * 
 * For scenarios where multiple threads produce or consume:
 * - Multiple market data handlers
 * - Multiple order processors
 * 
 * @tparam T Element type
 * @tparam Capacity Buffer capacity (must be power of 2)
 */
template<typename T, size_t Capacity = MFTBufferSizes::DEFAULT>
class MPMCRingBuffer {
    static_assert((Capacity & (Capacity - 1)) == 0, "Capacity must be a power of 2");
    
    struct Slot {
        std::atomic<size_t> sequence;
        T data;
    };
    
public:
    MPMCRingBuffer() : head_(0), tail_(0) {
        for (size_t i = 0; i < Capacity; ++i) {
            slots_[i].sequence.store(i, std::memory_order_relaxed);
        }
    }
    
    ~MPMCRingBuffer() = default;
    
    MPMCRingBuffer(const MPMCRingBuffer&) = delete;
    MPMCRingBuffer& operator=(const MPMCRingBuffer&) = delete;
    
    /**
     * @brief Try to push (multiple producers safe)
     */
    bool tryPush(const T& value) noexcept {
        size_t head = head_.load(std::memory_order_relaxed);
        
        while (true) {
            Slot& slot = slots_[head & kMask];
            size_t seq = slot.sequence.load(std::memory_order_acquire);
            intptr_t diff = static_cast<intptr_t>(seq) - static_cast<intptr_t>(head);
            
            if (diff == 0) {
                if (head_.compare_exchange_weak(head, head + 1, std::memory_order_relaxed)) {
                    slot.data = value;
                    slot.sequence.store(head + 1, std::memory_order_release);
                    return true;
                }
            } else if (diff < 0) {
                return false;  // Full
            } else {
                head = head_.load(std::memory_order_relaxed);
            }
        }
    }
    
    bool tryPush(T&& value) noexcept {
        size_t head = head_.load(std::memory_order_relaxed);
        
        while (true) {
            Slot& slot = slots_[head & kMask];
            size_t seq = slot.sequence.load(std::memory_order_acquire);
            intptr_t diff = static_cast<intptr_t>(seq) - static_cast<intptr_t>(head);
            
            if (diff == 0) {
                if (head_.compare_exchange_weak(head, head + 1, std::memory_order_relaxed)) {
                    slot.data = std::move(value);
                    slot.sequence.store(head + 1, std::memory_order_release);
                    return true;
                }
            } else if (diff < 0) {
                return false;
            } else {
                head = head_.load(std::memory_order_relaxed);
            }
        }
    }
    
    /**
     * @brief Try to pop (multiple consumers safe)
     */
    bool tryPop(T& value) noexcept {
        size_t tail = tail_.load(std::memory_order_relaxed);
        
        while (true) {
            Slot& slot = slots_[tail & kMask];
            size_t seq = slot.sequence.load(std::memory_order_acquire);
            intptr_t diff = static_cast<intptr_t>(seq) - static_cast<intptr_t>(tail + 1);
            
            if (diff == 0) {
                if (tail_.compare_exchange_weak(tail, tail + 1, std::memory_order_relaxed)) {
                    value = std::move(slot.data);
                    slot.sequence.store(tail + Capacity, std::memory_order_release);
                    return true;
                }
            } else if (diff < 0) {
                return false;  // Empty
            } else {
                tail = tail_.load(std::memory_order_relaxed);
            }
        }
    }
    
    std::optional<T> tryPop() noexcept {
        T value;
        if (tryPop(value)) {
            return std::move(value);
        }
        return std::nullopt;
    }
    
    bool empty() const noexcept {
        return head_.load(std::memory_order_acquire) == tail_.load(std::memory_order_acquire);
    }
    
    size_t size() const noexcept {
        return head_.load(std::memory_order_acquire) - tail_.load(std::memory_order_acquire);
    }
    
    constexpr size_t capacity() const noexcept { return Capacity; }
    
private:
    static constexpr size_t kMask = Capacity - 1;
    
    alignas(CACHE_LINE_SIZE) std::atomic<size_t> head_;
    alignas(CACHE_LINE_SIZE) std::atomic<size_t> tail_;
    alignas(CACHE_LINE_SIZE) std::array<Slot, Capacity> slots_;
};

// =============================================================================
// Overwriting Ring Buffer (Rolling Window)
// =============================================================================

/**
 * @brief Ring buffer that overwrites oldest data when full
 * Thread-safe for single writer
 */
template<typename T, size_t Capacity = MFTBufferSizes::ROLLING_TICKS>
class OverwritingRingBuffer {
public:
    OverwritingRingBuffer() : head_(0), size_(0) {
        std::memset(buffer_.data(), 0, sizeof(buffer_));
    }
    
    void push(const T& value) noexcept {
        buffer_[head_] = value;
        head_ = (head_ + 1) & kMask;
        if (size_ < Capacity) ++size_;
    }
    
    void push(T&& value) noexcept {
        buffer_[head_] = std::move(value);
        head_ = (head_ + 1) & kMask;
        if (size_ < Capacity) ++size_;
    }
    
    /**
     * @brief Batch push for efficiency
     */
    void pushBatch(const T* data, size_t count) noexcept {
        for (size_t i = 0; i < count; ++i) {
            push(data[i]);
        }
    }
    
    /**
     * @brief Get element at index (0 = oldest)
     */
    const T& at(size_t index) const noexcept {
        size_t actual_index = (head_ - size_ + index) & kMask;
        return buffer_[actual_index];
    }
    
    /**
     * @brief Get element relative to newest (-1 = newest, -2 = second newest, etc.)
     */
    const T& relative(int offset) const noexcept {
        size_t actual_index = (head_ + offset) & kMask;
        return buffer_[actual_index];
    }
    
    const T& front() const noexcept { return at(0); }
    const T& back() const noexcept { return relative(-1); }
    
    /**
     * @brief Get pointer to contiguous data (for vectorized operations)
     * Note: May need to handle wrap-around separately
     */
    const T* data() const noexcept { return buffer_.data(); }
    
    /**
     * @brief Copy recent N elements to output array
     */
    size_t copyRecent(T* output, size_t n) const noexcept {
        n = std::min(n, size_);
        for (size_t i = 0; i < n; ++i) {
            output[i] = at(size_ - n + i);
        }
        return n;
    }
    
    size_t size() const noexcept { return size_; }
    bool empty() const noexcept { return size_ == 0; }
    bool full() const noexcept { return size_ == Capacity; }
    constexpr size_t capacity() const noexcept { return Capacity; }
    
    void clear() noexcept {
        head_ = 0;
        size_ = 0;
    }
    
    // Iterator support
    class iterator {
    public:
        using iterator_category = std::forward_iterator_tag;
        using value_type = T;
        using difference_type = std::ptrdiff_t;
        using pointer = const T*;
        using reference = const T&;
        
        iterator(const OverwritingRingBuffer* buf, size_t pos) : buffer_(buf), pos_(pos) {}
        
        reference operator*() const { return buffer_->at(pos_); }
        pointer operator->() const { return &buffer_->at(pos_); }
        
        iterator& operator++() { ++pos_; return *this; }
        iterator operator++(int) { iterator tmp = *this; ++pos_; return tmp; }
        
        bool operator==(const iterator& other) const { return pos_ == other.pos_; }
        bool operator!=(const iterator& other) const { return pos_ != other.pos_; }
        
    private:
        const OverwritingRingBuffer* buffer_;
        size_t pos_;
    };
    
    iterator begin() const { return iterator(this, 0); }
    iterator end() const { return iterator(this, size_); }
    
private:
    static constexpr size_t kMask = Capacity - 1;
    
    alignas(CACHE_LINE_SIZE) std::array<T, Capacity> buffer_;
    size_t head_;
    size_t size_;
};

// =============================================================================
// Type Aliases for MFT Use Cases
// =============================================================================

// Market data tick buffers (highest throughput)
template<typename T> using TickBuffer = SPSCRingBuffer<T, MFTBufferSizes::TICK_BUFFER>;
template<typename T> using TickBufferMPMC = MPMCRingBuffer<T, MFTBufferSizes::TICK_BUFFER>;

// Order book update buffers
template<typename T> using OrderBookBuffer = SPSCRingBuffer<T, MFTBufferSizes::ORDERBOOK_BUFFER>;

// Order and trade buffers
template<typename T> using OrderBuffer = SPSCRingBuffer<T, MFTBufferSizes::ORDER_BUFFER>;
template<typename T> using OrderBufferMPMC = MPMCRingBuffer<T, MFTBufferSizes::ORDER_BUFFER>;

// Event and signal buffers
template<typename T> using EventBuffer = SPSCRingBuffer<T, MFTBufferSizes::EVENT_BUFFER>;

// Feature vector buffers
template<typename T> using FeatureBuffer = SPSCRingBuffer<T, MFTBufferSizes::FEATURE_BUFFER>;

// Rolling window buffers
template<typename T> using RollingTickBuffer = OverwritingRingBuffer<T, MFTBufferSizes::ROLLING_TICKS>;
template<typename T> using RollingBarBuffer = OverwritingRingBuffer<T, MFTBufferSizes::ROLLING_BARS>;

// Legacy aliases (for compatibility)
template<typename T> using RingBuffer64K = SPSCRingBuffer<T, 65536>;
template<typename T> using RingBuffer256K = SPSCRingBuffer<T, 262144>;
template<typename T> using RingBuffer1M = SPSCRingBuffer<T, 1048576>;

} // namespace utils
} // namespace mft

// Platform-specific pause instruction
#ifndef _mm_pause
#ifdef _MSC_VER
#include <intrin.h>
#define _mm_pause() _mm_pause()
#elif defined(__x86_64__) || defined(__i386__)
#define _mm_pause() __builtin_ia32_pause()
#else
#define _mm_pause() std::this_thread::yield()
#endif
#endif
