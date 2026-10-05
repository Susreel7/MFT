# MFT External Data Client Service
# NSE scraping, FII/DII data, economic calendar

# Note: This service is primarily Python-based
# This CMakeLists.txt is for any C++ components

add_library(mft_external STATIC
    # Placeholder - add source files as they are created
    # external_data_client.cpp
)

target_include_directories(mft_external PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
)

target_link_libraries(mft_external PUBLIC
    mft_core_interface
    mft_utils_interface
    mft_database_interface
    # httplib::httplib
    Boost::system
    spdlog::spdlog
    nlohmann_json::nlohmann_json
)

