# =============================================================================
# MFT Trading System - Order Book Service CMake Configuration
# =============================================================================

# Define the library
add_library(mft_orderbook STATIC
    # Core order book
    price_level.h
    orderbook.h
    
    # Manager
    orderbook_manager.h
    
    # Service
    orderbook_service.h
)

# Set library properties
set_target_properties(mft_orderbook PROPERTIES
    LINKER_LANGUAGE CXX
)

# Include directories
target_include_directories(mft_orderbook PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
)

# Link dependencies
target_link_libraries(mft_orderbook PUBLIC
    mft_utils
    mft_core
    mft_database
    nlohmann_json::nlohmann_json
    httplib::httplib
    Threads::Threads
)

# Define the executable
add_executable(orderbook_service
    main.cpp
)

# Link the executable
target_link_libraries(orderbook_service PRIVATE
    mft_orderbook
)

# Set C++ standard
target_compile_features(orderbook_service PRIVATE cxx_std_20)

# Installation
install(TARGETS orderbook_service
    RUNTIME DESTINATION bin
)

# Install headers (for other services)
install(FILES
    price_level.h
    orderbook.h
    orderbook_manager.h
    orderbook_service.h
    DESTINATION include/mft/orderbook
)
