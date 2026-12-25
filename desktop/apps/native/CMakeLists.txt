# The apps that work on the user's own files: C++, because they have to open at once, on the
# libraries that KDE's file manager and editor use as well. ../build-packages.list has what this needs.
cmake_minimum_required(VERSION 3.25)
project(valcon-apps LANGUAGES CXX)

find_package(ECM 6.13 REQUIRED NO_MODULE)
list(APPEND CMAKE_MODULE_PATH ${ECM_MODULE_PATH})
include(KDEInstallDirs)
include(FeatureSummary)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_AUTOMOC ON)
if(NOT CMAKE_BUILD_TYPE)
	set(CMAKE_BUILD_TYPE Release)
endif()
add_compile_definitions(QT_NO_CAST_FROM_ASCII QT_NO_CAST_TO_ASCII QT_NO_URL_CAST_FROM_STRING QT_NO_CAST_FROM_BYTEARRAY
	QT_NO_NARROWING_CONVERSIONS_IN_CONNECT QT_NO_FOREACH QT_STRICT_ITERATORS _GLIBCXX_ASSERTIONS)
add_compile_options(-Wall -Wextra -fstack-protector-strong -fstack-clash-protection -fcf-protection $<$<CONFIG:Release>:-D_FORTIFY_SOURCE=3>)
add_link_options(-Wl,-z,relro,-z,now,--as-needed)

find_package(Qt6 6.8 REQUIRED COMPONENTS Concurrent DBus Network Test Widgets)
find_package(KF6 6.13 REQUIRED COMPONENTS Archive CoreAddons DBusAddons GuiAddons KIO Parts TextEditor WindowSystem XmlGui)
find_package(PkgConfig REQUIRED)
pkg_check_modules(AV REQUIRED IMPORTED_TARGET libavcodec libavformat libavutil libswscale)
pkg_check_modules(POPPLER REQUIRED IMPORTED_TARGET poppler-qt6)

add_subdirectory(shared)
add_subdirectory(files)
add_subdirectory(editor)
if(TESTS)
	add_subdirectory(tests)
endif()
