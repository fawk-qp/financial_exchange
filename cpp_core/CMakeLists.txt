cmake_minimum_required(VERSION 3.12)
project(PortfolioOptimizer VERSION 1.0.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(Python3 COMPONENTS Interpreter Development REQUIRED)
find_package(pybind11 CONFIG REQUIRED)

pybind11_add_module(portfolio_core bindings.cpp r4tn.cpp)

target_include_directories(portfolio_core PRIVATE 
    ${Python3_INCLUDE_DIRS}
    ${CMAKE_CURRENT_SOURCE_DIR}
)

target_compile_features(portfolio_core PRIVATE cxx_std_17)

if(CMAKE_BUILD_TYPE STREQUAL "Release")
    target_compile_options(portfolio_core PRIVATE -O3)
endif()

install(TARGETS portfolio_core
    LIBRARY DESTINATION lib
    ARCHIVE DESTINATION lib
)
