#include "look.h"
#include "shape.h"

#include <QApplication>
#include <QBoxLayout>
#include <QDateTime>
#include <QEvent>
#include <QFontDatabase>
#include <QIcon>
#include <QImage>
#include <QLocale>
#include <QPainter>
#include <QPixmapCache>
#include <QToolButton>
#include <cmath>

namespace Look
{
QString shown(const QString &text)
{
	QString out = text;
	for (QChar &c : out) {
		const char16_t u = c.unicode();
		const bool reorders = (u >= 0x202A && u <= 0x202E) || (u >= 0x2066 && u <= 0x2069);
		const bool hides = c.category() == QChar::Other_Control || u == 0x200B || u == 0x2060 || u == 0xFEFF || u == 0x00AD || u == 0x3164 || u == 0xFFA0;
		const bool breaks = u == 0x2028 || u == 0x2029;
		if (reorders || hides || breaks)
			c = QChar::ReplacementCharacter;
	}
	return out;
}

QString plain(const QString &text, int limit)
{
	QString out = shown(text.left(limit * 4).simplified());
	if (out.size() > limit)
		out = out.left(limit - 1) + QChar(0x2026);
	return out;
}

void english(const QLocale &here)
{
	QApplication::setLayoutDirection(Qt::LeftToRight);
	if (here.textDirection() == Qt::LeftToRight && here.zeroDigit() == QLatin1String("0"))
		return;
	const bool noon = here.timeFormat(QLocale::ShortFormat).contains(QLatin1Char('a'), Qt::CaseInsensitive);
	QLocale::setDefault(QLocale(QLocale::English, noon ? QLocale::UnitedStates : QLocale::UnitedKingdom));
}

QString size(qint64 bytes)
{
	QString text = bytes == 1 ? QStringLiteral("1 byte") : QLocale().formattedDataSize(bytes, bytes < 1000 ? 0 : 1, QLocale::DataSizeSIFormat);
	return text.replace(QLatin1Char(' '), QChar(QChar::Nbsp));	// the number and its unit stay on one line
}

QString moment(const QDateTime &when)
{
	if (!when.isValid())
		return {};
	const QLocale locale;
	const QDate day = when.date(), today = QDate::currentDate();
	const QString time = locale.toString(when.time(), QLocale::ShortFormat);
	if (day == today)
		return QStringLiteral("Today %1").arg(time);
	if (day == today.addDays(-1))
		return QStringLiteral("Yesterday %1").arg(time);
	if (day.year() == today.year() && day < today)
		return QStringLiteral("%1 %2").arg(locale.toString(day, QStringLiteral("d MMM")), time);
	return locale.toString(day, QStringLiteral("d MMM yyyy"));
}

QColor tint(qreal opacity, QPalette::ColorRole role)
{
	QColor color = QApplication::palette().color(role);
	color.setAlphaF(opacity);
	return color;
}

QColor warning()
{
	return QApplication::palette().color(QPalette::Window).lightness() < 128 ? QColor(0xF1, 0x8A, 0x59) : QColor(0xA8, 0x40, 0x0A);
}

// The same shares as in surface.py, so that windows in C++ and in Python look alike

QColor mix(const QColor &a, const QColor &b, qreal share)
{
	return QColor::fromRgbF(float(a.redF() + (b.redF() - a.redF()) * share), float(a.greenF() + (b.greenF() - a.greenF()) * share), float(a.blueF() + (b.blueF() - a.blueF()) * share));
}

QColor over(qreal share)
{
	const QPalette p = QApplication::palette();
	return mix(p.color(QPalette::Active, QPalette::Window), p.color(QPalette::Active, QPalette::WindowText), share);
}

void card(QPainter *painter, const QRectF &room, qreal radius, qreal cut, qreal lift, qreal warm, bool focus)
{
	const QPalette p = QApplication::palette();
	const QColor window = p.color(QPalette::Active, QPalette::Window), text = p.color(QPalette::Active, QPalette::WindowText);
	const QColor accent = p.color(QPalette::Active, QPalette::Highlight), paper = p.color(QPalette::Active, QPalette::Base);
	const bool dark = window.lightness() < 128;
	const QColor top = dark ? over(.062) : paper, bottom = dark ? over(.026) : mix(paper, window, .3);
	const QColor edge = over(dark ? .115 : .14), shine = dark ? over(.26) : paper;
	const QRectF box = room.adjusted(.5, .5, -.5, -.5);
	const QPainterPath path = Shape::outline(box, radius, cut);
	QLinearGradient line = Shape::lit(box, mix(shine, accent, std::min(1., warm * 4)), mix(edge, accent, std::min(1., warm * 1.6)));
	line.setColorAt(std::min(.99, 26 / std::max(box.height(), 1.)), mix(edge, accent, std::min(1., warm * 2.4)));
	painter->save();
	painter->setRenderHint(QPainter::Antialiasing);
	painter->fillPath(path, Shape::lit(box, mix(mix(top, text, lift), accent, warm), mix(mix(bottom, text, lift), accent, warm * .35)));
	painter->strokePath(path, focus ? QPen(accent, 1) : QPen(line, 1));
	painter->restore();
}

QPixmap light(const QString &name, int height, qreal scale)
{
	const QPalette p = QApplication::palette();
	const QColor accent = p.color(QPalette::Active, QPalette::Highlight), text = p.color(QPalette::Active, QPalette::WindowText);
	const bool dark = p.color(QPalette::Active, QPalette::Window).lightness() < 128;
	const QString key = QStringLiteral("light %1 %2 %3 %4 %5").arg(name).arg(accent.rgb()).arg(dark).arg(height).arg(scale);
	QPixmap ready;
	if (QPixmapCache::find(key, &ready))
		return ready;
	// The file holds only how bright each point is
	const QImage bright = QImage(QStringLiteral("/usr/share/valcon/light/%1.webp").arg(name)).convertToFormat(QImage::Format_Grayscale8);
	if (bright.isNull())
		return {};
	QImage shades(bright.constBits(), bright.width(), bright.height(), bright.bytesPerLine(), QImage::Format_Indexed8);
	const QColor hot = dark ? QColor(0xFF, 0xF4, 0xDC) : mix(accent, text, .35);
	QList<QRgb> table;
	for (int i = 0; i < 256; ++i) {
		const qreal part = i / 255.;
		QColor c = mix(accent, hot, std::pow(std::max(0., (part - .6) / .4), 1.3));
		c.setAlphaF(float(std::min(1., part * 1.06)));
		table += c.rgba();
	}
	shades.setColorTable(table);
	ready = QPixmap::fromImage(shades.convertToFormat(QImage::Format_ARGB32_Premultiplied).scaledToHeight(qRound(height * scale), Qt::SmoothTransformation));
	ready.setDevicePixelRatio(scale);
	QPixmapCache::insert(key, ready);
	return ready;
}

QFont font(Kind kind)
{
	QFont f = QApplication::font();
	switch (kind) {
	case Fixed:
		return QFontDatabase::systemFont(QFontDatabase::FixedFont);
	case Title:
		f.setPointSizeF(f.pointSizeF() * 1.7);
		f.setWeight(QFont::DemiBold);
		break;
	case Heading:
		f.setPointSizeF(f.pointSizeF() * 1.2);
		f.setWeight(QFont::DemiBold);
		break;
	case Strong:
		f.setWeight(QFont::DemiBold);
		break;
	case Note:
		f.setPointSizeF(f.pointSizeF() * .85);
		break;
	case Normal:
		break;
	}
	return f;
}

QLabel *label(const QString &text, Kind kind, bool muted)
{
	auto *w = new QLabel(text);
	w->setTextFormat(Qt::PlainText);
	w->setWordWrap(true);
	if (kind != Normal)
		w->setFont(font(kind));
	if (muted || kind == Note)
		w->setForegroundRole(QPalette::PlaceholderText);
	return w;
}

static QBoxLayout *bare(QBoxLayout *layout, int gap)
{
	layout->setContentsMargins(0, 0, 0, 0);
	layout->setSpacing(gap);
	return layout;
}

QBoxLayout *row(int gap)
{
	return bare(new QHBoxLayout, gap);
}

QBoxLayout *column(int gap)
{
	return bare(new QVBoxLayout, gap);
}
}

Line::Line(Qt::Orientation direction)
{
	if (direction == Qt::Horizontal)
		setFixedHeight(1);
	else
		setFixedWidth(1);
}

void Line::paintEvent(QPaintEvent *)
{
	QPainter(this).fillRect(rect(), Look::tint(.14));
}

void Card::paintEvent(QPaintEvent *)
{
	QPainter p(this);
	Look::card(&p, rect());
}

Notice::Notice(QWidget *parent)
	: QFrame(parent), m_text(Look::label()), m_action(new QToolButton), m_close(new QToolButton)
{
	m_text->setTextInteractionFlags(Qt::TextSelectableByMouse);
	m_action->setToolButtonStyle(Qt::ToolButtonTextOnly);
	m_close->setIcon(QIcon::fromTheme(QStringLiteral("window-close")));
	m_close->setAutoRaise(true);
	m_close->setToolTip(QStringLiteral("Close"));
	m_close->setAccessibleName(m_close->toolTip());
	auto *layout = Look::row(8);
	layout->setContentsMargins(12, 6, 6, 6);
	layout->addWidget(m_text, 1);
	layout->addWidget(m_action);
	layout->addWidget(m_close);
	setLayout(layout);
	connect(m_close, &QToolButton::clicked, this, &QWidget::hide);
	connect(m_action, &QToolButton::clicked, this, [this] {
		hide();
		if (m_then)
			m_then();
	});
	color();
	hide();
}

void Notice::say(const QString &text, bool problem)
{
	m_problem = problem;
	m_then = nullptr;
	m_action->hide();
	m_text->setText(text);
	color();
	show();
}

void Notice::offer(const QString &text, const QString &action, std::function<void()> then)
{
	say(text, false);
	m_then = std::move(then);
	m_action->setText(action);
	m_action->show();
}

QString Notice::text() const
{
	return isHidden() ? QString() : m_text->text();
}

void Notice::color()
{
	QPalette p = m_text->palette();
	p.setColor(QPalette::WindowText, m_problem ? Look::warning() : QApplication::palette().color(QPalette::WindowText));
	m_text->setPalette(p);
}

void Notice::changeEvent(QEvent *event)
{
	if (event->type() == QEvent::PaletteChange && m_text)
		color();
	QFrame::changeEvent(event);
}

void Notice::paintEvent(QPaintEvent *)
{
	QPainter p(this);
	p.fillRect(rect(), Look::tint(.07));
	p.fillRect(0, 0, 3, height(), m_problem ? Look::warning() : QApplication::palette().color(QPalette::Highlight));
}
