set_property(DIRECTORY PROPERTY COMPILE_DEFINITIONS _GLIBCXX_ASSERTIONS)	# tests are full of short texts
foreach(app files editor)
	add_executable(${app}-test ${app}_test.cpp)
	target_link_libraries(${app}-test PRIVATE ${app} KF6::Archive Qt6::DBus Qt6::Test)
endforeach()
