"""Geometry and timing contracts for the player camera view."""

import random
import sys

import pytest

from apps.desktop.ui.player_crop import CropFollower, player_crop_rect


def assert_crop(rect, width, height, aspect):
    x, y, w, h = rect
    assert all(isinstance(value, int) for value in rect)
    assert 0 <= x < x + w <= width
    assert 0 <= y < y + h <= height
    assert abs(w - h * aspect) <= 2
    if width >= height * 0.35 * aspect:
        assert h >= height * 0.35


@pytest.mark.parametrize("aspect", [0.5, 0.8, 1.0, 16 / 9, 3.5])
@pytest.mark.parametrize("dimensions", [(1280, 720), (720, 1280), (641, 481)])
def test_valid_geometry_and_centered_fallback(aspect, dimensions):
    width, height = dimensions
    centered = player_crop_rect(None, width, height, aspect)
    assert_crop(centered, width, height, aspect)
    x, y, w, h = centered
    assert abs(2 * x + w - width) <= 1
    assert abs(2 * y + h - height) <= 1
    assert abs(w - width) <= 1 or abs(h - height) <= 1
    for invalid in ((0, 0, 0, 0), (10, 10, -2, 4), (-10, -20, 10, 20), (width, 5, 10, 20)):
        assert player_crop_rect(invalid, width, height, aspect) == centered


@pytest.mark.parametrize("box", [(300, 220, 160, 200), (5, 6, 160, 200), (475, 270, 160, 200)])
def test_contains_padded_box_or_all_margins_that_fit(box):
    width, height = 640, 480
    x, y, w, h = player_crop_rect(box, width, height, 0.8)
    bx, by, bw, bh = box
    assert_crop((x, y, w, h), width, height, 0.8)
    assert x <= max(0, bx - 0.1 * bw)
    assert y <= max(0, by - 0.1 * bh)
    assert x + w >= min(width, bx + 1.1 * bw)
    assert y + h >= min(height, by + 1.1 * bh)


def test_insufficient_space_keeps_available_margin_then_centers_on_oversized_box():
    largest = player_crop_rect(None, 640, 480, 0.8)
    x, y, w, h = player_crop_rect((100, 10, 370, 460), 640, 480, 0.8)
    assert (w, h) == largest[2:]
    assert x <= 100 and x + w >= 470
    assert y == 0
    x, y, w, h = player_crop_rect((10, 80, 510, 300), 640, 480, 0.8)
    assert (w, h) == largest[2:]
    assert x + w / 2 == 265
    assert y == 0

    partial = player_crop_rect((-10, 300, 90, 160), 640, 480, 0.8)
    assert partial == (0, 0, *largest[2:])


def test_follower_settles_filters_jitter_and_holds_then_releases_view():
    dimensions = (1280, 720)
    follower = CropFollower(0.8)
    first = (140, 170, 120, 280)
    original = follower.update(first, *dimensions, 0)
    for i in range(1, 16):
        jitter = (-1) ** i
        assert follower.update((140 + jitter * 12, 170 + jitter * 7, 120, 280),
                               *dimensions, i / 15) == original
    moving = (750, 195, 110, 310)
    target = player_crop_rect(moving, *dimensions, 0.8)
    for i in range(16, 31):
        current = follower.update(moving, *dimensions, i / 15)
        assert_crop(current, *dimensions, 0.8)
    assert max(abs(a - b) for a, b in zip(current, target)) <= 1
    assert follower.update(None, *dimensions, 3.0) == current
    released = follower.update(None, *dimensions, 3.2)
    assert current != released != player_crop_rect(None, *dimensions, 0.8)
    assert follower.update(None, *dimensions, 4.0) == player_crop_rect(None, *dimensions, 0.8)
    assert_crop(follower.update(None, 640, 480, 4.1), 640, 480, 0.8)


def test_crop_and_pad_modules_import_without_qt_or_pygame():
    from subprocess import run

    code = """
import sys
from apps.desktop.ui.player_crop import CropFollower
from apps.desktop.gamepad import PadActions
assert not any(name.startswith(('PySide6', 'pygame')) for name in sys.modules)
"""
    run([sys.executable, "-c", code], check=True)

@pytest.mark.parametrize("width,height", [(1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)])
def test_combined_position_and_size_jitter_stays_still(width, height):
    rng = random.Random(10)
    base = (500 * width / 1280, 150 * height / 720,
            240 * width / 1280, 420 * height / 720)
    limits = (width * 0.01, height * 0.01) * 2
    follower = CropFollower(4 / 5)
    views = []
    for tick in range(300):
        box = tuple(value + rng.uniform(-limit, limit) for value, limit in zip(base, limits))
        views.append(follower.update(box, width, height, tick / 15))
    assert len(set(views[-75:])) == 1
