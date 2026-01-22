# =============================================================================
# MFT Broker Adapter Service
# Zerodha Kite Connect API integration
# =============================================================================

# Find required packages
find_package(OpenSSL REQUIRED)
find_package(spdlog REQUIRED)
find_package(nlohmann_json REQUIRED)
find_package(yaml-cpp QUIET)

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
    ${CMAKE_SOURCE_DIR}/third_party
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
# BROKER ADAPTER LIBRARY
# =============================================================================

add_library(mft_broker_adapter STATIC
    broker_adapter.cpp
    order_executor.cpp
)

target_include_directories(mft_broker_adapter PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
)

target_link_libraries(mft_broker_adapter PUBLIC
    mft_kite_api
    mft_utils
    spdlog::spdlog
    nlohmann_json::nlohmann_json
)

# Link yaml-cpp if found
if(yaml-cpp_FOUND)
    target_link_libraries(mft_broker_adapter PUBLIC yaml-cpp)
else()
    find_package(PkgConfig QUIET)
    if(PkgConfig_FOUND)
        pkg_check_modules(YAMLCPP yaml-cpp)
        if(YAMLCPP_FOUND)
            target_include_directories(mft_broker_adapter PUBLIC ${YAMLCPP_INCLUDE_DIRS})
            target_link_libraries(mft_broker_adapter PUBLIC ${YAMLCPP_LIBRARIES})
        endif()
    endif()
endif()

target_compile_features(mft_broker_adapter PUBLIC cxx_std_20)

if(WIN32)
    target_link_libraries(mft_broker_adapter PUBLIC ws2_32 crypt32)
endif()

# =============================================================================
# BROKER SERVICE LIBRARY (REST API)
# =============================================================================

add_library(mft_broker_service STATIC
    broker_service.cpp
)

target_include_directories(mft_broker_service PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
    ${CMAKE_SOURCE_DIR}/third_party/cpp-httplib
    ${CMAKE_SOURCE_DIR}/third_party
)

target_link_libraries(mft_broker_service PUBLIC
    mft_broker_adapter
    mft_utils
    OpenSSL::SSL
    OpenSSL::Crypto
    spdlog::spdlog
    nlohmann_json::nlohmann_json
    Threads::Threads
)

# Link yaml-cpp
if(yaml-cpp_FOUND)
    target_link_libraries(mft_broker_service PUBLIC yaml-cpp)
elseif(YAMLCPP_FOUND)
    target_link_libraries(mft_broker_service PUBLIC ${YAMLCPP_LIBRARIES})
endif()

target_compile_features(mft_broker_service PUBLIC cxx_std_20)
target_compile_definitions(mft_broker_service PRIVATE CPPHTTPLIB_OPENSSL_SUPPORT)

if(WIN32)
    target_link_libraries(mft_broker_service PUBLIC ws2_32 crypt32)
    target_compile_definitions(mft_broker_service PRIVATE
        _WIN32_WINNT=0x0601
        WIN32_LEAN_AND_MEAN
        NOMINMAX
    )
endif()

# =============================================================================
# BROKER SERVICE EXECUTABLE
# =============================================================================

add_executable(broker_adapter_service main.cpp)

target_link_libraries(broker_adapter_service PRIVATE
    mft_broker_service
)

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

install(TARGETS broker_adapter_service DESTINATION bin)

install(TARGETS mft_kite_api mft_broker_adapter mft_broker_service
    ARCHIVE DESTINATION lib
    LIBRARY DESTINATION lib
)

install(FILES
    kite_api.h
    kite_types.h
    kite_exceptions.h
    broker_adapter.h
    order_executor.h
    broker_service.h
    DESTINATION include/mft/broker
)

install(FILES
    ${CMAKE_SOURCE_DIR}/config/services_config.yaml
    ${CMAKE_SOURCE_DIR}/config/trading_config.yaml
    DESTINATION config
)
