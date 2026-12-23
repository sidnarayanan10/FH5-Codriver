"""Forza Horizon 5 co-driver: watches your driving and gives spoken tips.

Replay a recording:  python codriver.py --replay data/CivicRun1_baseline.csv --car "Civic"
Drive live:          python codriver.py --live --port 20044
"""

import argparse
import sys
from pathlib import Path

import cars
from dynamics import MPS_TO_MPH, DynamicsAnalyzer
from instructor import Instructor
from language import SentenceBuilder
from telemetry import live_stream, replay_stream
from telemetry_logger import DEFAULT_PORT
from voice import Speaker


def build_parser():
    parser = argparse.ArgumentParser(description="Offline driving co-driver for Forza Horizon 5.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--live", action="store_true", help="Listen to the running game.")
    source.add_argument("--replay", type=Path, metavar="CSV", help="Play back a recorded CSV.")
    parser.add_argument("--car", help='Car name for replay, e.g. "Civic" or "2018 Civic".')
    parser.add_argument("--speed", type=float, default=1.0, help="Replay speed (0 = instant).")
    parser.add_argument("--host", default="0.0.0.0", help="Address to listen on (default 0.0.0.0).")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"UDP port (default {DEFAULT_PORT}).")
    parser.add_argument("--no-voice", action="store_true", help="Print callouts without speaking.")
    parser.add_argument("--debug", action="store_true", help="Show live stats and detected events.")
    return parser


def pick_replay_car(query):
    """Find the car named on the command line. Returns None if nothing matches."""
    if not query:
        print("No --car given, so using average car specs.")
        return cars.get_profile(None)
    matches = cars.search_cars(query)
    if not matches:
        return None
    if len(matches) > 1:
        print(f'{len(matches)} cars match "{query}". Using the first; add a year to choose another:')
        for profile in matches[:8]:
            print(f"    {profile.name} ({profile.drivetrain})")
    return matches[0]


def print_car(profile, heading="Car"):
    modified = "  (modified)" if profile.is_modified else ""
    print(f"{heading + ':':<12}{profile.name}{modified}")
    print(f"  Drivetrain: {profile.drivetrain}, {profile.engine_placement}")
    print(f"  Class:      {profile.car_class} {profile.pi}")
    print(f"  Weight:     {profile.weight_lbs:,.0f} lb ({profile.weight_dist_front:.0%} front)")
    print(f"  Grip:       G60 {profile.g60:.2f} g, G120 {profile.g120:.2f} g (stock)")


class CoDriver:
    """Connects the pieces: frame -> events -> decision -> sentence -> voice."""

    def __init__(self, profile, speaker, debug=False):
        self.profile = profile
        self.speaker = speaker
        self.debug = debug
        self.analyzer = DynamicsAnalyzer(profile or cars.get_profile(None))
        self.instructor = Instructor()
        self.language = SentenceBuilder()
        self.live_key = None
        self.previous_ms = None
        self.elapsed_ms = 0
        self.next_stats_ms = 0
        self.active = set()

    def handle(self, frame):
        """Process one frame. This runs 60 times a second, so keep it light."""
        self._advance_clock(frame.timestamp_ms)
        if frame.car_ordinal is not None:
            self._check_car(frame)

        events = self.analyzer.update(frame)
        if self.debug:
            self._show_debug(frame, events)

        event = self.instructor.choose(events, frame.timestamp_ms)
        if event:
            text = self.language.build(event, self.profile)
            urgent = self.instructor.is_urgent(event)
            print(f"[{self._clock()}] {'(!) ' if urgent else ''}{text}", flush=True)
            self.speaker.say(text, urgent=urgent)

    def _advance_clock(self, now_ms):
        """Count driving time only, leaving out pauses."""
        if self.previous_ms is not None and 0 < now_ms - self.previous_ms <= 500:
            self.elapsed_ms += now_ms - self.previous_ms
        self.previous_ms = now_ms

    def _clock(self):
        minutes, ms = divmod(self.elapsed_ms, 60_000)
        return f"{minutes:02d}:{ms / 1000:04.1f}"

    def _check_car(self, frame):
        """Live only: load a new profile when the car (or its upgrades) changes."""
        key = (frame.car_ordinal, frame.car_performance_index, frame.drivetrain_type)
        if key == self.live_key:
            return
        first = self.live_key is None
        self.live_key = key
        self.profile = cars.get_profile(frame.car_ordinal, frame)
        self.analyzer.set_profile(self.profile)
        self.active.clear()
        print()
        print_car(self.profile, "Car" if first else "Car switch")
        if not cars.is_known(frame.car_ordinal):
            print(f"  Unknown car ordinal {frame.car_ordinal}: using safe default specs.")
            print(f"  To name it, add {frame.car_ordinal} to data/ordinal_map.json.")
        print(flush=True)

    def _show_debug(self, frame, events):
        if self.elapsed_ms >= self.next_stats_ms:  # one stats line per second
            self.next_stats_ms = self.elapsed_ms + 1000
            slip = " ".join(f"{s:5.2f}" for s in frame.tire_slip_ratio)
            print(
                f"  {self._clock()} {frame.speed_mps * MPS_TO_MPH:5.1f}mph "
                f"steer {frame.steer_input:5.2f} thr {frame.throttle:.2f} brk {frame.brake:.2f} "
                f"lat {frame.lat_accel_g:5.2f}g slip {slip} {self.analyzer.phase}"
            )
        current = {event["condition"] for event in events}
        for event in events:
            if event["condition"] not in self.active:  # only when it starts
                print(
                    f"  {self._clock()} >> {event['condition']} {event['phase']} "
                    f"severity {event['severity']:.2f} confidence {event['confidence']:.2f} "
                    f"{event['trend']}"
                )
        self.active = current

    def print_summary(self):
        print(f"\nSession: {self._clock()} of driving")
        if not self.instructor.issue_counts:
            print("  No problems detected.")
        for condition, count in self.instructor.issue_counts.most_common():
            spoken = self.instructor.callout_counts[condition]
            print(f"  {condition.replace('_', ' '):<20} happened {count}x, called out {spoken}x")


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.speed < 0:
        parser.error("--speed must be 0 or higher")
    if not 0 < args.port < 65536:
        parser.error("--port must be between 1 and 65535")

    print("FH5 Co-Driver")
    try:
        cars.load_cars()  # read the car list now, so a car switch is instant later
        if args.live:
            profile = None  # detected from the first packet
            frames = live_stream(args.host, args.port)
        else:
            profile = pick_replay_car(args.car)
            if profile is None:
                print(f'error: no car matches "{args.car}"', file=sys.stderr)
                return 2
            print_car(profile)
            frames = replay_stream(args.replay, args.speed)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Voice:      {'off' if args.no_voice else 'on'}\n", flush=True)

    speaker = Speaker(enabled=not args.no_voice)
    codriver = CoDriver(profile, speaker, args.debug)
    try:
        for frame in frames:
            codriver.handle(frame)
    except KeyboardInterrupt:
        print("\nStopping.")
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        if args.live:
            print("Is another telemetry program already using this port?", file=sys.stderr)
        return 1
    codriver.print_summary()
    speaker.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
