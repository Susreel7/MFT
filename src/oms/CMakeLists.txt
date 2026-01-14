# MFT Order Management Service (OMS)
# Order lifecycle management

add_library(mft_oms STATIC
    # Placeholder - add source files as they are created
    # oms_service.cpp
    # order_manager.cpp
    # order_router.cpp
    # execution_tracker.cpp
    # fill_processor.cpp
)

target_include_directories(mft_oms PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
)

target_link_libraries(mft_oms PUBLIC
    mft_core_interface
    mft_utils_interface
    mft_database_interface
    mft_risk
    Boost::system
    spdlog::spdlog
    nlohmann_json::nlohmann_json
)

# Executable for standalone service
# add_executable(oms_service main.cpp)
# target_link_libraries(oms_service PRIVATE mft_oms)

