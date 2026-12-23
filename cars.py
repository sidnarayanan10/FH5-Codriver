"""Looks up car specs from data/cars-with-ids.csv.

Live mode finds the car by its ordinal (the ID number FH5 sends).
Replay mode finds it by name, because the CSV logs do not store the ordinal.
"""

import json
import math
from dataclasses import dataclass, fields, replace
from functools import lru_cache
from pathlib import Path
from typing import Optional

DATA_DIR = Path(__file__).resolve().parent / "data"
CARS_CSV = DATA_DIR / "cars-with-ids.csv"
ORDINAL_MAP_JSON = DATA_DIR / "ordinal_map.json"

CAR_CLASSES = {0: "D", 1: "C", 2: "B", 3: "A", 4: "S1", 5: "S2", 6: "X"}
DRIVETRAIN_NAMES = {
    "Front-Wheel Drive": "FWD",
    "Rear-Wheel Drive": "RWD",
    "All-Wheel Drive": "AWD",
}
WATTS_PER_HP = 745.7
LBFT_PER_NM = 0.73756


@dataclass(frozen=True)
class CarProfile:
    """What the co-driver knows about the car. Defaults describe an average car."""

    car_ordinal: Optional[int] = None
    name: str = "Unknown car"
    drivetrain: str = "FWD"
    engine_placement: str = "Front-Engine"
    weight_lbs: float = 3000.0
    weight_dist_front: float = 0.52  # 0.52 = 52% of the weight on the front
    car_class: str = "?"
    pi: int = 0
    power_hp: float = 250.0
    torque_lbft: float = 250.0
    g60: float = 0.95  # cornering grip at 60 mph, in g
    g120: float = 0.95  # cornering grip at 120 mph, in g
    b60: float = 130.0  # braking distance from 60 mph, in feet
    b100: float = 325.0  # braking distance from 100 mph, in feet
    top_speed: float = 150.0  # mph
    is_modified: bool = False


def _number(value, default):
    """Return value as a float, or the default if it is blank/NaN/not a number."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _text(value, default):
    """Return value as text, or the default if it is blank (pandas uses NaN)."""
    return value if isinstance(value, str) and value else default


def _profile_from_row(row):
    ordinal = _number(row["ID"], None)
    g60 = _number(row["G60"], 0.95)
    b60 = _number(row["B60"], 130.0)
    return CarProfile(
        car_ordinal=None if ordinal is None else int(ordinal),
        name=f"{int(_number(row['Year'], 0))} {row['Manufacturer']} {row['Model']}",
        drivetrain=DRIVETRAIN_NAMES.get(row["Drivetrain"], "FWD"),
        engine_placement=_text(row["EnginePlacement"], "Front-Engine"),
        weight_lbs=_number(row["Weight"], 3000.0),
        weight_dist_front=_number(row["WeightDistribution"], 0.52),
        car_class=_text(row["CarClass"], "?"),
        pi=int(_number(row["PI"], 0)),
        power_hp=_number(row["Power"], 250.0),
        torque_lbft=_number(row["Torque"], 250.0),
        g60=g60,
        g120=_number(row["G120"], g60),
        b60=b60,
        b100=_number(row["B100"], b60 * 2.5),
        top_speed=_number(row["TopSpeed"], 150.0),
    )


@lru_cache(maxsize=1)
def load_cars():
    """Read the car list once. Returns ({ordinal: profile}, searchable_list)."""
    import pandas as pd

    by_ordinal = {}
    searchable = []
    for row in pd.read_csv(CARS_CSV).to_dict("records"):
        profile = _profile_from_row(row)
        # Real production cars are the most likely match for a short search.
        is_production = row["BuildType"] == "Production"
        searchable.append((is_production, _number(row["Year"], 0), profile))
        if profile.car_ordinal is not None:  # skip the cars with no ID
            by_ordinal[profile.car_ordinal] = profile

    by_name = {profile.name.lower(): profile for _, _, profile in searchable}
    for ordinal, profile in _load_ordinal_map(by_name).items():
        by_ordinal.setdefault(ordinal, profile)
    return by_ordinal, searchable


def _load_ordinal_map(by_name):
    """Read your own additions from data/ordinal_map.json.

    Each entry looks like  "1234": {"name": "2018 Ford Mustang RTR"}.
    If the name matches a car in the CSV, its specs are used. You can also add
    any CarProfile field (such as "drivetrain" or "g60") to set it yourself.
    """
    try:
        entries = json.loads(ORDINAL_MAP_JSON.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        print(f"warning: ignoring {ORDINAL_MAP_JSON.name}: {exc}")
        return {}

    allowed = {field.name for field in fields(CarProfile)} - {"car_ordinal"}
    result = {}
    for key, entry in entries.items():
        if not key.isdigit() or not isinstance(entry, dict):
            continue  # lets the file contain notes such as "_help"
        base = by_name.get(str(entry.get("name", "")).lower(), CarProfile())
        changes = {k: v for k, v in entry.items() if k in allowed}
        result[int(key)] = replace(base, car_ordinal=int(key), **changes)
    return result


def is_known(car_ordinal):
    return car_ordinal in load_cars()[0]


def get_profile(car_ordinal, live_frame=None, fallback_drivetrain="FWD"):
    """Return the best CarProfile available. Never fails and never asks for input."""
    known = load_cars()[0].get(car_ordinal)
    if known is not None:
        profile = known
    else:
        name = "Unknown car" if car_ordinal is None else f"Unknown car #{car_ordinal}"
        profile = CarProfile(
            car_ordinal=car_ordinal, name=name, drivetrain=fallback_drivetrain
        )

    if live_frame is None:
        return profile

    # Upgrades can change all of these, so trust the game over the stock CSV.
    drivetrain = live_frame.drivetrain_type or profile.drivetrain
    pi = live_frame.car_performance_index or profile.pi
    # The game sends power at THIS instant (near zero while coasting), not the
    # peak. So it only replaces the stock number when it is higher.
    live_hp = (live_frame.power or 0.0) / WATTS_PER_HP
    live_lbft = (live_frame.torque or 0.0) * LBFT_PER_NM
    return replace(
        profile,
        drivetrain=drivetrain,
        car_class=CAR_CLASSES.get(live_frame.car_class, profile.car_class),
        pi=pi,
        power_hp=max(profile.power_hp, live_hp),
        torque_lbft=max(profile.torque_lbft, live_lbft),
        is_modified=known is not None
        and (
            drivetrain != profile.drivetrain
            or pi != profile.pi
            or live_hp > profile.power_hp * 1.05
        ),
    )


def search_cars(query):
    """Find cars whose name contains every word in query, best match first.

    "Civic" finds every Civic; "2018 Civic" or "Honda CRX" narrows it down.
    Production cars come first, then the newest.
    """
    words = query.lower().split()
    if not words:
        return []
    matches = [
        item for item in load_cars()[1] if all(w in item[2].name.lower() for w in words)
    ]
    matches.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [profile for _, _, profile in matches]
