add_library(files STATIC details.cpp facts.cpp model.cpp nearby.cpp network.cpp pane.cpp places.cpp previews.cpp quick.cpp service.cpp start.cpp unfinished.cpp view.cpp window.cpp)
target_include_directories(files PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(files PUBLIC shared Qt6::Concurrent Qt6::DBus Qt6::Network Qt6::Widgets KF6::GuiAddons KF6::KIOFileWidgets KF6::KIOWidgets KF6::WindowSystem)

add_executable(valcon-files main.cpp)
target_link_libraries(valcon-files PRIVATE files KF6::DBusAddons)
install(TARGETS valcon-files DESTINATION bin)

# Opens files that can be hostile, in a sandbox, so it gets no more than it needs
add_executable(valcon-picture picture.cpp)
target_link_libraries(valcon-picture PRIVATE Qt6::Gui KF6::Archive PkgConfig::AV PkgConfig::POPPLER)
install(TARGETS valcon-picture DESTINATION lib/valcon-apps)
