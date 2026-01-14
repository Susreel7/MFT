# MFT Trading System - Root CMakeLists.txt
cmake_minimum_required(VERSION 3.20)
project(MFT VERSION 1.0.0 LANGUAGES CXX)

# ============================================================================
# C++ Standard Configuration
# ============================================================================
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# Export compile commands for IDE support
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

# ============================================================================
# Build Type Configuration
# ============================================================================
if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()

message(STATUS "Build type: ${CMAKE_BUILD_TYPE}")

# ============================================================================
# Compiler Flags
# ============================================================================
if(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
    add_compile_options(
        -Wall
        -Wextra
        -Wpedantic
        -Werror
        -Wno-unused-parameter
        -fPIC
    )
    
    # Debug flags
    if(CMAKE_BUILD_TYPE STREQUAL "Debug")
        add_compile_options(-g -O0 -fsanitize=address,undefined)
        add_link_options(-fsanitize=address,undefined)
    endif()
    
    # Release flags
    if(CMAKE_BUILD_TYPE STREQUAL "Release")
        add_compile_options(-O3 -march=native -DNDEBUG)
    endif()
elseif(MSVC)
    add_compile_options(/W4 /WX /permissive-)
    if(CMAKE_BUILD_TYPE STREQUAL "Release")
        add_compile_options(/O2)
    endif()
endif()

# ============================================================================
# Conan Package Manager Integration
# ============================================================================
if(EXISTS "${CMAKE_BINARY_DIR}/conanbuildinfo.cmake")
    include(${CMAKE_BINARY_DIR}/conanbuildinfo.cmake)
    conan_basic_setup(TARGETS)
elseif(EXISTS "${CMAKE_BINARY_DIR}/conan_toolchain.cmake")
    include(${CMAKE_BINARY_DIR}/conan_toolchain.cmake)
endif()

# ============================================================================
# Find Required Packages
# ============================================================================
find_package(Boost 1.83.0 REQUIRED COMPONENTS 
    system 
    thread 
    chrono 
    date_time 
    filesystem
    program_options
    json
)
find_package(OpenSSL 3.1.0 REQUIRED)
find_package(nlohmann_json 3.11.2 REQUIRED)
find_package(spdlog 1.12.0 REQUIRED)
find_package(httplib 0.14.0 CONFIG)
find_package(hiredis 1.2.0 CONFIG)
find_package(libpqxx 7.8.0 CONFIG)
find_package(onnxruntime 1.16.0 CONFIG)

# ============================================================================
# Global Include Directories
# ============================================================================
include_directories(
    ${CMAKE_SOURCE_DIR}/src
    ${CMAKE_SOURCE_DIR}/src/core
)

# ============================================================================
# Output Directories
# ============================================================================
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/bin)
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/lib)
set(CMAKE_ARCHIVE_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/lib)

# ============================================================================
# Add Subdirectories (Services)
# ============================================================================

# Core library (shared utilities and types)
add_subdirectory(src/core)

# Utility libraries
add_subdirectory(src/utils)

# Database abstraction layer
add_subdirectory(src/database)

# Service modules
add_subdirectory(src/market_data)      # Market Data Gateway Service
add_subdirectory(src/orderbook)        # Order Book Service
add_subdirectory(src/features)         # Feature Engine Service
add_subdirectory(src/prediction)       # Prediction Engine Service
add_subdirectory(src/strategy)         # Strategy Engine Service
add_subdirectory(src/risk)             # Risk Engine Service
add_subdirectory(src/oms)              # Order Management Service
add_subdirectory(src/position)         # Position Sizing Service
add_subdirectory(src/broker)           # Broker Adapter Service
add_subdirectory(src/external)         # External Data Client Service
add_subdirectory(src/monitoring)       # Monitoring Service

# ============================================================================
# Testing Configuration
# ============================================================================
option(BUILD_TESTS "Build unit and integration tests" ON)

if(BUILD_TESTS)
    enable_testing()
    find_package(GTest CONFIG)
    if(GTest_FOUND)
        add_subdirectory(tests/unit)
        add_subdirectory(tests/integration)
    else()
        message(WARNING "GTest not found, tests will not be built")
    endif()
endif()

# ============================================================================
# Installation Rules
# ============================================================================
install(TARGETS 
    RUNTIME DESTINATION bin
    LIBRARY DESTINATION lib
    ARCHIVE DESTINATION lib
)

install(DIRECTORY config/ DESTINATION etc/mft)
install(DIRECTORY models/ DESTINATION share/mft/models)

# ============================================================================
# Summary
# ============================================================================
message(STATUS "")
message(STATUS "MFT Trading System Configuration Summary")
message(STATUS "========================================")
message(STATUS "Version:          ${PROJECT_VERSION}")
message(STATUS "C++ Standard:     C++${CMAKE_CXX_STANDARD}")
message(STATUS "Build Type:       ${CMAKE_BUILD_TYPE}")
message(STATUS "Compiler:         ${CMAKE_CXX_COMPILER_ID} ${CMAKE_CXX_COMPILER_VERSION}")
message(STATUS "Install Prefix:   ${CMAKE_INSTALL_PREFIX}")
message(STATUS "Build Tests:      ${BUILD_TESTS}")
message(STATUS "")

