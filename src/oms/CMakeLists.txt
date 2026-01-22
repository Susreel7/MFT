# MFT Order Management Service (OMS)
# Order lifecycle management with spread execution support

# Find yaml-cpp
find_package(yaml-cpp QUIET)

# OMS Core Library
add_library(mft_oms STATIC
    order_manager.cpp
    execution_algo.cpp
    config_loader.cpp
)

target_include_directories(mft_oms PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
)

target_link_libraries(mft_oms PUBLIC
    mft_utils
    mft_database_interface
    spdlog::spdlog
    nlohmann_json::nlohmann_json
    Threads::Threads
)

# Link yaml-cpp if found
if(yaml-cpp_FOUND)
    target_link_libraries(mft_oms PUBLIC yaml-cpp)
else()
    # Try pkg-config
    find_package(PkgConfig QUIET)
    if(PkgConfig_FOUND)
        pkg_check_modules(YAMLCPP yaml-cpp)
        if(YAMLCPP_FOUND)
            target_include_directories(mft_oms PUBLIC ${YAMLCPP_INCLUDE_DIRS})
            target_link_libraries(mft_oms PUBLIC ${YAMLCPP_LIBRARIES})
        endif()
    endif()
endif()

# Link to broker types (header-only for now)
target_include_directories(mft_oms PUBLIC
    ${CMAKE_SOURCE_DIR}/src/broker
)

# Add compiler flags for warnings
if(MSVC)
    target_compile_options(mft_oms PRIVATE /W4)
else()
    target_compile_options(mft_oms PRIVATE -Wall -Wextra -Wpedantic)
endif()

# OMS Service Library (includes HTTP server)
add_library(mft_oms_service STATIC
    oms_service.cpp
)

target_include_directories(mft_oms_service PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
    ${CMAKE_SOURCE_DIR}/third_party
)

target_link_libraries(mft_oms_service PUBLIC
    mft_oms
    mft_utils
    mft_database_interface
    spdlog::spdlog
    nlohmann_json::nlohmann_json
    Threads::Threads
)

# For httplib
find_package(OpenSSL QUIET)
if(OpenSSL_FOUND)
    target_link_libraries(mft_oms_service PUBLIC OpenSSL::SSL OpenSSL::Crypto)
    target_compile_definitions(mft_oms_service PUBLIC CPPHTTPLIB_OPENSSL_SUPPORT)
endif()

if(MSVC)
    target_compile_options(mft_oms_service PRIVATE /W4)
else()
    target_compile_options(mft_oms_service PRIVATE -Wall -Wextra -Wpedantic)
endif()

# OMS Service Executable
add_executable(oms_service main.cpp)

target_link_libraries(oms_service PRIVATE
    mft_oms_service
)

# Install target
install(TARGETS oms_service DESTINATION bin)
install(FILES 
    ${CMAKE_SOURCE_DIR}/config/services_config.yaml 
    ${CMAKE_SOURCE_DIR}/config/trading_config.yaml 
    ${CMAKE_SOURCE_DIR}/config/risk_config.yaml 
    DESTINATION config)
