# =============================================================================
# MFT Trading System - Features Library CMake Configuration
# =============================================================================

# Create features library
add_library(mft_features
    volatility_features.cpp
    price_features.cpp
    orderflow_features.cpp
)

# Header-only feature vector and engine
set(FEATURE_HEADERS
    volatility_features.h
    price_features.h
    orderflow_features.h
    feature_vector.h
    feature_engine.h
)

# Set include directories
target_include_directories(mft_features
    PUBLIC
        ${CMAKE_CURRENT_SOURCE_DIR}
)

# Enable optimizations for release builds
target_compile_options(mft_features PRIVATE
    $<$<CONFIG:Release>:-O3 -march=native -ffast-math>
    $<$<CONFIG:RelWithDebInfo>:-O2 -march=native>
)

# Set C++20 standard
target_compile_features(mft_features PUBLIC cxx_std_20)

# Link with math library on Unix
if(UNIX)
    target_link_libraries(mft_features PRIVATE m)
endif()

# Export headers
set_target_properties(mft_features PROPERTIES
    PUBLIC_HEADER "volatility_features.h"
)
