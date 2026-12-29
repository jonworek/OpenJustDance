"""Player cameras and scores below the reference video."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QLabel, QWidget

from apps.desktop.i18n import tr
from apps.desktop.ui.icons import pixmap
from apps.desktop.ui.stage_widgets import (
    PLAYER_COLORS,
    size_text,
    text_size,
)
from apps.desktop.ui.theme import COLORS


class CameraTile(QWidget):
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
        border = max(2, round(self.height() * 0.018))
        bounds = QRectF(self.rect()).adjusted(border / 2, border / 2, -border / 2, -border / 2)
        radius = max(8, self.height() * 0.12)
        shape = QPainterPath()
        shape.addRoundedRect(bounds, radius, radius)
        painter.save()
        painter.setClipPath(shape)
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
        self.color = PLAYER_COLORS[player_id - 1]
        self.preview = CameraTile(self.color, self, placeholder=True)
        self.preview.setObjectName("playerPreview")
        self.name_label = QLabel(tr(lang, "stage.player", n=player_id), self)
        self.rating_label = QLabel(tr(lang, "stage.step_into_view"), self)
        self.score_label = QLabel("0", self)
        self.last_rating = None
        self._frame_key = None

    def resize_contents(self, height, count):
        compact = count > 2
        camera_h = text_size(height, 0.134)
        camera_w = text_size(camera_h, 1.12 if compact else 1.45)
        gap = text_size(height, 0.016)
        px = text_size(height)
        size_text(self.name_label, px, bold=True, color=self.color)
        size_text(self.rating_label, px, color=COLORS["text2"])
        size_text(self.score_label, text_size(height, 0.037 if compact else 0.048), bold=True)
        labels = (self.name_label, self.score_label, self.rating_label)
        text_w = max(
            self.score_label.fontMetrics().horizontalAdvance("1,234,567"),
            self.rating_label.fontMetrics().horizontalAdvance(tr("es", "stage.step_into_view")),
            *(label.sizeHint().width() for label in labels),
        ) + 4
        x = max(0, (self.width() - camera_w - gap - text_w) // 2)
        self.preview.setGeometry(x, (self.height() - camera_h) // 2, camera_w, camera_h)
        x += camera_w + gap
        heights = [label.sizeHint().height() for label in labels]
        y = (self.height() - sum(heights)) // 2
        for label, line_h in zip(labels, heights):
            label.setGeometry(x, y, self.width() - x, line_h)
            y += line_h
