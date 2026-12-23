cmake_minimum_required(VERSION 3.16)
project(valcon-minimize CXX)

find_package(ECM 6.0 REQUIRED NO_MODULE)
set(CMAKE_MODULE_PATH ${ECM_MODULE_PATH})
include(KDEInstallDirs)
include(KDECMakeSettings)
include(KDECompilerSettings NO_POLICY_SCOPE)
set(CMAKE_CXX_STANDARD 20)  # KWin's headers need it
find_package(Qt6 REQUIRED COMPONENTS Core DBus Gui Qml Quick Widgets)
find_package(KF6 REQUIRED COMPONENTS CoreAddons Config WindowSystem)
find_package(KWin REQUIRED)

add_library(valconminimizeplugin MODULE minimize.cpp)
set_target_properties(valconminimizeplugin PROPERTIES PREFIX "lib")
target_compile_definitions(valconminimizeplugin PRIVATE BUILT_FOR="${KWin_VERSION}")
target_link_libraries(valconminimizeplugin PRIVATE Qt6::Gui Qt6::Qml Qt6::Quick KWin::kwin)
install(TARGETS valconminimizeplugin DESTINATION lib/${CMAKE_LIBRARY_ARCHITECTURE}/qt6/qml/com/cazonet/valcon/minimize)
install(FILES qmldir DESTINATION lib/${CMAKE_LIBRARY_ARCHITECTURE}/qt6/qml/com/cazonet/valcon/minimize)
