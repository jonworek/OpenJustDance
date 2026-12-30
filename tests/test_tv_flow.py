"""Exercise the desktop play flow and stage at TV sizes without devices."""

import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QKeyEvent
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QStatusBar, QWidget

from apps.desktop.i18n import tr
from apps.desktop.settings import Settings
from apps.desktop.threads import CameraThread, SharedState, TrackedPerson
from apps.desktop.ui import navigation
from apps.desktop.ui.game_view import GameView
from apps.desktop.ui.stage_widgets import format_score, stars_for_accuracy
from apps.desktop.ui.views import MainWindow
from engine.pose_engine.skeleton import Pose
from shared.dance_format.loader import save_song
from shared.dance_format.models import DancerPose, FramePose, Song

SIZES = [(1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)]
JOINTS = {"head": [0, 1, 0, 1], "left_shoulder": [-0.5, 0.5, 0, 1],
          "right_shoulder": [0.5, 0.5, 0, 1], "left_hip": [-0.4, 0, 0, 1],
          "right_hip": [0.4, 0, 0, 1]}


class TestMedia(QObject):
    __test__ = False
    positionChanged = Signal(int)
    mediaStatusChanged = Signal(object)
    errorOccurred = Signal(object, str)

    def __init__(self, parent):
        super().__init__(parent)
        self.state = QMediaPlayer.PlayingState
        self.position_ms = 0

    def pause(self):
        self.state = QMediaPlayer.PausedState

    def play(self):
        self.state = QMediaPlayer.PlayingState

    def stop(self):
        self.state = QMediaPlayer.StoppedState

    def playbackState(self):
        return self.state

    def position(self):
        return self.position_ms

    def duration(self):
        return 92500


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    def setup_media(view, _song):
        view.player = TestMedia(view)
        view.player.positionChanged.connect(view._on_position)
        view.player.mediaStatusChanged.connect(view._on_status)
        view.player.errorOccurred.connect(view._on_player_error)

    folder = tmp_path / "songs" / "test-song"
    folder.mkdir(parents=True)
    song = Song("A Rather Long Song Title for Checking the Layout",
                "Someone featuring Somebody Else", 15.0, 92.5,
                poses=[FramePose(0, dancers=[DancerPose(i, JOINTS) for i in range(4)])],
                path=folder, num_dancers=4, reference_aspect=16 / 9)
    save_song(song, folder / "song.json")
    image = QImage(100, 100, QImage.Format_RGB32)
    image.fill(QColor("orange"))
    assert image.save(str(folder / "cover.png"))

    monkeypatch.setattr(GameView, "_setup_player", setup_media)
    monkeypatch.setattr(MainWindow, "ensure_camera", lambda self: None)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    win = MainWindow(Settings(songs_dir=str(folder.parent)))
    win.show()
    win.activateWindow()
    app.processEvents()
    yield win, win.song_view.songs[0]
    win.close()
    app.processEvents()


def focus_on(button):
    assert button.isVisible() and button.isEnabled() and button.hasFocus()


def key(keycode):
    focus = QApplication.focusWidget() or QApplication.activeWindow()
    assert focus is not None
    QTest.keyClick(focus, keycode)
    QApplication.processEvents()


def rect_in(widget, parent):
    return QRect(widget.mapTo(parent, QPoint(0, 0)), widget.size())


def set_tracks(shared, ids):
    pose = Pose.from_dict(JOINTS)
    shared.update_multi({tid: TrackedPerson(tid, (0, 0, 50, 100), pose, pose, pose)
                         for tid in ids}, 1, 85)


def assert_screen(window, view):
    assert window.stack.currentWidget() is view
    focus = QApplication.focusWidget()
    if view is window.game_view and view.pause_button.isHidden() and not view.paused:
        assert focus is None
    else:
        assert view.isAncestorOf(focus)
        focus_on(focus)
    for widget in view.findChildren(QPushButton):
        if widget.isVisibleTo(view):
            assert view.rect().contains(rect_in(widget, view)), widget.text()
            assert widget.fontMetrics().horizontalAdvance(widget.text()) <= widget.width(), widget.text()
    for label in view.findChildren(QLabel):
        if label.isVisibleTo(view) and label.text().strip() and "<" not in label.text():
            assert view.rect().contains(rect_in(label, view)), label.text()
            minimum = 0.045 if label.objectName() in ("title", "display") else 0.02
            assert label.font().pixelSize() >= window.height() * minimum, label.text()


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("count", [1, 2, 3, 4])
def test_stage_and_play_flow_for_every_size_language_and_player_count(window, size, lang, count):
    win, song = window
    win.resize(*size)
    win.apply_language(lang)
    QApplication.processEvents()
    assert win.size().toTuple() == size
    assert not win.findChild(QStatusBar)
    assert_screen(win, win.menu_view)
    focus_on(win.menu_view.play)
    focused_button = win.menu_view.play.grab().toImage()
    assert focused_button.pixelColor(2, focused_button.height() // 2) == QColor("#FFF2A8")
    key(Qt.Key_Return)
    assert_screen(win, win.song_view)
    focus_on(win.song_view.play_btn)
    assert not win.song_view.list_widget.item(0).icon().isNull()
    assert song.title in win.song_view.info.text() and song.artist in win.song_view.info.text()
    assert "fps" not in win.song_view.info.text()
    key(Qt.Key_Return)
    assert_screen(win, win.player_count_view)
    for _ in range(count - 1):
        key(Qt.Key_Right)
    key(Qt.Key_Return)
    focus_on(win.player_count_view.confirm_btn)
    key(Qt.Key_Return)
    assert_screen(win, win.join_view)
    focus_on(win.join_view.just_watch_btn)
    assert win.join_view.just_watch_btn.objectName() == "justWatchButton"
    assert not win.join_view.status_label.isVisible()
    ids = list(range(50, 50 + count))
    set_tracks(win.shared, ids)
    key(Qt.Key_Up)
    focus_on(win.join_view.add_btn)
    for _ in ids:
        key(Qt.Key_Return)
    focus_on(win.join_view.start_btn)
    assert "Track" not in win.join_view.list_label.text()
    key(Qt.Key_Return)
    assert_screen(win, win.dancer_view)
    for _ in ids:
        key(Qt.Key_Return)
    focus_on(win.dancer_view.confirm_btn)
    key(Qt.Key_Return)
    assert_screen(win, win.calibration_view)
    assert not win.calibration_view.status_label.isVisible()
    win.calibration_view._countdown_value = 1
    win.calibration_view._tick_countdown()
    game = win.game_view
    game.timer.stop()  # Drive scoring explicitly while checking the initial cards.
    QApplication.processEvents()

    assert_screen(win, game)
    assert game.pause_button.isHidden()
    video = rect_in(game.video_widget, win)
    assert video.width() * video.height() >= 0.62 * size[0] * size[1]
    assert video.top() <= size[1] * 0.01
    assert abs(video.width() - video.height() * 16 / 9) <= 1
    assert abs(video.left() - (win.width() - video.right() - 1)) <= 1
    progress = rect_in(game.progress, win)
    assert progress.top() == video.bottom() + 1
    assert progress.x() == 0 and progress.width() == win.width()
    assert 0.004 * size[1] <= progress.height() <= 0.01 * size[1]
    for widget in (game.song_title, game.song_artist, game.time_label):
        assert rect_in(widget, win).top() == progress.bottom() + 1
        assert widget.height() <= 0.04 * size[1]

    assert win.shared.player_view_request()[1] == tuple(ids)
    cards = [game.findChild(QWidget, f"playerCard{i}") for i in range(1, count + 1)]
    meters = [game.findChild(QWidget, f"starMeter{i}") for i in range(1, count + 1)]
    for other in game.findChildren(QWidget):
        if other.isVisible() and other not in (game.video_widget, game.glow):
            assert not rect_in(other, win).intersects(video), other.objectName()
    previous_meter = None
    for index, (card, meter) in enumerate(zip(cards, meters)):
        assert card.name_label.text() == tr(lang, "stage.player", n=index + 1)
        assert card.score_label.text() == "0"
        rect = rect_in(card, win)
        assert rect.top() > game.time_label.geometry().bottom()
        assert rect.x() == index * card.width()
        assert card.size() == cards[0].size()
        assert abs(card.width() * count - win.width()) < count
        assert card.preview.objectName() == "playerPreview"
        assert card.preview.height() >= 0.13 * size[1]
        assert card.preview.width() >= (1.4 if count <= 2 else 1.1) * card.preview.height()
        assert card.rect().contains(card.preview.geometry())
        card.score_label.setText(format_score(1234567, lang))
        assert card.score_label.font().pixelSize() >= (0.045 if count <= 2 else 0.035) * size[1]
        for label in (card.name_label, card.score_label, card.rating_label):
            assert label.x() > card.preview.geometry().right()
            assert card.rect().contains(label.geometry())
            assert label.fontMetrics().horizontalAdvance(label.text()) <= label.width()
            assert label.fontMetrics().height() <= label.height()
        card.score_label.setText("0")
        assert meter.value == meter.stars == 0
        assert meter.label == ("J" if lang == "es" else "P") + str(index + 1)
        assert meter.size() == meters[0].size() and meter.height() >= 0.60 * video.height()
        meter_rect = rect_in(meter, win)
        if index < (count + 1) // 2:
            assert meter_rect.right() < video.left()
        else:
            assert meter_rect.left() > video.right()
        assert meter_rect.bottom() <= video.bottom() and win.rect().contains(meter_rect)
        if previous_meter:
            assert meter_rect.left() > previous_meter.right()
        previous_meter = meter_rect
    assert len({card.color for card in cards}) == count
    win._on_camera_failed("camera detail")
    warning = rect_in(game.camera_warning, win)
    assert game.camera_warning.isVisible() and warning.top() == progress.bottom() + 1
    assert all(not warning.intersects(rect_in(label, win))
               for label in (game.song_title, game.song_artist, game.time_label))
    win._on_frame(QImage(16, 9, QImage.Format_RGB32), None)
    assert not game.camera_warning.isVisible()
    set_tracks(win.shared, ids)
    game.player.positionChanged.emit(62100)
    assert game.time_label.text() == "1:02 / 1:32"
    assert game.progress.value() == 67
    assert game.song_title.text() == song.title and game.song_artist.text() == song.artist

    game._tick()
    assert all(int(card.score_label.text()) > 0 for card in cards)
    set_tracks(win.shared, ids[1:])
    before = cards[0].score_label.text()
    game._tick()
    assert cards[0].rating_label.text() == tr(lang, "stage.step_into_view")
    assert cards[0].score_label.text() == before
    set_tracks(win.shared, ids)
    game._tick()
    assert cards[0].rating_label.text() != tr(lang, "stage.step_into_view")
    assert int(cards[0].score_label.text()) > int(before)

    key(Qt.Key_Backspace)
    assert game.player.playbackState() == QMediaPlayer.PausedState
    focus_on(game.resume_button)
    assert game.pause_panel.objectName() == "pausePanel"
    assert game.resume_button.objectName() == "resumeButton"
    assert game.quit_song_button.objectName() == "quitSongButton"
    assert rect_in(game.pause_panel, win).intersects(video)
    assert game.children().index(game.pause_panel) > game.children().index(game.video_widget)
    scores = [ctrl.total_points for ctrl in game.multi_controllers.values()]
    game._last_advance_wall = -100
    game._tick()
    assert [ctrl.total_points for ctrl in game.multi_controllers.values()] == scores
    key(Qt.Key_Backspace)
    assert game.player.playbackState() == QMediaPlayer.PlayingState
    assert game._last_advance_wall > 0
    game.player.mediaStatusChanged.emit(QMediaPlayer.EndOfMedia)
    QApplication.processEvents()
    assert_screen(win, win.result_view)
    assert not win.shared.player_view_request()[1]
    assert not win.result_view.comparison.isVisible()
    focus_on(win.result_view.replay_btn)
    key(Qt.Key_Left)
    focus_on(win.result_view.see_moves_btn)
    key(Qt.Key_Return)
    assert win.result_view.comparison.isVisible()
    key(Qt.Key_Backspace)
    assert not win.result_view.comparison.isVisible()


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("lang", ["en", "es"])
def test_watch_without_camera_end_quit_and_start_normal_game(window, size, lang):
    win, song = window
    win.resize(*size)
    win.apply_language(lang)
    win._go_player_count(song)
    win._on_player_count(4)
    win._on_camera_failed("technical backend error from camera")
    assert win.join_view.camera_warning.text() == tr(lang, "stage.camera_problem")
    assert win.join_view.camera_warning.isVisible()
    key(Qt.Key_Return)
    game = win.game_view
    assert game.watching and not game.cards and not game.multi_controllers
    area = game.video_widget.width() * game.video_widget.height()
    assert area >= 0.62 * size[0] * size[1]
    video = game.video_widget.geometry()
    assert not game.meters and game.glow.isVisible()
    assert not win.shared.player_view_request()[1]
    camera = game.watch_camera
    assert camera.objectName() == "watchCamera" and camera.isHidden()
    image = QImage(640, 360, QImage.Format_RGB32)
    image.fill(QColor("#837062"))
    win._on_frame(image, None)
    assert camera.isVisible() and not camera.findChildren(QLabel)
    assert camera.y() > game.time_label.geometry().bottom()
    assert abs(camera.geometry().center().x() - game.rect().center().x()) <= 1
    assert camera.height() >= 0.13 * size[1]
    assert abs(camera.width() - camera.height() * 16 / 9) <= 2
    assert game.shared.snapshot_player_views() == {}
    win._on_camera_failed("camera detail")
    assert camera.isHidden() and not game.camera_warning.isVisible()
    win._on_frame(image, None)
    assert camera.isVisible()
    game.player.mediaStatusChanged.emit(QMediaPlayer.EndOfMedia)
    assert win.stack.currentWidget() is win.song_view

    win._go_player_count(song)
    win._on_player_count(1)
    player = win.player_manager.claim(71)
    player.controller.total_points = 923
    win._start_game()
    assert not game.watching
    assert game.video_widget.geometry() == video
    assert game.cards[1].score_label.text() == "0"
    assert player.controller.total_points == 0
    assert win.shared.player_view_request()[1] == (71,)
    key(Qt.Key_Backspace)
    key(Qt.Key_Down)
    focus_on(game.quit_song_button)
    key(Qt.Key_Return)
    assert win.stack.currentWidget() is win.song_view


def test_frame_aspect_centering_and_uncropped_borders(window):
    win, song = window
    win.resize(1280, 720)
    win.current_song = song
    win._start_watching()
    game = win.game_view
    vertical = QImage(72, 128, QImage.Format_RGB32)
    vertical.fill(QColor("red"))
    game._on_video_image(vertical)
    shot = game.video_widget.grab().toImage()
    assert shot.pixelColor(0, shot.height() // 2) == QColor("black")
    assert shot.pixelColor(shot.width() // 2, 0) == QColor("red")
    assert shot.pixelColor(shot.width() // 2, shot.height() - 1) == QColor("red")
    wide = QImage(160, 90, QImage.Format_RGB32)
    wide.fill(QColor("green"))
    game._on_video_image(wide)
    shot = game.video_widget.grab().toImage()
    assert shot.pixelColor(1, 1) == QColor("green")
    assert shot.pixelColor(shot.width() - 2, shot.height() - 2) == QColor("green")


def test_results_ties_and_shared_star_thresholds(window):
    win, song = window
    multi = {1: {"score": 4000, "accuracy": 20, "max_combo": 12},
             2: {"score": 5000, "accuracy": 80, "max_combo": 24},
             3: {"score": 5000, "accuracy": 60, "max_combo": 18}}
    win._show_results({"summary": {"multi": multi}, "song": song})
    view = win.result_view
    cards = [view.findChild(QWidget, f"resultCard{id_}") for id_ in (2, 3, 1)]
    assert [c.property("place") for c in cards] == [1, 1, 3]
    QApplication.processEvents()
    assert [c.x() for c in cards] == sorted(c.x() for c in cards)
    assert ["★★★★★", "★★★★☆", "★★☆☆☆"] == [
        next(label.text() for label in c.findChildren(QLabel) if "★" in label.text())
        for c in cards
    ]
    assert [stars_for_accuracy(x) for x in (0, 19.9, 20, 40, 60, 80, 100)] == [1, 1, 2, 3, 4, 5, 5]


def test_crops_are_capture_resolution_and_follow_track_through_crossing(window):
    win, song = window
    win.current_song = song
    manager = win.player_manager
    manager.claim(71)
    manager.claim(15)
    win._start_game()
    shared = win.shared
    camera = CameraThread(win.settings, shared)
    request = shared.player_view_request()
    full = np.zeros((720, 1280, 3), dtype=np.uint8)
    left, right = (110, 100, 50, 140), (470, 100, 50, 140)
    full[:, :640] = (0, 0, 255)
    full[:, 640:] = (255, 0, 0)
    camera._publish_crops(full, (640, 360), {71: left, 15: right}, request, 1.0)
    images = shared.snapshot_player_views()
    assert set(images) == {71, 15}
    preview = win.game_view.cards[1].preview
    assert images[71].width() <= preview.width()
    assert images[71].height() <= preview.height()
    assert abs(images[71].height() * preview.width() / preview.height() - images[71].width()) <= 2
    assert images[71].pixelColor(images[71].rect().center()) == QColor("red")
    assert images[15].pixelColor(images[15].rect().center()) == QColor("blue")
    set_tracks(shared, [71, 15])
    win.game_view._tick()
    assert win.game_view.cards[1].preview._image.cacheKey() == images[71].cacheKey()
    assert win.game_view.cards[2].preview._image.cacheKey() == images[15].cacheKey()

    full[:, :640] = (255, 0, 0)
    full[:, 640:] = (0, 0, 255)
    for step in range(1, 16):
        camera._publish_crops(full, (640, 360), {15: left, 71: right}, request, 1 + step * 0.067)
    win.game_view._tick()
    for player, color in ((1, "red"), (2, "blue")):
        image = win.game_view.cards[player].preview._image
        assert image.pixelColor(image.rect().center()) == QColor(color)
    win.game_view.quit_song()
    shared.publish_player_views(request, images)
    assert not shared.snapshot_player_views()


@pytest.mark.parametrize("preview_size", [(265, 238), (265, 180)])
@pytest.mark.parametrize(("box_top", "box_bottom", "crop_top", "crop_bottom"), [
    (240, 480, 216, 504),
    (60, 660, 0, 720),
])
def test_published_player_view_keeps_the_whole_dancer_and_margins(
    preview_size, box_top, box_bottom, crop_top, crop_bottom,
):
    shared = SharedState()
    shared.request_player_views((9,), preview_size)
    camera = CameraThread(Settings(), shared)
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    # The red channel identifies the source row to within three pixels.
    frame[:, :, 2] = (np.arange(720) // 3)[:, None]
    box = (270, box_top // 2, 100, (box_bottom - box_top) // 2)

    camera._publish_crops(frame, (640, 360), {9: box}, shared.player_view_request(), 1.0)

    image = shared.snapshot_player_views()[9]
    assert image.size().toTuple() == preview_size
    mid_x = image.width() // 2
    assert image.pixelColor(mid_x, 0).red() == crop_top // 3
    assert image.pixelColor(mid_x, image.height() - 1).red() == (crop_bottom - 1) // 3


def pad_state(**pressed):
    return {"x": 0, "y": 0, "hat": (0, 0), "a": False, "b": False, "start": False} | pressed


def test_pad_inactive_hotplug_search_backspace_and_pause(window, monkeypatch):
    win, song = window
    win.navigation._poll_timer.stop()
    devices = {1: pad_state(a=True)}
    monkeypatch.setattr(win.navigation._joysticks, "states", lambda: devices.items())
    with monkeypatch.context() as inactive:
        inactive.setattr(win, "isActiveWindow", lambda: False)
        win.navigation._poll()
    assert win.stack.currentWidget() is win.menu_view
    win.navigation._poll()  # A is still held after the ignored background press.
    assert win.stack.currentWidget() is win.menu_view
    devices.clear()
    win.navigation._poll()
    devices[2] = pad_state(a=True)
    win.navigation._poll()
    assert win.stack.currentWidget() is win.song_view

    search = win.song_view.search_edit
    search.setFocus()
    QTest.keyClicks(search, "ab")
    key(Qt.Key_Backspace)
    assert search.text() == "a"
    assert win.stack.currentWidget() is win.song_view
    win.current_song = song
    win._start_watching()
    for input_ in ("start", "b"):
        devices[2] = pad_state(**{input_: True})
        win.navigation._poll()
        assert win.game_view.paused
        win.navigation._poll()
        assert win.game_view.paused
        devices[2] = pad_state()
        win.navigation._poll()
        devices[2] = pad_state(**{input_: True})
        win.navigation._poll()
        assert not win.game_view.paused
        devices[2] = pad_state()
        win.navigation._poll()
    release = QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)
    QApplication.sendEvent(win.game_view.pause_button, release)
    assert not win.game_view.paused


def test_joystick_init_failure_keeps_keyboard_and_logs_once(app, monkeypatch, caplog):
    def unavailable():
        raise ImportError("pygame-ce missing")

    monkeypatch.setattr(navigation, "JoystickInput", unavailable)
    win = MainWindow(Settings())
    win.show()
    win.activateWindow()
    QApplication.processEvents()
    try:
        key(Qt.Key_Return)
        assert win.stack.currentWidget() is win.song_view
        assert sum("Controller input unavailable" in record.message for record in caplog.records) == 1
    finally:
        win.close()


def test_fullscreen_persistence_and_preexisting_settings(app, tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    path = Settings._config_path()
    path.parent.mkdir()
    path.write_text('{"language": "es", "camera_index": 2, "mirror": false}', encoding="utf-8")
    previous = Settings.load()
    assert (previous.language, previous.camera_index, previous.mirror, previous.fullscreen) == (
        "es", 2, False, False,
    )
    win = MainWindow(previous)
    win.show()
    win.activateWindow()
    QApplication.processEvents()
    try:
        key(Qt.Key_F11)
        assert win.isFullScreen()
        key(Qt.Key_F11)
        assert not win.isFullScreen()
        win.settings_view.fullscreen.setChecked(True)
        win.settings_view._save()
        restored = Settings.load()
        assert restored.fullscreen and restored.language == "es" and restored.camera_index == 2
    finally:
        win.close()
    startup = MainWindow(restored)
    startup.show()
    assert startup.isFullScreen()
    startup.close()


@pytest.mark.parametrize(("requested", "watching"), [(False, False), (True, False), (False, True)])
def test_camera_capture_uses_full_resolution_without_changing_detector_input(
    window, monkeypatch, requested, watching,
):
    from types import SimpleNamespace

    import apps.desktop.threads as camera_module
    from apps.desktop.ui.player_crop import PLAYER_VIEW_ASPECT, player_crop_rect

    win, song = window
    shared = win.shared
    shared.set_setup_preview(not requested and not watching)
    camera = CameraThread(Settings(mirror=watching, developer_mode=not requested), shared)
    if watching:
        win.settings.developer_mode = True
        win.current_song = song
        win._start_watching()
        win._wire_camera(camera)
        assert shared.showing_watch_preview()
    preview = []
    camera.frame_ready.connect(lambda image, tracks: preview.append((image, tracks)))
    camera.set_multi(True)
    if requested:
        shared.request_player_views((9,))
    capture = np.full((720, 1280, 3), 120, dtype=np.uint8)
    capture[:, ::2, :] = 160
    if watching:
        capture[:40, :40] = (30, 90, 220)
    detection_boxes = {(8, (200, 50, 80, 200))}
    observed_sizes = []

    class Camera:
        sent_frame = False

        def read(self):
            if not self.sent_frame:
                self.sent_frame = True
                return capture.copy()
            camera._stop.set()
            return None

        def release(self):
            pass

    def detect(frame, *args, **kwargs):
        observed_sizes.append(frame.shape)
        return [(slot, box, Pose.from_dict(JOINTS)) for slot, box in detection_boxes]

    backend = SimpleNamespace(close=lambda: None, name="test")
    monkeypatch.setattr(camera_module, "create_backend", lambda _: backend)
    monkeypatch.setattr(camera_module, "open_camera_with_fallback", lambda *args: (Camera(), None, None))
    monkeypatch.setattr(camera_module, "create_live_yolo_backend", lambda *args: (backend, None))
    monkeypatch.setattr(camera_module, "get_multi_backends", lambda **kwargs: SimpleNamespace())
    monkeypatch.setattr(camera_module, "track_multi_poses", detect)
    camera.run()

    assert observed_sizes == [(360, 640, 3)]
    assert set(shared.snapshot_multi()[0]) == {9}
    images = shared.snapshot_player_views()
    assert bool(images) is requested
    frame, preview_tracks = preview[0]
    if watching:
        expected = QImage(frame.size(), QImage.Format_RGB888)
        expected.fill(QColor(140, 140, 140))
        for y in range(20):
            for x in range(frame.width() - 20, frame.width()):
                expected.setPixelColor(x, y, QColor(220, 90, 30))
        assert frame == expected
        assert preview_tracks is None
        assert win.game_view.watch_camera.isVisible()
        win.game_view.quit_song()
        assert not shared.showing_watch_preview()
    elif not requested:
        assert set(preview_tracks) == {9}
        # Uniform at detection resolution. No box, skeleton or text was baked in.
        clean = QImage(frame.size(), QImage.Format_RGB888)
        clean.fill(QColor(140, 140, 140))
        assert frame == clean
    if requested:
        image = images[9]
        x, _, width, height = player_crop_rect((400, 100, 160, 400), 1280, 720, PLAYER_VIEW_ASPECT)
        assert image.size().toTuple() == (width, height)
        assert image.pixelColor(0, 0).red() == int(capture[0, x, 2])
        assert image.pixelColor(1, 0).red() == int(capture[0, x + 1, 2])


def test_keyboard_repeat_schedule(window):
    win, _ = window
    QTest.keyPress(win.menu_view.play, Qt.Key_Down)
    focus_on(win.menu_view.settings_btn)
    assert win.navigation._key_timer.interval() == 400
    win.navigation._repeat_key()
    focus_on(win.menu_view.quit_btn)
    assert win.navigation._key_timer.interval() == 120
    QTest.keyRelease(win.menu_view.quit_btn, Qt.Key_Down)
    assert not win.navigation._key_timer.isActive()


def test_sdl_joystick_polling_and_device_mapping(app):
    import ctypes

    import pygame

    input_ = navigation.JoystickInput()
    sdl = input_._sdl
    sdl.SDL_JoystickOpen.argtypes = [ctypes.c_int]
    sdl.SDL_JoystickOpen.restype = ctypes.c_void_p
    sdl.SDL_JoystickClose.argtypes = [ctypes.c_void_p]
    sdl.SDL_JoystickSetVirtualButton.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint8]
    sdl.SDL_JoystickSetVirtualAxis.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int16]
    index = sdl.SDL_JoystickAttachVirtual(1, 2, 16, 0)
    assert index >= 0
    joystick = sdl.SDL_JoystickOpen(index)
    try:
        instance, sample = list(input_.states())[-1]
        assert sample == pad_state()
        for button in (0, 1, 6, 11):
            assert sdl.SDL_JoystickSetVirtualButton(joystick, button, 1) == 0
        assert sdl.SDL_JoystickSetVirtualAxis(joystick, 1, 16384) == 0
        sample = dict(input_.states())[instance]
        assert sample == pad_state(y=pytest.approx(0.5, abs=0.001),
                                   a=True, b=True, start=True, hat=(0, 1))
    finally:
        sdl.SDL_JoystickDetachVirtual(index)
        sdl.SDL_JoystickClose(joystick)
    assert instance not in dict(input_.states())
    assert not pygame.display.get_init()
    assert pygame.mixer.get_init() is None


def test_replay_replaces_players_cards_and_score_state(window):
    win, song = window
    win.current_song = song
    manager = win.player_manager
    for tid in [41, 12, 29, 33]:
        manager.claim(tid)
    set_tracks(win.shared, [41, 12, 29, 33])
    win._start_game()
    game = win.game_view
    game._tick()
    assert len(game.cards) == 4
    assert all(card.score_label.text() != "0" for card in game.cards.values())
    game.player.mediaStatusChanged.emit(QMediaPlayer.EndOfMedia)
    win.result_view.replay_btn.click()
    win._on_player_count(2)
    manager.claim(61)
    manager.claim(62)
    set_tracks(win.shared, [61, 62])
    win._start_game()
    assert [card.objectName() for card in game.cards.values()] == ["playerCard1", "playerCard2"]
    assert game.findChild(QWidget, "playerCard3") is None
    assert game.findChild(QWidget, "playerCard4") is None
    assert all(card.score_label.text() == "0" for card in game.cards.values())
    assert win.shared.player_view_request()[1] == (61, 62)


def test_back_on_main_menu_keeps_window_open(window):
    win, _ = window
    key(Qt.Key_Backspace)
    win.navigation.dispatch("back")
    assert win.isVisible() and win.stack.currentWidget() is win.menu_view
    win.menu_view.quit_btn.setFocus()
    key(Qt.Key_Return)
    assert not win.isVisible()


@pytest.mark.parametrize("route", ["back", "quit", "finish", "watch-end", "missing"])
def test_song_list_restores_selection_and_scroll(window, route):
    win, original = window
    root = original.path.parent
    for i in range(15):
        selected = root / f"extra-{i:02}"
        selected.mkdir()
        save_song(Song(f"Extra song {i}", "Example artist", 30, 12), selected / "song.json")
    win.resize(1280, 720)
    win._go_songs()
    songs = win.song_view
    listing = songs.list_widget
    if route == "missing":
        songs.search_edit.setText("Extra song 12")
    else:
        listing.setCurrentRow(12)
    selected_path = songs._current_song().path
    selected_title = songs._current_song().title
    songs.play_btn.click()
    if route in ("back", "missing"):
        if route == "missing":
            (selected_path / "song.json").unlink()
        key(Qt.Key_Backspace)
    else:
        if route == "watch-end":
            win._on_player_count(1)
            win.join_view.just_watch_btn.click()
        else:
            win.player_manager.claim(1)
            win._start_game()
        if route == "quit":
            win.game_view.toggle_pause()
            win.game_view.quit_song_button.click()
        else:
            win.game_view.player.mediaStatusChanged.emit(QMediaPlayer.EndOfMedia)
            if route == "finish":
                win.result_view.menu_btn.click()
                win.menu_view.play.click()
    QApplication.processEvents()
    assert win.stack.currentWidget() is songs
    if route == "missing":
        assert listing.currentRow() == 0
        assert songs.search_edit.text() == ""
    else:
        assert songs._current_song().path == selected_path
        assert selected_title in songs.info.text()
        assert listing.viewport().rect().contains(listing.visualItemRect(listing.currentItem()))


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080)])
def test_setup_previews_draw_tracks_in_guest_and_player_colors(window, size):
    from apps.desktop.ui.camera_preview import GUEST_COLORS
    from apps.desktop.ui.stage_widgets import PLAYER_COLORS

    win, song = window
    win.resize(*size)
    win._go_player_count(song)
    win._on_player_count(2)
    tracks = {}
    for tid, x in ((20, 20), (10, 100)):
        raw = Pose.from_dict({"left_shoulder": [(x + 10) / 160, 0.4, 0, 1],
                              "right_shoulder": [(x + 30) / 160, 0.4, 0, 1]})
        tracks[tid] = TrackedPerson(tid, (x, 12, 40, 60), raw, raw, raw)
    frame = QImage(160, 90, QImage.Format_RGB32)
    frame.fill(QColor("black"))

    def colors_at(preview, *samples):
        QApplication.processEvents()
        image = preview.grab().toImage()
        width, height = frame.size().scaled(image.size(), Qt.KeepAspectRatio).toTuple()
        x0, y0 = (image.width() - width) // 2, (image.height() - height) // 2
        return [{image.pixelColor(x, y).name() for x in range(x0 + round(cx * width) - 6,
                                                              x0 + round(cx * width) + 6)
                 for y in range(y0 + round(cy * height) - 6, y0 + round(cy * height) + 6)}
                for cx, cy in samples]

    win._on_frame(frame, tracks)
    left, right = (20 / 160, 0.5), (100 / 160, 0.5)
    left_colors, right_colors, _ = colors_at(win.join_view.camera_label, left, right, (0.75, 0.4))
    assert GUEST_COLORS[1] in left_colors and GUEST_COLORS[0] in right_colors

    # Join in the reverse order from the tracks' IDs.
    win.player_manager.claim(20)
    win.player_manager.claim(10)
    win._on_frame(frame, tracks)
    left_colors, right_colors, skeleton = colors_at(
        win.join_view.camera_label, left, right, (0.75, 0.4)
    )
    assert PLAYER_COLORS[0] in left_colors and PLAYER_COLORS[1] in right_colors
    assert PLAYER_COLORS[1] in skeleton
    win._start_calibration_direct()
    win._on_frame(frame, tracks)
    left_colors, right_colors = colors_at(win.calibration_view.camera_label, left, right)
    assert PLAYER_COLORS[0] in left_colors and PLAYER_COLORS[1] in right_colors
    assert frame.pixelColor(20, 45) == QColor("black")


def test_watch_camera_expires_recovers_and_rejects_previous_song_frames(window, monkeypatch):
    win, song = window
    win.current_song = song
    now = 100.0
    monkeypatch.setattr("apps.desktop.ui.game_view.time.monotonic", lambda: now)
    win._start_watching()
    game = win.game_view
    camera = game.watch_camera
    portrait = QImage(180, 320, QImage.Format_RGB32)
    portrait.fill(QColor("wheat"))
    win._on_frame(portrait, None, captured_at=now - 0.1)
    assert camera.isHidden()
    win._on_frame(portrait, None, captured_at=now)
    assert camera.isVisible()
    assert abs(camera.height() * 9 / 16 - camera.width()) <= 1
    game.toggle_pause()
    now += 2.99
    game._tick()
    assert camera.isVisible()
    now += 0.01
    game._tick()
    assert camera.isHidden() and camera._image.isNull()
    win._on_frame(portrait, None, captured_at=now)
    assert camera.isVisible()
    game.quit_song()

    now += 0.1
    win._start_watching()
    win._on_frame(portrait, None, captured_at=now - 0.05)
    assert camera.isHidden() and camera._image.isNull()
    win._on_frame(portrait, None, captured_at=now)
    assert camera.isVisible()


def test_developer_game_keeps_stacked_technical_view(window):
    win, song = window
    win.settings.developer_mode = True
    win.current_song = song
    win.player_manager.claim(3).reference_dancer_id = 0
    win._start_game()
    game = win.game_view
    assert game.video_card.isAncestorOf(game.video_widget)
    assert game.video_widget.geometry().bottom() < game.cam_container.geometry().top()
    assert game.camera_label.isVisible()
    assert "Track 3" in game.player_rows[1][0].text()
    assert not game.cards[1].isVisible()
    assert not game.shared.player_view_request()[1]


def test_opaque_cameras_and_dim_video_glow(window, monkeypatch):
    win, song = window
    win.current_song = song
    win.player_manager.claim(1)
    win._start_game()
    game = win.game_view
    card = game.cards[1]
    preview = card.preview
    camera = QImage(preview.size(), QImage.Format_RGB32)
    camera.fill(QColor("#777777"))
    preview.set_image(camera)
    now = 10.0
    monkeypatch.setattr("apps.desktop.ui.game_view.time.monotonic", lambda: now)
    point = QPoint(4, 35)
    before = game.grab().toImage().pixelColor(point)
    video = QImage(160, 90, QImage.Format_RGB32)
    video.fill(QColor("white"))
    game._on_video_image(video)
    bright = game.grab().toImage().pixelColor(point)
    assert before != bright
    assert 20 < bright.red() < 100
    assert max(game.glow._image.size().toTuple()) <= 72
    assert preview.grab().toImage().pixelColor(preview.rect().center()) == QColor("#777777")
    assert preview.grab().toImage().pixelColor(preview.width() // 2, 1) == QColor(card.color)

    video.fill(QColor("red"))
    now += 0.39
    game._on_video_image(video)
    assert game.grab().toImage().pixelColor(point) == bright
    now += 0.02
    game._on_video_image(video)
    red = game.grab().toImage().pixelColor(point)
    assert red.red() - red.green() >= 25

    game.quit_song()
    win._start_watching()
    assert game.glow._image.isNull()
    win._on_frame(camera, None)
    watch = game.watch_camera
    assert watch.grab().toImage().pixelColor(watch.rect().center()) == QColor("#777777")


def test_pause_mouse_reveal_expires_even_when_focused(window):
    win, song = window
    win.current_song = song
    win._start_watching()
    game = win.game_view
    game.timer.stop()
    assert game.pause_button.isHidden()
    key(Qt.Key_Return)
    key(Qt.Key_Left)
    win.navigation.dispatch("confirm")
    assert not game.paused and QApplication.focusWidget() is None
    QTest.mouseMove(game.video_widget, QPoint(40, 20))
    assert game.pause_button.isVisible() and game._pause_reveal.interval() == 3000
    game.pause_button.setFocus()
    focus_on(game.pause_button)
    assert game.pause_button.y() == game.song_title.y()
    assert game.pause_button.x() > game.song_artist.geometry().right()
    assert game.pause_button.geometry().right() < game.time_label.x()
    QTest.qWait(60)
    QTest.mouseMove(game.video_widget, QPoint(50, 25))
    assert game._pause_reveal.remainingTime() >= 2980
    QTest.qWait(3030)
    assert game.pause_button.isHidden() and QApplication.focusWidget() is None
    key(Qt.Key_Backspace)
    assert game.paused
    key(Qt.Key_Return)
    assert not game.paused and game.pause_button.isHidden()


def test_metadata_elides_with_pause_and_camera_warning(window):
    win, song = window
    song.title = "A long song title " * 20
    win.current_song = song
    win.player_manager.claim(1)
    win._start_game()
    game = win.game_view
    game.reveal_pause_button()
    game.show_camera_warning()
    labels = (game.song_title, game.song_artist, game.camera_warning, game.pause_button, game.time_label)
    assert all(label.isVisible() and label.y() == game.song_title.y() for label in labels)
    assert all(left.geometry().right() < right.x() for left, right in zip(labels, labels[1:]))
    title = game.song_title
    assert title.fontMetrics().elidedText(title.text(), Qt.ElideRight, title.width()).endswith("…")


def test_meter_counts_only_selected_dancers_nonempty_frames_and_animates(window):
    win, song = window
    song.poses = [
        FramePose(0, dancers=[DancerPose(1, JOINTS)]),
        FramePose(1, dancers=[DancerPose(0, JOINTS), DancerPose(1, JOINTS)]),
        FramePose(2, dancers=[DancerPose(1, {})]),
        FramePose(3, dancers=[DancerPose(1, JOINTS)]),
    ]
    win.current_song = song
    win.player_manager.claim(1).reference_dancer_id = 1
    win._start_game()
    game = win.game_view
    game.timer.stop()
    set_tracks(win.shared, [1])
    meter = game.meters[1]
    assert game._star_progress[1].times == (0, 1, 3)
    game._tick_multi(0)
    assert (meter.value, meter.stars) == (1 / 3, 2)
    assert meter._shown < meter.value
    QTest.qWait(420)
    assert meter._shown == meter.value and meter._lit_stars() == meter.stars
    game._tick_multi(2)
    assert (meter.value, meter.stars) == (1 / 3, 2)
    game._tick_multi(3)
    assert meter.value == 1
    assert meter.stars == stars_for_accuracy(game.multi_controllers[1].summary()["accuracy"])


@pytest.mark.parametrize("resume", ["backspace", "enter", "pad"])
def test_resuming_clears_focus_from_hidden_pause_panel(window, resume):
    win, song = window
    win.current_song = song
    win.player_manager.claim(1)
    set_tracks(win.shared, [1])
    win._start_game()
    game = win.game_view
    key(Qt.Key_Backspace)
    focus_on(game.resume_button)
    if resume == "pad":
        win.navigation.dispatch("confirm")
        QApplication.processEvents()
    else:
        key(Qt.Key_Backspace if resume == "backspace" else Qt.Key_Return)
    assert not game.paused and game.timer.isActive()
    assert not game.resume_button.isVisible()
    assert game.pause_button.isHidden()
    assert QApplication.focusWidget() is None
    key(Qt.Key_Return)
    key(Qt.Key_Left)
    win.navigation.dispatch("confirm")
    assert not game.paused and QApplication.focusWidget() is None


@pytest.mark.parametrize(("error", "missing", "expected"), [
    (1.0, False, 1), (0.75, False, 2), (1.0, True, 0),
])
def test_zero_point_meter_matches_results_only_after_full_play(window, monkeypatch, error, missing, expected):
    win, song = window
    win.current_song = song
    win.player_manager.claim(1)
    win._start_game()
    game = win.game_view
    game.timer.stop()
    ctrl = game.multi_controllers[1]
    monkeypatch.setattr(ctrl.comparator, "compare",
                        lambda *_: {"error": error, "tracking": True})
    if missing:
        game._tick_multi(0)
    set_tracks(win.shared, [1])
    game._tick_multi(0)
    meter = game.meters[1]
    assert ctrl.summary()["score"] == 0
    assert meter.stars == 0
    value = meter.value
    game.player.mediaStatusChanged.emit(QMediaPlayer.EndOfMedia)
    assert win.stack.currentWidget() is win.result_view
    assert meter.stars == meter._visible_stars == expected and meter.value == value
    card = win.result_view.findChild(QWidget, "resultCard1")
    stars = next(label.text() for label in card.findChildren(QLabel) if "★" in label.text())
    if not missing:
        assert stars.count("★") == expected
