"""Dance playback, scoring and its stage layout."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtMultimedia import QMediaDevices, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from apps.desktop.controller import GameController
from apps.desktop.i18n import normalize_lang, tr
from apps.desktop.settings import Settings
from apps.desktop.threads import SharedState
from apps.desktop.ui.audio_route import AudioRoute
from apps.desktop.ui.stage_overlays import CameraOverlay, PlayerCard
from apps.desktop.ui.stage_widgets import (
    FittedLabel,
    StageImage,
    format_score,
    size_text,
    stars_for_accuracy,
    text_size,
)
from apps.desktop.ui.theme import COLORS
from apps.desktop.ui.widgets import RatingBadge, StatBox
from engine.pose_engine import Pose
from engine.score_engine import PoseComparator, Scorer
from engine.timing_engine import SongSynchronizer


def format_time(seconds: float) -> str:
    minutes, sec = divmod(max(0, int(seconds)), 60)
    return f"{minutes}:{sec:02d}"


class GameView(QWidget):
    game_finished = Signal(object)
    song_quit = Signal()
    watching_finished = Signal()

    def __init__(self, shared: SharedState, parent=None) -> None:
        super().__init__(parent)
        self.shared = shared
        self.song = None
        self._lang = "en"
        self.synchronizer = None
        self.player = None
        self._media_player = None
        self._video_sink = None
        self._audio_route = AudioRoute(self, lambda: QMediaDevices.defaultAudioOutput())
        self._last_frame_time = None
        self._video_timer = QTimer(self)
        self._video_timer.setTimerType(Qt.PreciseTimer)
        self._video_timer.setInterval(34)
        self._video_timer.timeout.connect(self._poll_video_frame)
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self._tick)
        self.recording: list[dict] = []  # history for the result comparison
        self._max_recording = 5000  # bound memory
        self._ref_aspect: float | None = None  # reference video W/H
        # --- robustness for long/heavy videos (e.g. 4K 235s): never block the UI ---
        self._tick_busy = False  # reentrancy guard: ticks never pile up
        self._finished = True  # idempotent _finish (error + EndOfMedia)
        self._last_cam_wall = 0.0  # last painted camera frame (throttle)
        self._min_frame_interval = 0.066  # ~15 fps of painting is enough in game
        self._last_rec_t = -1.0  # last (decimated) recording
        self._rec_interval = 0.10  # record at 10 Hz (comparison needs no 20 Hz)
        self._last_pos_ms = -1  # stuck-player watchdog
        self._last_advance_wall = 0.0

        self.settings = None  # MainWindow supplies the current settings.
        self._developer_mode = False
        self.watching = True
        self.paused = False
        self.cards = {}
        self.player_rows = {}
        self.video_widget = StageImage(self, matte="#000000")
        self.video_widget.setObjectName("referenceVideo")
        self.watch_camera = CameraOverlay(COLORS["accent2"], self.video_widget)
        self.watch_camera.setObjectName("watchCamera")
        self.watch_camera.hide()
        self._watch_image = QImage()
        self._watch_last_picture = 0.0
        self._watch_after = 0.0
        self.video_card = QWidget(self)
        self._developer_layout = QVBoxLayout(self.video_card)
        self.cam_container = QWidget(self.video_card)
        cam_layout = QVBoxLayout(self.cam_container)
        cam_layout.setContentsMargins(0, 0, 0, 0)
        self.camera_label = QLabel()
        self.camera_label.setAlignment(Qt.AlignCenter)
        self.camera_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.camera_label.setObjectName("video")
        cam_layout.addWidget(self.camera_label)
        self._developer_layout.addWidget(self.cam_container, 2)
        self.multi_container = QFrame()
        self.multi_container.setObjectName("card")
        self.multi_layout = QVBoxLayout(self.multi_container)
        self._developer_layout.addWidget(self.multi_container)

        self.song_title = FittedLabel(self)
        self.song_title.setTextFormat(Qt.PlainText)
        self.song_artist = FittedLabel(self)
        self.song_artist.setTextFormat(Qt.PlainText)
        self.time_label = QLabel(self)
        self.time_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.progress = QProgressBar(self)
        self.progress.setObjectName("spotlight")
        self.progress.setTextVisible(False)
        self.pause_button = QPushButton(self)
        self.pause_button.clicked.connect(self.toggle_pause)
        self.camera_warning = QLabel(self.video_widget, objectName="warn")
        self.camera_warning.setAlignment(Qt.AlignCenter)
        self.camera_warning.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.camera_warning.setWordWrap(True)
        self.camera_warning.hide()

        self.pause_panel = QFrame(self)
        self.pause_panel.setObjectName("pausePanel")
        panel = QVBoxLayout(self.pause_panel)
        panel.setContentsMargins(24, 24, 24, 24)
        panel.setSpacing(14)
        self.pause_title = QLabel()
        self.pause_title.setObjectName("title")
        self.pause_title.setAlignment(Qt.AlignCenter)
        self.resume_button = QPushButton(objectName="resumeButton")
        self.quit_song_button = QPushButton(objectName="quitSongButton")
        panel.addWidget(self.pause_title)
        panel.addWidget(self.resume_button)
        panel.addWidget(self.quit_song_button)
        self.resume_button.clicked.connect(self.toggle_pause)
        self.quit_song_button.clicked.connect(self.quit_song)
        self.pause_panel.hide()
        self.retranslate()
        self.apply_layout_mode(False)

    def apply_layout_mode(self, developer_mode: bool) -> None:
        self._developer_mode = developer_mode
        stacked = developer_mode and not self.watching
        if stacked:
            self._developer_layout.insertWidget(0, self.video_widget, 2)
        elif self.video_widget.parent() is not self:
            self._developer_layout.removeWidget(self.video_widget)
            self.video_widget.setParent(self)
        self.video_card.setVisible(stacked)
        self.video_widget.show()
        for card in self.cards.values():
            card.setVisible(not stacked)
        self._layout_stage()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_stage()

    def _layout_stage(self):
        w, h = self.width(), self.height()
        if not w or not h:
            return
        gap = max(5, round(h * 0.014))
        stacked = self._developer_mode and not self.watching
        metadata_h = text_size(h, 0.079)
        if stacked:
            vw = w - 2 * gap
            self.video_card.setGeometry(gap, gap, vw, h - metadata_h - 2 * gap)
            footer_y = self.video_card.geometry().bottom() + 1
        else:
            available_h = max(1, h - metadata_h - 2 * gap)
            vw = min(w - 2 * gap, round(available_h * 16 / 9))
            vh = round(vw * 9 / 16)
            self.video_widget.setGeometry((w - vw) // 2, gap, vw, vh)
            footer_y = vh + gap
            self._layout_overlays()

        x = gap if stacked else (w - vw) // 2
        footer_gap = gap if stacked else gap // 2
        title_h = text_size(h, 0.037)
        artist_h = text_size(h, 0.026)
        time_w = text_size(h, 0.32)
        text_w = max(1, vw - time_w - gap)
        size_text(self.song_title, text_size(h, 0.031), bold=True)
        size_text(self.song_artist, text_size(h), color=COLORS["text2"])
        size_text(self.time_label, text_size(h), color=COLORS["text2"])
        self.song_title.setGeometry(x, footer_y + footer_gap, text_w, title_h)
        self.song_artist.setGeometry(x, footer_y + footer_gap + title_h, text_w, artist_h)
        size_text(self.pause_button, text_size(h))
        pause_h = title_h + artist_h - 3
        self.pause_button.setGeometry(x + text_w + gap, footer_y + footer_gap, time_w // 2, pause_h)
        self.time_label.setGeometry(x + text_w + time_w // 2 + gap, footer_y + footer_gap,
                                    time_w // 2, pause_h)
        bar_y = footer_y + footer_gap + title_h + artist_h
        self.progress.setGeometry(x, bar_y, vw, max(5, gap * 2 // 3))

        size_text(self.pause_title, text_size(h, 0.045), bold=True)
        for button in (self.resume_button, self.quit_song_button):
            size_text(button, text_size(h))
        panel = self.pause_panel.sizeHint().expandedTo(self.pause_panel.minimumSizeHint())
        panel.setWidth(max(panel.width(), round(w * 0.30)))
        self.pause_panel.setGeometry(
            (w - panel.width()) // 2, (h - panel.height()) // 2, panel.width(), panel.height()
        )

    def _layout_overlays(self):
        vw, vh = self.video_widget.width(), self.video_widget.height()
        inset = max(4, round(vh * 0.014))
        card_w = max(1, int(vw * 0.24) - inset)
        card_h = max(1, round(vh * (0.28 if len(self.cards) > 2 else 0.37)))
        for index, card in enumerate(self.cards.values()):
            x = vw - inset - card_w if index % 2 else inset
            y = inset + (index // 2) * (card_h + inset)
            card.setGeometry(x, y, card_w, card_h)
            card.resize_text(self.height())
        if self.cards and not self._finished and self.isVisible():
            self._request_views()

        self._layout_camera_warning(vw, vh)
        if not self._watch_image.isNull():
            self._layout_watch_camera()

    def _layout_camera_warning(self, vw, vh):
        inset = max(4, round(vh * 0.014))
        size_text(self.camera_warning, text_size(self.height()), bold=True)
        text_width = self.camera_warning.fontMetrics().horizontalAdvance(self.camera_warning.text())
        warning_w = min(int(vw * 0.52) - 2 * inset, text_width + 4 * inset)
        warning_h = min(text_size(self.height(), 0.061), int(vh * 0.4) - inset)
        self.camera_warning.setGeometry((vw - warning_w) // 2, inset, warning_w, warning_h)

    def _layout_watch_camera(self):
        vw, vh = self.video_widget.width(), self.video_widget.height()
        inset = max(4, round(vh * 0.014))
        target = self._watch_image.size()
        target.scale(int(vw * 0.24) - inset, int(vh * 0.60) - inset, Qt.KeepAspectRatio)
        if target.isEmpty():
            return
        self.watch_camera.setGeometry(vw - inset - target.width(), inset,
                                      target.width(), target.height())
        image = self._watch_image
        if image.width() > target.width() or image.height() > target.height():
            image = image.scaled(target, Qt.KeepAspectRatio, Qt.FastTransformation)
        self.watch_camera.set_image(image)
        self.watch_camera.show()

    def _clear_watch_camera(self, now):
        self._watch_after = now
        self._watch_image = QImage()
        self.watch_camera.set_image(self._watch_image)
        self.watch_camera.hide()

    def begin(self, song, player_manager=None) -> None:
        self.stop()
        self.song = song
        self.player_manager = player_manager
        settings = self.settings or Settings.load()
        players = sorted(player_manager.players, key=lambda p: p.player_id) if player_manager else []
        self.watching = not players
        self.synchronizer = SongSynchronizer(song)
        self.multi_controllers = {}
        self._setup_player_ui(players, settings)
        self.apply_layout_mode(settings.developer_mode)
        self.song_title.setText(song.title)
        self.song_artist.setText(song.artist)
        self.time_label.setText(f"0:00 / {format_time(song.duration)}")
        self.progress.setValue(0)
        self.video_widget.set_image(QImage())
        self.camera_label.clear()
        self.camera_warning.hide()
        self._layout_stage()
        self.recording = []
        self._tick_busy = False
        self._finished = False
        self._last_cam_wall = 0.0
        self.shared.set_watch_preview(self.watching and self.isVisible())
        self._clear_watch_camera(time.monotonic())
        self._last_rec_t = -1.0
        self._last_pos_ms = -1
        self._last_advance_wall = time.monotonic()

        from shared.dance_format.loader import song_reference_aspect

        self._ref_aspect = song_reference_aspect(song)
        self.shared.set_reference_aspect(self._ref_aspect)
        self._setup_player(song)
        self.timer.start()
        if self.isVisible():
            self._request_views()

    def _setup_player_ui(self, players, settings):
        for card in self.cards.values():
            card.hide()
            card.setParent(None)
            card.deleteLater()
        self.cards.clear()
        while self.multi_layout.count():
            row = self.multi_layout.takeAt(0).widget()
            row.hide()
            row.deleteLater()
        self.player_rows.clear()
        for number, player in enumerate(players, start=1):
            pid = player.player_id
            if player.controller is None:
                player.controller = GameController(
                    PoseComparator(weights=settings.weights, angle_weight=settings.angle_weight),
                    Scorer(thresholds=settings.thresholds()),
                )
            else:
                player.controller.reset()
            self.multi_controllers[pid] = player.controller
            if player.reference_dancer_id is None:
                player.reference_dancer_id = 0
            self.cards[pid] = PlayerCard(number, self._lang, self.video_widget)
            row = QWidget()
            layout = QHBoxLayout(row)
            label = QLabel()
            label.setObjectName("mono")
            score = StatBox(f"P{pid}", "0")
            combo = StatBox(f"C{pid}", "0")
            accuracy = StatBox(f"%{pid}")
            badge = RatingBadge()
            for widget in (label, score, combo, accuracy, badge):
                layout.addWidget(widget)
            self.multi_layout.addWidget(row)
            self.player_rows[pid] = label, score, combo, accuracy, badge
        self.retranslate()

    def retranslate(self, lang: str | None = None) -> None:
        if lang is not None:
            self._lang = normalize_lang(lang)
        self.pause_button.setText(tr(self._lang, "stage.pause"))
        self.pause_title.setText(tr(self._lang, "stage.paused"))
        self.resume_button.setText(tr(self._lang, "stage.resume"))
        self.quit_song_button.setText(tr(self._lang, "stage.quit_song"))
        for pid, card in self.cards.items():
            card.name_label.setText(tr(self._lang, "stage.player", n=card.player_id))
            p = self.player_manager.get_by_player(pid)
            self.player_rows[pid][0].setText(
                tr(self._lang, "game.player_row", pid=pid, tid=p.camera_track_id,
                   did=p.reference_dancer_id + 1)
            )

    def _request_views(self):
        ids = ()
        if not self.watching and not self._developer_mode and not self._finished:
            ids = tuple(p.camera_track_id for p in self.player_manager.players)
        size = next(iter(self.cards.values())).preview.size().toTuple() if ids else None
        self.shared.request_player_views(ids, size)

    def showEvent(self, event):
        super().showEvent(event)
        self._request_views()
        if self.watching and not self._finished:
            self.shared.set_watch_preview(True)
            self._clear_watch_camera(time.monotonic())

    def hideEvent(self, event):
        self.shared.set_watch_preview(False)
        self.shared.request_player_views(())
        super().hideEvent(event)

    def toggle_pause(self):
        if self.player is None or self._finished:
            return
        self.paused = not self.paused
        if self.paused:
            self.player.pause()
            self._layout_stage()
            self.pause_panel.show()
            self.pause_panel.raise_()
            self.pause_button.hide()
            self.resume_button.setFocus()
        else:
            self.pause_panel.hide()
            self.pause_title.setText(tr(self._lang, "stage.paused"))
            self._last_advance_wall = time.monotonic()
            self._audio_route.refresh(force=True)
            self.player.play()
            self.pause_button.show()
            self.pause_button.setFocus()

    def show_camera_warning(self):
        if self.watching:
            self._clear_watch_camera(time.monotonic())
            return
        if self._developer_mode:
            return
        self.camera_warning.setText(tr(self._lang, "stage.camera_disconnected"))
        self._layout_camera_warning(self.video_widget.width(), self.video_widget.height())
        self.camera_warning.show()

    def quit_song(self):
        self.stop()
        self.song_quit.emit()

    def stop(self):
        self._finished = True
        self.paused = False
        self.timer.stop()
        self._video_timer.stop()
        self._audio_route.stop()
        self.shared.set_watch_preview(False)
        self._clear_watch_camera(time.monotonic())
        self.pause_panel.hide()
        self.pause_button.show()
        self.shared.request_player_views(())
        self.shared.set_reference_aspect(None)
        player, self.player = self.player, None
        if player is not None:
            # Keep the sink attached through stop and reuse it for the next song.
            player.stop()

    def _setup_player(self, song) -> None:
        if self._media_player is None:
            self._media_player = QMediaPlayer(self)
            self._video_sink = QVideoSink(self._media_player)
            self._media_player.setVideoSink(self._video_sink)
            self._media_player.positionChanged.connect(self._on_position)
            self._media_player.mediaStatusChanged.connect(self._on_status)
            self._media_player.errorOccurred.connect(self._on_player_error)
        self.player = self._media_player
        self._last_frame_time = None
        url = QUrl()
        if song.path:
            for name in ("song.mp4", "song.mp3"):
                candidate = Path(song.path) / name
                if candidate.exists():
                    url = QUrl.fromLocalFile(str(candidate))
                    break
        self.player.setSource(url)
        if not url.isEmpty():
            self._audio_route.start(self.player)
            self.player.play()
            self._video_timer.start()

    def _poll_video_frame(self) -> None:
        # Poll the sink so the decoder never calls Python to deliver frames.
        if self.player is None:
            return
        frame = self._video_sink.videoFrame()
        if not frame.isValid():
            return
        timestamp = frame.startTime()
        if timestamp >= 0 and timestamp == self._last_frame_time:
            return
        self._last_frame_time = timestamp
        image = frame.toImage()
        if not image.isNull():
            target = self.video_widget.size()
            if image.width() > target.width() or image.height() > target.height():
                image = image.scaled(target, Qt.KeepAspectRatio, Qt.FastTransformation)
            self._on_video_image(image)

    def _on_video_image(self, image: QImage) -> None:
        self.video_widget.set_image(image)

    def update_frame(self, image, captured_at=None) -> None:
        if image is None or image.isNull() or self._finished:
            return
        now = time.monotonic()
        if self.watching:
            captured_at = now if captured_at is None else captured_at
            if captured_at < max(self._watch_after, self._watch_last_picture) or now - captured_at >= 3:
                return
            self._watch_last_picture = captured_at
            if now - self._last_cam_wall >= self._min_frame_interval or self.watch_camera.isHidden():
                self._last_cam_wall = now
                self._watch_image = image
                self._layout_watch_camera()
            return
        self.camera_warning.hide()
        if not self._developer_mode:
            return
        if now - self._last_cam_wall < self._min_frame_interval:
            return
        self._last_cam_wall = now
        target = self.camera_label.size()
        if not target.isEmpty() and (image.width() > target.width() or image.height() > target.height()):
            image = image.scaled(target, Qt.KeepAspectRatio, Qt.FastTransformation)
        self.camera_label.setPixmap(QPixmap.fromImage(image))

    def _on_position(self, position_ms: int) -> None:
        duration = self.player.duration() if self.player is not None else 0
        if duration > 0:
            self.time_label.setText(
                f"{format_time(position_ms / 1000)} / {format_time(duration / 1000)}"
            )
            self.progress.setValue(int(100 * position_ms / duration))

    def _on_status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self._finish()

    def _on_player_error(self, error, error_string: str) -> None:
        if error == QMediaPlayer.Error.NoError or self._finished:
            return
        print(f"[video] error: {error_string}")
        player = self.player

        def show_error():
            if self._finished or self.player is not player:
                return
            self.timer.stop()
            player.pause()
            message = (tr(self._lang, "game.video_error_msg", err=error_string)
                       if self._developer_mode else tr(self._lang, "stage.video_problem"))
            QMessageBox.warning(self, tr(self._lang, "game.video_error_title"), message)
            self._finish()

        QTimer.singleShot(0, self, show_error)

    def _tick(self) -> None:
        if self.player is None or self._finished or self._tick_busy:
            return
        if self.watching:
            now = time.monotonic()
            if not self.watch_camera.isHidden() and now - self._watch_last_picture >= 3:
                self._clear_watch_camera(now)
        if self.paused:
            return
        self._tick_busy = True
        try:
            pos_ms = self.player.position()
            self._watchdog_player(pos_ms)
            if not self._finished and not self.paused and not self.watching:
                self._tick_multi(pos_ms / 1000.0)
        finally:
            self._tick_busy = False

    @staticmethod
    def _ensure_y_up(p: Pose | None) -> Pose | None:
        # Orientation fix: the old reference pose (song.json)
        # may have negative Y up (head y = -3) while the
        # current BodyNormalizer gives positive Y up (head y = +3).
        if p is None or p.is_empty():
            return p
        from engine.pose_engine.skeleton import Joint as _Joint

        head = p.get("head")
        lh = p.get("left_hip")
        rh = p.get("right_hip")
        if head is None:
            head = p.get("left_shoulder") or p.get("right_shoulder")
        hip_y = None
        if lh and rh:
            hip_y = (lh.y + rh.y) / 2.0
        elif lh:
            hip_y = lh.y
        elif rh:
            hip_y = rh.y
        if head is None or hip_y is None:
            return p
        if head.y < hip_y:  # negative Y up -> flip
            return Pose(joints={name: _Joint(x=j.x, y=-j.y, z=j.z, visibility=j.visibility) for name, j in p.joints.items()})
        return p

    def _watchdog_player(self, pos_ms: int) -> None:
        now = time.monotonic()
        if pos_ms != self._last_pos_ms:
            self._last_pos_ms = pos_ms
            self._last_advance_wall = now
            return
        duration = self.player.duration()
        if (duration > 0 and pos_ms < duration - 500
                and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                and now - self._last_advance_wall >= 5.0):
            self.toggle_pause()
            self.pause_title.setText(tr(self._lang, "stage.video_stalled"))
            self._layout_stage()

    def _tick_multi(self, t: float) -> None:
        tracks, _, _ = self.shared.snapshot_multi()
        self.player_manager.update_tracks(list(tracks))
        images = self.shared.snapshot_player_views() if not self._developer_mode else {}
        frame = self.synchronizer.frame_at(t)
        for index, p in enumerate(self.player_manager.players):
            pid = p.player_id
            card = self.cards[pid]
            image = images.get(p.camera_track_id)
            if image is not None and image.cacheKey() != card._frame_key:
                card.preview.set_image(image)
                card._frame_key = image.cacheKey()
            _, score_box, combo_box, acc_box, badge = self.player_rows[pid]
            tp = tracks.get(p.camera_track_id)
            if p.state == "LOST" or tp is None:
                card.rating_label.setText(tr(self._lang, "stage.step_into_view"))
                if self._developer_mode:
                    badge.set_rating("LOST")
                    acc_box.set_value("—")
                continue

            dancer_id = p.reference_dancer_id
            dpose = frame.get_dancer(dancer_id) if frame else None
            ref_pose = Pose.from_dict(dpose.joints) if dpose and dpose.joints else None
            player_pose = self._ensure_y_up(tp.norm_pose)
            ctrl = self.multi_controllers[pid]
            result = ctrl.evaluate(player_pose, self._ensure_y_up(ref_pose))
            if result.get("neutral"):
                # Keep the player's last move rating through gaps in the choreography.
                card.rating_label.setText(tr(self._lang, f"rating.{card.last_rating or 'Neutral'}"))
                if self._developer_mode:
                    badge.set_rating("—")
                continue

            card.last_rating = result["rating"]
            card.rating_label.setText(tr(self._lang, f"rating.{card.last_rating}"))
            card.score_label.setText(format_score(result["score"], self._lang))
            accuracy = ctrl.accuracy_sum / ctrl.frames
            card.set_stars(stars_for_accuracy(accuracy))
            if self._developer_mode:
                score_box.set_value(str(result["score"]))
                combo_box.set_value(str(result["combo"]))
                acc_box.set_value(f"{result['frame_score']:.0f}%")
                badge.set_rating(result["rating"])

            # Preserve the existing comparison recording for the first player.
            if (index == 0 and t - self._last_rec_t >= self._rec_interval - 1e-6
                    and len(self.recording) < self._max_recording):
                self._last_rec_t = t
                self.recording.append({
                    "time": float(t),
                    "player": player_pose.to_dict() if player_pose and not player_pose.is_empty() else None,
                    "rating": result["rating"], "neutral": False,
                    "error": result.get("error"), "tracking": bool(result.get("tracking")),
                    "player_id": pid, "dancer_id": dancer_id,
                })

    def _finish(self) -> None:
        if self._finished:
            return
        self.stop()
        if self.watching:
            self.watching_finished.emit()
            return
        summaries = {pid: ctrl.summary() for pid, ctrl in self.multi_controllers.items()}
        summary = dict(next(iter(summaries.values())), multi=summaries)
        self.game_finished.emit({
            "summary": summary, "recording": list(self.recording), "song": self.song,
            "player_manager": self.player_manager.to_list(),
        })
