"""Cover, title and artist rendering for the song list."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QStyle, QStyledItemDelegate

from apps.desktop.ui.theme import COLORS, RADIUS


class SongRow(QStyledItemDelegate):
    def sizeHint(self, option, index):
        if index.data(Qt.UserRole) is None:
            return super().sizeHint(option, index)
        return QSize(0, round(option.fontMetrics.height() * 3.6))

    def paint(self, painter, option, index):
        song = index.data(Qt.UserRole)
        if song is None:
            super().paint(painter, option, index)
            return
        painter.save()
        painter.setClipRect(option.rect)
        selected = bool(option.state & QStyle.State_Selected)
        row = option.rect.adjusted(3, 3, -3, -3)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(COLORS["accent_dim"] if selected else COLORS["bg2"]))
        painter.drawRoundedRect(row, RADIUS["lg"], RADIUS["lg"])
        inset = round(row.height() * 0.11)
        side = row.height() - 2 * inset
        icon = index.data(Qt.DecorationRole)
        if icon is not None:
            icon.paint(painter, row.x() + inset, row.y() + inset, side, side)
        text_x = row.x() + side + 2 * inset
        text_w = row.right() - text_x - inset
        font = QFont(option.font)
        font.setBold(True)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        painter.setPen(QColor(COLORS["text1"]))
        painter.drawText(text_x, row.center().y() - 2,
                         metrics.elidedText(song.title, Qt.ElideRight, text_w))
        painter.setFont(option.font)
        metrics = painter.fontMetrics()
        painter.setPen(QColor(COLORS["text2"]))
        painter.drawText(text_x, row.center().y() + metrics.height(),
                         metrics.elidedText(song.artist, Qt.ElideRight, text_w))
        painter.restore()
