cmake_minimum_required(VERSION 3.16)
project(valcon-screencast CXX)

find_package(ECM 6.0 REQUIRED NO_MODULE)
set(CMAKE_MODULE_PATH ${ECM_MODULE_PATH})
include(KDEInstallDirs)
include(KDECMakeSettings)
include(KDECompilerSettings NO_POLICY_SCOPE)
include(ECMQtDeclareLoggingCategory)
set(CMAKE_CXX_STANDARD 20)  # KWin's headers need it
add_definitions(-DTRANSLATION_DOMAIN="kwin")

find_package(Qt6 REQUIRED COMPONENTS Core Gui Quick Widgets)
find_package(KF6CoreAddons REQUIRED)
find_package(KF6I18n REQUIRED)
find_package(KWin REQUIRED)
find_package(PkgConfig REQUIRED)
pkg_check_modules(PipeWire REQUIRED IMPORTED_TARGET libpipewire-0.3)
pkg_check_modules(Libdrm REQUIRED IMPORTED_TARGET libdrm)

kcoreaddons_add_plugin(valcon-screencast SOURCES screencast.cpp stream.cpp pipewirecore.cpp INSTALL_NAMESPACE "kwin/effects/plugins")
ecm_qt_declare_logging_category(valcon-screencast
    HEADER logging.h
    IDENTIFIER KWIN_SCREENCAST
    CATEGORY_NAME kwin_screencast
    DEFAULT_SEVERITY Warning)
target_compile_options(valcon-screencast PRIVATE -Wno-missing-field-initializers -Wno-pedantic)  # PipeWire's own headers
target_link_libraries(valcon-screencast PRIVATE
    Qt6::Core Qt6::Gui KF6::CoreAddons KF6::I18n KWin::kwin PkgConfig::PipeWire PkgConfig::Libdrm)
