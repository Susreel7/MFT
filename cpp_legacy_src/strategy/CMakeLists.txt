# MFT Strategy Engine Service
# Trading signal generation and strategy logic

add_library(mft_strategy STATIC
    # Placeholder - add source files as they are created
    # strategy_engine.cpp
    # debit_spread_strategy.cpp
    # controlled_straddle_strategy.cpp
    # iv_crush_strategy.cpp
    # signal_generator.cpp
)

target_include_directories(mft_strategy PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
)

target_link_libraries(mft_strategy PUBLIC
    mft_core_interface
    mft_utils_interface
    mft_features
    mft_prediction
    Boost::system
    spdlog::spdlog
    nlohmann_json::nlohmann_json
)

# Executable for standalone service
# add_executable(strategy_service main.cpp)
# target_link_libraries(strategy_service PRIVATE mft_strategy)

