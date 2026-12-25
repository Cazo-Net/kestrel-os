// The terminal's own window frame, with its tabs in the header. See terminal.cpp.
#pragma once

#include <QRect>
#include <QStyle>

class QPainter;
class QStyleOption;
class QStyleOptionTab;
class QStyleOptionToolButton;
class QTabBar;
class QWidget;

namespace Terminal
{
// To be called for every widget that gets the style.
void adopt(QWidget *widget);
// True for the tab bar and the tab widget of a window that has this frame.
bool owns(const QWidget *widget);

QSize tabSize(const QStyleOptionTab *tab, const QWidget *bar);
QRect tabWidgetPart(QStyle::SubElement part, const QStyleOption *option, const QWidget *tabs);
QRect closeButton(const QStyleOptionTab *tab, const QWidget *bar);
void drawTab(const QStyleOptionTab *tab, QPainter *painter, const QWidget *bar);
void drawClose(const QStyleOption *option, QPainter *painter, const QWidget *button);
// One of the two buttons that show more tabs, where they do not fit
void drawScroll(const QStyleOptionToolButton *option, QPainter *painter, const QWidget *button);
}
