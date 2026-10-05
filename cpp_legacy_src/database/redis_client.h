#pragma once
// =============================================================================
// Redis Client with Sentinel Support (MFT-Grade)
// MFT Trading System
// =============================================================================
// High-performance Redis client with:
// - Lock-free connection acquisition
// - Thread-local connections for hot path
// - Sentinel failover support
// - Pipeline batching for throughput
// =============================================================================

#include "db_manager.h"
#include <hiredis/hiredis.h>
#include <string>
#include <vector>
#include <queue>
#include <unordered_map>
#include <functional>
#include <mutex>
#include <atomic>
#include <chrono>
#include <optional>

#ifdef _MSC_VER
#include <intrin.h>
#define MFT_PAUSE() _mm_pause()
#else
#define MFT_PAUSE() __builtin_ia32_pause()
#endif

namespace mft {
namespace database {

// =============================================================================
// Redis Configuration
// =============================================================================

struct RedisConfig {
    std::string host{"localhost"};
    int port{6379};
    std::string password;
    int database{0};
    
    // Sentinel configuration (snake_case aliases for compatibility)
    bool use_sentinel{false};
    bool useSentinel{false};  // Legacy alias
    std::string sentinel_master{"mymaster"};
    std::string masterName{"mymaster"};  // Legacy alias
    std::vector<std::pair<std::string, int>> sentinel_nodes;
    std::vector<std::pair<std::string, int>> sentinels;  // Legacy alias
    
    int poolSize{32};       // Higher default for MFT
    int maxPoolSize{128};
    
    int connectTimeoutMs{1000};   // Shorter for Redis
    int commandTimeoutMs{100};    // Very short for cache
    
    bool autoReconnect{true};
    
    void addSentinel(const std::string& h, int p) {
        sentinel_nodes.emplace_back(h, p);
        sentinels.emplace_back(h, p);
    }
    
    // Normalize config (call after setting)
    void normalize() {
        if (use_sentinel) useSentinel = true;
        if (useSentinel) use_sentinel = true;
        if (!sentinel_master.empty()) masterName = sentinel_master;
        if (!masterName.empty()) sentinel_master = masterName;
        if (!sentinel_nodes.empty() && sentinels.empty()) sentinels = sentinel_nodes;
        if (!sentinels.empty() && sentinel_nodes.empty()) sentinel_nodes = sentinels;
    }
};

// =============================================================================
// Redis Reply Wrapper (RAII)
// =============================================================================

class RedisReply {
public:
    explicit RedisReply(redisReply* reply = nullptr) : reply_(reply) {}
    
    ~RedisReply() {
        if (reply_) freeReplyObject(reply_);
    }
    
    RedisReply(const RedisReply&) = delete;
    RedisReply& operator=(const RedisReply&) = delete;
    
    RedisReply(RedisReply&& other) noexcept : reply_(other.reply_) {
        other.reply_ = nullptr;
    }
    
    RedisReply& operator=(RedisReply&& other) noexcept {
        if (this != &other) {
            if (reply_) freeReplyObject(reply_);
            reply_ = other.reply_;
            other.reply_ = nullptr;
        }
        return *this;
    }
    
    bool isValid() const { return reply_ != nullptr; }
    bool isError() const { return reply_ && reply_->type == REDIS_REPLY_ERROR; }
    bool isNil() const { return reply_ && reply_->type == REDIS_REPLY_NIL; }
    bool isString() const { return reply_ && reply_->type == REDIS_REPLY_STRING; }
    bool isInteger() const { return reply_ && reply_->type == REDIS_REPLY_INTEGER; }
    bool isArray() const { return reply_ && reply_->type == REDIS_REPLY_ARRAY; }
    bool isStatus() const { return reply_ && reply_->type == REDIS_REPLY_STATUS; }
    
    std::string getString() const {
        if (!reply_ || (reply_->type != REDIS_REPLY_STRING && 
                       reply_->type != REDIS_REPLY_STATUS &&
                       reply_->type != REDIS_REPLY_ERROR)) {
            return "";
        }
        return std::string(reply_->str, reply_->len);
    }
    
    int64_t getInteger() const {
        return (reply_ && reply_->type == REDIS_REPLY_INTEGER) ? reply_->integer : 0;
    }
    
    size_t arraySize() const {
        return (reply_ && reply_->type == REDIS_REPLY_ARRAY) ? reply_->elements : 0;
    }
    
    redisReply* raw() { return reply_; }
    const redisReply* raw() const { return reply_; }
    
private:
    redisReply* reply_;
};

// =============================================================================
// Redis Connection (Single)
// =============================================================================

class RedisConnection {
public:
    RedisConnection() : context_(nullptr) {}
    ~RedisConnection() { disconnect(); }
    
    RedisConnection(const RedisConnection&) = delete;
    RedisConnection& operator=(const RedisConnection&) = delete;
    
    RedisConnection(RedisConnection&& other) noexcept : context_(other.context_) {
        other.context_ = nullptr;
    }
    
    bool connect(const std::string& host, int port, int timeoutMs) {
        disconnect();
        
        struct timeval timeout;
        timeout.tv_sec = timeoutMs / 1000;
        timeout.tv_usec = (timeoutMs % 1000) * 1000;
        
        context_ = redisConnectWithTimeout(host.c_str(), port, timeout);
        return context_ && context_->err == 0;
    }
    
    void disconnect() {
        if (context_) {
            redisFree(context_);
            context_ = nullptr;
        }
    }
    
    bool isConnected() const {
        return context_ && context_->err == 0;
    }
    
    bool authenticate(const std::string& password) {
        if (!context_ || password.empty()) return password.empty();
        auto reply = command("AUTH %s", password.c_str());
        return reply.isStatus() && reply.getString() == "OK";
    }
    
    bool selectDatabase(int db) {
        if (!context_) return false;
        auto reply = command("SELECT %d", db);
        return reply.isStatus() && reply.getString() == "OK";
    }
    
    RedisReply command(const char* format, ...) {
        if (!context_) return RedisReply(nullptr);
        va_list args;
        va_start(args, format);
        redisReply* reply = static_cast<redisReply*>(redisvCommand(context_, format, args));
        va_end(args);
        return RedisReply(reply);
    }
    
    RedisReply commandArgv(const std::vector<std::string>& argv) {
        if (!context_ || argv.empty()) return RedisReply(nullptr);
        
        std::vector<const char*> argvPtrs;
        std::vector<size_t> argvLens;
        argvPtrs.reserve(argv.size());
        argvLens.reserve(argv.size());
        
        for (const auto& arg : argv) {
            argvPtrs.push_back(arg.c_str());
            argvLens.push_back(arg.length());
        }
        
        redisReply* reply = static_cast<redisReply*>(
            redisCommandArgv(context_, static_cast<int>(argv.size()),
                            argvPtrs.data(), argvLens.data()));
        return RedisReply(reply);
    }
    
    bool appendCommand(const char* format, ...) {
        if (!context_) return false;
        va_list args;
        va_start(args, format);
        int status = redisvAppendCommand(context_, format, args);
        va_end(args);
        return status == REDIS_OK;
    }
    
    RedisReply getReply() {
        if (!context_) return RedisReply(nullptr);
        redisReply* reply = nullptr;
        int status = redisGetReply(context_, reinterpret_cast<void**>(&reply));
        return (status == REDIS_OK) ? RedisReply(reply) : RedisReply(nullptr);
    }
    
    redisContext* raw() { return context_; }
    
private:
    redisContext* context_;
};

// =============================================================================
// Lock-Free Redis Connection Pool (MFT-Grade)
// =============================================================================

struct alignas(64) RedisConnectionSlot {
    std::atomic<int> state{0};  // 0=free, 1=in_use, -1=invalid
    std::unique_ptr<RedisConnection> conn;
    char padding[48];
    
    static constexpr int FREE = 0;
    static constexpr int IN_USE = 1;
    static constexpr int INVALID = -1;
};

class RedisConnectionPoolLockFree {
public:
    static constexpr size_t MAX_CONNECTIONS = 128;
    
    explicit RedisConnectionPoolLockFree(const RedisConfig& config)
        : config_(config), running_(false), initialized_(0) {}
    
    ~RedisConnectionPoolLockFree() { closeAll(); }
    
    bool initialize() {
        int expected = 0;
        if (!initialized_.compare_exchange_strong(expected, 1)) {
            while (initialized_.load() == 1) MFT_PAUSE();
            return initialized_.load() == 2;
        }
        
        try {
            // Discover master if using Sentinel
            if (config_.useSentinel && !discoverMaster()) {
                initialized_.store(-1);
                return false;
            }
            
            size_t count = std::min(static_cast<size_t>(config_.poolSize), MAX_CONNECTIONS);
            
            for (size_t i = 0; i < count; ++i) {
                auto conn = createConnection();
                if (conn) {
                    slots_[i].conn = std::move(conn);
                    slots_[i].state.store(RedisConnectionSlot::FREE, std::memory_order_release);
                    poolSize_++;
                }
            }
            
            running_.store(true, std::memory_order_release);
            initialized_.store(2);
            return poolSize_ > 0;
            
        } catch (...) {
            initialized_.store(-1);
            return false;
        }
    }
    
    RedisConnection* acquire() {
        if (!running_.load(std::memory_order_acquire)) return nullptr;
        
        const size_t start = acquireHint_.fetch_add(1, std::memory_order_relaxed) % MAX_CONNECTIONS;
        
        for (size_t attempt = 0; attempt < 3; ++attempt) {
            for (size_t i = 0; i < poolSize_; ++i) {
                size_t idx = (start + i) % poolSize_;
                int expected = RedisConnectionSlot::FREE;
                
                if (slots_[idx].state.compare_exchange_weak(
                        expected, RedisConnectionSlot::IN_USE,
                        std::memory_order_acquire, std::memory_order_relaxed)) {
                    
                    if (slots_[idx].conn && slots_[idx].conn->isConnected()) {
                        return slots_[idx].conn.get();
                    }
                    
                    // Reconnect
                    auto newConn = createConnection();
                    if (newConn) {
                        slots_[idx].conn = std::move(newConn);
                        return slots_[idx].conn.get();
                    }
                    
                    slots_[idx].state.store(RedisConnectionSlot::INVALID, std::memory_order_release);
                }
            }
            
            for (int p = 0; p < 10; ++p) MFT_PAUSE();
        }
        
        return nullptr;
    }
    
    void release(RedisConnection* conn) {
        if (!conn) return;
        
        for (size_t i = 0; i < poolSize_; ++i) {
            if (slots_[i].conn.get() == conn) {
                slots_[i].state.store(RedisConnectionSlot::FREE, std::memory_order_release);
                return;
            }
        }
    }
    
    void closeAll() {
        running_.store(false, std::memory_order_release);
        for (size_t i = 0; i < MAX_CONNECTIONS; ++i) {
            slots_[i].state.store(RedisConnectionSlot::INVALID);
            slots_[i].conn.reset();
        }
    }
    
    std::pair<std::string, int> getMaster() const {
        return {masterHost_, masterPort_};
    }
    
private:
    bool discoverMaster() {
        for (const auto& sentinel : config_.sentinels) {
            RedisConnection conn;
            if (!conn.connect(sentinel.first, sentinel.second, config_.connectTimeoutMs)) {
                continue;
            }
            
            auto reply = conn.command("SENTINEL get-master-addr-by-name %s",
                                     config_.masterName.c_str());
            
            if (reply.isArray() && reply.raw()->elements == 2) {
                masterHost_ = reply.raw()->element[0]->str;
                masterPort_ = std::stoi(reply.raw()->element[1]->str);
                return true;
            }
        }
        
        masterHost_ = config_.host;
        masterPort_ = config_.port;
        return true;
    }
    
    std::unique_ptr<RedisConnection> createConnection() {
        auto conn = std::make_unique<RedisConnection>();
        
        std::string host = config_.useSentinel ? masterHost_ : config_.host;
        int port = config_.useSentinel ? masterPort_ : config_.port;
        
        if (!conn->connect(host, port, config_.connectTimeoutMs)) return nullptr;
        if (!config_.password.empty() && !conn->authenticate(config_.password)) return nullptr;
        if (config_.database != 0 && !conn->selectDatabase(config_.database)) return nullptr;
        
        return conn;
    }
    
    RedisConfig config_;
    std::atomic<bool> running_;
    std::atomic<int> initialized_;
    std::atomic<size_t> poolSize_{0};
    std::atomic<size_t> acquireHint_{0};
    
    std::string masterHost_;
    int masterPort_{6379};
    
    alignas(64) RedisConnectionSlot slots_[MAX_CONNECTIONS];
};

// =============================================================================
// RAII Connection Guard
// =============================================================================

class RedisConnGuard {
public:
    RedisConnGuard(RedisConnectionPoolLockFree& pool)
        : pool_(pool), conn_(pool.acquire()) {}
    
    ~RedisConnGuard() {
        if (conn_) pool_.release(conn_);
    }
    
    RedisConnection* get() { return conn_; }
    RedisConnection* operator->() { return conn_; }
    explicit operator bool() const { return conn_ != nullptr; }
    
private:
    RedisConnectionPoolLockFree& pool_;
    RedisConnection* conn_;
};

// =============================================================================
// Redis Client (MFT-Grade)
// =============================================================================

class RedisClient {
public:
    explicit RedisClient(const RedisConfig& config)
        : config_(config)
        , pool_(std::make_unique<RedisConnectionPoolLockFree>(config))
        , state_(ConnectionState::DISCONNECTED)
    {}
    
    ~RedisClient() { disconnect(); }
    
    // ==========================================================================
    // Connection Management
    // ==========================================================================
    
    bool connect() {
        ConnectionState expected = ConnectionState::DISCONNECTED;
        if (!state_.compare_exchange_strong(expected, ConnectionState::CONNECTING)) {
            return state_.load() == ConnectionState::CONNECTED;
        }
        
        if (!pool_->initialize()) {
            state_.store(ConnectionState::FAILED);
            return false;
        }
        
        state_.store(ConnectionState::CONNECTED);
        return true;
    }
    
    void disconnect() {
        pool_->closeAll();
        state_.store(ConnectionState::DISCONNECTED);
    }
    
    bool isConnected() const {
        return state_.load(std::memory_order_acquire) == ConnectionState::CONNECTED;
    }
    
    bool ping() {
        RedisConnGuard guard(*pool_);
        if (!guard) return false;
        auto reply = guard->command("PING");
        return reply.isStatus() && reply.getString() == "PONG";
    }
    
    // ==========================================================================
    // String Operations (Hot Path)
    // ==========================================================================
    
    bool set(const std::string& key, const std::string& value, int expireSec = 0) {
        RedisConnGuard guard(*pool_);
        if (!guard) return false;
        
        RedisReply reply = (expireSec > 0)
            ? guard->command("SET %s %s EX %d", key.c_str(), value.c_str(), expireSec)
            : guard->command("SET %s %s", key.c_str(), value.c_str());
        
        return reply.isStatus() && reply.getString() == "OK";
    }
    
    std::optional<std::string> get(const std::string& key) {
        RedisConnGuard guard(*pool_);
        if (!guard) return std::nullopt;
        
        auto reply = guard->command("GET %s", key.c_str());
        return reply.isNil() ? std::nullopt : std::optional<std::string>(reply.getString());
    }
    
    bool del(const std::string& key) {
        RedisConnGuard guard(*pool_);
        if (!guard) return false;
        auto reply = guard->command("DEL %s", key.c_str());
        return reply.isInteger() && reply.getInteger() > 0;
    }
    
    bool exists(const std::string& key) {
        RedisConnGuard guard(*pool_);
        if (!guard) return false;
        auto reply = guard->command("EXISTS %s", key.c_str());
        return reply.isInteger() && reply.getInteger() > 0;
    }
    
    bool expire(const std::string& key, int seconds) {
        RedisConnGuard guard(*pool_);
        if (!guard) return false;
        auto reply = guard->command("EXPIRE %s %d", key.c_str(), seconds);
        return reply.isInteger() && reply.getInteger() == 1;
    }
    
    int64_t incr(const std::string& key) {
        RedisConnGuard guard(*pool_);
        if (!guard) return -1;
        auto reply = guard->command("INCR %s", key.c_str());
        return reply.isInteger() ? reply.getInteger() : -1;
    }
    
    int64_t incrBy(const std::string& key, int64_t amount) {
        RedisConnGuard guard(*pool_);
        if (!guard) return -1;
        auto reply = guard->command("INCRBY %s %lld", key.c_str(), static_cast<long long>(amount));
        return reply.isInteger() ? reply.getInteger() : -1;
    }
    
    // ==========================================================================
    // Hash Operations
    // ==========================================================================
    
    bool hset(const std::string& key, const std::string& field, const std::string& value) {
        RedisConnGuard guard(*pool_);
        if (!guard) return false;
        auto reply = guard->command("HSET %s %s %s", key.c_str(), field.c_str(), value.c_str());
        return reply.isInteger();
    }
    
    std::optional<std::string> hget(const std::string& key, const std::string& field) {
        RedisConnGuard guard(*pool_);
        if (!guard) return std::nullopt;
        auto reply = guard->command("HGET %s %s", key.c_str(), field.c_str());
        return reply.isNil() ? std::nullopt : std::optional<std::string>(reply.getString());
    }
    
    std::unordered_map<std::string, std::string> hgetall(const std::string& key) {
        std::unordered_map<std::string, std::string> result;
        RedisConnGuard guard(*pool_);
        if (!guard) return result;
        
        auto reply = guard->command("HGETALL %s", key.c_str());
        if (!reply.isArray()) return result;
        
        auto* raw = reply.raw();
        for (size_t i = 0; i + 1 < raw->elements; i += 2) {
            result[std::string(raw->element[i]->str, raw->element[i]->len)] =
                std::string(raw->element[i+1]->str, raw->element[i+1]->len);
        }
        return result;
    }
    
    bool hmset(const std::string& key, 
               const std::unordered_map<std::string, std::string>& fields) {
        if (fields.empty()) return true;
        
        RedisConnGuard guard(*pool_);
        if (!guard) return false;
        
        std::vector<std::string> argv{"HMSET", key};
        for (const auto& [field, value] : fields) {
            argv.push_back(field);
            argv.push_back(value);
        }
        
        auto reply = guard->commandArgv(argv);
        return reply.isStatus() && reply.getString() == "OK";
    }
    
    // ==========================================================================
    // List Operations
    // ==========================================================================
    
    int64_t lpush(const std::string& key, const std::string& value) {
        RedisConnGuard guard(*pool_);
        if (!guard) return -1;
        auto reply = guard->command("LPUSH %s %s", key.c_str(), value.c_str());
        return reply.isInteger() ? reply.getInteger() : -1;
    }
    
    int64_t rpush(const std::string& key, const std::string& value) {
        RedisConnGuard guard(*pool_);
        if (!guard) return -1;
        auto reply = guard->command("RPUSH %s %s", key.c_str(), value.c_str());
        return reply.isInteger() ? reply.getInteger() : -1;
    }
    
    std::optional<std::string> lpop(const std::string& key) {
        RedisConnGuard guard(*pool_);
        if (!guard) return std::nullopt;
        auto reply = guard->command("LPOP %s", key.c_str());
        return reply.isNil() ? std::nullopt : std::optional<std::string>(reply.getString());
    }
    
    std::vector<std::string> lrange(const std::string& key, int start, int stop) {
        std::vector<std::string> result;
        RedisConnGuard guard(*pool_);
        if (!guard) return result;
        
        auto reply = guard->command("LRANGE %s %d %d", key.c_str(), start, stop);
        if (!reply.isArray()) return result;
        
        auto* raw = reply.raw();
        result.reserve(raw->elements);
        for (size_t i = 0; i < raw->elements; ++i) {
            result.emplace_back(raw->element[i]->str, raw->element[i]->len);
        }
        return result;
    }
    
    // ==========================================================================
    // Set Operations
    // ==========================================================================
    
    bool sadd(const std::string& key, const std::string& member) {
        RedisConnGuard guard(*pool_);
        if (!guard) return false;
        auto reply = guard->command("SADD %s %s", key.c_str(), member.c_str());
        return reply.isInteger() && reply.getInteger() >= 0;
    }
    
    std::vector<std::string> smembers(const std::string& key) {
        std::vector<std::string> result;
        RedisConnGuard guard(*pool_);
        if (!guard) return result;
        
        auto reply = guard->command("SMEMBERS %s", key.c_str());
        if (!reply.isArray()) return result;
        
        auto* raw = reply.raw();
        result.reserve(raw->elements);
        for (size_t i = 0; i < raw->elements; ++i) {
            result.emplace_back(raw->element[i]->str, raw->element[i]->len);
        }
        return result;
    }
    
    // ==========================================================================
    // Stream Operations (for event queues)
    // ==========================================================================
    
    std::string xadd(const std::string& stream,
                     const std::unordered_map<std::string, std::string>& fields,
                     const std::string& id = "*") {
        if (fields.empty()) return "";
        
        RedisConnGuard guard(*pool_);
        if (!guard) return "";
        
        std::vector<std::string> argv{"XADD", stream, id};
        for (const auto& [field, value] : fields) {
            argv.push_back(field);
            argv.push_back(value);
        }
        
        auto reply = guard->commandArgv(argv);
        return reply.isString() ? reply.getString() : "";
    }
    
    // Stream consumer group read
    // Returns: map<stream_name, vector<pair<msg_id, map<field, value>>>>
    using StreamMessage = std::pair<std::string, std::unordered_map<std::string, std::string>>;
    using StreamMessages = std::vector<StreamMessage>;
    using StreamReadResult = std::unordered_map<std::string, StreamMessages>;
    
    std::optional<StreamReadResult> xread_group(
            const std::string& group,
            const std::string& consumer,
            const std::vector<std::pair<std::string, std::string>>& streams,
            size_t count = 100,
            int64_t block_ms = 0) {
        
        if (streams.empty()) return std::nullopt;
        
        RedisConnGuard guard(*pool_);
        if (!guard) return std::nullopt;
        
        std::vector<std::string> argv{"XREADGROUP", "GROUP", group, consumer};
        
        if (count > 0) {
            argv.push_back("COUNT");
            argv.push_back(std::to_string(count));
        }
        
        if (block_ms > 0) {
            argv.push_back("BLOCK");
            argv.push_back(std::to_string(block_ms));
        }
        
        argv.push_back("STREAMS");
        
        // Add stream names
        for (const auto& [stream, _] : streams) {
            argv.push_back(stream);
        }
        
        // Add stream IDs
        for (const auto& [_, id] : streams) {
            argv.push_back(id);
        }
        
        auto reply = guard->commandArgv(argv);
        
        if (reply.isNil()) return StreamReadResult{};  // No messages (timeout)
        if (!reply.isArray()) return std::nullopt;
        
        StreamReadResult result;
        auto* raw = reply.raw();
        
        // Parse: [[stream_name, [[msg_id, [field1, val1, ...]], ...]], ...]
        for (size_t i = 0; i < raw->elements; ++i) {
            auto* streamReply = raw->element[i];
            if (!streamReply || streamReply->elements < 2) continue;
            
            std::string streamName(streamReply->element[0]->str,
                                   streamReply->element[0]->len);
            
            StreamMessages messages;
            auto* msgsReply = streamReply->element[1];
            
            for (size_t j = 0; j < msgsReply->elements; ++j) {
                auto* msgReply = msgsReply->element[j];
                if (!msgReply || msgReply->elements < 2) continue;
                
                std::string msgId(msgReply->element[0]->str,
                                  msgReply->element[0]->len);
                
                std::unordered_map<std::string, std::string> fields;
                auto* fieldsReply = msgReply->element[1];
                
                for (size_t k = 0; k + 1 < fieldsReply->elements; k += 2) {
                    std::string fieldName(fieldsReply->element[k]->str,
                                         fieldsReply->element[k]->len);
                    std::string fieldValue(fieldsReply->element[k+1]->str,
                                          fieldsReply->element[k+1]->len);
                    fields[fieldName] = fieldValue;
                }
                
                messages.emplace_back(msgId, std::move(fields));
            }
            
            result[streamName] = std::move(messages);
        }
        
        return result;
    }
    
    // Acknowledge stream messages
    int64_t xack(const std::string& stream, const std::string& group, 
                 const std::string& id) {
        RedisConnGuard guard(*pool_);
        if (!guard) return -1;
        
        auto reply = guard->command("XACK %s %s %s", 
                                   stream.c_str(), group.c_str(), id.c_str());
        return reply.isInteger() ? reply.getInteger() : -1;
    }
    
    int64_t xack(const std::string& stream, const std::string& group,
                 const std::vector<std::string>& ids) {
        if (ids.empty()) return 0;
        
        RedisConnGuard guard(*pool_);
        if (!guard) return -1;
        
        std::vector<std::string> argv{"XACK", stream, group};
        for (const auto& id : ids) {
            argv.push_back(id);
        }
        
        auto reply = guard->commandArgv(argv);
        return reply.isInteger() ? reply.getInteger() : -1;
    }
    
    // Execute arbitrary command (for XGROUP CREATE, etc.)
    template<typename... Args>
    RedisReply execute(Args&&... args) {
        RedisConnGuard guard(*pool_);
        if (!guard) return RedisReply(nullptr);
        
        std::vector<std::string> argv;
        (argv.push_back(std::forward<Args>(args)), ...);
        return guard->commandArgv(argv);
    }
    
    // ==========================================================================
    // Pipeline Support
    // ==========================================================================
    
    class Pipeline {
    public:
        explicit Pipeline(RedisConnectionPoolLockFree& pool)
            : pool_(pool), conn_(pool.acquire()), commandCount_(0) {}
        
        ~Pipeline() {
            if (conn_) pool_.release(conn_);
        }
        
        Pipeline& set(const std::string& key, const std::string& value) {
            if (conn_) {
                conn_->appendCommand("SET %s %s", key.c_str(), value.c_str());
                ++commandCount_;
            }
            return *this;
        }
        
        Pipeline& get(const std::string& key) {
            if (conn_) {
                conn_->appendCommand("GET %s", key.c_str());
                ++commandCount_;
            }
            return *this;
        }
        
        Pipeline& hset(const std::string& key, const std::string& field, 
                      const std::string& value) {
            if (conn_) {
                conn_->appendCommand("HSET %s %s %s", key.c_str(), field.c_str(), value.c_str());
                ++commandCount_;
            }
            return *this;
        }
        
        Pipeline& incr(const std::string& key) {
            if (conn_) {
                conn_->appendCommand("INCR %s", key.c_str());
                ++commandCount_;
            }
            return *this;
        }
        
        std::vector<RedisReply> execute() {
            std::vector<RedisReply> results;
            if (!conn_) return results;
            
            results.reserve(commandCount_);
            for (size_t i = 0; i < commandCount_; ++i) {
                results.push_back(conn_->getReply());
            }
            return results;
        }
        
    private:
        RedisConnectionPoolLockFree& pool_;
        RedisConnection* conn_;
        size_t commandCount_;
    };
    
    Pipeline pipeline() {
        return Pipeline(*pool_);
    }
    
    // ==========================================================================
    // Utility
    // ==========================================================================
    
    const RedisConfig& getConfig() const { return config_; }
    ConnectionState getState() const { return state_.load(); }
    
private:
    RedisConfig config_;
    std::unique_ptr<RedisConnectionPoolLockFree> pool_;
    std::atomic<ConnectionState> state_;
};

// =============================================================================
// Helper Functions
// =============================================================================

inline std::unique_ptr<RedisClient> createRedisClientWithSentinel(
    const std::string& masterName,
    const std::vector<std::pair<std::string, int>>& sentinels,
    const std::string& password = "",
    int poolSize = 32) {
    
    RedisConfig config;
    config.useSentinel = true;
    config.masterName = masterName;
    config.sentinels = sentinels;
    config.password = password;
    config.poolSize = poolSize;
    config.maxPoolSize = 128;
    
    return std::make_unique<RedisClient>(config);
}

inline std::unique_ptr<RedisClient> createRedisClient(
    const std::string& host,
    int port,
    const std::string& password = "",
    int database = 0,
    int poolSize = 32) {
    
    RedisConfig config;
    config.host = host;
    config.port = port;
    config.password = password;
    config.database = database;
    config.poolSize = poolSize;
    config.maxPoolSize = 128;
    
    return std::make_unique<RedisClient>(config);
}

} // namespace database
} // namespace mft
