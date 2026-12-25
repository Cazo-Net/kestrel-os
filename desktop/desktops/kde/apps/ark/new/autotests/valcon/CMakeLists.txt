# The whole window with the program's own parts. Its main() comes first and wins over the program's.
# Debian builds the package without tests. To run this one, see desktops/kde/apps/README.md in Valcon.
add_executable(ark_window_test windowtest.cpp)
target_include_directories(ark_window_test PRIVATE $<TARGET_PROPERTY:ark,INCLUDE_DIRECTORIES>)
target_compile_definitions(ark_window_test PRIVATE DATA="${CMAKE_SOURCE_DIR}/autotests/kerfuffle/data/" PART="$<TARGET_FILE:arkpart>")
target_link_libraries(ark_window_test $<TARGET_OBJECTS:ark> $<TARGET_PROPERTY:ark,LINK_LIBRARIES> Qt::Test)
target_link_options(ark_window_test PRIVATE -Wl,--allow-multiple-definition)
add_dependencies(ark_window_test ark arkpart)
add_test(NAME ark_window_test COMMAND dbus-run-session $<TARGET_FILE:ark_window_test>)
set_tests_properties(ark_window_test PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C.UTF-8")

add_executable(ark_zipnames_test zipnamestest.cpp)
target_include_directories(ark_zipnames_test PRIVATE ../../valcon)
target_link_libraries(ark_zipnames_test LibZip::LibZip Qt::Core Qt::Test)
add_test(NAME ark_zipnames_test COMMAND ark_zipnames_test)
