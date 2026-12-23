"""Decides which problem is worth mentioning, and when to stay quiet.

All timing uses the telemetry clock, not the computer clock, so cooldowns work
the same in live mode, normal replay and instant (--speed 0) replay.
"""

from collections import Counter

# ---- Settings you may want to tweak ----------------------------------------
GLOBAL_COOLDOWN_MS = 5_000  # quiet time between any two callouts
REPEAT_COOLDOWN_MS = 10_000  # quiet time before repeating the same problem
URGENT_COOLDOWN_MS = 2_500  # shorter quiet time for urgent problems
URGENT_SEVERITY = 0.85
NEW_EPISODE_MS = 1_000  # a problem gone this long counts as a new one next time

# Higher = more important when two problems happen together.
PRIORITY = {
    "braking_instability": 1.5,
    "rear_traction_loss": 1.5,
    "understeer": 1.0,
    "bottoming_out": 0.7,
}
# -----------------------------------------------------------------------------


class Instructor:
    def __init__(self):
        self.issue_counts = Counter()  # separate times each problem happened
        self.callout_counts = Counter()  # times we spoke about it
        self._last_seen = {}
        self._last_callout_ms = None
        self._last_by_condition = {}
        self._last_now = None

    def choose(self, events, now_ms):
        """Return the one event to talk about now, or None to stay quiet."""
        if self._last_now is not None and now_ms < self._last_now:
            # The game clock restarted, so the old times mean nothing.
            self._last_seen.clear()
            self._last_by_condition.clear()
            self._last_callout_ms = None
        self._last_now = now_ms

        for event in events:
            self._count(event["condition"], now_ms)

        ready = [event for event in events if self._is_ready(event, now_ms)]
        if not ready:
            return None
        best = max(ready, key=self._importance)
        self._last_callout_ms = now_ms
        self._last_by_condition[best["condition"]] = now_ms
        self.callout_counts[best["condition"]] += 1
        return best

    @staticmethod
    def is_urgent(event):
        return event["severity"] >= URGENT_SEVERITY

    @staticmethod
    def _importance(event):
        return event["severity"] * event["confidence"] * PRIORITY[event["condition"]]

    def _count(self, condition, now_ms):
        """Count one long slide as a single issue, not 60 per second."""
        last = self._last_seen.get(condition)
        if last is None or now_ms - last > NEW_EPISODE_MS:
            self.issue_counts[condition] += 1
        self._last_seen[condition] = now_ms

    def _is_ready(self, event, now_ms):
        """Check both cooldown timers."""
        last_same = self._last_by_condition.get(event["condition"])
        if last_same is not None and now_ms - last_same < REPEAT_COOLDOWN_MS:
            return False
        if self._last_callout_ms is None:
            return True
        wait = URGENT_COOLDOWN_MS if self.is_urgent(event) else GLOBAL_COOLDOWN_MS
        return now_ms - self._last_callout_ms >= wait
