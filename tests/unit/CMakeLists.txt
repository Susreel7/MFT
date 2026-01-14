# MFT Unit Tests

# Find GTest
find_package(GTest REQUIRED CONFIG)

# Add unit test executable
add_executable(mft_unit_tests
    # Placeholder - add test files as they are created
    # test_main.cpp
    # test_core.cpp
    # test_orderbook.cpp
    # test_features.cpp
    # test_risk.cpp
    # test_strategy.cpp
)

target_link_libraries(mft_unit_tests PRIVATE
    GTest::gtest
    GTest::gtest_main
    GTest::gmock
    mft_core_interface
    mft_utils_interface
    # Add other libraries as needed
)

# Register tests with CTest
include(GoogleTest)
gtest_discover_tests(mft_unit_tests)

