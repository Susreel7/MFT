# =============================================================================
# MFT Broker Adapter Service
# Zerodha Kite Connect API integration
# =============================================================================

# Find required packages
find_package(OpenSSL REQUIRED)
find_package(spdlog REQUIRED)
find_package(nlohmann_json REQUIRED)

# =============================================================================
# KITE API LIBRARY
# =============================================================================

add_library(mft_kite_api STATIC
    kite_api.cpp
)

target_include_directories(mft_kite_api PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
)

# cpp-httplib is header-only, include it
target_include_directories(mft_kite_api PRIVATE
    ${CMAKE_SOURCE_DIR}/third_party/cpp-httplib
)

target_link_libraries(mft_kite_api PUBLIC
    OpenSSL::SSL
    OpenSSL::Crypto
    spdlog::spdlog
    nlohmann_json::nlohmann_json
)

# Enable C++20 features
target_compile_features(mft_kite_api PUBLIC cxx_std_20)

# Platform-specific settings
if(WIN32)
    target_link_libraries(mft_kite_api PUBLIC ws2_32 crypt32)
    target_compile_definitions(mft_kite_api PRIVATE
        _WIN32_WINNT=0x0601
        WIN32_LEAN_AND_MEAN
        NOMINMAX
    )
endif()

# Optimization for release builds
if(CMAKE_BUILD_TYPE STREQUAL "Release")
    target_compile_options(mft_kite_api PRIVATE
        $<$<CXX_COMPILER_ID:GNU,Clang>:-O3 -march=native>
        $<$<CXX_COMPILER_ID:MSVC>:/O2 /arch:AVX2>
    )
endif()

# =============================================================================
# BROKER SERVICE LIBRARY (full service with order management)
# =============================================================================

add_library(mft_broker STATIC
    kite_api.cpp
    # Future files:
    # broker_service.cpp
    # order_manager.cpp
    # position_tracker.cpp
)

target_include_directories(mft_broker PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
)

target_include_directories(mft_broker PRIVATE
    ${CMAKE_SOURCE_DIR}/third_party/cpp-httplib
)

target_link_libraries(mft_broker PUBLIC
    OpenSSL::SSL
    OpenSSL::Crypto
    spdlog::spdlog
    nlohmann_json::nlohmann_json
)

target_compile_features(mft_broker PUBLIC cxx_std_20)

if(WIN32)
    target_link_libraries(mft_broker PUBLIC ws2_32 crypt32)
    target_compile_definitions(mft_broker PRIVATE
        _WIN32_WINNT=0x0601
        WIN32_LEAN_AND_MEAN
        NOMINMAX
    )
endif()

# =============================================================================
# INTERFACE LIBRARY (header-only access)
# =============================================================================

add_library(mft_broker_interface INTERFACE)

target_include_directories(mft_broker_interface INTERFACE
    ${CMAKE_CURRENT_SOURCE_DIR}
)

# =============================================================================
# INSTALLATION
# =============================================================================

install(TARGETS mft_kite_api mft_broker
    ARCHIVE DESTINATION lib
    LIBRARY DESTINATION lib
)

install(FILES
    kite_api.h
    kite_types.h
    kite_exceptions.h
    DESTINATION include/mft/broker
)

