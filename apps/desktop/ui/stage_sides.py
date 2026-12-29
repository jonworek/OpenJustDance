"""Low-resolution video ambience and animated star meters."""

from PySide6.QtCore import QEasingCurve, QRect, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

from apps.desktop.i18n import tr
from apps.desktop.ui.star_progress import STAR_THRESHOLDS
from apps.desktop.ui.theme import COLORS


class StageGlow(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self._image = QImage()
        self._strips = ()
        self._tiles = ()

    def set_viewport(self, video):
        strips = (
            QRect(0, 0, video.left(), self.height()),
            QRect(video.right() + 1, 0, self.width() - video.right() - 1, self.height()),
        )
        if strips != self._strips:
            self._strips = strips
            self._rebuild_tiles()

    def set_frame(self, image):
        self._image = QImage()
        if not image.isNull():
            # Only these few pixels are resampled and blended into the stage colours.
            small = image.scaled(24, 14, Qt.IgnoreAspectRatio, Qt.FastTransformation)
            blurred = small.scaled(5, 3, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            self._image = blurred.scaled(72, 44, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            self._image = self._image.convertToFormat(QImage.Format_RGB32)
            painter = QPainter(self._image)
            shade = QLinearGradient(0, 0, 0, self._image.height())
            shade.setColorAt(0, QColor(19, 13, 36, 187))
            shade.setColorAt(1, QColor(19, 13, 36, 226))
            painter.fillRect(self._image.rect(), shade)
            painter.end()
        self._rebuild_tiles()

    def _rebuild_tiles(self):
        tiles = []
        for rect in self._strips:
            if not self._image.isNull() and not rect.isEmpty():
                tile = QImage(rect.size(), QImage.Format_RGB32)
                painter = QPainter(tile)
                painter.setRenderHint(QPainter.SmoothPixmapTransform)
                unit = self._image.width() / self.width()
                source = QRectF(rect.x() * unit, 0, rect.width() * unit, self._image.height())
                painter.drawImage(QRectF(tile.rect()), self._image, source)
                painter.end()
                tiles.append((rect.topLeft(), tile))
            self.update(rect)
        self._tiles = tiles

    def paintEvent(self, event):
        painter = QPainter(self)
        if self._tiles:
            for position, tile in self._tiles:
                painter.drawImage(position, tile)
        else:
            painter.fillRect(event.rect(), QColor(COLORS["bg0"]))


class StarMeter(QWidget):
    def __init__(self, number, color, parent):
        super().__init__(parent)
        self.setObjectName(f"starMeter{number}")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.number = number
        self.color = QColor(color)
        self.value = 0.0
        self.stars = 0
        self._shown = 0.0
        self._visible_stars = 0
        self._highlight_stars = range(0)
        self._shine = QVariantAnimation(self, duration=240)
        self._shine.setStartValue(1.0)
        self._shine.setEndValue(0.0)
        self._shine.valueChanged.connect(self._animate_shine)
        self._shine_strength = 0.0
        self._animation = QVariantAnimation(self, duration=320)
        self._animation.setStartValue(0.0)
        self._animation.setEndValue(1.0)
        self._animation.valueChanged.connect(self._animate)
        self._origin = 0.0
        self.label = ""

    def retranslate(self, lang):
        self.label = tr(lang, "stage.meter_player", n=self.number)
        self.update()

    def set_progress(self, value, stars):
        if (value, stars) == (self.value, self.stars):
            return
        self._animation.stop()
        self._origin = self._shown
        self.value, self.stars = value, stars
        self._animation.start()

    def show_final_stars(self, stars):
        self._animation.stop()
        self._shine.stop()
        self._shine_strength = 0.0
        self._shown = self.value
        self.stars = self._visible_stars = stars
        self.update()

    def _animate(self, fraction):
        travel = QEasingCurve(QEasingCurve.OutCubic).valueForProgress(min(1.0, fraction / 0.72))
        self._shown = self._origin + (self.value - self._origin) * travel
        lit = self._lit_stars()
        if lit > self._visible_stars:
            first = self._highlight_stars.start if self._shine_strength > 0 else self._visible_stars
            self._highlight_stars = range(first, lit)
            self._visible_stars = lit
            self._shine.stop()
            self._shine.start()
        self.update()

    def _animate_shine(self, strength):
        self._shine_strength = strength
        self.update()

    def _lit_stars(self):
        reached = 1 + sum(self._shown * 100 + 1e-8 >= threshold for threshold in STAR_THRESHOLDS)
        return min(self.stars, reached)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        font = QFont(self.font())
        font.setBold(True)
        font.setPixelSize(round(self.width() * 0.52))
        painter.setFont(font)
        label_h = painter.fontMetrics().height() + 4
        track = QRectF(2, 2, self.width() - 4, self.height() - label_h - 5)
        radius = track.width() / 2
        shape = QPainterPath()
        shape.addRoundedRect(track, radius, radius)
        painter.fillPath(shape, QColor("#171124"))
        painter.setPen(QColor("#60536e"))
        painter.drawPath(shape)
        painter.save()
        painter.setClipPath(shape)
        filled = track.height() * self._shown
        shine = QLinearGradient(track.left(), 0, track.right(), 0)
        shine.setColorAt(0, self.color.darker(195))
        shine.setColorAt(0.44, self.color.darker(118))
        shine.setColorAt(0.72, self.color.lighter(117))
        shine.setColorAt(1, self.color.darker(160))
        painter.fillRect(QRectF(track.left(), track.bottom() - filled, track.width(), filled), shine)
        painter.restore()

        star_size = track.width() * 0.78
        font.setPixelSize(round(star_size * 0.91))
        painter.setFont(font)
        lit = self._visible_stars
        for index, threshold in enumerate((0, *STAR_THRESHOLDS)):
            y = track.bottom() - max(star_size * 0.63, track.height() * threshold / 100)
            star = QRectF(track.center().x() - star_size / 2, y - star_size / 2, star_size, star_size)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#342a3e") if index >= lit else QColor("#3b2634"))
            painter.drawEllipse(star)
            if index in self._highlight_stars and self._shine_strength > 0:
                halo = QColor("#ffd46d")
                halo.setAlpha(round(185 * self._shine_strength))
                painter.setBrush(halo)
                painter.drawEllipse(star.adjusted(-2, -2, 2, 2))
            painter.setPen(QColor("#ffda83") if index < lit else QColor("#8c789d"))
            painter.drawText(star, Qt.AlignCenter, "★")

        font.setPixelSize(round(self.width() * 0.52))
        painter.setFont(font)
        painter.setPen(QColor(COLORS["text1"]))
        painter.drawText(QRectF(0, self.height() - label_h, self.width(), label_h),
                         Qt.AlignCenter, self.label)
