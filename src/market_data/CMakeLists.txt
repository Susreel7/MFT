# =============================================================================
# MFT Market Data Gateway Service
# WebSocket market data ingestion from Zerodha Kite Ticker
# =============================================================================

# Find required packages
find_package(Boost REQUIRED COMPONENTS system thread)
find_package(OpenSSL REQUIRED)
find_package(spdlog REQUIRED)
find_package(nlohmann_json REQUIRED)

# =============================================================================
# TICK PARSER LIBRARY (Low-level binary parsing)
# =============================================================================

add_library(mft_tick_parser STATIC
    tick_parser.cpp
)

target_include_directories(mft_tick_parser PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
)

target_link_libraries(mft_tick_parser PUBLIC
    spdlog::spdlog
)

target_compile_features(mft_tick_parser PUBLIC cxx_std_20)

# =============================================================================
# KITE TICKER LIBRARY (WebSocket client)
# =============================================================================

add_library(mft_kite_ticker STATIC
    kite_ticker.cpp
    tick_parser.cpp
)

target_include_directories(mft_kite_ticker PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
)

target_link_libraries(mft_kite_ticker PUBLIC
    Boost::system
    Boost::thread
    OpenSSL::SSL
    OpenSSL::Crypto
    spdlog::spdlog
    nlohmann_json::nlohmann_json
)

target_compile_features(mft_kite_ticker PUBLIC cxx_std_20)

# Platform-specific settings
if(WIN32)
    target_link_libraries(mft_kite_ticker PUBLIC ws2_32 crypt32 mswsock)
    target_compile_definitions(mft_kite_ticker PRIVATE
        _WIN32_WINNT=0x0601
        WIN32_LEAN_AND_MEAN
        NOMINMAX
        BOOST_ASIO_NO_DEPRECATED
    )
endif()

# Optimization for release builds
if(CMAKE_BUILD_TYPE STREQUAL "Release")
    target_compile_options(mft_kite_ticker PRIVATE
        $<$<CXX_COMPILER_ID:GNU,Clang>:-O3 -march=native>
        $<$<CXX_COMPILER_ID:MSVC>:/O2 /arch:AVX2>
    )
endif()

# =============================================================================
# BAR AGGREGATOR LIBRARY
# =============================================================================

add_library(mft_bar_aggregator STATIC
    bar_aggregator.cpp
)

target_include_directories(mft_bar_aggregator PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
)

target_link_libraries(mft_bar_aggregator PUBLIC
    spdlog::spdlog
)

target_compile_features(mft_bar_aggregator PUBLIC cxx_std_20)

# =============================================================================
# DATA PUBLISHER LIBRARY (Redis Streams)
# =============================================================================

add_library(mft_data_publisher STATIC
    data_publisher.cpp
)

target_include_directories(mft_data_publisher PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
)

# Find hiredis
find_library(HIREDIS_LIB hiredis)
if(NOT HIREDIS_LIB)
    message(STATUS "hiredis not found, will look in system paths")
    set(HIREDIS_LIB hiredis)
endif()

target_link_libraries(mft_data_publisher PUBLIC
    ${HIREDIS_LIB}
    spdlog::spdlog
)

target_compile_features(mft_data_publisher PUBLIC cxx_std_20)

# =============================================================================
# FULL MARKET DATA SERVICE LIBRARY
# =============================================================================

add_library(mft_market_data STATIC
    kite_ticker.cpp
    tick_parser.cpp
    bar_aggregator.cpp
    data_publisher.cpp
    gateway.cpp
)

target_include_directories(mft_market_data PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
    ${CMAKE_SOURCE_DIR}/third_party/cpp-httplib
)

target_link_libraries(mft_market_data PUBLIC
    Boost::system
    Boost::thread
    OpenSSL::SSL
    OpenSSL::Crypto
    ${HIREDIS_LIB}
    spdlog::spdlog
    nlohmann_json::nlohmann_json
)

target_compile_features(mft_market_data PUBLIC cxx_std_20)

if(WIN32)
    target_link_libraries(mft_market_data PUBLIC ws2_32 crypt32 mswsock)
    target_compile_definitions(mft_market_data PRIVATE
        _WIN32_WINNT=0x0601
        WIN32_LEAN_AND_MEAN
        NOMINMAX
        BOOST_ASIO_NO_DEPRECATED
    )
endif()

# =============================================================================
# MARKET DATA GATEWAY EXECUTABLE
# =============================================================================

if(BUILD_MARKET_DATA_GATEWAY OR BUILD_ALL_SERVICES)
    add_executable(market_data_gateway
        main.cpp
    )
    
    target_link_libraries(market_data_gateway PRIVATE
        mft_market_data
    )
    
    target_compile_features(market_data_gateway PRIVATE cxx_std_20)
    
    # Set output directory
    set_target_properties(market_data_gateway PROPERTIES
        RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin"
    )
    
    # Install
    install(TARGETS market_data_gateway
        RUNTIME DESTINATION bin
    )
endif()

# =============================================================================
# INTERFACE LIBRARY (header-only access)
# =============================================================================

add_library(mft_market_data_interface INTERFACE)

target_include_directories(mft_market_data_interface INTERFACE
    ${CMAKE_CURRENT_SOURCE_DIR}
)

# =============================================================================
# INSTALLATION
# =============================================================================

install(TARGETS mft_kite_ticker mft_tick_parser mft_bar_aggregator 
                mft_data_publisher mft_market_data
    ARCHIVE DESTINATION lib
    LIBRARY DESTINATION lib
)

install(FILES
    tick_types.h
    tick_parser.h
    kite_ticker.h
    bar_aggregator.h
    data_publisher.h
    gateway.h
    DESTINATION include/mft/market_data
)

