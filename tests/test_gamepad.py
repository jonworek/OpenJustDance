"""SDL-like state to navigation actions, including exact repeat timings."""

from apps.desktop.gamepad import PadActions


def state(**values):
    return {"x": 0.0, "y": 0.0, "hat": (0, 0), "a": False, "b": False, "start": False} | values


def test_stick_dead_zone_hat_and_button_edges():
    pad = PadActions()
    assert pad.update(state(x=0.49), 0) == []
    assert pad.update(state(x=0.5, a=True), 0.1) == ["right", "confirm"]
    assert pad.update(state(x=-1, a=True, b=True), 0.2) == ["left", "back"]
    assert pad.update(state(y=1, a=True, b=True, start=True), 0.3) == ["down", "start"]
    assert pad.update(state(y=1, hat=(0, 1), a=True, b=True, start=True), 0.4) == ["up"]
    assert pad.update(state(), 1) == []
    assert pad.update(state(hat=(0, -1), a=True, b=True, start=True), 1.1) == [
        "down", "confirm", "back", "start",
    ]


def test_direction_repeats_at_400_then_120_ms_and_buttons_do_not_repeat():
    pad = PadActions()
    held = state(y=-0.8, a=True, b=True, start=True)
    assert pad.update(held, 0) == ["up", "confirm", "back", "start"]
    for now, expected in [(0.399, []), (0.4, ["up"]), (0.519, []), (0.52, ["up"]),
                          (0.639, []), (0.64, ["up"])]:
        assert pad.update(held, now) == expected
    assert pad.update(state(), 0.65) == []
    assert pad.update(held, 0.66) == ["up", "confirm", "back", "start"]
