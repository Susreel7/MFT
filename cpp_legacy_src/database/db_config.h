#pragma once
// =============================================================================
// Database Configuration Helper
// MFT Trading System
// =============================================================================
// Reads database connection settings from:
// - Configuration files (YAML)
// - Environment variables
// - Connection string building
// =============================================================================

#include "db_manager.h"
#include "redis_client.h"
#include <string>
#include <cstdlib>
#include <memory>

namespace mft {
namespace database {

// =============================================================================
// Environment Variable Helper
// =============================================================================

inline std::string getEnvVar(const std::string& name, const std::string& defaultValue = "") {
    const char* value = std::getenv(name.c_str());
    return value ? std::string(value) : defaultValue;
}

inline int getEnvVarInt(const std::string& name, int defaultValue = 0) {
    const char* value = std::getenv(name.c_str());
    if (value) {
        try {
            return std::stoi(value);
        } catch (...) {
            return defaultValue;
        }
    }
    return defaultValue;
}

inline bool getEnvVarBool(const std::string& name, bool defaultValue = false) {
    const char* value = std::getenv(name.c_str());
    if (value) {
        std::string v(value);
        return v == "true" || v == "1" || v == "yes" || v == "TRUE" || v == "YES";
    }
    return defaultValue;
}

// =============================================================================
// PostgreSQL Configuration
// =============================================================================

inline DatabaseConfig loadPostgresConfig() {
    DatabaseConfig config;
    
    // Connection details
    config.host = getEnvVar("POSTGRES_HOST", "localhost");
    config.port = getEnvVarInt("POSTGRES_PORT", 5432);
    config.database = getEnvVar("POSTGRES_DB", "mft_trading");
    config.username = getEnvVar("POSTGRES_USER", "mft_admin");
    config.password = getEnvVar("POSTGRES_PASSWORD", "");
    
    // Pool settings
    config.poolSize = getEnvVarInt("POSTGRES_POOL_SIZE", 10);
    config.maxPoolSize = getEnvVarInt("POSTGRES_MAX_POOL_SIZE", 50);
    
    // Timeouts
    config.connectTimeoutMs = getEnvVarInt("POSTGRES_CONNECT_TIMEOUT_MS", 5000);
    config.queryTimeoutMs = getEnvVarInt("POSTGRES_QUERY_TIMEOUT_MS", 30000);
    config.idleTimeoutMs = getEnvVarInt("POSTGRES_IDLE_TIMEOUT_MS", 300000);
    
    // Reconnection
    config.autoReconnect = getEnvVarBool("POSTGRES_AUTO_RECONNECT", true);
    config.reconnectDelayMs = getEnvVarInt("POSTGRES_RECONNECT_DELAY_MS", 1000);
    config.maxReconnectAttempts = getEnvVarInt("POSTGRES_MAX_RECONNECT_ATTEMPTS", 10);
    
    // SSL
    config.useSSL = getEnvVarBool("POSTGRES_USE_SSL", false);
    config.sslCertPath = getEnvVar("POSTGRES_SSL_CERT", "");
    config.sslKeyPath = getEnvVar("POSTGRES_SSL_KEY", "");
    config.sslCAPath = getEnvVar("POSTGRES_SSL_CA", "");
    
    return config;
}

// Load from Pgpool endpoint
inline DatabaseConfig loadPostgresConfigViaPgpool() {
    DatabaseConfig config = loadPostgresConfig();
    
    // Override with Pgpool settings
    config.host = getEnvVar("PGPOOL_HOST", "localhost");
    config.port = getEnvVarInt("PGPOOL_PORT", 5430);
    
    return config;
}

// =============================================================================
// TimescaleDB Configuration
// =============================================================================

inline DatabaseConfig loadTimescaleConfig() {
    DatabaseConfig config;
    
    // Connection details
    config.host = getEnvVar("TIMESCALE_HOST", "localhost");
    config.port = getEnvVarInt("TIMESCALE_PORT", 5434);
    config.database = getEnvVar("TIMESCALE_DB", "mft_timeseries");
    config.username = getEnvVar("TIMESCALE_USER", "mft_admin");
    config.password = getEnvVar("TIMESCALE_PASSWORD", "");
    
    // Pool settings (larger for time-series workload)
    config.poolSize = getEnvVarInt("TIMESCALE_POOL_SIZE", 20);
    config.maxPoolSize = getEnvVarInt("TIMESCALE_MAX_POOL_SIZE", 100);
    
    // Timeouts (longer for bulk operations)
    config.connectTimeoutMs = getEnvVarInt("TIMESCALE_CONNECT_TIMEOUT_MS", 5000);
    config.queryTimeoutMs = getEnvVarInt("TIMESCALE_QUERY_TIMEOUT_MS", 60000);
    config.idleTimeoutMs = getEnvVarInt("TIMESCALE_IDLE_TIMEOUT_MS", 300000);
    
    // Reconnection
    config.autoReconnect = true;
    
    return config;
}

// Load from Pgpool endpoint
inline DatabaseConfig loadTimescaleConfigViaPgpool() {
    DatabaseConfig config = loadTimescaleConfig();
    
    // Override with Pgpool settings for TimescaleDB
    config.host = getEnvVar("TIMESCALE_PGPOOL_HOST", "localhost");
    config.port = getEnvVarInt("TIMESCALE_PGPOOL_PORT", 5436);
    
    return config;
}

// =============================================================================
// Redis Configuration
// =============================================================================

inline RedisConfig loadRedisConfig() {
    RedisConfig config;
    
    // Direct connection
    config.host = getEnvVar("REDIS_HOST", "localhost");
    config.port = getEnvVarInt("REDIS_PORT", 6379);
    config.password = getEnvVar("REDIS_PASSWORD", "");
    config.database = getEnvVarInt("REDIS_DB", 0);
    
    // Pool settings
    config.poolSize = getEnvVarInt("REDIS_POOL_SIZE", 10);
    config.maxPoolSize = getEnvVarInt("REDIS_MAX_POOL_SIZE", 50);
    
    // Timeouts (very short for Redis)
    config.connectTimeoutMs = getEnvVarInt("REDIS_CONNECT_TIMEOUT_MS", 1000);
    config.commandTimeoutMs = getEnvVarInt("REDIS_COMMAND_TIMEOUT_MS", 500);
    
    // Sentinel configuration
    config.useSentinel = getEnvVarBool("REDIS_USE_SENTINEL", false);
    config.masterName = getEnvVar("REDIS_MASTER_NAME", "mft_master");
    
    // Parse sentinel hosts (comma-separated host:port)
    std::string sentinelHosts = getEnvVar("REDIS_SENTINEL_HOSTS", "");
    if (!sentinelHosts.empty()) {
        size_t pos = 0;
        while ((pos = sentinelHosts.find(',')) != std::string::npos || !sentinelHosts.empty()) {
            std::string hostPort;
            if (pos != std::string::npos) {
                hostPort = sentinelHosts.substr(0, pos);
                sentinelHosts.erase(0, pos + 1);
            } else {
                hostPort = sentinelHosts;
                sentinelHosts.clear();
            }
            
            size_t colonPos = hostPort.find(':');
            if (colonPos != std::string::npos) {
                std::string host = hostPort.substr(0, colonPos);
                int port = std::stoi(hostPort.substr(colonPos + 1));
                config.addSentinel(host, port);
            }
        }
    }
    
    // Auto reconnect
    config.autoReconnect = getEnvVarBool("REDIS_AUTO_RECONNECT", true);
    
    return config;
}

// Load Redis config with Sentinel enabled
inline RedisConfig loadRedisConfigWithSentinel() {
    RedisConfig config = loadRedisConfig();
    
    config.useSentinel = true;
    config.masterName = getEnvVar("REDIS_MASTER_NAME", "mft_master");
    
    // Default sentinels if none provided
    if (config.sentinels.empty()) {
        config.addSentinel("redis-sentinel-1", 26379);
        config.addSentinel("redis-sentinel-2", 26379);
        config.addSentinel("redis-sentinel-3", 26379);
    }
    
    return config;
}

// =============================================================================
// Connection String Builders
// =============================================================================

inline std::string buildPostgresConnectionString(const DatabaseConfig& config) {
    return config.connectionString();
}

inline std::string buildRedisConnectionString(const RedisConfig& config) {
    std::string connStr = "redis://";
    
    if (!config.password.empty()) {
        connStr += ":" + config.password + "@";
    }
    
    connStr += config.host + ":" + std::to_string(config.port);
    
    if (config.database != 0) {
        connStr += "/" + std::to_string(config.database);
    }
    
    return connStr;
}

// =============================================================================
// Configuration Summary
// =============================================================================

struct DatabaseEndpoints {
    // PostgreSQL (transactional)
    std::string postgresHost;
    int postgresPort;
    std::string postgresDb;
    
    // TimescaleDB (time-series)
    std::string timescaleHost;
    int timescalePort;
    std::string timescaleDb;
    
    // Redis (cache)
    std::string redisHost;
    int redisPort;
    bool redisSentinel;
    
    // Print summary
    std::string summary() const {
        std::string s;
        s += "Database Endpoints:\n";
        s += "  PostgreSQL: " + postgresHost + ":" + std::to_string(postgresPort) + "/" + postgresDb + "\n";
        s += "  TimescaleDB: " + timescaleHost + ":" + std::to_string(timescalePort) + "/" + timescaleDb + "\n";
        s += "  Redis: " + redisHost + ":" + std::to_string(redisPort);
        if (redisSentinel) s += " (Sentinel)";
        s += "\n";
        return s;
    }
};

inline DatabaseEndpoints getEndpoints() {
    DatabaseEndpoints endpoints;
    
    auto pgConfig = loadPostgresConfigViaPgpool();
    endpoints.postgresHost = pgConfig.host;
    endpoints.postgresPort = pgConfig.port;
    endpoints.postgresDb = pgConfig.database;
    
    auto tsConfig = loadTimescaleConfigViaPgpool();
    endpoints.timescaleHost = tsConfig.host;
    endpoints.timescalePort = tsConfig.port;
    endpoints.timescaleDb = tsConfig.database;
    
    auto redisConfig = loadRedisConfig();
    endpoints.redisHost = redisConfig.host;
    endpoints.redisPort = redisConfig.port;
    endpoints.redisSentinel = redisConfig.useSentinel;
    
    return endpoints;
}

} // namespace database
} // namespace mft

