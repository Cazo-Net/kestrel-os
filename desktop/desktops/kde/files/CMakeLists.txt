cmake_minimum_required(VERSION 3.16)
project(valcon-files CXX)

find_package(ECM 6.0 REQUIRED NO_MODULE)
set(CMAKE_MODULE_PATH ${ECM_MODULE_PATH})
include(KDEInstallDirs)
include(KDECMakeSettings)
include(KDECompilerSettings NO_POLICY_SCOPE)

find_package(Qt6 REQUIRED COMPONENTS Core Gui)
find_package(KF6CoreAddons REQUIRED)
find_package(KF6KIO REQUIRED)
find_package(KF6Runner REQUIRED)

kcoreaddons_add_plugin(valcon-files SOURCES files.cpp INSTALL_NAMESPACE "kf6/krunner")
target_link_libraries(valcon-files PRIVATE Qt6::Core Qt6::Gui KF6::CoreAddons KF6::KIOGui KF6::Runner)
