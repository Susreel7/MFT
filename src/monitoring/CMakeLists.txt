# MFT Monitoring Service
# Metrics collection, health checks, and alerting

# Note: This service is primarily Python-based for Prometheus/Grafana integration
# This CMakeLists.txt is for any C++ components

add_library(mft_monitoring STATIC
    # Placeholder - add source files as they are created
    # metrics_exporter.cpp
    # health_checker.cpp
)

target_include_directories(mft_monitoring PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
)

target_link_libraries(mft_monitoring PUBLIC
    mft_core_interface
    mft_utils_interface
    # httplib::httplib
    Boost::system
    spdlog::spdlog
)

