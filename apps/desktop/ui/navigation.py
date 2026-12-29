"""Shared keyboard and joystick navigation for the desktop play flow."""

import ctypes
import logging
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QAbstractSlider,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QLineEdit,
    QScrollArea,
    QWidget,
)

from apps.desktop.gamepad import PadActions

DIRECTIONS = {
    Qt.Key_Up: "up", Qt.Key_Down: "down", Qt.Key_Left: "left", Qt.Key_Right: "right",
}
OFFSETS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
LOG = logging.getLogger(__name__)


class JoystickInput:
    """Sample pygame-ce joysticks without starting its video or audio systems."""

    def __init__(self):
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
        import pygame

        self.joystick = pygame.joystick
        self._device_error = pygame.error
        extension = Path(self.joystick.__file__)
        # pygame.event.pump() requires its video system. The SDL library
        # already loaded by pygame's joystick module can update it directly.
        if sys.platform == "win32":
            library = extension.parent / "SDL2.dll"
        else:
            library = extension
        self._sdl = ctypes.CDLL(str(library))
        self._refresh = self._sdl.SDL_JoystickUpdate
        self._refresh.argtypes = []
        self._refresh.restype = None
        self._mapping_for_index = self._sdl.SDL_GameControllerMappingForDeviceIndex
        self._mapping_for_index.argtypes = [ctypes.c_int]
        self._mapping_for_index.restype = ctypes.c_void_p
        self._sdl.SDL_free.argtypes = [ctypes.c_void_p]
        self._sdl.SDL_free.restype = None
        self.joystick.init()
        event_state = self._sdl.SDL_JoystickEventState
        event_state.argtypes = [ctypes.c_int]
        event_state.restype = ctypes.c_int
        event_state(0)
        self._mappings = {}

    def _get_mapping(self, index):
        # Read SDL's device bindings as metadata. Input itself is polled
        # through pygame.joystick and needs no SDL controller subsystem.
        pointer = self._mapping_for_index(index)
        if not pointer:
            return {}
        try:
            fields = ctypes.string_at(pointer).decode("utf-8", errors="replace").split(",")
            return dict(field.split(":", 1) for field in fields[2:] if ":" in field)
        finally:
            self._sdl.SDL_free(pointer)

    def states(self):
        self._refresh()
        connected = {}
        for index in range(self.joystick.get_count()):
            try:
                joystick = self.joystick.Joystick(index)
                instance = joystick.get_instance_id()
                mapping = self._mappings.get(instance)
                if mapping is None:
                    mapping = self._get_mapping(index)
                sample = self._read(joystick, mapping)
                connected[instance] = mapping
                yield instance, sample
            except self._device_error:
                # A device can disappear between enumeration and sampling.
                continue
        self._mappings = connected

    @staticmethod
    def _read(joystick, mapping):
        def axis(index):
            return joystick.get_axis(index) if index < joystick.get_numaxes() else 0.0

        def binding(value):
            if value.startswith("b"):
                index = int(value[1:])
                return index < joystick.get_numbuttons() and joystick.get_button(index)
            if value.startswith("h"):
                index, mask = map(int, value[1:].split("."))
                if index < joystick.get_numhats():
                    hx, hy = joystick.get_hat(index)
                    flags = {(0, 1): 1, (1, 0): 2, (0, -1): 4, (-1, 0): 8}
                    return bool(mask & (flags.get((hx, 0), 0) | flags.get((0, hy), 0)))
                return False
            if value.lstrip("+-").startswith("a"):
                index = int(value.lstrip("+-")[1:].rstrip("~"))
                amount = axis(index)
                return -amount if value.endswith("~") or value.startswith("-") else amount
            return 0

        if any(key in mapping for key in ("dpup", "dpdown", "dpleft", "dpright")):
            right, left, up, down = (binding(mapping.get(key, "")) >= 0.5
                                     for key in ("dpright", "dpleft", "dpup", "dpdown"))
            hat = (int(right) - int(left), int(up) - int(down))
        else:
            hat = joystick.get_hat(0) if joystick.get_numhats() else (0, 0)
        return {
            "x": float(binding(mapping.get("leftx", "a0"))),
            "y": float(binding(mapping.get("lefty", "a1"))),
            "hat": hat,
            "a": binding(mapping.get("a", "b0")) >= 0.5,
            "b": binding(mapping.get("b", "b1")) >= 0.5,
            "start": binding(mapping.get("start", "b7")) >= 0.5,
        }


class Navigation(QObject):
    def __init__(self, window, target, activate, go_back):
        super().__init__(window)
        self.window = window
        self.target = target
        self.activate = activate
        self.go_back = go_back
        self._key_direction = None
        self._dispatching = False
        self._pads = {}
        self._poll_timer = QTimer(self, interval=16)
        self._poll_timer.timeout.connect(self._poll)
        self._key_timer = QTimer(self)
        self._key_timer.setTimerType(Qt.PreciseTimer)
        self._key_timer.timeout.connect(self._repeat_key)
        QApplication.instance().installEventFilter(self)
        try:
            self._joysticks = JoystickInput()
        except (ImportError, OSError, AttributeError, RuntimeError) as exc:
            LOG.warning("Controller input unavailable: %s", exc)
        else:
            self._poll_timer.start()

    def _poll(self):
        try:
            devices = dict(self._joysticks.states())
        except (OSError, RuntimeError) as exc:
            self._poll_timer.stop()
            LOG.warning("Controller input unavailable: %s", exc)
            return
        now = time.monotonic()
        self._pads = {i: self._pads.get(i) or PadActions() for i in devices}
        for i, state in devices.items():
            actions = self._pads[i].update(state, now)
            if self.window.isActiveWindow():
                for action in actions:
                    self.dispatch(action)

    def ensure_focus(self):
        root, preferred = self.target()
        current = QApplication.focusWidget()
        if self._valid(current, root):
            return
        if self._valid(preferred, root):
            preferred.setFocus(Qt.OtherFocusReason)
        else:
            controls = self._controls(root)
            if controls:
                controls[0].setFocus(Qt.OtherFocusReason)

    @staticmethod
    def _valid(widget, root):
        return (
            isinstance(widget, QWidget) and (root is widget or root.isAncestorOf(widget))
            and widget.isVisible() and widget.isEnabled() and widget.focusPolicy() != Qt.NoFocus
        )

    def _controls(self, root):
        return [
            widget for widget in root.findChildren(QWidget)
            if isinstance(widget, (QAbstractButton, QAbstractItemView, QLineEdit,
                                   QAbstractSlider, QComboBox, QAbstractSpinBox))
            and not widget.inherits("QScrollBar")
            and self._valid(widget, root)
        ]

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.MouseMove:
            game = self.window.game_view
            if game.isVisible() and isinstance(obj, QWidget) and obj.window() is self.window:
                game.reveal_pause_button()
        if kind == QEvent.WindowDeactivate and obj is self.window:
            self._key_timer.stop()
            self._key_direction = None
        if self._dispatching or kind not in (QEvent.KeyPress, QEvent.KeyRelease):
            return False
        if not isinstance(obj, QWidget) or obj.window() is not self.window:
            return False
        key = event.key()
        is_press = kind == QEvent.KeyPress
        if key == Qt.Key_F11:
            if is_press and not event.isAutoRepeat():
                self.window.toggle_fullscreen()
            return True
        if event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            return False

        focused = QApplication.focusWidget()
        if isinstance(focused, QLineEdit) and key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Backspace):
            return False
        if key in DIRECTIONS:
            if is_press and not event.isAutoRepeat():
                self._key_direction = key
                self._key_timer.start(400)
                self.dispatch(DIRECTIONS[key])
            elif not is_press and not event.isAutoRepeat() and self._key_direction == key:
                self._key_direction = None
                self._key_timer.stop()
            return True
        action = {
            Qt.Key_Return: "confirm", Qt.Key_Enter: "confirm", Qt.Key_Backspace: "back",
        }.get(key)
        if action:
            if is_press and not event.isAutoRepeat():
                self.dispatch(action)
            return True
        return False

    def _repeat_key(self):
        if self._key_direction is not None:
            self._key_timer.start(120)
            self.dispatch(DIRECTIONS[self._key_direction])

    def _send_key(self, widget, key):
        self._dispatching = True
        try:
            QApplication.sendEvent(widget, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier))
        finally:
            self._dispatching = False

    def dispatch(self, action):
        if action in ("back", "start"):
            if action == "back" or self.target()[0] is self.window.game_view or self.window.game_view.paused:
                self.go_back()
            return
        self.ensure_focus()
        root, _ = self.target()
        current = QApplication.focusWidget()
        if not self._valid(current, root):
            return
        if action == "confirm":
            if not self.activate(current):
                if isinstance(current, QAbstractButton):
                    current.click()
                elif isinstance(current, QLineEdit):
                    self._send_key(current, Qt.Key_Return)
            return
        if isinstance(current, QAbstractItemView) and action in ("up", "down"):
            step = -1 if action == "up" else 1
            row = current.currentIndex().row() + step
            if 0 <= row < current.model().rowCount():
                index = current.model().index(row, 0)
                if index.flags() & Qt.ItemIsSelectable:
                    current.setCurrentIndex(index)
                    return
        if isinstance(current, (QAbstractSlider, QComboBox, QAbstractSpinBox)) and action in ("left", "right"):
            decrement = action == "left"
            if isinstance(current, (QComboBox, QAbstractSpinBox)):
                self._send_key(current, Qt.Key_Up if decrement else Qt.Key_Down)
            else:
                self._send_key(current, Qt.Key_Left if decrement else Qt.Key_Right)
            return

        dx, dy = OFFSETS[action]
        origin = current.mapToGlobal(current.rect().center())
        candidates = []
        for control in self._controls(root):
            if control is current:
                continue
            delta = control.mapToGlobal(control.rect().center()) - origin
            forward = QPoint.dotProduct(delta, QPoint(dx, dy))
            sideways = abs(QPoint.dotProduct(delta, QPoint(dy, dx)))
            # Avoid jumping between controls in almost the same row/column
            # due solely to a difference of a few pixels in their centers.
            if forward >= 8:
                candidates.append((forward + 3 * sideways, control))
        if candidates:
            control = min(candidates, key=lambda pair: pair[0])[1]
            control.setFocus(Qt.OtherFocusReason)
            parent = control.parentWidget()
            while parent and parent is not root:
                if isinstance(parent, QScrollArea):
                    parent.ensureWidgetVisible(control)
                parent = parent.parentWidget()
