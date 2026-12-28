"""Draw setup guides over the camera image without modifying its pixels."""

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPen

from apps.desktop.ui.stage_widgets import PLAYER_COLORS, StageImage
from engine.pose_engine.skeleton import POSE_CONNECTIONS

GUEST_COLORS = ("#ffd477", "#b8ee85", "#ffab77", "#fbebd7")


class CameraPreview(StageImage):
    def __init__(self):
        super().__init__(placeholder="video")
        self.tracks = {}
        self.players = ()

    def set_tracks(self, tracks, players):
        self.tracks = tracks
        self.players = players
        self.update()

    def _paint_overlay(self, painter, target):
        joined = {player.camera_track_id: PLAYER_COLORS[i]
                  for i, player in enumerate(sorted(self.players, key=lambda p: p.player_id))}
        painter.setClipRect(target)
        painter.setRenderHint(QPainter.Antialiasing)
        width = max(2.0, target.height() / 220)
        image_w, image_h = self._image.width(), self._image.height()
        for i, (track_id, track) in enumerate(sorted(self.tracks.items())):
            if track.raw is None:
                continue
            points = {
                name: QPointF(target.x() + joint.x * target.width(),
                              target.y() + joint.y * target.height())
                for name, joint in track.raw.joints.items() if joint.visibility >= 0.3
            }
            color = QColor(joined.get(track_id, GUEST_COLORS[i % len(GUEST_COLORS)]))
            painter.setPen(QPen(color, width))
            x, y, w, h = track.bbox
            box = QRectF(target.x() + x * target.width() / image_w,
                         target.y() + y * target.height() / image_h,
                         w * target.width() / image_w, h * target.height() / image_h)
            if points and (box.contains(QRectF(target)) or box.isEmpty()):
                # The single-person fallback reports a full-frame tracking box.
                xs = [point.x() for point in points.values()]
                ys = [point.y() for point in points.values()]
                margin = target.height() * 0.035
                box = QRectF(QPointF(min(xs), min(ys)), QPointF(max(xs), max(ys)))
                box.adjust(-margin, -margin, margin, margin)
            painter.drawRoundedRect(box.adjusted(width, width, -width, -width), 8, 8)
            for a, b in POSE_CONNECTIONS:
                if a in points and b in points:
                    painter.drawLine(points[a], points[b])
            for point in points.values():
                painter.drawEllipse(point, width, width)
