# MFT Prediction Engine Service
# ONNX Runtime ML model inference

add_library(mft_prediction STATIC
    # Placeholder - add source files as they are created
    # prediction_engine.cpp
    # model_loader.cpp
    # inference_runner.cpp
    # regime_classifier.cpp
    # direction_predictor.cpp
)

target_include_directories(mft_prediction PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
)

target_link_libraries(mft_prediction PUBLIC
    mft_core_interface
    mft_utils_interface
    mft_features
    # onnxruntime::onnxruntime
    Boost::system
    spdlog::spdlog
)

# Executable for standalone service
# add_executable(prediction_service main.cpp)
# target_link_libraries(prediction_service PRIVATE mft_prediction)

