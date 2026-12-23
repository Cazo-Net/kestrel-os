cmake_minimum_required(VERSION 3.16)
project(valcon-screenshot CXX)

find_package(ECM 6.0 REQUIRED NO_MODULE)
set(CMAKE_MODULE_PATH ${ECM_MODULE_PATH})
include(KDEInstallDirs)
include(KDECMakeSettings)
include(KDECompilerSettings NO_POLICY_SCOPE)
include(ECMQtDeclareLoggingCategory)
set(CMAKE_CXX_STANDARD 20)  # KWin's headers need it
add_definitions(-DTRANSLATION_DOMAIN="kwin")

find_package(Qt6 REQUIRED COMPONENTS Core DBus Gui Quick Widgets)
find_package(KF6CoreAddons REQUIRED)
find_package(KF6I18n REQUIRED)
find_package(KF6Service REQUIRED)
find_package(KWin REQUIRED)

set(screenshot_sources screenshot.cpp screenshotdbusinterface2.cpp)
qt_add_dbus_adaptor(screenshot_sources org.kde.KWin.ScreenShot2.xml screenshotdbusinterface2.h KWin::ScreenShotDBusInterface2)
kcoreaddons_add_plugin(valcon-screenshot SOURCES ${screenshot_sources} INSTALL_NAMESPACE "kwin/effects/plugins")
# Spectacle asks KWin for an effect of this name. KWin tries its own first and then this one.
set_target_properties(valcon-screenshot PROPERTIES OUTPUT_NAME screenshot)
ecm_qt_declare_logging_category(valcon-screenshot
    HEADER screenshotlogging.h
    IDENTIFIER KWIN_SCREENSHOT
    CATEGORY_NAME kwin_effect_screenshot
    DEFAULT_SEVERITY Warning)
target_link_libraries(valcon-screenshot PRIVATE
    Qt6::Core Qt6::DBus Qt6::Gui KF6::CoreAddons KF6::I18n KF6::Service KWin::kwin)
