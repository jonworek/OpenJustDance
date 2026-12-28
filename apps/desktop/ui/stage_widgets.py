"""Shared presentation for the dance stage and results."""

from math import ceil

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFont, QImage, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from apps.desktop.i18n import tr
from apps.desktop.ui.icons import pixmap
from apps.desktop.ui.theme import COLORS, RADIUS

PLAYER_COLORS = ("#62efd0", "#8fc8ff", "#ff9eba", "#e2bdff")


def stars_for_accuracy(accuracy: float) -> int:
    return 1 + sum(accuracy >= threshold for threshold in (20, 40, 60, 80))


def format_score(score: int, lang: str) -> str:
    formatted = f"{score:,}"
    return formatted.replace(",", ".") if lang == "es" else formatted


def text_size(height: int, ratio: float = 0.02) -> int:
    return ceil(height * ratio)


def size_text(label, pixels, *, bold=False, color=None):
    style = f"font-size:{pixels}px;"
    if bold:
        style += "font-weight:700;"
    if color:
        style += f"color:{color};"
    if label.styleSheet() != style:
        label.setStyleSheet(style)


def stage_card(card, player_id):
    color = PLAYER_COLORS[(player_id - 1) % len(PLAYER_COLORS)]
    card.setProperty("stageCard", True)
    card.setStyleSheet(
        f'QFrame[stageCard="true"] {{ background:{COLORS["bg1"]};'
        f' border:1px solid {COLORS["line"]}; border-left:4px solid {color};'
        f' border-radius:{RADIUS["lg"]}px; }}'
    )
    return color


class StageImage(QWidget):
    """Paint frames with an aspect fit inside a stable, black viewport."""

    def __init__(self, parent=None, *, placeholder=None, matte="#07050d"):
        super().__init__(parent)
        self._matte = matte
        self._placeholder = pixmap(placeholder, 96, COLORS["text3"]).toImage() if placeholder else QImage()
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self._image = QImage()

    def set_image(self, image):
        self._image = image
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._matte)
        if not self._image.isNull():
            size = self._image.size().scaled(self.size(), Qt.KeepAspectRatio)
            target = QRect(0, 0, size.width(), size.height())
            target.moveCenter(self.rect().center())
            painter.drawImage(target, self._image)
            self._paint_overlay(painter, target)
        elif not self._placeholder.isNull():
            side = round(min(self.width(), self.height()) * 0.22)
            target = QRect(0, 0, side, side)
            target.moveCenter(self.rect().center())
            painter.drawImage(target, self._placeholder)

    def _paint_overlay(self, painter, target):
        pass


class PlayerCard(QFrame):
    def __init__(self, player_id, lang, parent=None, *, tall=False):
        super().__init__(parent)
        self.player_id = player_id
        self.setObjectName(f"playerCard{player_id}")
        self.color = stage_card(self, player_id)
        self.preview = StageImage(placeholder="person-standing", matte=COLORS["bg1"])
        self.name_label = QLabel(tr(lang, "stage.player", n=player_id))
        self.rating_label = QLabel(tr(lang, "stage.step_into_view"))
        self.rating_label.setWordWrap(True)
        self.score_label = QLabel("0")
        self.stars_label = QLabel()
        self.last_rating = None
        self._frame_key = None
        if tall:
            layout = QVBoxLayout(self)
            layout.addWidget(self.preview, 1)
            stats = QGridLayout()
            stats.setHorizontalSpacing(8)
            stats.addWidget(self.name_label, 0, 0)
            stats.addWidget(self.score_label, 0, 1, Qt.AlignRight)
            stats.addWidget(self.rating_label, 1, 0)
            stats.addWidget(self.stars_label, 1, 1, Qt.AlignRight)
            layout.addLayout(stats)
        else:
            layout = QHBoxLayout(self)
            layout.addWidget(self.preview, 5)
            stats = QVBoxLayout()
            stats.setSpacing(2)
            stats.addStretch()
            stats.addWidget(self.name_label)
            stats.addWidget(self.rating_label)
            stats.addWidget(self.score_label)
            stats.addWidget(self.stars_label)
            stats.addStretch()
            layout.addLayout(stats, 6)
        layout.setContentsMargins(11, 8, 9, 8)
        layout.setSpacing(9)
        self.set_stars(stars_for_accuracy(0))

    def set_stars(self, count):
        self.stars_label.setText("★" * count + "☆" * (5 - count))

    def resize_text(self, height):
        px = text_size(height, 0.023)
        size_text(self.name_label, px, bold=True, color=self.color)
        size_text(self.rating_label, px, color=COLORS["text2"])
        size_text(self.score_label, text_size(height, 0.036), bold=True)
        size_text(self.stars_label, px, color="#ffd582")


class FittedLabel(QLabel):
    """Keep readable type for metadata with arbitrarily long user text."""

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setFont(QFont(self.font()))
        painter.setPen(self.palette().windowText().color())
        rect = self.contentsRect()
        text = painter.fontMetrics().elidedText(self.text(), Qt.ElideRight, rect.width())
        painter.drawText(rect, Qt.AlignVCenter | Qt.AlignLeft, text)
