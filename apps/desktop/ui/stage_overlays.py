"""Camera overlays composited over the reference video."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGridLayout, QLabel, QWidget

from apps.desktop.i18n import tr
from apps.desktop.ui.icons import pixmap
from apps.desktop.ui.stage_widgets import (
    PLAYER_COLORS,
    size_text,
    stars_for_accuracy,
    text_size,
)
from apps.desktop.ui.theme import COLORS


class CameraOverlay(QWidget):
    def __init__(self, color, parent, *, placeholder=False):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)
        self._color = QColor(color)
        self._image = QImage()
        self._placeholder = (
            pixmap("person-standing", 96, COLORS["text3"]).toImage() if placeholder else QImage()
        )

    def set_image(self, image):
        self._image = image
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        border = max(2, round(self.width() * 0.01))
        bounds = QRectF(self.rect()).adjusted(border / 2, border / 2, -border / 2, -border / 2)
        radius = max(8, self.width() * 0.047)
        shape = QPainterPath()
        shape.addRoundedRect(bounds, radius, radius)
        painter.save()
        painter.setClipPath(shape)
        painter.setOpacity(0.8)
        if self._image.isNull():
            painter.fillPath(shape, QColor(COLORS["bg1"]))
            side = round(min(self.width(), self.height()) * 0.26)
            target = QRectF(0, 0, side, side)
            target.moveCenter(bounds.center())
            painter.drawImage(target, self._placeholder)
        else:
            painter.drawImage(QRectF(self.rect()), self._image)
        painter.restore()
        painter.setPen(QPen(self._color, border))
        painter.drawPath(shape)


class PlayerCard(QWidget):
    def __init__(self, player_id, lang, parent):
        super().__init__(parent)
        self.player_id = player_id
        self.setObjectName(f"playerCard{player_id}")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)
        self.color = PLAYER_COLORS[player_id - 1]
        self.preview = CameraOverlay(self.color, self, placeholder=True)
        self.preview.setObjectName("playerPreview")

        self.badge = QWidget(self, objectName="scoreBadge")
        self.name_label = QLabel(tr(lang, "stage.player", n=player_id))
        self.rating_label = QLabel(tr(lang, "stage.step_into_view"))
        self.score_label = QLabel("0")
        self.stars_label = QLabel()
        self.last_rating = None
        self._frame_key = None
        self._stats = QGridLayout(self.badge)
        self._stats.addWidget(self.name_label, 0, 0)
        self._stats.addWidget(self.score_label, 0, 1, Qt.AlignRight)
        self._stats.addWidget(self.rating_label, 1, 0)
        self._stats.addWidget(self.stars_label, 1, 1, Qt.AlignRight)
        self._stats.setColumnStretch(0, 1)
        self.set_stars(stars_for_accuracy(0))

    def set_stars(self, count):
        self.stars_label.setText("★" * count + "☆" * (5 - count))

    def resize_text(self, height):
        self.preview.setGeometry(self.rect())
        px = text_size(height)
        size_text(self.name_label, px, bold=True, color=self.color)
        size_text(self.rating_label, px, color=COLORS["text1"])
        size_text(self.score_label, text_size(height, 0.034), bold=True, color="#ffffff")
        size_text(self.stars_label, px, color="#ffd582")
        inset = max(5, round(height * 0.009))
        padding = max(5, round(height * 0.010))
        self._stats.setContentsMargins(padding, 1, padding, 1)
        self._stats.setHorizontalSpacing(padding)
        self._stats.setVerticalSpacing(2)
        badge_height = self._stats.sizeHint().height()
        self.badge.setGeometry(inset, self.height() - badge_height - inset,
                               self.width() - 2 * inset, badge_height)
        self.badge.setStyleSheet(
            f"QWidget#scoreBadge {{ background:#190f2a; border-radius:{inset}px; }}"
        )
