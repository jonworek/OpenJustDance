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
    def __init__(self, name=None):
        self.name = name

    def isNull(self):
        return self.name is None

    def id(self):
        return self.name


class Output(QObject):
    def __init__(self, device, parent):
        super().__init__(parent)
        self.device = device
        self._volume = 1.0
        self.muted = False
        self.connected = True
        self.device_changes = []
        parent.audio_output_constructions += 1

    def setDevice(self, device):
        self.device_changes.append(device.id())
        if self.device.id() != device.id():
            self.device = device
            self.connected = not device.isNull()

    def volume(self):
        return self._volume

    def setVolume(self, volume):
        self._volume = volume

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
        self.audio_output_constructions = 0
        self.audio_output_assignments = []
        self.sources = 0
        self.plays = 0
        self.position_ms = 0
        self.paused = False

    def setVideoSink(self, sink):
        self.sink = sink

    def setAudioOutput(self, output):
        self.audio_output_assignments.append(output)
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
    monkeypatch.setattr(audio_route, "QAudioDevice", Device)
    monkeypatch.setattr(audio_route, "QAudioOutput", Output)
    (tmp_path / "song.mp4").touch()
    song = Song("Example", "Artist", 30, 30, path=tmp_path)
    views = []

    def make_stage(read_default):
        class Devices(QObject):
            audioOutputsChanged = Signal()
            defaultAudioOutput = staticmethod(read_default)

        monkeypatch.setattr(game_view, "QMediaDevices", Devices)
        view = game_view.GameView(SharedState())
        view.settings = Settings()
        views.append(view)
        return app, view, song

    yield make_stage
    for view in views:
        view.stop()
        view.close()


def until(app, condition, timeout=2):
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.003)
    assert condition()


def test_sound_tracks_default_during_play_pause_and_resume(stage):
    default = "Speakers"
    calls = []
    main_thread = threading.get_ident()

    def read_default():
        calls.append(threading.get_ident())
        return Device(default)

    app, view, song = stage(read_default)
    assert view.player is None
    assert calls == [main_thread]

    view.begin(song, None)
    player = view.player
    until(app, lambda: player.audioOutput() is not None)
    output = player.audioOutput()
    output.setVolume(0.37)
    assert output.device.id() == "Speakers"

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
    assert player.sources == 1 and player.plays == 2 and output.volume() == 0.37

    view.stop()
    default = "Speakers"
    view.begin(song, None)
    until(app, lambda: output.device.id() == "Speakers")
    assert view.player is player and player.audioOutput() is output
    assert player.sources == 2 and output.volume() == 0.37
    assert calls[1:] and all(thread != main_thread for thread in calls[1:])


@pytest.mark.parametrize("muted", [False, True])
def test_sound_recovers_with_devices_added_and_removed(stage, muted):
    default = None
    app, view, song = stage(lambda: Device(default))
    view.begin(song, None)
    player = view.player
    until(app, lambda: not view._audio_route._pending)
    assert player.plays == 1 and player.audioOutput() is None

    default = "TV"
    until(app, lambda: player.audioOutput() is not None)
    original = player.audioOutput()
    assert original.device.id() == "TV"
    original.setMuted(muted)
    original.setVolume(0.37)
    original.connected = False

    default = None
    until(app, lambda: view._audio_route._muted_before_loss is not None)
    assert original.isMuted() and player.plays == 1 and not player.paused

    default = "TV"
    until(app, lambda: original.connected)
    assert original.device_changes == [None, "TV"]
    assert player.audioOutput() is original
    assert player.audio_output_constructions == 1
    assert player.audio_output_assignments == [original]
    assert original.isMuted() == muted and original.volume() == 0.37
    assert player.plays == 1 and player.sources == 1


def test_outputs_changed_queries_on_a_worker_before_the_first_song(stage):
    calls = []

    def read_default():
        calls.append(threading.get_ident())
        return Device("TV")

    app, view, _song = stage(read_default)
    route = view._audio_route
    route._devices.audioOutputsChanged.emit()
    until(app, lambda: not route._pending)
    assert view.player is None and not route._timer.isActive()
    assert len(calls) == 2 and calls[0] == threading.get_ident() and calls[1] != calls[0]


def test_outputs_changed_queries_without_waiting_for_the_poll_timer(stage):
    default = "Speakers"
    calls = []

    def read_default():
        calls.append(threading.get_ident())
        return Device(default)

    app, view, song = stage(read_default)
    view.begin(song, None)
    route = view._audio_route
    route._timer.stop()
    player = view.player
    until(app, lambda: player.audioOutput() is not None)
    view.toggle_pause()

    default = "TV"
    before = len(calls)
    route._devices.audioOutputsChanged.emit()
    assert route._pending and not route._timer.isActive()
    until(app, lambda: player.audioOutput().device.id() == "TV")
    assert len(calls) == before + 1 and calls[-1] != threading.get_ident()
    assert player.paused


@pytest.mark.parametrize("paused", [False, True])
@pytest.mark.parametrize("muted", [False, True])
def test_same_id_recovers_when_no_query_saw_the_loss(stage, paused, muted):
    default = "TV"
    reads = []

    def read_default():
        reads.append(default)
        return Device(default)

    app, view, song = stage(read_default)
    view.begin(song, None)
    route = view._audio_route
    route._timer.stop()
    player = view.player
    until(app, lambda: player.audioOutput() is not None)
    original = player.audioOutput()
    original.setVolume(0.37)
    original.setMuted(muted)
    player.position_ms = 5750
    if paused:
        view.toggle_pause()

    default = None
    original.connected = False
    default = "TV"
    route._devices.audioOutputsChanged.emit()
    until(app, lambda: not route._pending)
    assert player.audio_output_constructions == 1
    assert player.audio_output_assignments == [original]
    assert player.audioOutput() is original
    assert original.connected and original.device_changes == [None, "TV"]
    assert all(device == "TV" for device in reads)
    assert original.isMuted() == muted and original.volume() == 0.37
    assert player.position_ms == 5750 and player.paused == paused
    assert player.sources == 1 and player.plays == 1


def test_slow_device_read_does_not_block_gui_events(stage):
    release = threading.Event()
    started = threading.Event()
    main_thread = threading.get_ident()
    device = Device("TV")
    ui_ticks = []

    def read_default():
        if threading.get_ident() != main_thread:
            started.set()
            release.wait(timeout=2)
        return device

    app, view, song = stage(read_default)
    try:
        view.begin(song, None)
        QTimer.singleShot(0, lambda: ui_ticks.append(True))
        until(app, lambda: started.is_set() and ui_ticks, timeout=0.5)
        assert view.player.audioOutput() is None
    finally:
        release.set()
    until(app, lambda: view.player.audioOutput() is not None)
