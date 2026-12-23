cmake_minimum_required(VERSION 3.16)
project(valcon-games CXX)

find_package(ECM 6.0 REQUIRED NO_MODULE)
set(CMAKE_MODULE_PATH ${ECM_MODULE_PATH})
include(KDEInstallDirs)
include(KDECMakeSettings)
include(KDECompilerSettings NO_POLICY_SCOPE)
set(CMAKE_CXX_STANDARD 20)  # KWin's headers need it

find_package(Qt6 REQUIRED COMPONENTS Core DBus Gui Quick Widgets)
find_package(KF6CoreAddons REQUIRED)
find_package(KF6Service REQUIRED)
find_package(KWin REQUIRED)
find_package(PkgConfig REQUIRED)
pkg_check_modules(XCB REQUIRED IMPORTED_TARGET xcb xcb-res)

kcoreaddons_add_plugin(valcon-games
    SOURCES games.cpp
    INSTALL_NAMESPACE "kwin/plugins")
target_link_libraries(valcon-games PRIVATE
    Qt6::Core Qt6::DBus Qt6::Gui Qt6::Quick Qt6::Widgets KF6::CoreAddons KF6::Service KWin::kwin PkgConfig::XCB)
