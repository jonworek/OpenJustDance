"""Pixel geometry for camera views, independent of the display toolkit."""

from math import ceil, exp, floor, isfinite

PLAYER_VIEW_ASPECT = 4 / 5


def _size(height, frame_w, frame_h, aspect):
    height = max(1, min(height, frame_h, round(frame_w / aspect)))
    width = max(1, min(frame_w, round(height * aspect)))
    return width, height


def _place(cx, cy, width, height, frame_w, frame_h):
    x = max(0, min(frame_w - width, round(cx - width / 2)))
    y = max(0, min(frame_h - height, round(cy - height / 2)))
    return x, y, width, height


def player_crop_rect(
    box: tuple[float, float, float, float] | None,
    frame_w: int,
    frame_h: int,
    aspect: float,
) -> tuple[int, int, int, int]:
    """Fit a padded person box into an aspect-locked window."""
    max_w, max_h = _size(frame_h, frame_w, frame_h, aspect)
    if box is None or len(box) == 0 or not all(map(isfinite, box)):
        return _place(frame_w / 2, frame_h / 2, max_w, max_h, frame_w, frame_h)

    x, y, w, h = box
    left, top = max(0, x), max(0, y)
    right, bottom = min(frame_w, x + w), min(frame_h, y + h)
    if left >= right or top >= bottom:
        return player_crop_rect(None, frame_w, frame_h, aspect)
    if (left != x or top != y or right != x + w or bottom != y + h
            or max_w < ceil(right) - floor(left) or max_h < ceil(bottom) - floor(top)):
        return _place(x + w / 2, y + h / 2, max_w, max_h, frame_w, frame_h)

    # Round the padded edges outwards so the integer crop preserves the margin.
    l_pad = max(0, floor(x - w * 0.1))
    r_pad = min(frame_w, ceil(x + w * 1.1))
    t_pad = max(0, floor(y - h * 0.1))
    b_pad = min(frame_h, ceil(y + h * 1.1))
    height = max(ceil(frame_h * 0.35), b_pad - t_pad, round((r_pad - l_pad) / aspect))
    width, height = _size(height, frame_w, frame_h, aspect)
    if width < r_pad - l_pad and height < max_h:
        width, height = _size(height + 1, frame_w, frame_h, aspect)

    def fit_axis(center, length, limit, low, high, padded_low, padded_high):
        if padded_high - padded_low <= length:
            low, high = padded_low, padded_high
        start = max(ceil(high) - length, min(floor(low), round(center - length / 2)))
        return max(0, min(limit - length, start))

    return (
        fit_axis(x + w / 2, width, frame_w, left, right, l_pad, r_pad),
        fit_axis(y + h / 2, height, frame_h, top, bottom, t_pad, b_pad),
        width, height,
    )


class CropFollower:
    """Time-based smoothing with a tracking deadband and a short loss hold."""

    def __init__(self, aspect):
        self.aspect = aspect
        self._size = None
        self._view = None
        self._target = None
        self._box = None
        self._last_seen = None
        self._last_update = None

    def update(self, box_or_None, frame_w, frame_h, now):
        dimensions = frame_w, frame_h
        if dimensions != self._size:
            self._size = dimensions
            self._box = None
            self._last_seen = None
            self._last_update = now
            self._view = None

        previous = self._last_update
        self._last_update = now
        if box_or_None is not None:
            self._last_seen = now
            # Anchor the detector's four measurements before computing a crop.
            # Two readings can span twice the jitter around the true box.
            limits = (frame_w * 0.02, frame_h * 0.02) * 2
            if self._box is None or any(
                abs(new - old) > limit
                for new, old, limit in zip(box_or_None, self._box, limits)
            ):
                self._box = tuple(box_or_None)
                self._target = self._goal(self._box, dimensions)
        else:
            if self._last_seen is not None:
                previous = max(previous, self._last_seen + 1)
            if self._box is not None or self._view is None:
                self._box = None
                self._target = self._goal(None, dimensions)
        if self._view is None:
            self._view = self._target
        elapsed = max(0, now - previous)
        weight = 1 - exp(-elapsed / 0.12)
        self._view = tuple(old + (new - old) * weight for old, new in zip(self._view, self._target))
        cx, cy, height = self._view
        w, h = _size(round(height), frame_w, frame_h, self.aspect)
        return _place(cx, cy, w, h, frame_w, frame_h)

    def _goal(self, box, dimensions):
        x, y, w, h = player_crop_rect(box, *dimensions, self.aspect)
        return x + w / 2, y + h / 2, h
