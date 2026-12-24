# The whole window with the program's own parts. Its main() comes first and wins over the program's.
# Debian builds the package without tests. To run this one, see desktops/kde/apps/README.md in Valcon.
add_executable(gwenview_window_test windowtest.cpp)
target_include_directories(gwenview_window_test PRIVATE ../../app ${CMAKE_BINARY_DIR}/app $<TARGET_PROPERTY:gwenview,INCLUDE_DIRECTORIES>)
target_link_libraries(gwenview_window_test $<TARGET_OBJECTS:gwenview> $<TARGET_PROPERTY:gwenview,LINK_LIBRARIES> Qt::Test)
target_link_options(gwenview_window_test PRIVATE -Wl,--allow-multiple-definition)
add_dependencies(gwenview_window_test gwenview)
add_test(NAME gwenview_window_test COMMAND dbus-run-session $<TARGET_FILE:gwenview_window_test>)
set_tests_properties(gwenview_window_test PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C.UTF-8")
