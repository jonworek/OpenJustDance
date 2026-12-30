"""Guard the Windows-safe media control path without audio hardware."""

import os
import time

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QImage
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QApplication

from apps.desktop.settings import Settings
from apps.desktop.threads import SharedState
from apps.desktop.ui import game_view
from engine.tracking.player_manager import PlayerManager
from shared.dance_format.models import Song

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.mark.parametrize("exit_route", ["end", "quit", "quit-watching"])
def test_video_is_polled_and_sink_stays_attached_through_stop(exit_route, tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    events = []

    class Frame:
        timestamp = 100
        conversions = 0

        def isValid(self):
            return True

        def startTime(self):
            return self.timestamp

        def toImage(self):
            self.conversions += 1
            image = QImage(16, 9, QImage.Format_RGB32)
            image.fill(QColor("green"))
            return image

    frame = Frame()

    class Sink:
        def __init__(self, parent):
            self.parent = parent

        @property
        def videoFrameChanged(self):
            pytest.fail("The video sink signal must have no Python handler")

        def videoFrame(self):
            return frame

    class Player(QObject):
        positionChanged = Signal(int)
        mediaStatusChanged = Signal(object)
        errorOccurred = Signal(object, str)
        MediaStatus = QMediaPlayer.MediaStatus
        PlaybackState = QMediaPlayer.PlaybackState

        def setVideoSink(self, sink):
            events.append("attach" if sink is not None else "detach")
            self.sink = sink

        def setSource(self, url):
            if events:
                assert events[-1] in ("attach", "stop")
            events.append("source")

        def play(self):
            events.append("play")

        def pause(self):
            events.append("pause")

        def stop(self):
            assert self.sink is view._video_sink
            assert not view._video_timer.isActive()
            events.append("stop")

        def position(self):
            return 0

        def duration(self):
            return 1000

    class NoAudio(QObject):
        audioOutputsChanged = Signal()

        @classmethod
        def defaultAudioOutput(cls):
            return cls()

        def isNull(self):
            return True

    monkeypatch.setattr(game_view, "QMediaPlayer", Player)
    monkeypatch.setattr(game_view, "QVideoSink", Sink)
    monkeypatch.setattr(game_view, "QMediaDevices", NoAudio)
    view = game_view.GameView(SharedState())
    view.settings = Settings()
    song = Song("Example", "Artist", 30, 1, path=tmp_path)
    (tmp_path / "song.mp4").touch()
    manager = PlayerManager()
    if exit_route != "quit-watching":
        manager.claim(1)

    def end_song():
        if exit_route == "end":
            view.player.mediaStatusChanged.emit(QMediaPlayer.EndOfMedia)
        else:
            view.toggle_pause()
            view.quit_song_button.click()

    try:
        view.begin(song, manager)
        view.timer.stop()
        player = view.player
        sink = view._video_sink
        assert view._video_timer.isActive()
        assert 33 <= view._video_timer.interval() <= 34
        deadline = time.monotonic() + 1
        while frame.conversions == 0 and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.005)
        assert frame.conversions == 1

        view._poll_video_frame()
        assert frame.conversions == 1
        frame.timestamp += 33
        view._poll_video_frame()
        assert frame.conversions == 2

        end_song()
        assert events[-1] == "stop"
        assert "detach" not in events
        view.begin(song, manager)
        assert view.player is player and view._video_sink is sink
        view._poll_video_frame()
        assert frame.conversions == 3
        assert events.count("attach") == 1
    finally:
        view.stop()
        view.close()
