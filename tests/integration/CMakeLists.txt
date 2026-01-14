# MFT Integration Tests

# Find GTest
find_package(GTest REQUIRED CONFIG)

# Add integration test executable
add_executable(mft_integration_tests
    # Placeholder - add test files as they are created
    # test_main.cpp
    # test_market_data_flow.cpp
    # test_order_flow.cpp
    # test_end_to_end.cpp
)

target_link_libraries(mft_integration_tests PRIVATE
    GTest::gtest
    GTest::gtest_main
    GTest::gmock
    mft_core_interface
    mft_utils_interface
    mft_database_interface
    # Add other libraries as needed
)

# Register tests with CTest
include(GoogleTest)
gtest_discover_tests(mft_integration_tests)

