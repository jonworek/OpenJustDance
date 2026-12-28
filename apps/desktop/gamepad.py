"""Convert a sampled controller state into discrete navigation actions."""

from math import hypot


class PadActions:
    def __init__(self):
        self._direction = None
        self._repeat_at = 0.0
        self._pressed = set()

    def update(self, state: dict, now: float) -> list[str]:
        actions = []
        x, y = state["x"], state["y"]
        hx, hy = state["hat"]
        if hx or hy:
            x, y = hx, -hy
        direction = None
        if hypot(x, y) >= 0.5:
            if abs(y) >= abs(x):
                direction = "down" if y > 0 else "up"
            else:
                direction = "right" if x > 0 else "left"
        if direction != self._direction:
            self._direction = direction
            self._repeat_at = now + 0.4
            if direction:
                actions.append(direction)
        elif direction and now + 1e-9 >= self._repeat_at:
            actions.append(direction)
            deadline = self._repeat_at + 0.12
            self._repeat_at = deadline if deadline > now else now + 0.12

        pressed = set()
        for key, action in (("a", "confirm"), ("b", "back"), ("start", "start")):
            if state[key]:
                pressed.add(key)
                if key not in self._pressed:
                    actions.append(action)
        self._pressed = pressed
        return actions
