cmake_minimum_required(VERSION 3.16)
project(valcon-system CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_AUTOMOC ON)
find_package(Qt6 REQUIRED COMPONENTS DBus Gui Qml Quick)
find_package(KF6CoreAddons REQUIRED)
find_package(KF6GlobalAccel REQUIRED)

add_library(valconsystemplugin MODULE system.cpp)
target_link_libraries(valconsystemplugin PRIVATE KF6::CoreAddons KF6::GlobalAccel Qt6::DBus Qt6::Gui Qt6::Qml Qt6::Quick)
install(TARGETS valconsystemplugin DESTINATION lib/${CMAKE_LIBRARY_ARCHITECTURE}/qt6/qml/com/cazonet/valcon/system)
install(FILES qmldir DESTINATION lib/${CMAKE_LIBRARY_ARCHITECTURE}/qt6/qml/com/cazonet/valcon/system)
