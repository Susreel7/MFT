# =============================================================================
# MFT Trading System - Tests CMakeLists.txt
# =============================================================================

# Enable testing
enable_testing()

# Find Google Test
find_package(GTest QUIET)

if(GTest_FOUND)
    message(STATUS "Google Test found - building unit tests")
    
    # Add test subdirectories
    add_subdirectory(database)
    
    # Future test directories:
    # add_subdirectory(core)
    # add_subdirectory(market_data)
    # add_subdirectory(execution)
    # add_subdirectory(risk)
    # add_subdirectory(strategy)
    
else()
    message(WARNING "Google Test not found - skipping unit tests")
    message(STATUS "Install GTest: conan install gtest/1.14.0")
endif()

