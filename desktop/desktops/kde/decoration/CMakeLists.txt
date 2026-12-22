cmake_minimum_required(VERSION 3.16)
project(valcon-decoration CXX)

find_package(ECM 6.0 REQUIRED NO_MODULE)
set(CMAKE_MODULE_PATH ${ECM_MODULE_PATH})
include(KDEInstallDirs)
include(KDECMakeSettings)
include(KDECompilerSettings NO_POLICY_SCOPE)

find_package(Qt6 REQUIRED COMPONENTS Core Gui)
find_package(KF6CoreAddons REQUIRED)
find_package(KDecoration3 REQUIRED)

kcoreaddons_add_plugin(com.cazonet.valcon
    SOURCES decoration.cpp
    INSTALL_NAMESPACE "org.kde.kdecoration3")
target_link_libraries(com.cazonet.valcon PRIVATE
    Qt6::Core Qt6::Gui KF6::CoreAddons KDecoration3::KDecoration)
