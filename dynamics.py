"""Watches the last half second of driving and spots mistakes.

Each detector produces a "score": below 1.0 is normal, 1.0 is the trigger
point, and higher is worse. A score has to stay above 1.0 for 200 ms before it
becomes an event, so small bumps are ignored.

Only plain Python math is used here. The window holds about 30 frames, and for
lists that short it is quicker than converting to numpy arrays every frame.
"""

from collections import deque

G = 9.80665
MPS_TO_MPH = 2.23694

# ---- Settings you may want to tweak ----------------------------------------
WINDOW_MS = 500  # how much driving history to keep
RECENT_MS = 150  # short average that smooths out noise
MIN_SPEED_MPS = 8.0  # ignore parking-lot speeds (about 18 mph)
MIN_EVENT_MS = 200  # a problem must last this long
DROPOUT_MS = 60  # a flicker shorter than this does not restart the timer

UNDERSTEER_STEER = 0.25  # must be steering at least this much
UNDERSTEER_DEFICIT = 0.15  # car turns 15% less than the steering asks for
FRONT_SLIP_LIMIT = 0.35  # average front slip that counts as elevated
COMBINED_SLIP_LIMIT = 1.0  # live only: beyond 1.0 the tire has let go

REAR_THROTTLE = 0.45
REAR_SLIP_LIMIT = {"RWD": 0.35, "AWD": 0.50, "FWD": 0.70}  # lower = more sensitive

HARD_BRAKE = 0.5
LOCK_SLIP = 0.8  # braking slip deeper than this is close to locking
YAW_WOBBLE = 0.12  # rad/s of side-to-side twitching

BOTTOM_TRAVEL = 0.97
BOTTOM_FRAMES = 3  # frames at the limit needed inside the window

# Tightest turn per unit of steering at low speed (1/metres), from the Civic logs.
MAX_CURVATURE = 0.06
# Full steering asks for a bit more turning than the tires can deliver. That is
# what lets us notice full lock with sliding fronts. Raise for more callouts.
STEER_OVERASK = 1.25
# -----------------------------------------------------------------------------

CONDITIONS = (
    "understeer",
    "rear_traction_loss",
    "braking_instability",
    "bottoming_out",
)


def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def _mean(values):
    values = list(values)
    return sum(values) / len(values) if values else 0.0


class DynamicsAnalyzer:
    """Feed it frames with update(); it returns the problems happening right now."""

    def __init__(self, profile):
        self.set_profile(profile)

    def set_profile(self, profile):
        """Switch to a different car and forget everything about the old one."""
        self.profile = profile
        # Upgraded tires can grip far better than stock, and dirt far worse.
        # This multiplier starts at stock and adapts while you drive.
        self.grip_scale = 1.0
        self.phase = "straight"
        self.reset()

    def reset(self):
        """Forget recent frames (used after pauses, rewinds and car switches)."""
        self.frames = deque()
        self.scores = {name: deque() for name in CONDITIONS}  # (time, score)
        self.started = {name: None for name in CONDITIONS}
        self.last_active = {name: None for name in CONDITIONS}

    # ---- main entry point ----------------------------------------------------
    def update(self, frame):
        """Add one frame and return a list of event dictionaries (often empty)."""
        now = frame.timestamp_ms
        if self.frames:
            gap = now - self.frames[-1].timestamp_ms
            if gap < 0 or gap > WINDOW_MS:  # rewind, pause or loading screen
                self.reset()
        if frame.speed_mps < MIN_SPEED_MPS:
            self.reset()
            self.phase = "straight"
            return []

        self.frames.append(frame)
        while now - self.frames[0].timestamp_ms > WINDOW_MS:
            self.frames.popleft()
        recent = [f for f in self.frames if now - f.timestamp_ms <= RECENT_MS]

        steer = _mean(f.steer_input for f in recent)
        lat_g = _mean(abs(f.lat_accel_g) for f in recent)
        grip = self.expected_grip(frame.speed_mps)
        cornering = lat_g > 0.25 * grip or (
            abs(steer) > UNDERSTEER_STEER and lat_g > 0.12 * grip
        )
        self.phase = self._find_phase(frame, lat_g, cornering)

        scores = {
            "understeer": self._understeer(frame, recent, steer, grip, cornering),
            "rear_traction_loss": self._rear_loss(frame, recent, cornering),
            "braking_instability": self._braking(frame, recent),
            "bottoming_out": self._bottoming(),
        }
        # Rumble strips shake the tires and fake slip. Bottoming out is still real.
        if frame.wheel_on_rumble_strip and any(frame.wheel_on_rumble_strip):
            for name in CONDITIONS[:3]:
                scores[name] = 0.0

        self._learn_grip(recent, steer, lat_g, grip)
        events = []
        for name, score in scores.items():
            event = self._track(name, score, frame)
            if event:
                events.append(event)
        return events

    # ---- grip ----------------------------------------------------------------
    def expected_grip(self, speed_mps):
        """Cornering g this car should manage, blending G60 to G120 by speed."""
        blend = _clamp((speed_mps * MPS_TO_MPH - 60.0) / 60.0)
        stock = self.profile.g60 + (self.profile.g120 - self.profile.g60) * blend
        return stock * self.grip_scale

    def _learn_grip(self, recent, steer, lat_g, grip):
        """Raise the grip estimate quickly, and lower it slowly on loose ground."""
        if len(recent) < 3:
            return
        if lat_g > grip:
            self.grip_scale = min(2.5, self.grip_scale * (1 + 0.2 * (lat_g / grip - 1)))
        elif abs(steer) > 0.9 and self._front_slip(recent) > 1.0:
            # Full steering with sliding fronts: this is all the grip there is.
            self.grip_scale = max(0.5, self.grip_scale * (1 - 0.001 * (1 - lat_g / grip)))

    # ---- driving phase --------------------------------------------------------
    def _find_phase(self, frame, lat_g, cornering):
        if not cornering:
            return "braking_zone" if frame.brake > 0.1 else "straight"
        if frame.brake > 0.1:
            return "corner_entry"
        # Compare cornering force now with the start of the window.
        change = lat_g - abs(self.frames[0].lat_accel_g)
        if frame.throttle > 0.45 and (frame.long_accel_g > 0.1 or change < -0.15):
            return "corner_exit"
        if frame.throttle < 0.3 and change > 0.25:
            return "corner_entry"
        return "mid_corner"

    # ---- the four detectors ---------------------------------------------------
    def _front_slip(self, recent):
        """Front slip compared with its limit (1.0 = elevated)."""
        # Nose-heavy cars overload the front tires sooner, so trigger earlier.
        nose_heavy = self.profile.weight_dist_front - 0.52
        limit = FRONT_SLIP_LIMIT * _clamp(1.0 - nose_heavy, 0.8, 1.2)
        slip = _mean(sum(map(abs, f.tire_slip_ratio[:2])) / 2 for f in recent) / limit
        if recent[-1].tire_combined_slip:
            combined = _mean(sum(map(abs, f.tire_combined_slip[:2])) / 2 for f in recent)
            slip = max(slip, combined / COMBINED_SLIP_LIMIT)
        return slip

    def _understeer(self, frame, recent, steer, grip, cornering):
        if not cornering or min(abs(steer), abs(frame.steer_input)) < UNDERSTEER_STEER:
            return 0.0
        yaw = _mean(f.yaw_rate for f in recent)
        if yaw * steer < 0:
            return 0.0  # countersteering: that is a slide, not understeer
        if frame.tire_slip_angle:
            front = sum(map(abs, frame.tire_slip_angle[:2]))
            rear = sum(map(abs, frame.tire_slip_angle[2:]))
            if rear > front:
                return 0.0  # the rear is sliding more than the front

        # How fast should the car rotate? Limited by steering at low speed and
        # by tire grip at high speed.
        speed = frame.speed_mps
        steer_avg = abs(_mean(f.steer_input for f in self.frames))
        expected = steer_avg * min(MAX_CURVATURE * speed, STEER_OVERASK * grip * G / speed)
        if expected < 0.05:
            return 0.0
        deficit = 1.0 - abs(yaw) / expected
        # BOTH signs are needed, so the weaker one decides the score.
        return min(deficit / UNDERSTEER_DEFICIT, self._front_slip(recent))

    def _rear_loss(self, frame, recent, cornering):
        if frame.throttle <= REAR_THROTTLE or not cornering:
            return 0.0
        drivetrain = self.profile.drivetrain
        if drivetrain == "FWD":
            # Power cannot spin undriven rear wheels, and hard cornering often
            # lifts the inside one. So both rear tires must be slipping.
            slip = _mean(min(map(abs, f.tire_slip_ratio[2:])) for f in recent)
        else:
            # Only positive slip is wheelspin.
            slip = _mean(sum(max(0.0, s) for s in f.tire_slip_ratio[2:]) / 2 for f in recent)
        limit = REAR_SLIP_LIMIT[drivetrain]
        # A light rear end breaks loose sooner.
        limit *= _clamp(1.0 - (self.profile.weight_dist_front - 0.52), 0.8, 1.2)
        score = slip / limit
        if frame.tire_combined_slip and frame.tire_slip_angle:
            front = sum(map(abs, frame.tire_slip_angle[:2]))
            rear = sum(map(abs, frame.tire_slip_angle[2:]))
            if rear > front:  # the tail really is stepping out sideways
                combined = _mean(sum(map(abs, f.tire_combined_slip[2:])) / 2 for f in recent)
                score = max(score, combined / COMBINED_SLIP_LIMIT)
        return score

    def _braking(self, frame, recent):
        if frame.brake <= HARD_BRAKE:
            return 0.0
        # Add up how far each tire is past the limit. Each wheel is capped, so
        # one lifted wheel (which reads -9) does not look like a disaster.
        lock = _mean(
            sum(_clamp(-s - LOCK_SLIP, 0.0, 1.2) for s in f.tire_slip_ratio)
            for f in recent
        )
        score = lock / 0.8

        # Wobble: the car twitches left and right without being steered.
        if len(self.frames) >= 6 and all(abs(f.steer_input) < 0.3 for f in self.frames):
            yaws = [f.yaw_rate for f in self.frames]
            average = _mean(yaws)
            swing = _mean((y - average) ** 2 for y in yaws) ** 0.5
            if min(yaws) < -0.05 and max(yaws) > 0.05:
                score = max(score, swing / YAW_WOBBLE)
        return score

    def _bottoming(self):
        hits = sum(max(f.susp_travel_norm) >= BOTTOM_TRAVEL for f in self.frames)
        return hits / BOTTOM_FRAMES

    # ---- turning scores into events -------------------------------------------
    def _track(self, name, score, frame):
        """Apply the 200 ms rule, then build the event dictionary."""
        now = frame.timestamp_ms
        history = self.scores[name]
        history.append((now, score))
        while now - history[0][0] > WINDOW_MS:
            history.popleft()

        if score < 1.0:
            last = self.last_active[name]
            if last is None or now - last > DROPOUT_MS:
                self.started[name] = None
            return None

        self.last_active[name] = now
        if self.started[name] is None:
            self.started[name] = now
        lasted = now - self.started[name]
        if lasted < MIN_EVENT_MS:
            return None

        # Severity uses a short average so one spike cannot look urgent.
        level = _mean(s for t, s in history if now - t <= MIN_EVENT_MS)
        severity = _clamp(0.35 + 0.25 * (level - 1.0))
        if name == "bottoming_out":
            severity = min(severity, 0.8)  # a hard landing is never urgent
        confidence = 0.5 + 0.3 * _clamp(lasted / 500.0) + 0.1 * _clamp(level - 1.0)
        if frame.tire_combined_slip:
            confidence += 0.1  # live data has more evidence to go on

        return {
            "condition": name,
            "phase": self.phase,
            "severity": round(severity, 3),
            "trend": self._trend(history),
            "throttle": round(_clamp(frame.throttle), 3),
            "brake": round(_clamp(frame.brake), 3),
            "lat_g": round(frame.lat_accel_g, 3),
            "speed_mph": round(frame.speed_mps * MPS_TO_MPH, 1),
            "drivetrain": self.profile.drivetrain,
            "confidence": round(_clamp(confidence), 3),
            "timestamp_ms": now,
        }

    @staticmethod
    def _trend(history):
        """Compare the last 100 ms with the 100 ms before it."""
        now = history[-1][0]
        newer = _mean(s for t, s in history if now - t <= 100)
        older = _mean(s for t, s in history if 100 < now - t <= 200)
        if newer > older * 1.15:
            return "increasing"
        if newer < older * 0.85:
            return "decreasing"
        return "steady"
