# =============================================================================
# MFT Position Sizing Service
# Dynamic position sizing based on risk limits and market conditions
# Port: 8009
# =============================================================================

find_package(spdlog REQUIRED)
find_package(nlohmann_json REQUIRED)
find_package(Threads REQUIRED)
find_package(OpenSSL REQUIRED)
find_package(yaml-cpp QUIET)

# =============================================================================
# POSITION SIZER LIBRARY
# =============================================================================

add_library(mft_position_sizer STATIC
    position_sizer.cpp
)

target_include_directories(mft_position_sizer PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
)

target_link_libraries(mft_position_sizer PUBLIC
    mft_utils
    spdlog::spdlog
)

# Link yaml-cpp
if(yaml-cpp_FOUND)
    target_link_libraries(mft_position_sizer PUBLIC yaml-cpp)
else()
    find_package(PkgConfig QUIET)
    if(PkgConfig_FOUND)
        pkg_check_modules(YAMLCPP yaml-cpp)
        if(YAMLCPP_FOUND)
            target_include_directories(mft_position_sizer PUBLIC ${YAMLCPP_INCLUDE_DIRS})
            target_link_libraries(mft_position_sizer PUBLIC ${YAMLCPP_LIBRARIES})
        endif()
    endif()
endif()

target_compile_features(mft_position_sizer PUBLIC cxx_std_20)

if(WIN32)
    target_compile_definitions(mft_position_sizer PRIVATE
        _WIN32_WINNT=0x0601
        WIN32_LEAN_AND_MEAN
        NOMINMAX
    )
endif()

# =============================================================================
# POSITION SERVICE LIBRARY (REST API)
# =============================================================================

add_library(mft_position_service STATIC
    position_service.cpp
)

target_include_directories(mft_position_service PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src
    ${CMAKE_SOURCE_DIR}/third_party/cpp-httplib
    ${CMAKE_SOURCE_DIR}/third_party
)

target_link_libraries(mft_position_service PUBLIC
    mft_position_sizer
    mft_utils
    OpenSSL::SSL
    OpenSSL::Crypto
    spdlog::spdlog
    nlohmann_json::nlohmann_json
    Threads::Threads
)

# Link yaml-cpp
if(yaml-cpp_FOUND)
    target_link_libraries(mft_position_service PUBLIC yaml-cpp)
elseif(YAMLCPP_FOUND)
    target_link_libraries(mft_position_service PUBLIC ${YAMLCPP_LIBRARIES})
endif()

target_compile_features(mft_position_service PUBLIC cxx_std_20)
target_compile_definitions(mft_position_service PRIVATE CPPHTTPLIB_OPENSSL_SUPPORT)

if(WIN32)
    target_link_libraries(mft_position_service PUBLIC ws2_32 crypt32)
    target_compile_definitions(mft_position_service PRIVATE
        _WIN32_WINNT=0x0601
        WIN32_LEAN_AND_MEAN
        NOMINMAX
    )
endif()

# =============================================================================
# POSITION SIZING SERVICE EXECUTABLE
# =============================================================================

add_executable(position_sizing_service main.cpp)

target_link_libraries(position_sizing_service PRIVATE
    mft_position_service
)

# =============================================================================
# INSTALLATION
# =============================================================================

install(TARGETS position_sizing_service DESTINATION bin)

install(TARGETS mft_position_sizer mft_position_service
    ARCHIVE DESTINATION lib
    LIBRARY DESTINATION lib
)

install(FILES
    position_sizer.h
    position_service.h
    DESTINATION include/mft/position
)
