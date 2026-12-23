"""Reads driving data from either the live game (UDP) or a recorded CSV file.

Both sources produce the same TelemetryFrame, so the rest of the program does
not care where the data came from.
"""

import socket
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from telemetry_logger import (
    CSV_COLUMNS,
    DEFAULT_PORT,
    PACKET_SIZE,
    parse_packet,
    to_log_row,
)

WHEELS = ("fl", "fr", "rl", "rr")  # front-left, front-right, rear-left, rear-right
DRIVETRAINS = {0: "FWD", 1: "RWD", 2: "AWD"}
MAX_REPLAY_GAP_MS = 500  # longer gaps are pauses, so replay skips them


@dataclass(slots=True)
class TelemetryFrame:
    """One snapshot of the car. Four-wheel values are always (fl, fr, rl, rr)."""

    timestamp_ms: int
    speed_mps: float
    yaw_rate: float  # rad/s, same sign as steer_input
    pitch: float
    roll: float
    lat_accel_g: float
    long_accel_g: float  # negative = slowing down
    steer_input: float  # -1 (left) to 1 (right)
    throttle: float  # 0 to 1
    brake: float  # 0 to 1
    gear: int
    rpm: float
    # FH5 slip is scaled so 0 = full grip and beyond +/-1 = grip lost.
    # Positive = wheelspin, negative = the wheel is locking.
    tire_slip_ratio: tuple
    susp_travel_norm: tuple  # 0 = fully stretched, 1 = fully compressed

    # Only the live game sends these. They stay None during CSV replay.
    car_ordinal: Optional[int] = None
    car_class: Optional[int] = None
    car_performance_index: Optional[int] = None
    drivetrain_type: Optional[str] = None  # "FWD", "RWD" or "AWD"
    power: Optional[float] = None  # watts, at this instant
    torque: Optional[float] = None  # newton-metres, at this instant
    wheel_on_rumble_strip: Optional[tuple] = None
    tire_combined_slip: Optional[tuple] = None
    tire_slip_angle: Optional[tuple] = None


def _four(row, prefix):
    """Collect the four per-wheel values of one field into a tuple."""
    return tuple(row[f"{prefix}_{wheel}"] for wheel in WHEELS)


def _base_fields(row):
    """Fields that exist in both CSV rows and live packets."""
    return {
        "timestamp_ms": int(row["timestamp_ms"]),
        "speed_mps": row["speed_mps"],
        "yaw_rate": row["yaw_rate"],
        "pitch": row["pitch"],
        "roll": row["roll"],
        "lat_accel_g": row["lat_accel_g"],
        "long_accel_g": row["long_accel_g"],
        "steer_input": row["steer_input"],
        "throttle": row["throttle"],
        "brake": row["brake"],
        "gear": int(row["gear"]),
        "rpm": row["rpm"],
        "tire_slip_ratio": _four(row, "tire_slip_ratio"),
        "susp_travel_norm": _four(row, "susp_travel_norm"),
    }


def frame_from_packet(raw):
    """Turn a parse_packet() dictionary into a TelemetryFrame."""
    return TelemetryFrame(
        # to_log_row() does the unit conversions, so live matches the CSV files.
        **_base_fields(to_log_row(raw)),
        car_ordinal=raw["car_ordinal"],
        car_class=raw["car_class"],
        car_performance_index=raw["car_performance_index"],
        drivetrain_type=DRIVETRAINS.get(raw["drivetrain_type"]),
        power=raw["power"],
        torque=raw["torque"],
        wheel_on_rumble_strip=_four(raw, "wheel_on_rumble_strip"),
        tire_combined_slip=_four(raw, "tire_combined_slip"),
        tire_slip_angle=_four(raw, "tire_slip_angle"),
    )


def live_stream(host="0.0.0.0", port=DEFAULT_PORT):
    """Yield a TelemetryFrame for every driving packet FH5 sends. Runs until Ctrl+C."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        # A roomier buffer means a brief Windows hiccup does not lose packets.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 18)
        sock.settimeout(1.0)  # wake up regularly so Ctrl+C works on Windows
        sock.bind((host, port))
        print(f"Listening for FH5 Data Out on udp://{host}:{port} (Ctrl+C to stop)")

        last_packet = time.monotonic()
        last_hint = last_packet
        warned_size = False
        while True:
            try:
                data, _ = sock.recvfrom(2048)
            except socket.timeout:
                now = time.monotonic()
                if now - last_packet >= 5.0 and now - last_hint >= 15.0:
                    print("  ...no packets yet. Is Data Out on, and are you driving?")
                    last_hint = now
                continue
            except ConnectionResetError:
                continue  # harmless Windows UDP quirk

            last_packet = time.monotonic()
            raw = parse_packet(data)
            if raw is None:
                if not warned_size:
                    print(
                        f"  warning: got a {len(data)}-byte packet, expected {PACKET_SIZE}. "
                        "If FH5 offers a Data Out format, choose 'Car Dash'.",
                        file=sys.stderr,
                    )
                    warned_size = True
                continue
            if raw["is_race_on"] != 1:
                continue  # paused or in a menu
            yield frame_from_packet(raw)


def replay_stream(csv_path, speed=1.0):
    """Yield frames from a recorded CSV.

    speed=1.0 is real time, 2.0 is double speed, 0 is as fast as possible.
    """
    if speed < 0:
        raise ValueError("speed must be 0 or higher")

    import pandas as pd  # imported here because live mode does not need it

    table = pd.read_csv(Path(csv_path))
    missing = [name for name in CSV_COLUMNS if name not in table.columns]
    if missing:
        raise ValueError(f"{csv_path} is missing columns: {', '.join(missing)}")

    # Convert once up front. Looping over plain dictionaries is much faster
    # than asking pandas for one row at a time.
    rows = table.to_dict("records")

    previous_ms = None
    due = time.perf_counter()
    for row in rows:
        frame = TelemetryFrame(**_base_fields(row))
        if speed > 0 and previous_ms is not None:
            gap_ms = frame.timestamp_ms - previous_ms
            if 0 < gap_ms <= MAX_REPLAY_GAP_MS:
                # Following a running schedule stops small sleep errors adding up.
                due += gap_ms / 1000.0 / speed
                time.sleep(max(0.0, due - time.perf_counter()))
            else:
                due = time.perf_counter()
        previous_ms = frame.timestamp_ms
        yield frame
