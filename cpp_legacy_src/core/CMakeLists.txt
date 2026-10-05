# MFT Core Library
# Shared types, utilities, configuration management, and common functionality

# Find yaml-cpp for configuration parsing
find_package(yaml-cpp CONFIG REQUIRED)

# Core library sources
set(CORE_SOURCES
    config_manager.cpp
    # Add more source files as they are created:
    # types.cpp
    # constants.cpp
    # logger.cpp
)

set(CORE_HEADERS
    config_manager.h
    # Add more headers as they are created:
    # types.h
    # constants.h
    # logger.h
)

# Create the core library
add_library(mft_core STATIC ${CORE_SOURCES})

# Set include directories
target_include_directories(mft_core PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
)

# Link dependencies
target_link_libraries(mft_core PUBLIC
    Boost::system
    Boost::thread
    Boost::chrono
    Boost::date_time
    Boost::filesystem
    spdlog::spdlog
    nlohmann_json::nlohmann_json
    yaml-cpp::yaml-cpp
)

# Set C++20 features
target_compile_features(mft_core PUBLIC cxx_std_20)

# Install headers
install(FILES ${CORE_HEADERS} DESTINATION include/mft/core)
