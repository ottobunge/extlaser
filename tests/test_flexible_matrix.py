"""Sample the home-pose services against the rigid geometry in every layout."""

import math
import os
from concurrent.futures import ProcessPoolExecutor
from typing import NamedTuple

from extlaser.assembly import SUBS, Assembly
from extlaser.build import machine_id
from extlaser.dsl import ROT
from extlaser.layout import (
    BRACKET,
    CRADLE_BASE_HALF,
    CRADLE_UPRIGHT_HALF,
    FLEXIBLE_CLEARANCE_MM,
    Layout,
    matrix_specs,
)
from extlaser.parts import all_parts

SAMPLE_MM = 1.0
TOLERANCE_MM = 1e-6


class Allowance(NamedTuple):
    minimum_mm: float
    maximum_mm: float
    machine: str
    kernel_mm: float


# Each entry identifies a real part at a specific placement and a measured
# prototype. Signed values are sample-to-box distances minus the route radius.
# Boxes fill openings, hollows and slots that exist in the actual solids.
ALLOWLIST = {
    # Openings in the guard, rear wall and deck.
    ("exhaust_duct", "tube_guard", "tube_guard"): Allowance(-39., -26.5, "lc1000x300x50-60w", 3.991),
    ("exhaust_duct", "wall_rear", "rear_panel"): Allowance(-39., -26.5, "lc1500x1500x80-50w", 11.),
    ("wire_chain_feed", "deck", "deck_panel"): Allowance(-4.5, -4.5, "lc1500x1500x80-130w", 5.),
    ("wire_interlock", "deck", "deck_panel"): Allowance(-1.75, -1.75, "lc200x600x10-150w", 7.75),
    ("wire_laser_anode", "deck", "deck_panel"): Allowance(-5., -5., "lc1500x150x30-100w", 5.),
    ("wire_laser_return", "deck", "deck_panel"): Allowance(-5., -5., "lc1500x1500x80-130w", 3.),
    ("wire_limit_y", "deck", "deck_panel"): Allowance(-1.75, -1.75, "lc600x200x30-80w", 7.75),
    ("wire_limit_yr", "deck", "deck_panel"): Allowance(-1.75, -1.75, "lc1200x300x10-130w", 7.75),
    ("wire_meter_return", "deck", "deck_panel"): Allowance(-1.75, -1.75, "lc1500x100x60-130w", 7.75),
    ("wire_motor_l", "deck", "deck_panel"): Allowance(-2.75, -2.75, "lc300x1500x30-130w", 6.75),
    ("wire_motor_r", "deck", "deck_panel"): Allowance(-2.75, -2.75, "lc100x1500x20-130w", 6.75),
    # Switch slots, the bored chain pad and the hollow intake.
    ("wire_limit_y", "limit_bracket_y", "limit_bracket_y"): Allowance(-1.75, -1.75, "lc400x200x20-40w", 3.2),
    ("wire_limit_yr", "limit_bracket_yr", "limit_bracket_yr"): Allowance(-1.75, -1.75, "lc1000x300x50-60w", 3.2),
    ("wire_limit_z", "limit_bracket_z", "limit_bracket_z"): Allowance(0.149, 0.151, "lc100x100x80-130w", 3.722),
    ("wire_motor_x", "chain_x_fixed", "chain_x_fixed"): Allowance(-2.75, -2.75, "lc300x200x30-40w", 3.25),
    ("wire_motor_x", "exhaust_plenum", "exhaust_plenum"): Allowance(-2.75, 0.651, "lc100x100x10-40w", 52.203),
}


def _world_box(placement, lo, hi):
    axes = ROT[placement.rot] if isinstance(placement.rot, str) else placement.rot
    center = tuple((a + b) / 2 for a, b in zip(lo, hi, strict=True))
    half = tuple((b - a) / 2 for a, b in zip(lo, hi, strict=True))
    origin = tuple(placement.translate[i] + sum(center[j] * axes[j][i] for j in range(3)) for i in range(3))
    extent = tuple(sum(half[j] * abs(axes[j][i]) for j in range(3)) for i in range(3))
    return (tuple(origin[i] - extent[i] for i in range(3)), tuple(origin[i] + extent[i] for i in range(3)))


def _rigid_boxes(layout, assembly):
    parts = all_parts(layout)
    boxes = []
    for placement in [*assembly.frame, *(part for group, *_ in SUBS for part in assembly.groups[group])]:
        part = parts[placement.part]
        if part.flexible:
            continue
        assert part.bbox is not None, f"{placement.name} ({part.name}) has no bounds"
        cells = (part.bbox,)
        if part.name == "corner_bracket_2020":
            size, leaf = BRACKET["size"], BRACKET["leaf"]
            cells = (((0, 0, 0), (size, leaf, size)), ((0, 0, 0), (leaf, size, size)))
        elif placement.name in ("cradle_1", "cradle_2"):
            base, plate, r = CRADLE_BASE_HALF, CRADLE_UPRIGHT_HALF, layout.r
            height = part.bbox[1][2]
            cells = (
                ((-base, -r - 18, 0), (base, r + 18, 6)),
                ((-plate, -r - 8, 0), (plate, r + 8, height)),
            )
        family = part.name.rsplit("_", 1)[0] if part.kind == "extrusion" else part.name
        boxes.append((placement.name, family, [_world_box(placement, *cell) for cell in cells]))
    return boxes


def _distance_sq(point, lo, hi):
    dx = max(lo[0] - point[0], 0.0, point[0] - hi[0])
    dy = max(lo[1] - point[1], 0.0, point[1] - hi[1])
    dz = max(lo[2] - point[2], 0.0, point[2] - hi[2])
    return dx * dx + dy * dy + dz * dz


def _arc_samples(segment):
    a, b, m = segment.start, segment.end, segment.through
    chord_center = tuple((x + y) / 2 for x, y in zip(a, b, strict=True))
    half_chord = math.dist(a, b) / 2
    sagitta = math.dist(chord_center, m)
    radius = (half_chord**2 + sagitta**2) / (2 * sagitta)
    normal = tuple((m[i] - chord_center[i]) / sagitta for i in range(3))
    tangent = tuple((b[i] - a[i]) / (2 * half_chord) for i in range(3))
    count = max(2, math.ceil(segment.length / SAMPLE_MM))
    for j in range(count + 1):
        angle = segment.length / radius * (j / count - 0.5)
        radial, along = radius * (math.cos(angle) - 1), radius * math.sin(angle)
        yield tuple(m[i] + radial * normal[i] + along * tangent[i] for i in range(3))


def _line_samples_near_box(segment, lo, hi, reach):
    """Clip the sampling interval to an expanded box, preserving the original sample positions."""
    a, b = segment.start, segment.end
    low, high = 0.0, 1.0
    for i in range(3):
        length = b[i] - a[i]
        if abs(length) < TOLERANCE_MM:
            if not lo[i] - reach <= a[i] <= hi[i] + reach:
                return
        else:
            start, end = sorted(((lo[i] - reach - a[i]) / length, (hi[i] + reach - a[i]) / length))
            low, high = max(low, start), min(high, end)
            if low > high:
                return
    count = max(1, math.ceil(segment.length / SAMPLE_MM))
    for j in range(math.ceil(low * count), math.floor(high * count) + 1):
        yield tuple(a[i] + (b[i] - a[i]) * (j / count) for i in range(3))


def _sampled_clearance(route, cells, arcs):
    radius = route.diameter / 2
    best = radius + FLEXIBLE_CLEARANCE_MM
    for lo, hi in cells:
        for index, segment in enumerate(route.path):
            if segment.through is None:
                samples = _line_samples_near_box(segment, lo, hi, best)
            else:
                # The endpoints and midpoint are at most a quarter arc
                # length from any point on the arc.
                bound = best + segment.length / 4
                points = (segment.start, segment.through, segment.end)
                if min(_distance_sq(p, lo, hi) for p in points) > bound**2:
                    continue
                if index not in arcs:
                    arcs[index] = tuple(_arc_samples(segment))
                samples = arcs[index]
            best = math.sqrt(min(best**2, min((_distance_sq(p, lo, hi) for p in samples), default=math.inf)))
            if best == 0:
                return -radius
    return best - radius


def _measure_layout(spec):
    layout = Layout(spec)
    assembly = Assembly(layout)
    rigid = _rigid_boxes(layout, assembly)
    failures = []
    seats = assembly.flexible_routes()
    for route in layout.service_routes():
        arcs = {}
        points = [p for segment in route.path for p in (segment.start, segment.through, segment.end) if p is not None]
        padding = max((s.length / 4 for s in route.path if s.through is not None), default=0.0)
        reach = route.diameter / 2 + FLEXIBLE_CLEARANCE_MM + padding
        lo = tuple(min(p[i] for p in points) - reach for i in range(3))
        hi = tuple(max(p[i] for p in points) + reach for i in range(3))
        for name, family, boxes in rigid:
            if name in seats[route.name].attached:
                continue
            nearby = [(a, b) for a, b in boxes if all(a[i] <= hi[i] and lo[i] <= b[i] for i in range(3))]
            if not nearby:
                continue
            # Use both true radii where the exhaust passes under the tube.
            tube_gap = (route.name, name) == ("exhaust_duct", "laser_tube")
            gap = layout.exhaust_tube_gap() if tube_gap else _sampled_clearance(route, nearby, arcs)
            if gap >= FLEXIBLE_CLEARANCE_MM - TOLERANCE_MM:
                continue
            allowance = ALLOWLIST.get((route.name, name, family))
            if allowance and allowance.minimum_mm - TOLERANCE_MM <= gap <= allowance.maximum_mm + TOLERANCE_MM:
                continue
            failures.append(f"{route.name} to {name} ({family}): {gap:.3f} mm")
    return machine_id(spec), failures


def test_flexible_clearance_matrix():
    specs = list(matrix_specs())
    assert len(specs) == 4620
    with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        results = list(pool.map(_measure_layout, specs, chunksize=16))
    failures = {name: pairs for name, pairs in results if pairs}
    first = "\n".join(f"{name}: {', '.join(pairs)}" for name, pairs in list(failures.items())[:25])
    assert not failures, f"{len(failures)} of {len(specs)} layouts below the {FLEXIBLE_CLEARANCE_MM:g} mm gate:\n{first}"
