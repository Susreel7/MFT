# MFT Monitoring Service
# Metrics collection, health checks, and alerting

add_library(mft_monitoring STATIC
    alerter.cpp
    telegram_bot.cpp
)

target_include_directories(mft_monitoring PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
)

target_link_libraries(mft_monitoring PUBLIC
    mft_core_interface
    mft_utils_interface
    Boost::system
    spdlog::spdlog
    yaml-cpp
    CURL::libcurl
)
