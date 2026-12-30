"""The live display samples the choreography timeline independently of Qt."""

import pytest

from apps.desktop.ui.star_progress import StarProgress, stars_for_accuracy


@pytest.mark.parametrize(("accuracy", "expected"), [(0, 1), (20, 2), (40, 3), (60, 4), (80, 5)])
def test_meter_uses_result_thresholds(accuracy, expected):
    meter = StarProgress([0, 1])
    assert (meter.value, meter.stars) == (0, 0)
    if not accuracy:
        assert meter.scored(1, accuracy, 0) == (0, 0)
    else:
        assert meter.scored(1, accuracy, 1)[1] == expected == stars_for_accuracy(accuracy)


def test_meter_samples_passed_dance_frames_and_never_goes_back():
    meter = StarProgress([1, 3, 10, 20])
    assert meter.scored(1, 40, 5) == (0.1, 1)
    assert meter.scored(3, 80, 8) == (0.4, 3)
    assert meter.scored(10, 30, 10) == (0.4, 3)
    assert meter.scored(20, 80, 15) == (0.8, 5)
