"""Exercise the playback command queue without audio hardware."""

import os
import time
from threading import Event

import pytest
from PySide6.QtCore import QThread, QUrl
from PySide6.QtWidgets import QApplication

from apps.desktop.ui import playback

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_slow_teardown_keeps_gui_free_and_replay_ignores_late_events(monkeypatch):
    app = QApplication.instance() or QApplication([])
    stopping, resume_teardown = Event(), Event()

    stop = playback._MediaWorker._stop

    def slow_stop(worker):
        if worker.player is not None and not stopping.is_set():
            assert QThread.currentThread() is not app.thread()
            stopping.set()
            assert resume_teardown.wait(4)
            worker.position.emit(worker.session, 999)
        stop(worker)

    monkeypatch.setattr(playback._MediaWorker, "_stop", slow_stop)
    service = playback.SongPlayback(None)
    positions = []
    service.positionChanged.connect(positions.append)

    def wait_for(check):
        for _ in range(150):
            app.processEvents()
            if check():
                return
            time.sleep(0.01)
        pytest.fail("Playback event did not arrive")

    try:
        service.open(QUrl())
        service.stop()
        wait_for(stopping.is_set)
        service.open(QUrl())
        assert service.position() == 0
        resume_teardown.set()
    finally:
        resume_teardown.set()
        service.shutdown()
        assert service.thread_handle.wait(4000)
    app.processEvents()
    assert 999 not in positions
