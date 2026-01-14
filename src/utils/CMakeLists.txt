# MFT Utilities Library
# Common utilities: logging, metrics, config parsing, networking helpers

# Find required packages
find_package(spdlog REQUIRED CONFIG)
find_package(nlohmann_json REQUIRED CONFIG)

# Utility library sources
set(UTILS_SOURCES
    logger.cpp
    # Add more source files as they are created:
    # time_utils.cpp
    # string_utils.cpp
    # network_utils.cpp
)

set(UTILS_HEADERS
    logger.h
    metrics.h
    time_utils.h
    math_utils.h
    json_utils.h
    ring_buffer.h
    thread_pool.h
)

# Create the utils library
add_library(mft_utils STATIC ${UTILS_SOURCES})

# Set include directories
target_include_directories(mft_utils PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
)

# Link dependencies
target_link_libraries(mft_utils PUBLIC
    Boost::system
    Boost::filesystem
    spdlog::spdlog
    nlohmann_json::nlohmann_json
)

# Set C++20 features
target_compile_features(mft_utils PUBLIC cxx_std_20)

# Platform-specific settings
if(WIN32)
    target_compile_definitions(mft_utils PRIVATE _WIN32_WINNT=0x0A00)
endif()

# Install headers
install(FILES ${UTILS_HEADERS} DESTINATION include/mft/utils)
