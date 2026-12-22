add_library(editor STATIC disk.cpp finder.cpp hidden.cpp rights.cpp search.cpp shelf.cpp side.cpp tree.cpp walk.cpp window.cpp)
target_include_directories(editor PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(editor PUBLIC shared Qt6::Concurrent Qt6::DBus Qt6::Widgets KF6::CoreAddons KF6::KIOWidgets KF6::TextEditor KF6::WindowSystem KF6::XmlGui)

add_executable(valcon-editor main.cpp)
target_link_libraries(valcon-editor PRIVATE editor KF6::DBusAddons)
install(TARGETS valcon-editor DESTINATION bin)
