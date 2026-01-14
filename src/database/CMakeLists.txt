# =============================================================================
# Database Module - CMakeLists.txt
# MFT Trading System
# =============================================================================

# Find required packages
find_package(libpqxx REQUIRED)
find_package(hiredis REQUIRED)

# Define library sources (header-only for now)
set(DATABASE_HEADERS
    db_manager.h
    db_config.h
    postgres_client.h
    redis_client.h
    timescale_client.h
)

# Create header-only interface library
add_library(mft_database INTERFACE)

# Set include directories
target_include_directories(mft_database INTERFACE
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
)

# Link dependencies
target_link_libraries(mft_database INTERFACE
    libpqxx::pqxx
    hiredis::hiredis
)

# Install headers
install(FILES ${DATABASE_HEADERS} DESTINATION include/mft/database)

# Add alias for consistent naming
add_library(mft::database ALIAS mft_database)
