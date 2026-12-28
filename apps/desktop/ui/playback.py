"""Own song decoding and teardown on a Qt worker thread."""

import time

from PySide6.QtCore import QObject, Qt, QThread, QUrl, Signal, Slot
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer, QVideoSink


class _MediaWorker(QObject):
    position = Signal(int, int)
    duration = Signal(int, int)
    state = Signal(int, object)
    status = Signal(int, object)
    error = Signal(int, object, str)
    image = Signal(int, QImage)

    def __init__(self):
        super().__init__()
        self.player = None
        self.sink = None
        self.session = 0
        self.last_frame = 0.0

    @Slot(int, QUrl)
    def open(self, session, url):
        self._stop()
        self.session = session
        self.last_frame = 0.0
        player = self.player = QMediaPlayer(self)
        device = QMediaDevices.defaultAudioOutput()
        if not device.isNull():
            player.setAudioOutput(QAudioOutput(device, player))
        self.sink = QVideoSink(player)
        player.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self._frame)
        player.positionChanged.connect(lambda value: self.position.emit(session, value))
        player.durationChanged.connect(lambda value: self.duration.emit(session, value))
        player.playbackStateChanged.connect(lambda value: self.state.emit(session, value))
        player.mediaStatusChanged.connect(lambda value: self.status.emit(session, value))
        player.errorOccurred.connect(lambda error, message: self.error.emit(session, error, message))
        if not url.isEmpty():
            player.setSource(url)
            player.play()

    def _frame(self, frame):
        now = time.monotonic()
        if now - self.last_frame >= 0.066:
            self.last_frame = now
            image = frame.toImage()
            if not image.isNull():
                self.image.emit(self.session, image)

    def _stop(self):
        if self.player is not None:
            self.sink.videoFrameChanged.disconnect(self._frame)
            self.player.setVideoSink(None)
            self.player.stop()
            self.player.deleteLater()
            self.player = self.sink = None

    @Slot(int, str)
    def control(self, session, action):
        if self.player is None or session != self.session:
            return
        if action == "stop":
            self._stop()
        elif action == "pause":
            self.player.pause()
        elif action == "play":
            self.player.play()

    @Slot()
    def shutdown(self):
        self._stop()
        self.thread().quit()


class SongPlayback(QObject):
    """UI-side playback state with queued commands and session-filtered events."""

    positionChanged = Signal(int)
    mediaStatusChanged = Signal(object)
    errorOccurred = Signal(object, str)
    imageReady = Signal(QImage)
    _open = Signal(int, QUrl)
    _control = Signal(int, str)
    _shutdown = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self._session = 0
        self._position = self._duration = 0
        self._state = QMediaPlayer.StoppedState
        self.thread_handle = QThread(self)
        self._worker = _MediaWorker()
        self._worker.moveToThread(self.thread_handle)
        self.thread_handle.finished.connect(self._worker.deleteLater)
        self._open.connect(self._worker.open, Qt.QueuedConnection)
        self._control.connect(self._worker.control, Qt.QueuedConnection)
        self._shutdown.connect(self._worker.shutdown, Qt.QueuedConnection)
        self._worker.position.connect(self._on_position)
        self._worker.duration.connect(self._on_duration)
        self._worker.state.connect(self._on_state)
        self._worker.status.connect(self._on_status)
        self._worker.error.connect(self._on_error)
        self._worker.image.connect(self._on_image)
        self.thread_handle.start()

    def open(self, url):
        self._session += 1
        self._position = self._duration = 0
        self._state = QMediaPlayer.StoppedState
        self._open.emit(self._session, url)

    def stop(self):
        self._control.emit(self._session, "stop")
        self._session += 1

    def pause(self):
        self._control.emit(self._session, "pause")

    def play(self):
        self._control.emit(self._session, "play")

    def shutdown(self):
        self._shutdown.emit()

    def position(self):
        return self._position

    def duration(self):
        return self._duration

    def playbackState(self):
        return self._state

    @Slot(int, int)
    def _on_position(self, session, position):
        if session == self._session:
            self._position = position
            self.positionChanged.emit(position)

    @Slot(int, int)
    def _on_duration(self, session, duration):
        if session == self._session:
            self._duration = duration

    @Slot(int, object)
    def _on_state(self, session, state):
        if session == self._session:
            self._state = state

    @Slot(int, object)
    def _on_status(self, session, status):
        if session == self._session:
            self.mediaStatusChanged.emit(status)

    @Slot(int, object, str)
    def _on_error(self, session, error, message):
        if session == self._session:
            self.errorOccurred.emit(error, message)

    @Slot(int, QImage)
    def _on_image(self, session, image):
        if session == self._session:
            self.imageReady.emit(image)
