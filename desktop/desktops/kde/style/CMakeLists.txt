cmake_minimum_required(VERSION 3.16)
project(valcon-style CXX)

find_package(ECM 6.0 REQUIRED NO_MODULE)
set(CMAKE_MODULE_PATH ${ECM_MODULE_PATH})
include(KDEInstallDirs)
include(KDECMakeSettings)
include(KDECompilerSettings NO_POLICY_SCOPE)

find_package(Qt6 REQUIRED COMPONENTS Core Gui Widgets)

add_library(valcon-style MODULE style.cpp)
target_link_libraries(valcon-style PRIVATE Qt6::Core Qt6::Gui Qt6::Widgets)
install(TARGETS valcon-style DESTINATION ${KDE_INSTALL_QTPLUGINDIR}/styles)
