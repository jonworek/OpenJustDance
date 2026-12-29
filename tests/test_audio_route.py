"""Exercise default-device changes with real timers and stand-in audio devices."""

import os
import threading
import time

import pytest
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QApplication

from apps.desktop.settings import Settings
from apps.desktop.threads import SharedState
from apps.desktop.ui import audio_route, game_view
from shared.dance_format.models import Song

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class Device:
    def __init__(self, name):
        self.name = name

    def isNull(self):
        return self.name is None

    def id(self):
        return self.name


class Output:
    def __init__(self, device, parent):
        self.device = device
        self.parent = parent
        self.volume = 0.37
        self.muted = False

    def setDevice(self, device):
        self.device = device

    def isMuted(self):
        return self.muted

    def setMuted(self, muted):
        self.muted = muted


class Player(QObject):
    positionChanged = Signal(int)
    mediaStatusChanged = Signal(object)
    errorOccurred = Signal(object, str)
    PlaybackState = QMediaPlayer.PlaybackState
    MediaStatus = QMediaPlayer.MediaStatus

    def __init__(self, parent):
        super().__init__(parent)
        self.output = None
        self.sources = 0
        self.plays = 0
        self.position_ms = 0
        self.paused = False

    def setVideoSink(self, sink):
        self.sink = sink

    def setAudioOutput(self, output):
        self.output = output

    def audioOutput(self):
        return self.output

    def setSource(self, _url):
        self.sources += 1

    def play(self):
        self.paused = False
        self.plays += 1

    def pause(self):
        self.paused = True

    def stop(self):
        self.paused = False

    def position(self):
        return self.position_ms

    def duration(self):
        return 30000


@pytest.fixture
def stage(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(game_view, "QMediaPlayer", Player)
    monkeypatch.setattr(audio_route, "QAudioOutput", Output)
    (tmp_path / "song.mp4").touch()
    song = Song("Example", "Artist", 30, 30, path=tmp_path)
    view = game_view.GameView(SharedState())
    view.settings = Settings()
    yield app, view, song
    view.stop()
    view.close()


def until(app, condition, timeout=2):
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.003)
    assert condition()


def test_sound_tracks_default_during_play_pause_and_resume(stage, monkeypatch):
    app, view, song = stage
    default = "Speakers"
    calls = []

    class Devices:
        @staticmethod
        def defaultAudioOutput():
            calls.append(threading.get_ident())
            return Device(default)

    monkeypatch.setattr(game_view, "QMediaDevices", Devices)
    view.begin(song, None)
    player = view.player
    until(app, lambda: player.audioOutput() is not None)
    output = player.audioOutput()
    assert output.device.id() == "Speakers"
    assert calls and all(thread != threading.get_ident() for thread in calls)

    player.position_ms = 5750
    default = "TV"
    until(app, lambda: output.device.id() == "TV")
    assert player.position_ms == 5750 and not player.paused

    view.toggle_pause()
    default = "Headphones"
    until(app, lambda: output.device.id() == "Headphones")
    assert player.position_ms == 5750 and player.paused

    default = "Stream"
    view._audio_route._timer.stop()
    view.toggle_pause()
    until(app, lambda: output.device.id() == "Stream")
    assert player.position_ms == 5750 and not player.paused
    assert player.sources == 1 and player.plays == 2 and output.volume == 0.37

    view.stop()
    default = "Speakers"
    view.begin(song, None)
    until(app, lambda: output.device.id() == "Speakers")
    assert view.player is player and player.audioOutput() is output
    assert player.sources == 2 and output.volume == 0.37


def test_sound_recovers_with_devices_added_and_removed(stage, monkeypatch):
    app, view, song = stage
    default = None

    class Devices:
        @staticmethod
        def defaultAudioOutput():
            return Device(default)

    monkeypatch.setattr(game_view, "QMediaDevices", Devices)
    view.begin(song, None)
    player = view.player
    until(app, lambda: not view._audio_route._pending)
    assert player.plays == 1 and player.audioOutput() is None

    default = "TV"
    until(app, lambda: player.audioOutput() is not None)
    output = player.audioOutput()
    assert output.device.id() == "TV" and not output.isMuted()

    default = None
    until(app, output.isMuted)
    assert player.plays == 1 and not player.paused
    # Reconnection can report the same device ID.
    default = "TV"
    until(app, lambda: not output.isMuted())
    assert player.plays == 1 and player.sources == 1 and output.volume == 0.37


def test_slow_device_read_does_not_block_gui_events(stage, monkeypatch):
    app, view, song = stage
    release = threading.Event()
    started = threading.Event()
    device = Device("TV")
    ui_ticks = []

    class Devices:
        @staticmethod
        def defaultAudioOutput():
            started.set()
            release.wait(timeout=2)
            return device

    monkeypatch.setattr(game_view, "QMediaDevices", Devices)
    try:
        view.begin(song, None)
        QTimer.singleShot(0, lambda: ui_ticks.append(True))
        until(app, lambda: started.is_set() and ui_ticks, timeout=0.5)
        assert view.player.audioOutput() is None
    finally:
        release.set()
    until(app, lambda: view.player.audioOutput() is not None)
