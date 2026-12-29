"""Follow changes to the system's default song output."""

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtMultimedia import QAudioOutput


class DefaultOutputQuery(QRunnable):
    def __init__(self, read_default, reply):
        super().__init__()
        self._read_default = read_default
        self._reply = reply

    def run(self):
        try:
            device = self._read_default()
        except RuntimeError:
            self._reply.ready.emit(None)
        else:
            self._reply.ready.emit(device)


class AudioRoute(QObject):
    def __init__(self, parent, read_default):
        super().__init__(parent)
        self._player = None
        self._output = None
        self._device_id = None
        self._muted_before_loss = False
        self._read_default = read_default
        self._pending = False
        self._refresh_again = False
        self._reply = OutputReply()
        self._reply.ready.connect(self._apply_default, Qt.QueuedConnection)
        self._timer = QTimer(self, interval=800)
        self._timer.timeout.connect(self.refresh)

    def start(self, player):
        self._player = player
        self.refresh(force=True)
        self._timer.start()

    def stop(self):
        self._timer.stop()
        self._player = None

    def refresh(self, *, force=False):
        if self._player is None:
            return
        if self._pending:
            self._refresh_again |= force
            return
        self._pending = True
        QThreadPool.globalInstance().start(
            DefaultOutputQuery(self._read_default, self._reply)
        )

    @Slot(object)
    def _apply_default(self, device):
        self._pending = False
        if self._refresh_again:
            self._refresh_again = False
            self.refresh()
            return
        player = self._player
        if player is None or device is None:
            return
        if device.isNull():
            if self._output is not None and self._device_id is not None:
                self._muted_before_loss = self._output.isMuted()
                self._output.setMuted(True)
                self._device_id = None
            return
        device_id = device.id()
        if device_id == self._device_id:
            return
        if self._output is None:
            self._output = QAudioOutput(device, player)
            player.setAudioOutput(self._output)
        else:
            was_silent = self._device_id is None
            self._output.setDevice(device)
            if was_silent:
                self._output.setMuted(self._muted_before_loss)
        self._device_id = device_id


class OutputReply(QObject):
    ready = Signal(object)
