"""Builds coaching sentences from small word pieces.

There are no complete sentences stored here. Every callout is assembled from:
  observation - what the car is doing  ("the nose is pushing wide badly")
  context     - when it is happening   ("on corner exit at full throttle")
  tip         - what to do about it    ("ease the throttle so the fronts can bite")

To change how the co-driver talks, edit the word lists below.
"""

import random
from collections import deque

# (subject, is/are)
SUBJECTS = {
    "understeer": [("the nose", "is"), ("the front end", "is"), ("the front tires", "are")],
    "rear_traction_loss": [("the rear", "is"), ("the tail", "is"), ("the rear tires", "are")],
    "braking_instability": [("the tires", "are"), ("the wheels", "are")],
    "bottoming_out": [("the suspension", "is"), ("the chassis", "is")],
}
ACTIONS = {
    "understeer": ["pushing wide", "washing out", "sliding wide"],
    "rear_traction_loss": ["breaking loose", "losing grip", "stepping out"],
    "braking_instability": ["locking up", "losing bite", "skidding"],
    "bottoming_out": ["bottoming out", "hitting its stops", "running out of travel"],
}
INTENSITY = {
    "mild": ["a little", "slightly"],
    "clear": ["quite a bit", "noticeably"],
    "strong": ["badly", "a lot"],
}
TREND_ENDINGS = {
    "increasing": ["and building", "and getting worse"],
    "decreasing": ["but settling", "but easing off"],
    "steady": [""],
}
PHASES = {
    "straight": ["on the straight", "in a straight line"],
    "braking_zone": ["in the braking zone", "slowing for the corner"],
    "corner_entry": ["on corner entry", "turning in"],
    "mid_corner": ["mid-corner", "through the middle of the corner"],
    "corner_exit": ["on corner exit", "coming out of the corner"],
}


def _pedal_words(event):
    """Describe what the driver's feet are doing."""
    if event["brake"] > 0.5:
        return ["hard on the brakes", "with heavy braking"]
    if event["brake"] > 0.1:
        return ["trailing the brake", "with some brake on"]
    if event["throttle"] > 0.85:
        return ["at full throttle", "flat on the gas"]
    if event["throttle"] > 0.45:
        return ["on the power", "with the throttle open"]
    if event["throttle"] > 0.1:
        return ["on light throttle", "with a little gas"]
    return ["off the pedals", "while coasting"]


def _tip_parts(event, profile):
    """Pick advice for this situation. Returns (verbs, objects, reasons)."""
    condition = event["condition"]
    drive = event["drivetrain"]
    on_power = event["throttle"] > 0.45
    turning = abs(event["lat_g"]) > 0.4
    engine_behind = profile.engine_placement in ("Mid-Engine", "Rear-Engine")
    nose_heavy = profile.weight_dist_front >= 0.57

    if condition == "understeer":
        if event["brake"] > 0.1:
            return (
                ["release", "bleed off"],
                ["the brake sooner", "some brake pressure"],
                ["so the fronts can steer", "to free up front grip"],
            )
        if on_power and drive == "FWD":
            # The front tires are pulling AND steering, so they need less work.
            return (
                ["ease", "trim", "breathe off"],
                ["the throttle", "the gas"],
                ["so the fronts can steer", "until the nose bites"]
                + (["to help that heavy nose turn"] if nose_heavy else []),
            )
        if on_power and drive == "AWD":
            return (
                ["hold back", "delay"],
                ["the throttle", "full power"],
                ["until the car rotates", "until the nose points at the exit"],
            )
        if on_power:  # RWD: power pushes the nose wide
            return (
                ["soften", "ease"],
                ["the throttle", "your power application"],
                ["to put weight back on the nose", "until the front grips"],
            )
        if engine_behind:
            return (
                ["carry", "hold"],
                ["a touch of brake into the turn", "light brake pressure longer"],
                ["to load that light front end", "to plant the nose"],
            )
        return (
            ["bring down", "reduce"],
            ["your entry speed", "the speed before turn-in"],
            ["so the fronts can bite", "to give the front tires a chance"],
        )

    if condition == "rear_traction_loss":
        if drive == "FWD":  # lifting off would swing the tail out further
            return (
                ["keep", "hold"],
                ["a steady throttle", "the gas gently on"],
                ["to pull the car straight", "so the rear settles"],
            )
        if engine_behind:  # snapping off the gas makes it spin like a pendulum
            return (
                ["gently roll back", "smoothly trim"],
                ["the throttle", "the power"],
                ["without snapping it shut", "to keep the engine weight from swinging"],
            )
        if drive == "AWD":
            return (
                ["ease", "smooth out"],
                ["the throttle", "your power application"],
                ["so all four tires hook up", "and let the car pull straight"],
            )
        if event["severity"] >= 0.85:  # already sliding: less power, right away
            return (["ease off", "back off"], ["the throttle", "the gas"], ["to catch the rear"])
        return (
            ["squeeze", "feed in"],
            ["the throttle more gradually", "the power more smoothly"],
            ["so the rear hooks up", "as you unwind the wheel"],
        )

    if condition == "braking_instability":
        if turning:
            return (
                ["ease", "taper"],
                ["the brake as you turn", "brake pressure into the corner"],
                ["to settle the light rear end"] if nose_heavy else ["to steady the car"],
            )
        return (
            ["soften", "back off"],
            ["the brake pedal", "your brake pressure"],
            ["until the tires roll again", "to get the grip back"],
        )

    return (  # bottoming_out
        ["pick", "take"],
        ["a smoother line", "a gentler path over the bumps"],
        ["or raise the ride height", "or try stiffer springs"],
    )


class SentenceBuilder:
    def __init__(self, seed=None):
        self._random = random.Random(seed)
        self._recent = deque(maxlen=14)  # word pieces used lately

    def build(self, event, profile):
        """Return one coaching sentence for this event."""
        if event["severity"] >= 0.85:
            return self._finish([self._tip(event, profile, short=True) + " now"])

        # Bringing the order through _pick() stops the same shape repeating.
        order = self._pick(["watch>tip", "when>watch>tip", "watch+when>tip"])
        tip = self._tip(event, profile)
        if order == "watch>tip":
            return self._finish([self._observation(event), tip])
        # With the context included, leave the trend out so it stays quick to say.
        observation = self._observation(event, with_trend=False)
        if order == "when>watch>tip":
            return self._finish([f"{self._context(event)}, {observation}", tip])
        return self._finish([f"{observation} {self._context(event)}", tip])

    # ---- the three pieces ------------------------------------------------------
    def _observation(self, event, with_trend=True):
        condition = event["condition"]
        subject, verb = self._pick(SUBJECTS[condition])
        action = self._pick(ACTIONS[condition])
        severity = event["severity"]
        level = "mild" if severity < 0.45 else "clear" if severity < 0.65 else "strong"
        words = [subject, verb, action, self._pick(INTENSITY[level])]
        if with_trend:
            words.append(self._pick(TREND_ENDINGS[event["trend"]]))
        return " ".join(word for word in words if word)

    def _context(self, event):
        return f"{self._pick(PHASES[event['phase']])}, {self._pick(_pedal_words(event))}"

    def _tip(self, event, profile, short=False):
        verbs, objects, reasons = _tip_parts(event, profile)
        tip = f"{self._pick(verbs)} {self._pick(objects)}"
        return tip if short else f"{tip} {self._pick(reasons)}"

    # ---- helpers ---------------------------------------------------------------
    def _pick(self, options):
        """Choose at random, avoiding pieces used recently."""
        fresh = [option for option in options if option not in self._recent]
        if not fresh:  # everything was used lately, so take the oldest
            history = list(self._recent)
            fresh = [min(options, key=lambda o: max(i for i, h in enumerate(history) if h == o))]
        choice = self._random.choice(fresh)
        if choice:
            self._recent.append(choice)
        return choice

    @staticmethod
    def _finish(parts):
        """Capitalise each part and join them with full stops."""
        return " ".join(part[0].upper() + part[1:] + "." for part in parts)
