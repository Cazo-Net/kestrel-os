add_library(shared STATIC look.cpp terminal.cpp)
target_include_directories(shared PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(shared PUBLIC Qt6::Widgets PRIVATE KF6::CoreAddons)
set_target_properties(shared PROPERTIES POSITION_INDEPENDENT_CODE ON)

add_library(valcon-terminal MODULE konsole.cpp)
set_target_properties(valcon-terminal PROPERTIES PREFIX "")
target_link_libraries(valcon-terminal PRIVATE shared KF6::Parts)
install(TARGETS valcon-terminal DESTINATION lib/valcon-apps)
