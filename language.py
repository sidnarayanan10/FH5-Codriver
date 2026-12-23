"""Builds short, punchy rally-style coaching callouts from small word pieces.

There are no complete sentences stored here. Every callout is assembled on the
fly from three modular pieces, kept brief (~5-9 words) so it finishes in ~1.5s:
  observation - what the car is doing  ("Nose pushing wide")
  context     - when it is happening   ("on exit")
  tip         - what to do about it    ("ease throttle")

To change how the co-driver talks, edit the word lists below.
"""

import random
from collections import deque

SUBJECTS = {
    "understeer": ["Nose", "Fronts", "Front end"],
    "rear_traction_loss": ["Rear", "Tail", "Rears"],
    "braking_instability": ["Brakes", "Fronts", "Tires"],
    "bottoming_out": ["Suspension", "Chassis"],
}
ACTIONS = {
    "understeer": ["pushing wide", "washing out", "sliding wide"],
    "rear_traction_loss": ["breaking loose", "stepping out", "spinning up"],
    "braking_instability": ["locking up", "skidding", "losing bite"],
    "bottoming_out": ["bottoming out", "hitting the stops"],
}
INTENSITY = {
    "mild": ["slightly", ""],
    "clear": ["hard", ""],
    "strong": ["badly", "hard"],
}
TREND_ENDINGS = {
    "increasing": ["building"],
    "decreasing": ["settling"],
    "steady": [""],
}
PHASES = {
    "straight": ["on the straight"],
    "braking_zone": ["under braking", "in the brake zone"],
    "corner_entry": ["on entry", "turning in"],
    "mid_corner": ["mid-corner", "at the apex"],
    "corner_exit": ["on exit", "coming out"],
}


def _pedal_words(event):
    """Short tag for what the driver's feet are doing."""
    if event["brake"] > 0.5:
        return ["heavy brake", "hard brake"]
    if event["brake"] > 0.1:
        return ["trail braking"]
    if event["throttle"] > 0.85:
        return ["full throttle", "flat out"]
    if event["throttle"] > 0.45:
        return ["on power"]
    return [""]


def _tip_parts(event, profile):
    """Pick short, direct advice for this situation. Returns (verbs, objects)."""
    condition = event["condition"]
    drive = event["drivetrain"]
    on_power = event["throttle"] > 0.45
    turning = abs(event["lat_g"]) > 0.4
    engine_behind = profile.engine_placement in ("Mid-Engine", "Rear-Engine")

    if condition == "understeer":
        if event["brake"] > 0.1:
            return ["release", "bleed off"], ["brake", "brake pressure"]
        if on_power and drive == "FWD":
            return ["ease", "trim", "lift"], ["throttle", "the gas"]
        if on_power and drive == "AWD":
            return ["delay", "hold back"], ["throttle", "full power"]
        if on_power:  # RWD
            return ["soften", "ease"], ["throttle", "the power"]
        if engine_behind:
            return ["trail", "hold"], ["light brake", "a touch of brake"]
        return ["trim", "drop"], ["entry speed", "speed before turn-in"]

    if condition == "rear_traction_loss":
        if drive == "FWD":
            return ["hold", "keep"], ["steady throttle", "light gas"]
        if engine_behind:
            return ["roll back", "smoothly trim"], ["throttle", "the gas"]
        if drive == "AWD":
            return ["ease", "smooth out"], ["throttle", "power"]
        if event["severity"] >= 0.85:
            return ["back off", "ease off"], ["throttle", "the gas"]
        return ["squeeze", "feed"], ["throttle smoothly", "power gently"]

    if condition == "braking_instability":
        if turning:
            return ["taper", "ease"], ["brake into turn", "brake pressure"]
        return ["back off", "soften"], ["the brake", "brake pedal"]

    return ["take", "pick"], ["a smoother line", "a cleaner line"]


class SentenceBuilder:
    def __init__(self, seed=None):
        self._random = random.Random(seed)
        self._recent = deque(maxlen=14)  # word pieces used lately

    def build(self, event, profile):
        """Return one short, energetic coaching callout for this event."""
        if event["severity"] >= 0.85:
            return self._finish(self._tip(event, profile) + " now!")

        order = self._pick(["watch>tip", "when>watch>tip", "watch+when>tip"])
        observation = self._observation(event)
        tip = self._tip(event, profile)
        if order == "watch>tip":
            return self._finish(f"{observation}, {tip}!")
        if order == "when>watch>tip":
            return self._finish(f"{self._context(event)}, {observation}, {tip}!")
        return self._finish(f"{observation} {self._context(event)}, {tip}!")

    # ---- the three pieces ------------------------------------------------------
    def _observation(self, event):
        condition = event["condition"]
        subject = self._pick(SUBJECTS[condition])
        action = self._pick(ACTIONS[condition])
        severity = event["severity"]
        level = "mild" if severity < 0.45 else "clear" if severity < 0.65 else "strong"
        intensity = self._pick(INTENSITY[level])
        trend = self._pick(TREND_ENDINGS[event["trend"]]) if not intensity else ""
        words = [subject, action, intensity, trend]
        return " ".join(word for word in words if word)

    def _context(self, event):
        phase = self._pick(PHASES[event["phase"]])
        pedal = self._pick(_pedal_words(event))
        return f"{phase}, {pedal}" if pedal and self._random.random() < 0.5 else phase

    def _tip(self, event, profile):
        verbs, objects = _tip_parts(event, profile)
        return f"{self._pick(verbs)} {self._pick(objects)}"

    # ---- helpers ---------------------------------------------------------------
    def _pick(self, options):
        """Choose at random, avoiding pieces used recently."""
        fresh = [option for option in options if option not in self._recent]
        if not fresh:
            history = list(self._recent)
            fresh = [min(options, key=lambda o: max(i for i, h in enumerate(history) if h == o))]
        choice = self._random.choice(fresh)
        if choice:
            self._recent.append(choice)
        return choice

    @staticmethod
    def _finish(text):
        return text[0].upper() + text[1:]
