# MFT Position Sizing Service
# Dynamic position sizing based on Kelly criterion and risk limits

add_library(mft_position STATIC
    # Placeholder - add source files as they are created
    # position_sizer.cpp
    # kelly_calculator.cpp
    # volatility_adjuster.cpp
    # regime_adjuster.cpp
)

target_include_directories(mft_position PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
)

target_link_libraries(mft_position PUBLIC
    mft_core_interface
    mft_utils_interface
    mft_risk
    Boost::system
    spdlog::spdlog
)

# Executable for standalone service
# add_executable(position_service main.cpp)
# target_link_libraries(position_service PRIVATE mft_position)

