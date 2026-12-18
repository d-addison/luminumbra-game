# Standalone game launchers built against an installed engine SDK.
# Configure with -DCMAKE_PREFIX_PATH=<engine SDK install prefix>; see
# docs/standalone-launchers.md. Only the installed package and its public
# headers are used: no engine source tree, private header or build directory.
cmake_minimum_required(VERSION 3.20)
project(LuminumbraGameLaunchers LANGUAGES CXX)

# Resolve the engine only from the explicit prefix, never from a user or
# system package registry left behind by another build.
set(CMAKE_FIND_USE_PACKAGE_REGISTRY FALSE)
set(CMAKE_FIND_USE_SYSTEM_PACKAGE_REGISTRY FALSE)

set(_pin_path "${CMAKE_CURRENT_LIST_DIR}/../config/engine-pin.json")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${_pin_path}")
file(READ "${_pin_path}" _pin)
string(JSON _pin_schema GET "${_pin}" schema)
if(NOT _pin_schema STREQUAL "luminumbra.game.engine-pin.v1")
    message(FATAL_ERROR "Unsupported engine pin schema: ${_pin_schema}")
endif()
string(JSON _engine_commit GET "${_pin}" commit)
string(JSON _sdk_package GET "${_pin}" sdk package)
string(JSON _sdk_version GET "${_pin}" sdk version)
string(JSON _component_count LENGTH "${_pin}" sdk components)
set(_components)
math(EXPR _last "${_component_count} - 1")
foreach(_index RANGE ${_last})
    string(JSON _component GET "${_pin}" sdk components ${_index})
    list(APPEND _components "${_component}")
endforeach()
if(NOT _sdk_package STREQUAL "Luminumbra")
    message(FATAL_ERROR "The engine pin must name the Luminumbra SDK package")
endif()

find_package(Luminumbra ${_sdk_version} EXACT CONFIG REQUIRED COMPONENTS ${_components})

add_executable(luminumbra_game_server server/main.cpp)
target_link_libraries(luminumbra_game_server PRIVATE
    Luminumbra::Runtime Luminumbra::SimulationClock Luminumbra::Commands)
set_target_properties(luminumbra_game_server PROPERTIES CXX_EXTENSIONS OFF)
target_compile_definitions(luminumbra_game_server PRIVATE
    "LUMINUMBRA_GAME_ENGINE_COMMIT=\"${_engine_commit}\""
    "LUMINUMBRA_GAME_SDK_VERSION=\"${Luminumbra_VERSION}\"")

enable_testing()
add_test(NAME server_skeleton_ticks COMMAND luminumbra_game_server --ticks 8)
set_tests_properties(server_skeleton_ticks PROPERTIES
    PASS_REGULAR_EXPRESSION "^luminumbra_game_server sdk=[0-9.]+ engine=[0-9a-f]+ ticks=8 status=ok ")
add_test(NAME server_skeleton_refuses_bad_ticks COMMAND luminumbra_game_server --ticks 0)
set_tests_properties(server_skeleton_refuses_bad_ticks PROPERTIES WILL_FAIL TRUE)
