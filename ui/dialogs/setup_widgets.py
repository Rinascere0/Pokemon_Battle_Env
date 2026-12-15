# -*- coding: utf-8 -*-
"""Small widgets the setup dialog is built from: a label that elides its text, a search
field and a combo box with an arrow that shows on the dark theme."""
import math

from PyQt5.QtCore import QPointF, QSize, Qt
from PyQt5.QtGui import QColor, QFontMetrics, QFontMetricsF, QPainter, QPalette, QPen
from PyQt5.QtWidgets import QComboBox, QLabel, QLineEdit, QSizePolicy

from ui.dialogs import setup_theme


class ElidedLabel(QLabel):
    """One line of text that ends in an ellipsis when it does not fit; the whole text is the
    tool tip.  Unlike ``QLabel`` it can be made narrower than its text.

    By default it asks for the width of its text (and is elided only when the row is too
    narrow for everything in it).  A label with ``fill`` set asks for nothing: it gets what
    the other widgets in the row leave, beside a stretch, and is elided to that."""

    def __init__(self, text='', parent=None, fill=False):
        super().__init__(parent)
        self._text = ''
        self.fill = fill
        # Preferred, not Ignored: the row is given the width of the text and may still take it away
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        if fill:
            self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def text(self):
        return self._text

    def setText(self, text):
        self._text = text or ''
        self.setToolTip(self._text)
        self.updateGeometry()
        self.update()

    @staticmethod
    def _drawn_width(font, text):
        """How wide ``text`` is drawn in ``font``, in whole pixels: glyphs drawn in a weight
        the font does not have (a synthesised bold) reach a little past their advance."""
        if not text:
            return 0
        metrics = QFontMetricsF(font)
        return max(math.ceil(metrics.horizontalAdvance(text)), math.ceil(metrics.boundingRect(text).width()))

    def sizeHint(self):
        width = 0 if self.fill else self._drawn_width(self.font(), self._text)
        return QSize(width, QFontMetrics(self.font()).height())

    def minimumSizeHint(self):
        return QSize(0, QFontMetrics(self.font()).height())

    def elided(self, width):
        """The text as it is drawn in a line ``width`` wide: whole while it fits, else cut with
        an ellipsis at the end."""
        text = self._text
        if not text:
            return text
        metrics = QFontMetrics(self.font())
        for _ in range(3):                             # until what is drawn fits, not only its advance
            text = metrics.elidedText(self._text, Qt.ElideRight, max(width, 0))
            drawn = self._drawn_width(self.font(), text)
            if drawn <= width or width <= 0:
                break
            width -= drawn - width + 1
        return text

    def paintEvent(self, event):
        painter = QPainter(self)
        self.drawFrame(painter)
        self.style().drawItemText(painter, self.contentsRect(), int(self.alignment()), self.palette(),
                                  self.isEnabled(), self.elided(self.contentsRect().width()), QPalette.WindowText)


class SearchBox(QLineEdit):
    """The search field of the team browser: a magnifier on the left, a cross on the right that
    clears the text, and keys that do not reach the dialog.  Return moves on to the results
    (``returnPressed``) instead of pressing the dialog's default button, and Escape clears the
    text before it closes anything."""

    _SIDE_WIDTH = 30

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('SearchBox')
        self.setTextMargins(self._SIDE_WIDTH, 0, self._SIDE_WIDTH, 0)
        palette = self.palette()
        palette.setColor(QPalette.PlaceholderText, QColor(setup_theme.t('muted')))
        self.setPalette(palette)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.save()
        painter.translate(9, (self.height() - 14) // 2)
        setup_theme.draw_icon(painter, 'search', setup_theme.t('muted'), 14.0)
        painter.restore()
        if self.text():
            painter.save()
            painter.translate(self.width() - 21, (self.height() - 14) // 2)
            setup_theme.draw_icon(painter, 'cross', setup_theme.t('muted'), 14.0)
            painter.restore()

    def mousePressEvent(self, event):
        if self.text() and event.pos().x() >= self.width() - self._SIDE_WIDTH:
            self.clear()
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.returnPressed.emit()
            event.accept()
        elif event.key() == Qt.Key_Escape and self.text():
            self.clear()
            event.accept()
        else:
            super().keyPressEvent(event)


class ComboBox(QComboBox):
    """A combo box whose arrow is drawn in the theme's colours: the platform's arrow is dark
    and cannot be seen on the dark background (the style sheet leaves it out)."""

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        color = setup_theme.t('text') if self.isEnabled() else setup_theme.t('muted')
        pen = QPen(QColor(color), 1.6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        x, y = self.width() - 15, self.height() / 2 - 1
        painter.drawPolyline([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])
