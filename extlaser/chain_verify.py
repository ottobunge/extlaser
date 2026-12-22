"""Drag-chain clearance over travel, against rigid bounds and exact flexible solids."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING

from . import cad
from .dsl import Script
from .layout import CHAIN, EXHAUST, HOME_ROOM_MM, DragChain
from .parts import sweep_drag_chain

if TYPE_CHECKING:
    from .build import Machine

STEP_MM = 0.5
FLEXIBLE_STEP_MM = 100.
CLEARANCE_MM = 3.
EPSILON_MM = 1e-6

GANTRY = {"gantry", "head", "lens"}
HEAD = {"head", "lens"}


def sample_positions(low: float, high: float, *, anchors=(), step: float = STEP_MM) -> list[float]:
    """Include both limits and listed positions, with no interval larger than step."""
    positions = sorted({low, high, *(value for value in anchors if low < value < high)})
    result = []
    for a, b in pairwise(positions):
        steps = math.ceil((b - a) / step)
        result.extend(a + (b - a) * i / steps for i in range(steps))
    return [*result, high]


def _gap(a: float, b: float, lo: float, hi: float) -> float:
    return max(a - hi, lo - b, 0.)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _point_gap2(x: float, z: float, a: float, b: float, lo: float, hi: float) -> float:
    return _gap(x, x, a, b)**2 + _gap(z, z, lo, hi)**2


def _bend_gap2(a: float, b: float, lo: float, hi: float, inner: float, outer: float) -> float:
    """Distance squared from a rectangle to a half annulus at x <= 0."""
    if a <= 0.:
        clipped = min(b, 0.)
        rmin = math.hypot(_gap(0., 0., a, clipped), _gap(0., 0., lo, hi))
        rmax = math.hypot(a, max(abs(lo), abs(hi)))
        if rmin <= outer and rmax >= inner:
            return 0.

    xgap2 = _gap(0., 0., a, b)**2
    best = xgap2 + min(_gap(lo, hi, inner, outer), _gap(lo, hi, -outer, -inner))**2
    for radius in (inner, outer):
        best = min(best, _point_gap2(-radius, 0., a, b, lo, hi))
        for x in (a, b):
            if x <= 0.:
                best = min(best, *((math.hypot(x, z) - radius)**2 for z in (lo, hi)))
    return best


@dataclass(frozen=True)
class Obstacle:
    name: str
    group: str
    box: cad.Box
    pieces: tuple[cad.Box, ...] = ()


def _plenum_boxes(layout) -> tuple[cad.Box, ...]:
    """Cover the folded intake, using its straight outline sides to bound each Y slice."""
    outline = layout.exhaust_plenum_outline()
    half = EXHAUST["plenum_width"] / 2
    edges = list(zip(outline, (*outline[1:], outline[0]), strict=True))
    stations = [min(y for y, _ in outline), max(y for y, _ in outline)]
    samples = sample_positions(*stations, anchors=(y for y, _ in outline))
    pieces = []
    for y0, y1 in pairwise(samples):
        levels = [z for y, z in outline if y0 <= y <= y1]
        for (a, z0), (b, z1) in edges:
            if a != b:
                levels.extend(z0 + (y - a) * (z1 - z0) / (b - a) for y in (y0, y1) if min(a, b) <= y <= max(a, b))
        pieces.append(((-half, y0, min(levels)), (half, y1, max(levels))))
    return tuple(pieces)


def obstacles(machine: Machine, design: Path, names: dict[str, str]) -> list[Obstacle]:
    """Measure the rigid assembly at rest, with tighter bounds for two compound profiles."""
    assembly = machine.assembly
    lookup = {o.name: group for group, occurrences in {"frame": assembly.frame, **assembly.groups}.items() for o in occurrences}
    result = []
    for body in cad.eval_design(design)["bodies"]:
        if body["name"] not in names:
            continue
        name = names[body["name"]]
        lo, hi = (tuple(body["bbox"][key]) for key in ("min", "max"))
        pieces = ()
        if name.startswith("limit_bracket_"):
            stop = machine.layout.endstop(name.removeprefix("limit_bracket_"))
            origin = stop["origin"]
            pieces = tuple(
                (tuple(p + a for p, a in zip(origin, corner, strict=True)),
                 tuple(p + a + d for p, a, d in zip(origin, corner, size, strict=True)))
                for corner, size in stop["boxes"]
            )
        elif name == "exhaust_plenum":
            pieces = _plenum_boxes(machine.layout)
        result.append(Obstacle(name, lookup[name], (lo, hi), pieces))
    if {r.name for r in result} != set(names.values()):
        raise RuntimeError("chain clearance: rigid bounds are incomplete")
    return result


@dataclass(frozen=True)
class ChainPose:
    chain: DragChain
    value: float
    other_limits: tuple[float, float]
    z_limits: tuple[float, float] = (0., 0.)

    @property
    def axis(self) -> int:
        return self.chain.axis

    def shape(self) -> tuple[float, ...]:
        """Bend tangent, straight ends, and the lateral and vertical spans of the chain."""
        path = self.chain.path_at(self.value)
        axis, across = self.axis, 1 - self.axis
        fixed, tangent, moving = path[0].start, path[0].end, path[-1].end
        w, h = CHAIN["width"] / 2, CHAIN["height"] / 2
        return tangent[axis], fixed[axis], moving[axis], fixed[across] - w, fixed[across] + w, fixed[2], moving[2], h


def _relative_shift(pose: ChainPose, group: str) -> tuple[float, int, tuple[float, float]]:
    """Motion along the chain, relative direction of the cross-axis, and Z motion."""
    if pose.axis == 0:
        along = pose.value if group in HEAD else 0.
        relative = 0 if group in GANTRY else -1
    else:
        along = pose.value if group in GANTRY else 0.
        relative = 1 if group in HEAD else 0
    return along, relative, pose.z_limits if group == "lens" else (0., 0.)


def _lateral_gap(cl: float, ch: float, bl: float, bh: float, relative: int, limits: tuple[float, float]) -> tuple[float, float]:
    """Minimum width-direction gap and a position attaining it over the whole other axis."""
    nominal = _clamp(0., *limits)
    if relative == 0:
        return _gap(cl, ch, bl, bh), nominal
    shift = _clamp(0., cl - bh, ch - bl)
    position = _clamp(shift * relative, *limits)
    return _gap(cl, ch, bl + position * relative, bh + position * relative), position


def _distance_bound(
    box: cad.Box, axis: int, shape: tuple[float, ...], motion: tuple[float, int, tuple[float, float]],
    other_limits: tuple[float, float], best2: float,
) -> tuple[float, float]:
    """A conservative squared gap and its other joint position."""
    tangent, fixed, moving, cl, ch, low, high, h = shape
    shift, relative, dz = motion
    lo, hi = box
    across = 1 - axis
    radius = CHAIN["radius"]
    x0, x1 = lo[axis] + shift, hi[axis] + shift
    z0, z1 = lo[2] + dz[0], hi[2] + dz[1]
    aside, other = _lateral_gap(cl, ch, lo[across], hi[across], relative, other_limits)
    aside2 = aside * aside
    rough = aside2 + _gap(tangent - radius - h, max(fixed, moving), x0, x1)**2 + _gap(low - h, high + h, z0, z1)**2
    if rough >= best2:
        return rough, other
    value = min(
        _gap(tangent, fixed, x0, x1)**2 + _gap(low - h, low + h, z0, z1)**2,
        _gap(tangent, moving, x0, x1)**2 + _gap(high - h, high + h, z0, z1)**2,
    )
    if _gap(tangent - radius - h, tangent, x0, x1)**2 + _gap(low - h, high + h, z0, z1)**2 < min(value, best2 - aside2):
        center = low + radius
        value = min(value, _bend_gap2(x0 - tangent, x1 - tangent, z0 - center, z1 - center, radius - h, radius + h))
    return aside2 + value, other


def nearest(pose: ChainPose, rigid: list[Obstacle]) -> dict:
    """Minimum separation of the chain envelope from any non-attached rigid bound."""
    shape = pose.shape()
    own = "xy"[pose.axis]
    attached = {f"chain_{own}_fixed", f"chain_{own}_moving"}
    best2, name, other = float("inf"), None, 0.
    for o in rigid:
        if o.name in attached:
            continue
        motion = _relative_shift(pose, o.group)
        bound, at = _distance_bound(o.box, pose.axis, shape, motion, pose.other_limits, best2)
        if bound >= best2:
            continue
        if o.pieces:
            bound, at = min(_distance_bound(b, pose.axis, shape, motion, pose.other_limits, float("inf")) for b in o.pieces)
        if bound < best2:
            best2, name, other = bound, o.name, at
    if name is None:
        raise RuntimeError("chain clearance: no rigid occurrence was available")
    coords = dict(zip(("X", "Y") if pose.axis == 0 else ("Y", "X"), (pose.value, other), strict=True))
    return {"distance_mm": math.sqrt(best2), "occurrence": name, "pose_mm": coords}


def _scan_chain(chain: DragChain, rigid: list[Obstacle], limits: tuple, nominal: tuple) -> dict:
    own, other = chain.axis, 1 - chain.axis
    low, high = limits[own]
    stations = sample_positions(low, high, anchors=(*nominal[own], 0.))
    invalid, close = [], []
    minimum = None
    straight = chain.runs(low)[1]
    for value in stations:
        if min(chain.runs(value)) <= 0.:
            invalid.append(value)
            continue
        row = nearest(ChainPose(chain, value, limits[other], limits[2]), rigid)
        if minimum is None or row["distance_mm"] < minimum["distance_mm"]:
            minimum = row
        if row["distance_mm"] < CLEARANCE_MM - EPSILON_MM:
            close.append(row)
    # Relative displacement along the chain is at most the joint's displacement.
    # Its ends move at most that fast and the bend moves at half speed.
    continuous = None if invalid or minimum is None else max(0., minimum["distance_mm"] - STEP_MM / 2)
    if minimum is not None:
        minimum["distance_mm"] = round(minimum["distance_mm"], 6)
    return {
        "ok": not (invalid or close) and straight >= CHAIN["end_run"] - EPSILON_MM and minimum is not None,
        "minimum": minimum,
        "continuous_lower_bound_mm": None if continuous is None else round(continuous, 6),
        "positions_checked": len(stations),
        "own_interval_mm": [low, high],
        "cross_interval_mm": list(limits[other]),
        "z_interval_mm": list(limits[2]),
        "minimum_upper_run_mm": round(straight, 6),
        "invalid_positions_mm": invalid,
        "below_clearance": close,
    }


def _chain_limited_room(key, end, room, chain, rigid, limits, nominal):
    """Find the last clear overtravel interval for a chain that failed its full scan."""
    axis = "XYZ".index(key)
    low_end = (end == "home") != (axis == 2)
    index = int(not low_end)
    start = nominal[axis][index]
    sign = -1 if low_end else 1

    def safe(distance):
        bound = start + sign * distance
        segment = (bound, start) if low_end else (start, bound)
        trial = (*limits[:axis], segment, *limits[axis + 1:])
        return _scan_chain(chain, rigid, trial, nominal)["ok"]

    if safe(room):
        return None
    if not safe(0.):
        return 0.
    low, high = 0., room
    while high - low > 0.02:
        mid = (low + high) / 2
        if safe(mid):
            low = mid
        else:
            high = mid
    return low


def _chain_flexible_clearance(chain: str, pairs: dict) -> dict:
    """Apply the chain's clearance requirement to its exact home-pose pairs."""
    rows = [row for row in pairs["pairs"] if chain in row["occurrences"]]
    measured = [row for row in rows if row["distance_mm"] is not None and "reason" not in row]
    nearest = min(measured, key=lambda row: row["distance_mm"], default=None)
    complete = nearest is not None and len(measured) == len(rows) and not pairs["truncated"]
    minimum = None
    if nearest is not None:
        other, = (name for name in nearest["occurrences"] if name != chain)
        minimum = {"distance_mm": nearest["distance_mm"], "occurrence": other}
    return {
        "minimum_flexible": minimum,
        "flexible_complete": complete,
        "ok": complete and minimum["distance_mm"] >= CLEARANCE_MM - EPSILON_MM,
    }


def _station_flexible_minimum(result: dict | None, body: str, against: dict[str, str]) -> dict | None:
    """Require one exact, usable clearance for every opposing flexible body."""
    if not result or result.get("truncated", True) or result.get("unchecked_count", 1) or result.get("unchecked"):
        return None
    distances = {row["body"]: row["distance_mm"] for row in result.get("nearest", {}).get(body, [])}
    for row in result.get("overlaps", []):
        other = row["b"] if row["a"] == body else row["a"]
        distances[other] = 0.
    if distances.keys() != against.keys() or not distances or not all(math.isfinite(d) and d >= 0. for d in distances.values()):
        return None
    other = min(against, key=distances.__getitem__)
    return {"distance_mm": round(distances[other], 6), "occurrence": against[other]}


def _scan_flexible_travel(machine: Machine, chain: DragChain, interval: list[float], bodies: dict[str, str], design: Path) -> dict:
    """Sweep fresh chain solids against the modelled flexible shapes carried by their groups."""
    joint = "XY"[chain.axis]
    name = f"chain_{joint.lower()}"
    against = {body: occurrence for body, occurrence in bodies.items() if occurrence != name}
    stations = sample_positions(*interval, step=FLEXIBLE_STEP_MM)
    script = Script(f"{joint} chain clearance to flexible occurrences")
    script.add("joint.limits", joint=joint, min=interval[0], max=interval[1])
    queries = []
    for i, value in enumerate(stations):
        if min(chain.runs(value)) <= 0.:
            continue
        body = f"{name}_station_{i}"
        sweep_drag_chain(script, joint.lower(), chain.path_at(value), body)
        queries.append((len(script.commands), body, value))
        script.add("joint.drive", joint=joint, value=value, quiet=True)
        script.add("inspect.clearance", bodies=[body], against=list(against), nearest=len(against))
    path = machine.folder("scripts") / f"{name}_flexible_travel.json"
    path.write_text(json.dumps(script.as_dict()))
    try:
        results = cad.run_script(path, label=script.title, inp=design).get("results", [])
        complete = len(results) == len(script.commands)
    except cad.CadError as error:
        results = error.results.get("results", []) if isinstance(error.results, dict) else []
        complete = False
    measured = []
    for index, body, value in queries:
        if index + 1 >= len(results):
            break
        reached = (results[index] or {}).get("values", [])
        if len(reached) != 1 or abs(reached[0]["value"] - value) > EPSILON_MM:
            continue
        entry = _station_flexible_minimum(results[index + 1], body, against)
        if entry is not None:
            pose = dict.fromkeys("XY", 0.)
            pose[joint] = value
            measured.append({**entry, "pose_mm": pose})
    minimum = min(measured, key=lambda row: row["distance_mm"], default=None)
    complete &= len(measured) == len(stations)
    return {
        "stations_flexible": len(measured),
        "minimum_flexible_over_travel": minimum,
        "flexible_complete": complete,
        "ok": complete and minimum is not None and minimum["distance_mm"] >= CLEARANCE_MM - EPSILON_MM,
    }


def chain_travel(
    machine: Machine, rigid: list[Obstacle], room: dict, flexible_pairs: dict,
    flexible_bodies: dict[str, str], *, design: Path | None = None,
) -> tuple[dict, dict]:
    """Check rigid travel bounds and exact flexible clearance at home and over travel.

    Each chain is evaluated on its own joint's sample grid. For each of those
    poses the closest lateral position is computed over the entire other
    joint's interval, including both overtravel allowances. Moving lens
    bodies use the union of their boxes over Z. The exact flexible checks keep
    the other joints at the built pose and retain the shape of the opposing
    flexible bodies. They gate the build independently of the rigid overtravel
    limits.
    """
    L = machine.layout
    nominal = ((-L.X / 2, L.X / 2), (-L.Y / 2, L.Y / 2), (0., L.Z))
    limits = tuple(
        (low - room[axis]["far" if axis == "Z" else "home"]["room_mm"],
         high + room[axis]["home" if axis == "Z" else "far"]["room_mm"])
        for axis, (low, high) in zip("XYZ", nominal, strict=True)
    )
    chains = L.chains()
    entries = {f"chain_{key}": _scan_chain(chain, rigid, limits, nominal) for key, chain in chains.items()}
    combined = dict(room)
    for axis in "XYZ":
        combined[axis] = {}
        for end, rigid_end in room[axis].items():
            pair = rigid_end["nearest_pair"]
            entry = {**rigid_end, "limiter": pair or "search limit"}
            for key, chain in chains.items():
                name = f"chain_{key}"
                if entries[name]["ok"]:
                    continue
                distance = _chain_limited_room(axis, end, entry["room_mm"], chain, rigid, limits, nominal)
                if distance is not None:
                    entry.update(room_mm=round(distance, 3), limiter=name, nearest_pair=None, at_least=False,
                                 ok=entry["complete"] and (end != "home" or distance >= HOME_ROOM_MM))
            combined[axis][end] = entry
    source = design or machine.design(machine.id)
    for key, chain in chains.items():
        name = f"chain_{key}"
        entry = entries[name]
        home = _chain_flexible_clearance(name, flexible_pairs)
        travel = _scan_flexible_travel(machine, chain, entry["own_interval_mm"], flexible_bodies, source)
        entry.update(minimum_flexible=home["minimum_flexible"],
                     stations_flexible=travel["stations_flexible"],
                     minimum_flexible_over_travel=travel["minimum_flexible_over_travel"],
                     flexible_complete=home["flexible_complete"] and travel["flexible_complete"],
                     ok=entry["ok"] and home["ok"] and travel["ok"])
    report = {"ok": all(entry["ok"] for entry in entries.values()), "step_mm": STEP_MM,
              "flexible_step_mm": FLEXIBLE_STEP_MM,
              "required_mm": CLEARANCE_MM, "required_upper_run_mm": CHAIN["end_run"], "chains": entries}
    return report, combined
