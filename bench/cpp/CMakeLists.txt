# Times Celvet in C++; see ../README.md. Builds the C++ that
# `temper build -b cpp` generates at the repo's top, with Celvet's own
# CMake project, as the tour does:
#
#     cmake -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build --target bench -j 2
#     ./build/bench time PLAN WORKLOADS

cmake_minimum_required(VERSION 3.16)
project(celvet_bench CXX)

set(CMAKE_CXX_STANDARD 14)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

add_subdirectory(../../temper.out/cpp/celvet celvet)

add_executable(bench bench.cpp)
target_link_libraries(bench PRIVATE celvet)
