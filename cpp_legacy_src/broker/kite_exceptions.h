// =============================================================================
// MFT Trading System - Kite Connect API Exceptions
// =============================================================================
// Custom exception hierarchy for Zerodha Kite Connect API errors
// =============================================================================

#pragma once

#include <stdexcept>
#include <string>

namespace mft::broker {

// =============================================================================
// BASE EXCEPTION
// =============================================================================

class KiteException : public std::runtime_error {
public:
    explicit KiteException(const std::string& message, 
                          const std::string& error_code = "")
        : std::runtime_error(message)
        , error_code_(error_code) {}
    
    const std::string& error_code() const { return error_code_; }
    
protected:
    std::string error_code_;
};

// =============================================================================
// AUTHENTICATION EXCEPTIONS
// =============================================================================

class AuthenticationException : public KiteException {
public:
    explicit AuthenticationException(const std::string& message)
        : KiteException(message, "TokenException") {}
};

class TokenExpiredException : public AuthenticationException {
public:
    explicit TokenExpiredException(const std::string& message = "Access token has expired")
        : AuthenticationException(message) {}
};

class InvalidTokenException : public AuthenticationException {
public:
    explicit InvalidTokenException(const std::string& message = "Invalid access token")
        : AuthenticationException(message) {}
};

// =============================================================================
// API EXCEPTIONS
// =============================================================================

class ApiException : public KiteException {
public:
    ApiException(const std::string& message, const std::string& error_code,
                 int http_status = 0)
        : KiteException(message, error_code)
        , http_status_(http_status) {}
    
    int http_status() const { return http_status_; }
    
protected:
    int http_status_;
};

// Input validation error
class InputException : public ApiException {
public:
    explicit InputException(const std::string& message)
        : ApiException(message, "InputException", 400) {}
};

// Order-related errors
class OrderException : public ApiException {
public:
    OrderException(const std::string& message, const std::string& order_id = "")
        : ApiException(message, "OrderException", 400)
        , order_id_(order_id) {}
    
    const std::string& order_id() const { return order_id_; }
    
protected:
    std::string order_id_;
};

// Margin/funds related
class MarginException : public ApiException {
public:
    explicit MarginException(const std::string& message)
        : ApiException(message, "MarginException", 400) {}
};

// Permission denied
class PermissionException : public ApiException {
public:
    explicit PermissionException(const std::string& message)
        : ApiException(message, "PermissionException", 403) {}
};

// Resource not found
class NotFoundException : public ApiException {
public:
    explicit NotFoundException(const std::string& message)
        : ApiException(message, "DataException", 404) {}
};

// =============================================================================
// NETWORK EXCEPTIONS
// =============================================================================

class NetworkException : public KiteException {
public:
    explicit NetworkException(const std::string& message)
        : KiteException(message, "NetworkException") {}
};

class ConnectionException : public NetworkException {
public:
    explicit ConnectionException(const std::string& message = "Failed to connect to Kite API")
        : NetworkException(message) {}
};

class TimeoutException : public NetworkException {
public:
    explicit TimeoutException(const std::string& message = "Request timed out")
        : NetworkException(message) {}
};

// =============================================================================
// RATE LIMITING
// =============================================================================

class RateLimitException : public ApiException {
public:
    explicit RateLimitException(const std::string& message = "Rate limit exceeded",
                               int retry_after_ms = 1000)
        : ApiException(message, "RateLimitException", 429)
        , retry_after_ms_(retry_after_ms) {}
    
    int retry_after_ms() const { return retry_after_ms_; }
    
protected:
    int retry_after_ms_;
};

// =============================================================================
// GENERAL EXCEPTIONS
// =============================================================================

class GeneralException : public ApiException {
public:
    explicit GeneralException(const std::string& message)
        : ApiException(message, "GeneralException", 500) {}
};

class DataException : public ApiException {
public:
    explicit DataException(const std::string& message)
        : ApiException(message, "DataException", 502) {}
};

// =============================================================================
// EXCEPTION FACTORY
// =============================================================================

inline void throw_kite_exception(const std::string& error_type, 
                                 const std::string& message,
                                 int http_status = 0) {
    if (error_type == "TokenException") {
        if (message.find("expired") != std::string::npos) {
            throw TokenExpiredException(message);
        }
        throw InvalidTokenException(message);
    }
    if (error_type == "InputException") {
        throw InputException(message);
    }
    if (error_type == "OrderException") {
        throw OrderException(message);
    }
    if (error_type == "MarginException") {
        throw MarginException(message);
    }
    if (error_type == "PermissionException") {
        throw PermissionException(message);
    }
    if (error_type == "DataException") {
        if (http_status == 404) {
            throw NotFoundException(message);
        }
        throw DataException(message);
    }
    if (error_type == "NetworkException") {
        throw NetworkException(message);
    }
    if (http_status == 429) {
        throw RateLimitException(message);
    }
    throw GeneralException(message);
}

} // namespace mft::broker


