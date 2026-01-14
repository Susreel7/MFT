# =============================================================================
# Database Unit Tests - CMakeLists.txt
# MFT Trading System
# =============================================================================

# Find Google Test
find_package(GTest REQUIRED)

# =============================================================================
# PostgreSQL Client Tests
# =============================================================================

add_executable(test_postgres_client
    test_postgres_client.cpp
)

target_link_libraries(test_postgres_client
    PRIVATE
        mft::database
        GTest::gtest
        GTest::gtest_main
)

target_include_directories(test_postgres_client
    PRIVATE
        ${CMAKE_SOURCE_DIR}/src
)

add_test(NAME PostgresClientTests COMMAND test_postgres_client)

# =============================================================================
# Redis Client Tests
# =============================================================================

add_executable(test_redis_client
    test_redis_client.cpp
)

target_link_libraries(test_redis_client
    PRIVATE
        mft::database
        GTest::gtest
        GTest::gtest_main
)

target_include_directories(test_redis_client
    PRIVATE
        ${CMAKE_SOURCE_DIR}/src
)

add_test(NAME RedisClientTests COMMAND test_redis_client)

# =============================================================================
# TimescaleDB Client Tests
# =============================================================================

add_executable(test_timescale_client
    test_timescale_client.cpp
)

target_link_libraries(test_timescale_client
    PRIVATE
        mft::database
        GTest::gtest
        GTest::gtest_main
)

target_include_directories(test_timescale_client
    PRIVATE
        ${CMAKE_SOURCE_DIR}/src
)

add_test(NAME TimescaleClientTests COMMAND test_timescale_client)

# =============================================================================
# Test Environment Variables
# =============================================================================

# Set default test environment (can be overridden at runtime)
set_tests_properties(PostgresClientTests PROPERTIES
    ENVIRONMENT "TEST_POSTGRES_HOST=localhost;TEST_POSTGRES_PORT=5430"
)

set_tests_properties(RedisClientTests PROPERTIES
    ENVIRONMENT "TEST_REDIS_HOST=localhost;TEST_REDIS_PORT=6379"
)

set_tests_properties(TimescaleClientTests PROPERTIES
    ENVIRONMENT "TEST_TIMESCALE_HOST=localhost;TEST_TIMESCALE_PORT=5436"
)

