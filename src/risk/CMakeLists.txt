# MFT Risk Engine Service
# Pre-trade and real-time risk management

add_library(mft_risk STATIC
    # Placeholder - add source files as they are created
    # risk_engine.cpp
    # pre_trade_validator.cpp
    # position_risk_monitor.cpp
    # kill_switch.cpp
    # greek_calculator.cpp
)

target_include_directories(mft_risk PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
)

target_link_libraries(mft_risk PUBLIC
    mft_core_interface
    mft_utils_interface
    mft_database_interface
    Boost::system
    spdlog::spdlog
    nlohmann_json::nlohmann_json
)

# Executable for standalone service
# add_executable(risk_service main.cpp)
# target_link_libraries(risk_service PRIVATE mft_risk)

