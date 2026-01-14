#pragma once

/**
 * @file json_utils.h
 * @brief JSON Utilities for MFT Trading System
 * 
 * Features:
 * - Safe JSON parsing with defaults
 * - Type-safe value extraction
 * - Serialization helpers
 * - JSON schema validation helpers
 */

#include <string>
#include <vector>
#include <optional>
#include <stdexcept>

#include <nlohmann/json.hpp>

namespace mft {
namespace utils {
namespace json {

using Json = nlohmann::json;

// =============================================================================
// Safe Value Extraction
// =============================================================================

/**
 * @brief Safely get a value from JSON with a default fallback
 * @param j JSON object
 * @param key Key to look up
 * @param default_value Default value if key doesn't exist or wrong type
 */
template<typename T>
inline T get(const Json& j, const std::string& key, const T& default_value) {
    try {
        if (j.contains(key) && !j[key].is_null()) {
            return j[key].get<T>();
        }
    } catch (const std::exception&) {
        // Type conversion failed, return default
    }
    return default_value;
}

/**
 * @brief Safely get a nested value using a path (e.g., "config.trading.enabled")
 */
template<typename T>
inline T getPath(const Json& j, const std::string& path, const T& default_value) {
    try {
        Json::json_pointer ptr("/" + path);
        // Replace dots with slashes for json_pointer
        std::string converted_path = "/" + path;
        for (auto& c : converted_path) {
            if (c == '.') c = '/';
        }
        
        Json::json_pointer json_ptr(converted_path);
        if (j.contains(json_ptr)) {
            return j.at(json_ptr).get<T>();
        }
    } catch (const std::exception&) {
        // Path doesn't exist or type conversion failed
    }
    return default_value;
}

/**
 * @brief Get optional value (returns nullopt if not found or wrong type)
 */
template<typename T>
inline std::optional<T> getOptional(const Json& j, const std::string& key) {
    try {
        if (j.contains(key) && !j[key].is_null()) {
            return j[key].get<T>();
        }
    } catch (const std::exception&) {
        // Type conversion failed
    }
    return std::nullopt;
}

/**
 * @brief Get value or throw with descriptive error
 */
template<typename T>
inline T getRequired(const Json& j, const std::string& key) {
    if (!j.contains(key)) {
        throw std::runtime_error("Required JSON key not found: " + key);
    }
    if (j[key].is_null()) {
        throw std::runtime_error("Required JSON key is null: " + key);
    }
    try {
        return j[key].get<T>();
    } catch (const std::exception& e) {
        throw std::runtime_error("Failed to parse JSON key '" + key + "': " + e.what());
    }
}

// =============================================================================
// Type Checking Helpers
// =============================================================================

/**
 * @brief Check if key exists and is not null
 */
inline bool has(const Json& j, const std::string& key) {
    return j.contains(key) && !j[key].is_null();
}

/**
 * @brief Check if key exists and is of expected type
 */
template<typename T>
inline bool hasType(const Json& j, const std::string& key) {
    if (!j.contains(key) || j[key].is_null()) return false;
    
    try {
        j[key].get<T>();
        return true;
    } catch (const std::exception&) {
        return false;
    }
}

/**
 * @brief Check if JSON is an object (dictionary)
 */
inline bool isObject(const Json& j) {
    return j.is_object();
}

/**
 * @brief Check if JSON is an array
 */
inline bool isArray(const Json& j) {
    return j.is_array();
}

// =============================================================================
// Array Helpers
// =============================================================================

/**
 * @brief Get array as vector with safe type conversion
 */
template<typename T>
inline std::vector<T> getArray(const Json& j, const std::string& key, 
                               const std::vector<T>& default_value = {}) {
    try {
        if (j.contains(key) && j[key].is_array()) {
            return j[key].get<std::vector<T>>();
        }
    } catch (const std::exception&) {
        // Conversion failed
    }
    return default_value;
}

/**
 * @brief Get array element by index with default
 */
template<typename T>
inline T getIndex(const Json& j, size_t index, const T& default_value) {
    try {
        if (j.is_array() && index < j.size()) {
            return j[index].get<T>();
        }
    } catch (const std::exception&) {
        // Conversion failed
    }
    return default_value;
}

// =============================================================================
// String Helpers
// =============================================================================

/**
 * @brief Get string with empty default
 */
inline std::string getString(const Json& j, const std::string& key, 
                             const std::string& default_value = "") {
    return get<std::string>(j, key, default_value);
}

/**
 * @brief Get int with 0 default
 */
inline int getInt(const Json& j, const std::string& key, int default_value = 0) {
    return get<int>(j, key, default_value);
}

/**
 * @brief Get double with 0.0 default
 */
inline double getDouble(const Json& j, const std::string& key, double default_value = 0.0) {
    return get<double>(j, key, default_value);
}

/**
 * @brief Get bool with false default
 */
inline bool getBool(const Json& j, const std::string& key, bool default_value = false) {
    return get<bool>(j, key, default_value);
}

// =============================================================================
// Parsing Helpers
// =============================================================================

/**
 * @brief Parse JSON from string with error handling
 * @return Optional JSON (nullopt on parse error)
 */
inline std::optional<Json> parse(const std::string& json_str) {
    try {
        return Json::parse(json_str);
    } catch (const std::exception&) {
        return std::nullopt;
    }
}

/**
 * @brief Parse JSON from string, throw on error
 */
inline Json parseOrThrow(const std::string& json_str) {
    try {
        return Json::parse(json_str);
    } catch (const std::exception& e) {
        throw std::runtime_error(std::string("JSON parse error: ") + e.what());
    }
}

/**
 * @brief Parse JSON with a default on failure
 */
inline Json parseWithDefault(const std::string& json_str, const Json& default_value) {
    auto result = parse(json_str);
    return result ? *result : default_value;
}

// =============================================================================
// Serialization Helpers
// =============================================================================

/**
 * @brief Serialize to compact JSON string
 */
inline std::string toJson(const Json& j) {
    return j.dump();
}

/**
 * @brief Serialize to pretty-printed JSON string
 */
inline std::string toPrettyJson(const Json& j, int indent = 2) {
    return j.dump(indent);
}

/**
 * @brief Create JSON object from key-value pairs
 */
template<typename... Args>
inline Json makeObject(Args&&... args) {
    return Json::object({std::forward<Args>(args)...});
}

/**
 * @brief Create JSON array from values
 */
template<typename... Args>
inline Json makeArray(Args&&... args) {
    return Json::array({std::forward<Args>(args)...});
}

// =============================================================================
// Merge Helpers
// =============================================================================

/**
 * @brief Merge two JSON objects (source into target)
 * Source values override target values
 */
inline void merge(Json& target, const Json& source) {
    if (!target.is_object() || !source.is_object()) {
        target = source;
        return;
    }
    
    for (auto it = source.begin(); it != source.end(); ++it) {
        if (target.contains(it.key()) && target[it.key()].is_object() && it.value().is_object()) {
            merge(target[it.key()], it.value());
        } else {
            target[it.key()] = it.value();
        }
    }
}

/**
 * @brief Deep merge (creates new object)
 */
inline Json merged(const Json& base, const Json& override) {
    Json result = base;
    merge(result, override);
    return result;
}

// =============================================================================
// Validation Helpers
// =============================================================================

/**
 * @brief Check if JSON object has all required keys
 */
inline bool hasAllKeys(const Json& j, const std::vector<std::string>& keys) {
    for (const auto& key : keys) {
        if (!has(j, key)) return false;
    }
    return true;
}

/**
 * @brief Get list of missing required keys
 */
inline std::vector<std::string> missingKeys(const Json& j, 
                                            const std::vector<std::string>& required_keys) {
    std::vector<std::string> missing;
    for (const auto& key : required_keys) {
        if (!has(j, key)) {
            missing.push_back(key);
        }
    }
    return missing;
}

/**
 * @brief Validate JSON has required structure
 * @return Error message or empty string if valid
 */
inline std::string validate(const Json& j, const std::vector<std::string>& required_keys) {
    auto missing = missingKeys(j, required_keys);
    if (missing.empty()) return "";
    
    std::string error = "Missing required keys: ";
    for (size_t i = 0; i < missing.size(); ++i) {
        if (i > 0) error += ", ";
        error += missing[i];
    }
    return error;
}

// =============================================================================
// Transformation Helpers
// =============================================================================

/**
 * @brief Remove null values from JSON object
 */
inline Json removeNulls(const Json& j) {
    if (!j.is_object()) return j;
    
    Json result = Json::object();
    for (auto it = j.begin(); it != j.end(); ++it) {
        if (!it.value().is_null()) {
            result[it.key()] = it.value().is_object() ? removeNulls(it.value()) : it.value();
        }
    }
    return result;
}

/**
 * @brief Extract subset of keys from JSON object
 */
inline Json pick(const Json& j, const std::vector<std::string>& keys) {
    if (!j.is_object()) return Json::object();
    
    Json result = Json::object();
    for (const auto& key : keys) {
        if (j.contains(key)) {
            result[key] = j[key];
        }
    }
    return result;
}

/**
 * @brief Remove specific keys from JSON object
 */
inline Json omit(const Json& j, const std::vector<std::string>& keys) {
    if (!j.is_object()) return j;
    
    Json result = j;
    for (const auto& key : keys) {
        result.erase(key);
    }
    return result;
}

// =============================================================================
// Trading-Specific Helpers
// =============================================================================

/**
 * @brief Create a trade event JSON
 */
inline Json createTradeEvent(
    const std::string& event_type,
    const std::string& symbol,
    const std::string& side,
    double price,
    int quantity,
    const std::string& order_id = "") 
{
    return Json{
        {"event", event_type},
        {"symbol", symbol},
        {"side", side},
        {"price", price},
        {"quantity", quantity},
        {"order_id", order_id},
        {"timestamp", std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::system_clock::now().time_since_epoch()).count()}
    };
}

/**
 * @brief Create an error response JSON
 */
inline Json createError(const std::string& code, const std::string& message) {
    return Json{
        {"success", false},
        {"error", {
            {"code", code},
            {"message", message}
        }}
    };
}

/**
 * @brief Create a success response JSON
 */
inline Json createSuccess(const Json& data = Json::object()) {
    return Json{
        {"success", true},
        {"data", data}
    };
}

} // namespace json
} // namespace utils
} // namespace mft

