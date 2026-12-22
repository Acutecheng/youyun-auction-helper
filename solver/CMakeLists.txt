cmake_minimum_required(VERSION 3.14)

# 默认使用 LLVM/clang++（必须在 project() 之前设置；可用 -DCMAKE_CXX_COMPILER=... 覆盖）
if(NOT DEFINED CMAKE_CXX_COMPILER)
    if(EXISTS "C:/Dev/LLVM/bin/clang++.exe")
        set(CMAKE_CXX_COMPILER "C:/Dev/LLVM/bin/clang++.exe" CACHE FILEPATH "C++ compiler")
    endif()
endif()

project(slover LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(Python3 COMPONENTS Interpreter Development REQUIRED)

add_subdirectory(third_party/pybind11)

pybind11_add_module(slover
        src/module.cpp
        src/bindings.cpp
        src/bindings.h
        src/Solver.cpp
        src/Solver.h
)

target_include_directories(slover PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/src
)

find_path(NLOHMANN_JSON_INCLUDE_DIR nlohmann/json.hpp
        PATHS ${CMAKE_CURRENT_SOURCE_DIR}/third_party
        NO_DEFAULT_PATH)
if(NOT NLOHMANN_JSON_INCLUDE_DIR)
    message(FATAL_ERROR "third_party/nlohmann/json.hpp not found")
endif()
target_include_directories(slover PRIVATE ${NLOHMANN_JSON_INCLUDE_DIR})
