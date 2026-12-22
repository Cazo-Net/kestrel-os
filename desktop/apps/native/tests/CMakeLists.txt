set_property(DIRECTORY PROPERTY COMPILE_DEFINITIONS _GLIBCXX_ASSERTIONS)	# tests are full of short texts
add_executable(files-test files_test.cpp)
target_link_libraries(files-test PRIVATE files Qt6::Test)
