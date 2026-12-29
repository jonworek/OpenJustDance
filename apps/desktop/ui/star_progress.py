"""Dance-frame progress and star thresholds without Qt."""

from bisect import bisect_right

STAR_THRESHOLDS = (20, 40, 60, 80)


def stars_for_accuracy(accuracy: float) -> int:
    return 1 + sum(accuracy >= threshold for threshold in STAR_THRESHOLDS)


class StarProgress:
    def __init__(self, times):
        self.times = tuple(sorted(times))
        self.value = 0.0
        self.stars = 0

    def scored(self, time_s, accuracy, score):
        share = bisect_right(self.times, time_s) / len(self.times) if self.times else 0
        self.value = max(self.value, min(1.0, accuracy / 100 * share))
        if score > 0:
            self.stars = stars_for_accuracy(self.value * 100)
        return self.value, self.stars

    def finish_zero_score(self, accuracy):
        """Use Results' thresholds at the handoff after a tracked zero-point song."""
        self.stars = stars_for_accuracy(accuracy)
        return self.stars
