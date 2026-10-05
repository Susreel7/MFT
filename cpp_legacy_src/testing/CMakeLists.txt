# =============================================================================
# MFT Testing Module - CMake Configuration
# =============================================================================

cmake_minimum_required(VERSION 3.16)

# -----------------------------------------------------------------------------
# Testing Library
# -----------------------------------------------------------------------------
add_library(mft_testing STATIC
    replay_publisher.cpp
    market_simulator.cpp
    paper_executor.cpp
    virtual_portfolio.cpp
)

target_include_directories(mft_testing
    PUBLIC
        ${CMAKE_CURRENT_SOURCE_DIR}
    PRIVATE
        ${CMAKE_SOURCE_DIR}/src
)

target_link_libraries(mft_testing
    PUBLIC
        spdlog::spdlog
        yaml-cpp
    PRIVATE
        pqxx
        hiredis::hiredis
)

# -----------------------------------------------------------------------------
# Replay Tool Executable
# -----------------------------------------------------------------------------
add_executable(replay_tool
    main.cpp
)

target_link_libraries(replay_tool
    PRIVATE
        mft_testing
        spdlog::spdlog
)

# Set C++20 standard
target_compile_features(mft_testing PUBLIC cxx_std_20)
target_compile_features(replay_tool PUBLIC cxx_std_20)

# Compiler warnings
if(MSVC)
    target_compile_options(mft_testing PRIVATE /W4)
else()
    target_compile_options(mft_testing PRIVATE -Wall -Wextra -Wpedantic)
endif()

