"""Parametric layout of the cutter.  Pure numbers, no CAD calls.

Units are mm.  World frame: X runs left (-) to right (+), Y front (-) to rear (+),
Z up.  The origin is the centre of the bed in X/Y, and the underside of the frame
in Z (the machine stands on feet below it).

The layout is the single source of truth: the parts, the assembly and the
verification all read the same numbers from a `Layout`.
"""
from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import asdict, dataclass, replace
from itertools import count, groupby, product

# Sealed CO2 tube: (glass envelope length, diameter) typical of each power class.
TUBE_DEFAULTS: dict[int, tuple[float, float]] = {
    40: (700.0, 50.0),
    50: (800.0, 50.0),
    60: (1000.0, 55.0),
    80: (1100.0, 60.0),
    100: (1250.0, 80.0),
    130: (1450.0, 80.0),
    150: (1650.0, 80.0),
}
# Laser PSU envelope (length, width, height) for each class.
PSU_ENVELOPES: dict[int, tuple[float, float, float]] = {
    40: (190.0, 130.0, 55.0),
    50: (206.0, 135.0, 55.0),
    60: (240.0, 150.0, 60.0),
    80: (255.0, 165.0, 65.0),
    100: (285.0, 165.0, 70.0),
    130: (305.0, 200.0, 75.0),
    150: (305.0, 200.0, 75.0),
}
# Cast inside corner bracket for 2020 (`parts.corner_bracket`): two `leaf` mm leaves `size` long, and a `web` mm plate
# across the corner.  Measured from the corner out along one leg and then the other, the web's far face lies
# `BRACKET_WEB_REACH` away, so it cuts the corner diagonally.
BRACKET = {"size": 20.0, "leaf": 4.0, "web": 3.0, "web_at": 9.2}
BRACKET_WEB_REACH = 2 * BRACKET["web_at"] + (BRACKET["web"] / 2) * math.sqrt(2.0)

FOCAL = 50.8  # focus lens focal length
LIMITS = {"x_travel": (100.0, 1500.0), "y_travel": (100.0, 1500.0), "z_travel": (10.0, 80.0), "panel_t": (3.0, 12.0)}
FRAME_STEP_MM = 5.0

# KW12-3 dimensional drawing from Sirius PCB. The unlabelled lever heights,
# roller diameter and terminal thickness are estimated from that drawing.
KW12 = {
    "size": (19.8, 6.4, 10.6), "holes": (5.15, 14.65), "hole_z": 2.9, "hole_d": 2.35,
    "pins": (1.85, 10.65, 17.95), "pin_size": (1.2, 0.5, 3.9),
    "lever_start": 3.0, "lever_w": 3.7, "lever_t": 0.8,
    "roller": (19.65, 17.5), "roller_d": 5.0,
}
HOME_ROOM_MM = 10.0
LEVER_TRAVEL_MM = 6.0  # estimated from the operating travel of comparable lever switches
STOP_CAM = {"depth": 7.5, "x_depth": 5.75, "width": 10.0, "free_gap": 0.005, "adjust": 3.0}
ROLLER_INSET = LEVER_TRAVEL_MM - KW12["roller_d"] / 2
RAIL_BLOCK_LENGTH = 45.4
HINGE_END_INSET_MM = 105.0
AZ15 = {
    "width": 52.0, "length": 75.0, "height": 30.0, "slot_from_top": 8.0,
    "mount_x": 20.0, "mount_y": 26.0, "hole_d": 5.5,
    "key_width": 27.0, "key_t": 2.0, "key_reach": 23.3,
    "flange_width": 56.0, "flange_height": 16.0, "flange_t": 5.0,
    "slot_width": 28.0, "slot_height": 3.8, "insertion": 15.0, "tip_clearance": 0.75, "flange_clearance": 0.8,
}
FOOT = {
    "diameter": 40.0, "height": 15.0, "stud_d": 8.0, "stud_length": 40.0,
    "bore": 9.0, "spacer_d": 22.0, "washer_d": 16.0, "washer_t": 1.6,
    "nut_flats": 13.0, "nut_t": 4.0,
}
METER = {
    "bezel": (64.0, 56.5, 3.0), "case": (60.0, 52.5, 62.0), "cutout": (64.5, 57.0),
    "trim": (84.0, 74.0, 2.0), "trim_opening": (61.0, 54.6),
    "trim_screws": ((-31.0, 33.5), (31.0, 33.5), (-15.0, -33.5), (15.0, -33.5)),
    "stud_pitch": 51.0, "stud_z": -25.5, "stud_d": 3.0, "stud_length": 22.0,
    "terminal_pitch": 51.0, "terminal_d": 4.0, "terminal_well": (10.0, 5.5),
    "clamp": (12.0, 13.0, 2.0), "clamp_hole": (6.0, 10.0, 3.4),
    "nut_flats": 5.5, "nut_t": 2.4,
}


# Water barbs and the panel fittings are nominal envelopes. The tube and
# nozzle suppliers determine the actual termination hardware.
WATER = {"od": 9.0, "bore": 6.0, "radius": 30.0, "port_inset": 31.0, "port_height": 6.0}
AIR = {"od": 6.0, "bore": 4.0, "radius": 8.0, "nozzle_z": -17.0, "nozzle_reach": 19.0}
BULKHEAD = {"hole": 13.0, "shank": 12.0, "flange": 18.0, "flange_t": 3.0, "barb": 11.0}
# Murrplastik MP15 020 R38 carrier, with a 15 x 20 opening.
CHAIN = {"radius": 38.0, "width": 28.0, "height": 19.0, "inside_width": 20.0,
         "inside_height": 15.0, "pitch": 26.0, "end_run": 20.0, "lug": 7.0}
CHAIN_HOME_ALLOWANCE = (12.0, 32.0)  # X west, Y front, beyond software travel
CHAIN_LUG_BORE = 6.5
EXHAUST = {"od": 100.0, "wall": 0.5, "opening": 102.0, "radius": 100.0,
           "rear_height": 45.0, "seat_rise": 14.0, "collar_od": 101.5, "collar_bore": 98.0,
           "plenum_width": 104.0, "plenum_wall": 1.0, "plenum_plate": 2.0}
CRADLE_UPRIGHT_HALF = 3
CRADLE_BASE_HALF = 20
MOTOR_TOWER_HALF = 32
GUARD_HOLDER_WIDTH = 40
FLEXIBLE_CLEARANCE_MM = 3.0
PAIR_CLEARANCE_MM = 0.5
MOTOR_CABLE_OD = 5.5
SIGNAL_CABLE_OD = 3.5
LASER_LEAD_OD = 10.0
NEMA_BODY_HALF = 21.15
DECK_CABLE_HOLE = 19.0


Point = tuple[float, float, float]


@dataclass(frozen=True)
class PathSegment:
    start: Point
    end: Point
    length: float
    through: Point | None = None


def line(start: Point, end: Point) -> PathSegment:
    return PathSegment(start, end, math.dist(start, end))


def rounded_path(points: tuple[Point, ...], radius: float) -> tuple[PathSegment, ...]:
    """Fillet consecutive straight legs, preserving the end positions and directions."""
    path = []
    points = tuple(point for point, _ in groupby(points))
    start = points[0]
    for prev, corner, nxt in zip(points[:-2], points[1:-1], points[2:], strict=True):
        a, b = math.dist(prev, corner), math.dist(corner, nxt)
        incoming = tuple((q - p) / a for p, q in zip(prev, corner, strict=True))
        outgoing = tuple((q - p) / b for p, q in zip(corner, nxt, strict=True))
        cosine = sum(u * v for u, v in zip(incoming, outgoing, strict=True))
        angle = math.acos(max(-1., min(1., cosine)))
        if angle < 1e-8:
            continue
        tangent = radius * math.tan(angle / 2)
        before = tuple(p - v * tangent for p, v in zip(corner, incoming, strict=True))
        after = tuple(p + v * tangent for p, v in zip(corner, outgoing, strict=True))
        if sum((q - p) * u for p, q, u in zip(start, before, incoming, strict=True)) <= 0 or tangent >= b:
            raise ValueError(f"{radius:g} mm bend does not fit at {corner}")
        offset = radius * (1 / math.cos(angle / 2) - 1) / (2 * math.sin(angle / 2))
        middle = tuple(p + (v - u) * offset for p, u, v in zip(corner, incoming, outgoing, strict=True))
        path.extend((line(start, before), PathSegment(before, after, radius * angle, middle)))
        start = after
    return (*path, line(start, points[-1]))


@dataclass(frozen=True)
class TubeRoute:
    name: str
    description: str
    path: tuple[PathSegment, ...]
    diameter: float
    wall: float | None
    colour: str
    ends: tuple[str, str]
    group: str | None = None
    wire_sizes: tuple[float, ...] = ()
    witnesses: tuple[Point, Point] | None = None

    @property
    def length(self) -> float:
        return sum(segment.length for segment in self.path)


@dataclass(frozen=True)
class DragChain:
    fixed: Point
    moving: Point
    travel: float
    axis: int

    @property
    def length(self) -> float:
        """Installed length in whole MP15 links, with room for the front/west overrun."""
        span = self.fixed[self.axis] - self.moving[self.axis] + self.travel / 2
        minimum = span + math.pi * CHAIN["radius"] + 2 * CHAIN["end_run"] + CHAIN_HOME_ALLOWANCE[self.axis]
        return ceil_to(minimum, CHAIN["pitch"])

    def runs(self, value: float) -> tuple[float, float]:
        """Lower and upper straight lengths at the chain's own joint value."""
        span = self.fixed[self.axis] - self.moving[self.axis] - value
        straight = self.length - math.pi * CHAIN["radius"]
        return (straight + span) / 2, (straight - span) / 2

    def path_at(self, value: float = 0., other: float = 0.) -> tuple[PathSegment, ...]:
        """Redraw the constant-length return at the joint pose, in world coordinates."""
        r = CHAIN["radius"]
        lower, upper = self.runs(value)
        if min(lower, upper) <= 0.:
            raise ValueError(f"{'XY'[self.axis]} chain has no straight run at {value:g} mm")
        fixed, moving = list(self.fixed), list(self.moving)
        if self.axis == 0:
            fixed[1] += other
            moving[1] += other
        moving[self.axis] += value
        bottom, top, bend = fixed.copy(), moving.copy(), fixed.copy()
        bottom[self.axis] -= lower
        top[self.axis] = bottom[self.axis]
        bend[self.axis], bend[2] = bottom[self.axis] - r, fixed[2] + r
        low, high, mid = tuple(bottom), tuple(top), tuple(bend)
        return line(tuple(fixed), low), PathSegment(low, high, math.pi * r, mid), line(high, tuple(moving))

    @property
    def path(self) -> tuple[PathSegment, ...]:
        return self.path_at()


@dataclass(frozen=True)
class ChainBracket:
    name: str
    group: str | None
    boxes: tuple[tuple[Point, Point], ...]
    holes: tuple[tuple[Point, float, float, str], ...]


def ceil_to(value: float, step: float) -> float:
    """Round up to a multiple of `step` (a hair under a multiple counts as that multiple)."""
    return math.ceil(value / step - 1e-7) * step


def fill(a: float, b: float, pitch: float) -> list[float]:
    """Evenly spaced positions strictly between a and b, none further than `pitch` apart."""
    if b <= a:
        return []
    n = max(0, math.ceil((b - a) / pitch - 1e-9) - 1)
    return [round(a + (b - a) * (i + 1) / (n + 1), 3) for i in range(n)]


@dataclass
class Spec:
    """The inputs: the travels asked for, and the bought-in parts they are built around."""

    x_travel: float
    y_travel: float
    z_travel: float
    tube_power: int = 50
    tube_length: float | None = None  # glass envelope length; the class default when None
    tube_diameter: float | None = None
    panel_t: float = 6.0

    def resolved(self) -> Spec:
        """The same spec with the tube's defaults filled in and the travels checked."""
        errors = []
        for name, (lo, hi) in LIMITS.items():
            value = getattr(self, name)
            if not lo <= value <= hi:
                errors.append(f"{name}={value:g} is outside {lo:g}..{hi:g}")
        if self.tube_power not in TUBE_DEFAULTS:
            errors.append(f"tube_power={self.tube_power} is not one of {sorted(TUBE_DEFAULTS)}")
        if errors:
            raise ValueError("; ".join(errors))
        length, diameter = TUBE_DEFAULTS[self.tube_power]
        return replace(self, tube_length=self.tube_length or length, tube_diameter=self.tube_diameter or diameter)

    @classmethod
    def from_dict(cls, data: dict) -> Spec:
        return cls(**{k: float(v) if k != "tube_power" else int(v) for k, v in data.items()})

    def to_dict(self) -> dict:
        return asdict(self)


def matrix_specs() -> Iterator[Spec]:
    """The published travel and power grid, for the CLI and the layout tests."""
    xs = (100, 150, 200, 300, 400, 500, 600, 800, 1000, 1200, 1500)
    ys = (100, 150, 200, 300, 400, 600, 800, 1000, 1200, 1500)
    zs = (10, 20, 30, 50, 60, 80)
    for dimensions in product(xs, ys, zs, TUBE_DEFAULTS):
        yield Spec(*dimensions)


@dataclass(frozen=True)
class Member:
    """An aluminium extrusion in the frame."""

    name: str
    profile: str  # "2020" or "2040"
    length: float
    centre: tuple[float, float, float]
    rot: str  # placement key, see dsl.ROT
    group: str = "frame"  # the design it is placed in: the frame, or a moving group


@dataclass(frozen=True)
class Bracket:
    """An inside corner bracket (20x20 cast type) in the concave corner `corner`.

    The two leaves lie against the planes perpendicular to `v` and `u` and extend
    along u and v; the bracket's 20 mm width runs along w = u x v from the corner.
    """

    name: str
    corner: tuple[float, float, float]
    u: tuple[float, float, float]
    v: tuple[float, float, float]

    @property
    def w(self) -> tuple[float, float, float]:
        a, b = self.u, self.v
        return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

    def footprint(self) -> tuple[float, float, float, float]:
        """The x/y rectangle the bracket covers (for panel notches)."""
        horiz = [a for a in (self.u, self.v, self.w) if abs(a[2]) < 1e-9]
        xs, ys = [], []
        for i in (0, 1):
            for j in (0, 1):
                xs.append(self.corner[0] + 20 * (i * horiz[0][0] + j * horiz[1][0]))
                ys.append(self.corner[1] + 20 * (i * horiz[0][1] + j * horiz[1][1]))
        return min(xs), min(ys), max(xs), max(ys)


class Layout:
    """Every dimension of one machine, derived from its `Spec`."""

    def __init__(self, spec: Spec) -> None:
        spec = spec.resolved()
        X, Y, Z = spec.x_travel, spec.y_travel, spec.z_travel
        T, D = spec.tube_length, spec.tube_diameter
        r = D / 2
        self.spec = spec
        self.X, self.Y, self.Z, self.T, self.D, self.r = X, Y, Z, T, D, r
        self.panel_t = spec.panel_t

        # ---- heights -------------------------------------------------------
        self.z_base = 20.0  # base panel underside: it rests on the bottom rails
        self.z_mid = 130.0  # underside of the mid rails
        self.z_deck = self.z_mid + 20.0 + self.panel_t  # deck top = floor of the cutting chamber
        zd = self.z_deck
        self.z_yrail = zd + 40.0  # Y rail seat, on top of the end stacks
        self.z_yblock = zd + 53.0  # Y carriage block top = underside of the joint plates
        self.z_gb = zd + 59.0  # gantry beam underside
        self.z_gt = zd + 99.0  # gantry beam top
        self.z_xrail = zd + 79.0  # X rail centreline
        self.belt_width = 6.0  # GT2 belt width along the vertical pulley shaft
        self.belt_t = 1.38
        self.belt_pitch_r = 6.1
        self.pulley_flange_d = 18.0
        self.pulley_half_height = 4.5
        self.motor_plate_t = 6.0
        self.motor_lift = self.motor_plate_t + 2.0 + self.pulley_half_height
        self.z_belt_x = zd + 114.0  # X belt centre plane above the gantry beam
        self.z_belt_y = zd + 47.0  # Y belt centre planes beside the end stacks
        self.z_xface = self.z_belt_x + self.motor_lift  # the X motor sits on its plate, shaft down
        # The bed and the lens.  Z = 0 puts the focal point on the bed's surface,
        # with the nozzle tip 3 mm above it; Z lifts the lens from there.
        self.z_bed = zd - 11.0  # top of the honeycomb bed: a shallow well in the deck
        self.deck_open_half = (X / 2 + HOME_ROOM_MM + 6.0, Y / 2 + 38.0)
        self.z_bf = self.z_bed - 11.5  # top of the bed frame (10 honeycomb + 1.5 tray)
        self.z_lens0 = self.z_bed + FOCAL  # lens centre at Z = 0
        self.mount_h = 18.0  # mirror centre above the mount base underside
        # Beam height: at Z top the lens carriage (16 + 3 for the nut's flange)
        # leaves homing room below the 25 mm coupler under the 6 mm shelf, on which
        # the turning mirror's mount stands (6 + 18 to the mirror centre).  A
        # short Z must not pull the shelf down into the X drive: its underside
        # stays 2 mm above the head's belt clamps (belt + 7), which leaves the
        # carriage plate 5 mm above their top screws.
        coupler_room = HOME_ROOM_MM + 0.5  # margin for the collision sweep and the assembled parts
        self.z_beam = max(self.z_lens0 + 19.0 + coupler_room + 25.0 + 1.0 + 6.0 + self.mount_h + Z,
                          self.z_belt_x + 7.0 + 2.0 + 24.0)
        self.shelf = self.z_beam - 24.0 - zd  # the head's shelf: underside, above the deck
        self.H_in = ceil_to(max(self.z_xface + 40.0 + 25.0, self.z_beam + r + 25.0), 5.0)  # clear height inside the walls: 25 over the X motor, or over the tube
        self.H = self.H_in + 40.0  # overall: bottom and top rails

        # ---- the drives, and so the X direction -----------------------------
        # Each belt path wraps two 20T pulleys with vertical shafts. The belt
        # stands on edge, with its straight runs a pitch diameter apart.
        self.clamp_depth = 10.0  # X clamp seating depth and Y clamp half-length
        self.y_clamp_web = 3.0  # solid stop between the two Y belt ends
        self.clamp_end_offset = 0.5  # home-pose end offset from the clamp face in the CAD display
        self.x_clamp_back = 5.0  # back edge of each head clamp, before the rear run
        self.idler_clear = 5.0  # an idler's lower flange above what it stands on
        self.idler_travel = 6.0  # centre-to-centre length of each tensioning slot
        self.idler_race_washer = 1.0  # washer thickness where the fastener bears on the inner race
        # X: a motor stands on the beam near its right end and a toothed idler
        # near its left, both on a line 3 mm behind the gantry's centreline, and
        # one belt runs in one plane over the beam's top.  Both its ends are
        # clamped on the head, one at each side, each in the run in front of the
        # pulleys; the run behind passes freely behind both clamps. As the
        # head travels east one side of the loop grows by exactly what the
        # other loses.  The motor has to ride on the gantry: from a motor on
        # the frame every path to the head would grow or shrink together, and
        # a belt cannot change its length.
        self.belt_line = 3.0  # the X pulleys' centres off the gantry centreline
        self.run_y = (self.belt_line - self.belt_pitch_r, self.belt_line + self.belt_pitch_r)  # the belt's two runs along the beam
        self.head_half = 23.0  # the head carrier's half width (its carriage plate)
        self.x_clamp_front = -23.0  # the clamp's front face, about the gantry centreline
        self.xy_plate_front = -25.0  # the joint plate's front edge, about the gantry centreline
        self.carriage_half = 22.0
        self.carriage_top = 16.0  # above the lens centre
        self.mount_half = 28.0  # the X motor mount's half width, about the motor's line
        self.x_idler_mount_half = self.mount_half - 4.0  # clears the clamp with the idler fully inboard
        self.x_idler_mount_holes = (-16.5, 16.5)  # nominal screw centres on the beam's T-slot
        # The beam stops `inset` short of the rail line: the Y block sits on the
        # rail and its bolts go in from above, under the beam.  A station stands
        # 30 from the beam's end, so that its mount is wholly on the beam and
        # its Y motor tower's base (64 wide) is 3 mm clear of the end stack (20
        # wide, on the rail line).  K, bed edge to the rail line, is then what
        # the station needs clear of the head's belt clamp at X = 0: 10 mm.
        inset, station, gap = 15.0, 30.0, 10.0
        K = inset + station + self.mount_half + gap + self.head_half + self.clamp_depth
        self.xL, self.xR = -X / 2 - K, X / 2 + K  # Y rail / end stack centre lines; the beam M1 -> M2 runs along the left one
        self.gx0, self.gx1 = self.xL + inset, self.xR - inset  # gantry beam ends
        self.L_gantry = self.gx1 - self.gx0
        # The stations' lines, west and east.  On the deck under each a Y motor
        # stands on its tower; on the beam over each stands the X drive's idler
        # (west) or motor (east).
        self.x_motor = (self.gx0 + station, self.gx1 - station)
        self.y_drive_offset = inset + station  # inboard of the Y rails, under the joint plate extensions
        self.tower_foot_holes = ((-25.0, 0.0), (25.0, 0.0))
        self.pedestal_foot_holes = ((-10.5, 0.0), (10.5, 0.0))
        self.door_z0 = 17.0  # the door's bottom edge: above the hinge knuckles
        width = ceil_to(max(X + 2 * K + 100.0, 2 * (self.xL + 75.0 + T)), FRAME_STEP_MM)
        rail_allowance = RAIL_BLOCK_LENGTH + 2 * HOME_ROOM_MM
        self.Lr_x = ceil_to(X + rail_allowance, 50.0)  # keep the carriage on the rail beyond software travel
        self.x_out = self.xL + 50.0  # tube output end (west)
        self.x_hv = self.x_out + T  # tube HV end (east)
        self.cradles = (self.x_out + 70.0, self.x_hv - 70.0)

        # ---- the Y direction ------------------------------------------------
        self.y_g0 = 50.0  # gantry centreline at Y = 0
        self.y_beam0 = self.y_g0 - 50.0  # lens / M2 / M3 line at Y = 0
        self.y_m = Y / 2 + 115.0  # Y motor line: the towers' top plates stop 15 mm short of the joint plate at Y rear
        self.y_fid = self.y_g0 - Y / 2 - 60.0  # front idlers: 35 mm ahead of the joint plate at Y front
        self.clamp_y = 15.0  # Y belt clamp centre, behind the gantry centreline
        self.y_clamp_mount_holes = ((-12.0, -5.0), (12.0, 5.0))
        self.y_tube = self.y_m + 30.0 + r  # tube axis: 9 mm clear of the motor bodies
        self.y_rear = Y / 2 + 155.0 + 2 * r  # inner face of the rear wall: 10 mm behind the tube
        cradle_edge = self.cradles[0] + CRADLE_UPRIGHT_HALF
        # Keep the standard hose where both the plenum and the slope fit.
        tight_cradle = cradle_edge > -EXHAUST["plenum_width"] / 2
        standard_leg = self._exhaust_path(0., 0.)[0]
        tight_tube = self._exhaust_tube_gap(standard_leg, EXHAUST["od"]) < FLEXIBLE_CLEARANCE_MM
        self.exhaust_reduction = 25.0 if tight_cradle or tight_tube else 0.0
        self.exhaust_diameter = EXHAUST["od"] - self.exhaust_reduction
        self.exhaust_plenum_width = EXHAUST["plenum_width"] - self.exhaust_reduction
        self.exhaust_x = max(0., cradle_edge + self.exhaust_plenum_width / 2 + 4.) if self.exhaust_reduction else 0.
        duct_margin = self.exhaust_diameter / 2 + CRADLE_UPRIGHT_HALF + FLEXIBLE_CLEARANCE_MM + 1.
        if abs(self.cradles[1] - self.exhaust_x) < duct_margin:
            # The east cradle can straddle the duct when a short tube fits a
            # wide frame. Move the upright off the duct's sloping inlet.
            side = math.copysign(duct_margin, self.cradles[1] - self.exhaust_x)
            self.cradles = (self.cradles[0], self.exhaust_x + side)
        depth = ceil_to(self.y_rear + (Y / 2 + 80.0), FRAME_STEP_MM)  # 80 mm in front of the bed
        self.Lx_in, self.Ly_in, self._electronics = self._fit_electronics(width, depth)
        self.electronics_growth = (self.Lx_in - width, self.Ly_in - depth)
        self._adjust_service_clearance = (tight_tube and not tight_cradle) or any(self.electronics_growth)
        dx = self.cradles[1] - self.x_motor[1]
        clearance = MOTOR_TOWER_HALF + CRADLE_BASE_HALF + FLEXIBLE_CLEARANCE_MM
        if abs(dx) < clearance:
            # The two feet share a deck plane. Slide the east cradle along
            # the tube until its foot clears the tower and the cable drop.
            self.cradles = (self.cradles[0], self.x_motor[1] + math.copysign(clearance, dx))
        self.Lx_o = self.Lx_in + 40.0
        self.y_front = self.y_rear - self.Ly_in  # inner face of the front wall
        self.Ly_o = self.Ly_in + 40.0
        self.fascia_w = 110.0  # fixed front strip between the left post and the door
        self.door_gap = 2.0
        self.door_x0 = -self.Lx_o / 2 + self.fascia_w + self.door_gap
        self.door_w = self.Lx_o / 2 - self.door_x0
        self.yc = (self.y_front + self.y_rear) / 2
        self.Lr_y = ceil_to(Y + rail_allowance, 50.0)
        ys0 = min(-Y / 2 - 35.0, self.y_g0 - self.Lr_y / 2 - 5.0)
        ys1 = max(Y / 2 + 78.0, self.y_g0 + self.Lr_y / 2 + 5.0)  # 19 mm short of the motor towers' bases
        self.stack_y = (ys0, ys1)
        self.L_stack = ceil_to(ys1 - ys0, 5.0)

        # ---- Z stage stock lengths -----------------------------------------
        # Lead screw and guide rod, cut to stock multiples of 5 mm.  The screw
        # hangs from the coupler under the shelf; the rod stands on the shelf.
        # Both run down through the lens carriage at Z = 0, 6 to 8 mm past it,
        # and so stay well clear of the bed.
        self.L_t8 = ceil_to(self.shelf - 50.0, 5.0)
        self.L_rod = ceil_to(self.shelf - 27.0, 5.0)

        # ---- frame members --------------------------------------------------
        self.members: list[Member] = []
        self.brackets: list[Bracket] = []
        self._frame()

        # ---- fixings and consumables ---------------------------------------
        self.n_brackets = len(self.brackets)
        self.n_panel_screws = sum(len(holes) for holes in self.panel_fixing_rows().values())
        # Two straight spans plus two half-wraps. The head replaces its width
        # in the X front run. The web replaces its thickness in one Y run.
        # The seated ends count toward the cut lengths on both axes.
        r_p = self.belt_pitch_r
        self.belt_x_span = self.x_motor[1] - self.x_motor[0]  # on the beam: idler line to motor line
        self.belt_y_span = self.y_m - self.y_fid  # beside the stack: motor line to front idler line
        self.belt_length = round(2 * self.belt_x_span - 2 * self.head_half + 2 * math.pi * r_p, 1)
        self.belt_length_y = round(2 * self.belt_y_span + 2 * math.pi * r_p - self.y_clamp_web, 1)

    # ------------------------------------------------------------------ frame
    def _member(self, name: str, profile: str, length: float, centre: tuple, rot: str, group: str = "frame") -> None:
        self.members.append(Member(name, profile, length, tuple(round(c, 4) for c in centre), rot, group))

    def _bracket(self, corner, u, v) -> None:
        self.brackets.append(Bracket(f"bracket_{len(self.brackets) + 1:02d}", tuple(round(c, 4) for c in corner), u, v))

    def _frame(self) -> None:
        Li, Lo, H = self.Lx_in, self.Lx_o, self.H
        yf, yr, yc, ym, yt = self.y_front, self.y_rear, self.yc, self.y_m, self.y_tube
        px = Li / 2 + 10  # post / side rail centreline
        R = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
        RX, RY, RZ = R
        NX, NY, NZ = (-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, -1.0)

        def x_rail(level: str, y: float, z: float, length: float) -> None:
            self._member(f"{level}_x_{'front' if y < yc else 'rear'}", "2020", length, (0.0, y, z), "X")

        # Bottom ring and base panel (z 0..20).
        for y in (yf - 10, yr + 10):
            x_rail("bot", y, 10.0, Lo)
        for sx, side in ((-1, "left"), (1, "right")):
            self._member(f"bot_{side}_y", "2020", self.Ly_in, (sx * px, yc, 10.0), "Y")
        self._member("bot_mid_x", "2020", Li, (0.0, 0.0, 10.0), "X")  # the base panel's one mid-span support

        # Mid ring: carries the deck; the bay below holds the electronics.
        for y in (yf - 10, yr + 10):
            self._member("mid_x_front" if y < yc else "mid_x_rear", "2020", Li, (0.0, y, 140.0), "X")
        for sx, side in ((-1, "left"), (1, "right")):
            self._member(f"mid_{side}_y", "2020", self.Ly_in, (sx * px, yc, 140.0), "Y")
        for tag, y in (("motor", ym), ("tube", yt)):
            self._member(f"mid_{tag}_x", "2020", Li, (0.0, y, 140.0), "X")
        span = ((ym - 10.0) + (yf + 20.0)) / 2
        self.mid_y_x = sorted(
            {self.xL, self.xR, *fill(-Li / 2 + 60.0, self.xL - 60.0, 350.0), *fill(self.xR + 60.0, Li / 2 - 60.0, 350.0)}
        )
        for i, x in enumerate(self.mid_y_x):
            self._member(f"mid_y_{i + 1}", "2020", (ym - 10.0) - (yf + 20.0), (x, span, 140.0), "Y")

        # Top ring and lid.
        for y in (yf - 10, yr + 10):
            x_rail("top", y, H - 10.0, Lo)
        for sx, side in ((-1, "left"), (1, "right")):
            self._member(f"top_{side}_y", "2020", self.Ly_in, (sx * px, yc, H - 10.0), "Y")
        self.top_y_x = fill(-Li / 2 + 200.0, Li / 2 - 200.0, 600.0)
        hose_height = self.water_ports()[0][2] + 1.5 + WATER["radius"]
        bracket_bottom = H - 20. - BRACKET["size"]
        if (self._adjust_service_clearance
                or hose_height + WATER["od"] / 2 + FLEXIBLE_CLEARANCE_MM >= bracket_bottom):
            # At the back of each lid brace the bracket projects down into
            # the water-hose bend. Keep its full width clear of both hoses.
            hose_xs = [p[0] for p in self.water_ports()]
            clearance = (BRACKET["size"] + WATER["od"]) / 2 + FLEXIBLE_CLEARANCE_MM + 1.
            for i, x in enumerate(self.top_y_x):
                for hose_x in hose_xs:
                    if abs(x - hose_x) < clearance:
                        x = hose_x + math.copysign(clearance, x - hose_x)
                self.top_y_x[i] = x
        for i, x in enumerate(self.top_y_x):
            self._member(f"top_y_{i + 1}", "2020", self.Ly_in, (x, yc, H - 10.0), "Y")

        # Corner posts.
        for sx, side in ((-1, "left"), (1, "right")):
            for y, end in ((yf - 10, "front"), (yr + 10, "rear")):
                self._member(f"post_{end}_{side}", "2020", H - 40.0, (sx * px, y, H / 2), "Z")

        # Moving structure and the bed.
        for sx, side in ((-1, "left"), (1, "right")):
            self._member(f"stack_{side}", "2040", self.L_stack, (sx * abs(self.xL), sum(self.stack_y) / 2, self.z_deck + 20.0), "edgeY")
        self._member("gantry", "2040", self.L_gantry, ((self.gx0 + self.gx1) / 2, self.y_g0, (self.z_gb + self.z_gt) / 2), "edgeX", "gantry")
        for sx, side in ((-1, "left"), (1, "right")):
            # each bed frame Y member hangs 3 mm inside the deck cut-out, under the deck
            self._member(f"bed_y_{side}", "2020", self.Y + 54.0, (sx * (self.X / 2 + 7.0), 0.0, self.z_bf - 10.0), "Y")
        # Each Y member lies just outside the bed's X travel (x from X/2 - 3 to
        # X/2 + 17), so the tray can overhang it; the X members and cross
        # members run between their faces toward the bed's centre.
        for sy, end in ((-1, "front"), (1, "rear")):
            self._member(f"bed_x_{end}", "2020", self.X - 6.0, (0.0, sy * (self.Y / 2 + 27.0), self.z_bf - 10.0), "X")
        self.bed_cross_y = fill(-self.Y / 2 + 150.0, self.Y / 2 - 150.0, 300.0)
        for i, y in enumerate(self.bed_cross_y):
            self._member(f"bed_cross_{i + 1}", "2020", self.X - 6.0, (0.0, y, self.z_bf - 10.0), "X")

        # ---- brackets ------------------------------------------------------
        B = self._bracket
        ring = [  # (corner, leg along the X rail, leg along the Y rail), legs pointing away from the corner
            ((-Li / 2, yf), RX, RY),
            ((-Li / 2, yr), (0.0, -1.0, 0.0), RX),
            ((Li / 2, yf), RY, NX),
            ((Li / 2, yr), NX, NY),
        ]
        for corner, a, b in ring:  # bottom: standing on the rails, the base panel is notched around them
            B((*corner, 20.0), a, b)
        for corner, a, b in ring:  # top: hanging under the rails, clear of the lid
            B((*corner, H - 20.0), b, a)
        B((-Li / 2, 10.0, 20.0), RX, RZ)  # the bottom mid-span member, on top of the rails
        B((Li / 2, -10.0, 20.0), NX, RZ)
        for y in (ym, yt):  # mid inner X members, hanging under
            B((-Li / 2, y - 10.0, 130.0), RX, NZ)
            B((Li / 2, y + 10.0, 130.0), NX, NZ)
        for x in self.mid_y_x:  # mid Y members, hanging under
            B((x + 10.0, yf + 20.0, 130.0), RY, NZ)
            B((x - 10.0, ym - 10.0, 130.0), NY, NZ)
        for x in self.top_y_x:  # top cross members, hanging under
            B((x + 10.0, yf, H - 20.0), RY, NZ)
            B((x - 10.0, yr, H - 20.0), NY, NZ)
        # Each post joins the bottom and top X rails (a leaf on the rail, a leaf on
        # the post's inner X face) and both mid rails (leaves on the rails' undersides).
        for sx in (-1, 1):
            ux = (-sx, 0.0, 0.0)
            for y_c, sy in ((yf - 10, 1.0), (yr + 10, -1.0)):
                B((sx * Li / 2, y_c - 10 * sx, 20.0), ux, RZ)
                B((sx * Li / 2, y_c + 10 * sx, H - 20.0), ux, NZ)
                B((sx * Li / 2, y_c + 10 * sx, 130.0), ux, NZ)
                B((sx * px + 10 * sy, y_c + 10 * sy, 130.0), (0.0, sy, 0.0), NZ)
        bx0, bx1 = -self.X / 2 + 3.0, self.X / 2 - 3.0  # bed frame corners: the Y members' inner faces, hanging under
        by0, by1 = -self.Y / 2 - 17.0, self.Y / 2 + 17.0
        zb = self.z_bf - 20.0
        B((bx0, by0, zb), RY, RX)
        B((bx1, by0, zb), NX, RY)
        B((bx0, by1, zb), RX, NY)
        B((bx1, by1, zb), NY, NX)
        for y in self.bed_cross_y:
            B((bx0, y - 10.0, zb), RX, NZ)
            B((bx1, y + 10.0, zb), NX, NZ)

    # ------------------------------------------------------------------ services
    @property
    def rear_panel_y(self) -> float:
        return self.y_rear + 20.0

    def chains(self) -> dict[str, DragChain]:
        x_z = self.z_gt + 16.5
        y_z = self.z_deck + 19.0
        lift = 2 * CHAIN["radius"]
        x_y, y_x = self.y_g0 + 29.4, self.xL - 54.0
        return {
            "x": DragChain((self.x_motor[1] - 56.0, x_y, x_z), (0., x_y, x_z + lift), self.X, 0),
            "y": DragChain((y_x, self.y_rear - 26.0, y_z), (y_x, self.y_g0 + 18.0, y_z + lift), self.Y, 1),
        }

    def chain_wire_ports(self) -> dict[str, tuple[str, Point, float]]:
        """Wire bores through the termination pads, beside the air-hose bore."""
        chains = self.chains()
        ports = {}
        for name, axis, end, across, height, diameter in (
            ("motor_z", "x", "moving", 7.0, 0., MOTOR_CABLE_OD),
            ("limit_z", "x", "moving", -7.0, 0., SIGNAL_CABLE_OD),
            ("bridge_x", "x", "fixed", -7.5, 0., 7.0),
            ("motor_x", "y", "moving", 7.2, -4.4, MOTOR_CABLE_OD),
            ("bridge_y", "y", "moving", 7.2, 3.8, 7.0),
            ("limit_x", "y", "moving", -7., 0., SIGNAL_CABLE_OD),
            ("feed", "y", "fixed", -8.5, 0., 9.0),
        ):
            x, y, z = getattr(chains[axis], end)
            lug = CHAIN["lug"]
            point = (x + lug, y + across, z + height) if axis == "x" else (x + across, y + lug, z + height)
            ports[name] = (f"chain_{axis}_{end}", point, diameter)
        return ports

    def chain_brackets(self) -> list[ChainBracket]:
        """Bracket material and drillings in the layout frame, including the chain-end pads."""
        chains = self.chains()
        half, h, lug = CHAIN["width"] / 2, CHAIN["height"] / 2, CHAIN["lug"]
        brackets = []

        x, y, z = chains["x"].fixed
        beam_back = self.y_g0 + 10.
        z_mount = self.z_gt - 10.
        brackets.append(ChainBracket("chain_x_fixed", "gantry", (
            ((x - 14, beam_back, z_mount - 8), (14., 6., 16.)),
            ((x - 14, beam_back + 6, z_mount - 8), (14., 6., 6.)),
            ((x - 7, beam_back + 12, z_mount - 8), (14., 4., 6.)),
            ((x, beam_back + 16, z_mount - 8), (lug, y - beam_back - 10, 6.)),
            ((x, y - 6, z_mount - 2), (lug, 12., z - h - z_mount + 2)),
            ((x, y - half, z - h), (lug, 2 * half, 2 * h)),
        ), (((x - 7, beam_back - 1, z_mount), 8., 4.5, "Y"),
            ((x - 1, y, z), lug + 2, CHAIN_LUG_BORE, "X"))))

        x, y, z = chains["x"].moving
        shelf_back, shelf_z = self.y_g0 - 23., self.z_beam - 18.
        arm_top = max(z - h + 5, shelf_z + 4)
        brackets.append(ChainBracket("chain_x_moving", "head", (
            ((x, shelf_back - 4.5, shelf_z), (14., 4.5, arm_top - shelf_z)),
            ((x, shelf_back, z - h), (lug, y - half - shelf_back, arm_top - z + h)),
            ((x, y - half, z - h), (lug, 2 * half, 2 * h)),
        ), (((x + 10., shelf_back - 2.25, shelf_z - 1), arm_top + 2 - shelf_z, 3.4, "Z"),
            ((x - 1, y, z), lug + 2, CHAIN_LUG_BORE, "X"))))

        x, y, z = chains["y"].fixed
        seat_x = max(x, -self.Lx_in / 2 + 11.)
        seat_y = self.y_rear + 10.
        seat_z = self.z_mid + 20.
        brackets.append(ChainBracket("chain_y_fixed", None, (
            ((seat_x - 8, seat_y - 4, seat_z), (16., 9., self.z_deck + 7 - seat_z)),
            ((x - 8, y, self.z_deck + 1), (seat_x - x + 16., self.y_rear - y - 10, 6.)),
            ((seat_x - 8, self.y_rear - 10, self.z_deck + 1), (16., seat_y - self.y_rear + 6, 6.)),
            ((x - 8, y, self.z_deck + 7), (16., lug, z - h - self.z_deck - 7)),
            ((x - half, y, z - h), (2 * half, lug, 2 * h)),
        ), (((seat_x, seat_y, seat_z - 1), self.z_deck + 9 - seat_z, 4.5, "Z"),
            ((x, y - 1, z), lug + 2, CHAIN_LUG_BORE, "Y"))))

        x, y, z = chains["y"].moving
        plate_z = self.z_yblock + 6.
        plate_x = self.xL - 40.
        brackets.append(ChainBracket("chain_y_moving", "gantry", (
            ((plate_x, y, plate_z), (14., lug, z - h + 5 - plate_z)),
            ((x, y, z - h), (plate_x - x, lug, 5.)),
            ((x - half, y, z - h), (2 * half, lug, 2 * h)),
        ), (((plate_x + 7, y + 1, plate_z - 1), z - h + 7 - plate_z, 3.4, "Z"),
            ((x, y - 1, z), lug + 2, CHAIN_LUG_BORE, "Y"))))
        for name, point, diameter in self.chain_wire_ports().values():
            axis = 0 if name.startswith("chain_x") else 1
            base = tuple(v - lug - 1 if i == axis else v for i, v in enumerate(point))
            for i, bracket in enumerate(brackets):
                if bracket.name == name:
                    holes = (*bracket.holes, (base, lug + 2, diameter + 0.4, "XY"[axis]))
                    brackets[i] = replace(bracket, holes=holes)
        feed_x, feed_y = self.deck_cable_crossings()["wire_chain_feed"]
        for i, bracket in enumerate(brackets):
            if bracket.name == "chain_y_fixed":
                holes = (*bracket.holes, ((feed_x, feed_y, self.z_deck - 1), 10., 10.8, "Z"))
                brackets[i] = replace(bracket, holes=holes)
        return brackets

    def water_ports(self) -> tuple[Point, Point]:
        z = self.z_beam + self.r + WATER["port_height"]
        inset = WATER["port_inset"]
        return ((self.x_out + inset, self.y_tube, z), (self.x_hv - inset, self.y_tube, z))

    def bulkheads(self) -> dict[str, tuple[Point, str]]:
        y = self.rear_panel_y
        water_z = self.water_ports()[0][2] + 1.5 + WATER["radius"]
        ax, _, az = self.chains()["y"].fixed
        return {
            **{f"water_bulkhead_{side}": ((p[0], y, water_z), "water")
               for side, p in zip(("west", "east"), self.water_ports(), strict=True)},
            "air_bulkhead": ((ax + 18.0, y, az), "air"),
        }

    def exhaust_path(self) -> tuple[PathSegment, ...]:
        """One shallow bend leaving the tray plenum and straightening for the rear collar."""
        return self._exhaust_path(self.exhaust_x, self.exhaust_reduction)

    def _exhaust_path(self, x: float, reduction: float) -> tuple[PathSegment, ...]:
        rear_z = self.z_deck + EXHAUST["rear_height"] + EXHAUST["seat_rise"] - reduction / 2
        return rounded_path(
            ((x, self.Y / 2 + 131., rear_z + 17.), (x, self.Y / 2 + 191., rear_z),
             (x, self.y_rear + 9., rear_z)),
            EXHAUST["radius"],
        )

    def _exhaust_tube_gap(self, leg: PathSegment, diameter: float) -> float:
        dy, dz = leg.end[1] - leg.start[1], leg.start[2] - leg.end[2]
        gap = ((self.y_tube - leg.start[1]) * dz + (self.z_beam - leg.start[2]) * dy) / leg.length
        return gap - diameter / 2 - self.r

    def exhaust_tube_gap(self) -> float:
        """Signed cross-section clearance between the sloping duct and the tube.

        Use the first straight run where the duct passes under the tube.
        The section along the tube's axis also bounds clearance when the tube
        ends short of the duct's centreline.
        """
        return self._exhaust_tube_gap(self.exhaust_path()[0], self.exhaust_diameter)

    def exhaust_plenum(self) -> tuple[tuple[Point, Point, float], ...]:
        """Tray intake profile stations, flattened above the deck under the gantry."""
        x, y, z = self.exhaust_x, self.Y / 2, self.z_deck
        path = self.exhaust_path()
        incline = math.atan2(path[0].start[2] - path[0].end[2], path[0].end[1] - path[0].start[1])
        return (
            ((x, y + 20., self.z_bf + 6.), (0., 0., 1.), 12.),
            ((x, y + 35., z + 11.), (0., 0., 1.), 12.),
            ((x, y + 65., z + 21.), (0., 0., 1.), 24.),
            ((x, y + 99., z + 53.), (0., 0., 1.), 71.),
            (path[0].start, (0., math.sin(incline), math.cos(incline)), self.exhaust_plenum_width),
        )

    def exhaust_plenum_outline(self) -> list[tuple[float, float]]:
        """Outside outline of the folded plenum in the YZ plane."""
        sections = self.exhaust_plenum()
        return [(p[1] + sign * v[1] * h / 2, p[2] + sign * v[2] * h / 2)
                for sign, stations in ((1, sections), (-1, sections[::-1])) for p, v, h in stations]

    def exhaust_guard_opening(self) -> tuple[float, float, float, float]:
        """Clearance around the plenum in the rear guard, below the optical line."""
        half = self.exhaust_diameter / 2 + 6.
        bottom = self.z_deck + (20. if self.exhaust_reduction else 23.)
        return (self.exhaust_x - half, bottom, self.exhaust_x + half, self.z_deck + 134.)

    def exhaust_outlet(self) -> Point:
        return (self.exhaust_x, self.rear_panel_y, self.z_deck + EXHAUST["rear_height"])

    def beam_segments(self) -> dict[str, tuple[Point, float, str]]:
        """Nominal optical centreline at the modelled pose, in increasing axis order."""
        x, y, z = self.xL, self.y_beam0, self.z_beam
        return {
            "beam_tube_to_m1": ((x, self.y_tube, z), self.x_out - x, "X"),
            "beam_m1_to_m2": ((x, y, z), self.y_tube - y, "Y"),
            "beam_m2_to_m3": ((x, y, z), -x, "X"),
            "beam_m3_to_bed": ((0., y, self.z_bed), z - self.z_bed, "Z"),
        }

    def anode_drop_x(self) -> float:
        """Take the positive side of the exhaust where the tube ends over it."""
        pole = self.x_hv + 12.
        edge = self.exhaust_diameter / 2 + 12.
        return max(self.exhaust_x + edge + 2., pole + 12.) if abs(pole - self.exhaust_x) < edge else pole

    def deck_cable_crossings(self) -> dict[str, tuple[float, float]]:
        """Cable penetrations in the deck, clear of the 2020 rails below it."""
        ly = [self.endstop(axis)["origin"][1] + KW12["pins"][1] + 24. for axis in ("y", "yr")]
        meter_x, meter_y, _ = self.meter()["origin"]
        meter_y += METER["case"][2]
        terminal_x = meter_x - METER["terminal_pitch"] / 2
        chain_x = self.chains()["y"].fixed[0]
        # The meter follows the fascia, which can move from one side of the
        # chain to the other as the tube and frame widths change. Keep the
        # lead and its deck opening on the nearer side of the chain envelope.
        center_gap = (CHAIN["width"] + LASER_LEAD_OD) / 2 + 4.
        offset = terminal_x - chain_x
        return_x = chain_x + math.copysign(max(abs(offset), center_gap), offset)
        right_limit_x = self.xR + 39.
        if self._adjust_service_clearance:
            px, py, turned = self._electronics["psu_laser"]
            length, width, _ = self.psu_envelope()
            half_x, half_y = (width / 2, length / 2) if turned else (length / 2, width / 2)
            margin = SIGNAL_CABLE_OD / 2 + FLEXIBLE_CLEARANCE_MM + 1.
            psu_left = px - half_x
            if (psu_left >= self.xR + 30. and right_limit_x > psu_left - margin
                    and ly[1] > py - half_y - margin and self.y_front + 40. < py + half_y + margin):
                right_limit_x = psu_left - margin
        return {
            "wire_motor_l": (self.x_motor[0] + 28., self.y_m + 36.),
            "wire_motor_r": (self.x_motor[1], self.y_m + 36.),
            "wire_limit_y": (self.xL - 34.5, ly[0]),
            "wire_limit_yr": (right_limit_x, ly[1]),
            "wire_chain_feed": (self.xL - 44., self.y_rear - 17.3),
            "wire_interlock": (self.Lx_in / 2 - 8., self.y_front + 80.),
            "wire_laser_return": (return_x, meter_y + 26.),
            "wire_meter_return": (meter_x + METER["terminal_pitch"] / 2, meter_y + 30.),
        }

    def wire_routes(self) -> list[TubeRoute]:
        """Exposed conductors and harness sections, with chain interiors counted for stock."""
        ports = self.chain_wire_ports()
        crossings = self.deck_cable_crossings()
        routes = []
        bay, front = self.z_base + self.panel_t + 70., self.y_front + 30.
        motor, signal, hv = MOTOR_CABLE_OD, SIGNAL_CABLE_OD, LASER_LEAD_OD
        wire_bend = 5.
        min_jog = 2 * wire_bend + 1.  # Two bend tangents with a straight between them.

        def wire(name, description, points, ends, *, diam=signal, group=None, witnesses=None, sizes=None, bend=wire_bend):
            path = rounded_path(tuple(points), bend)
            routes.append(TubeRoute(name, description, path, diam, None, "#663951" if diam == hv else "#41464e",
                                    ends, group, sizes or (diam,), witnesses))

        def port(name, sign=1):
            attachment, (x, y, z), d = ports[name]
            return attachment, (x, y, z + sign * d / 2)

        def controller(i):
            x, y, turned = self.electronics()["controller_octopus"]
            dx, dy = -54. + 16. * i, 17.
            if turned:
                dx, dy = -dy + 3. * i, dx
            return x + dx, y + dy, self.z_base + self.panel_t + 17.

        def bay_link(point, dest, front_y, deck_height, *, lane_x=None):
            """Turn across the front of the bay on an individual height and row."""
            x = point[0] if lane_x is None else lane_x
            z = point[2]
            xc, yc, zc = dest
            h = self.z_base + self.panel_t + deck_height
            return ((x, front_y, z), (x, front_y, h), (xc, front_y, h), (xc, yc, h), (xc, yc, zc))

        psu_x, psu_y, turned = self.electronics()["psu_laser"]
        lp, wp, hp = self.psu_envelope()
        psu_width, psu_depth = (wp, lp) if turned else (lp, wp)
        psu_top = self.z_base + self.panel_t + hp
        right_drop_x = crossings["wire_motor_r"][0]
        front_psu = any(self.electronics_growth) and psu_y + psu_depth / 2 <= -self.Y / 2 - 40.
        bypass_psu = front_psu and abs(right_drop_x - psu_x) < (psu_width + motor) / 2 + 3.

        # Stagger the bay crossings in Y and in height, including the turns.
        for i, side in enumerate("lr"):
            name = f"wire_motor_{side}"
            x, y = crossings[name]
            z = self.z_deck + 78.
            drop = (x, y, bay + 7. * i)
            jog = ()
            end = drop
            if i and bypass_psu:
                # Take the wall lane below the other right-hand cables, then
                # cross in front of the PSU with the other controller leads.
                drop = (x, y, bay - 14.)
                end = (self.Lx_in / 2 - 6., y, drop[2])
                jog = (end,)
            xm = self.x_motor[i]
            wire(name, f"{side.upper()} Y stepper cable",
                 ((xm, self.y_m + NEMA_BODY_HALF, z), (xm, y, z), (x, y, z), drop, *jog,
                  *bay_link(end, controller(i), front - 10. + 8. * i, 34. + 7. * i)),
                 (f"motor_{side}", "controller"), diam=motor)
        for i, (axis, sign) in enumerate((("y", -1), ("yr", 1))):
            name = f"wire_limit_{axis}"
            ox, oy, oz = self.endstop(axis)["origin"]
            py, pz = oy + KW12["pins"][1], oz - KW12["pin_size"][2]
            px = ox + sign * signal / 2
            x, y = crossings[name]
            low = self.z_deck + 20.
            # The west cable angles inboard of the lower Y chain run.
            approach = ()
            if i:
                elbow = ox + sign * 22.
                approach = ((elbow, py, low), (elbow, y, low))
            end = (x, y, bay if i else bay - 7.)
            dest = controller(i + 2)
            row = front + 4. + 6. * i
            bend = 4.
            lane_height = 47. + 5. * i
            cross = ()
            if i:
                # The deck penetration can be directly above the PSU even
                # on an ungrown frame. Carry the lead over the case and
                # drop to the controller lane as it turns across the bay.
                margin = signal / 2 + FLEXIBLE_CLEARANCE_MM
                if (abs(x - psu_x) < psu_width / 2 + margin
                        and row < psu_y + psu_depth / 2 + margin
                        and y > psu_y - psu_depth / 2 - margin
                        and bay < psu_top + margin):
                    end = (x, y, psu_top + margin + bend + 1.)
                    if row > psu_y - psu_depth / 2 - margin:
                        # A turned case can cover the crossover row. Clear
                        # its inboard face before descending to cross the bed.
                        clear_x = min(x - 2 * bend - 1., psu_x - psu_width / 2 - margin - bend - 1.)
                        cross = (end, (x, row, end[2]))
                        end = (clear_x, row, end[2])
            wire(name, f"{axis.upper()} home-switch cable",
                 ((px, py, pz), (px, py, low), *approach, (x, y, low), *cross,
                  end, *bay_link(end, dest, row, lane_height)),
                 (f"limit_{axis}", "controller"), witnesses=((ox, py, pz), dest), bend=bend)

        # Fixed interlock, outside the gantry envelope on the right side.
        ix, iy, iz = self.interlock()["body"]
        c, sn = math.cos(self.interlock()["angle"]), math.sin(self.interlock()["angle"])
        ly, lz = AZ15["length"], -13.
        source = (ix, iy + ly * c - lz * sn, iz + ly * sn + lz * c)
        x, y = crossings["wire_interlock"]
        end = (x, y, bay)
        wire("wire_interlock", "Door interlock cable",
             (source, (ix, y, source[2]), (x, y, source[2]), end, *bay_link(end, controller(4), front - 18., 57.)),
             ("interlock_body", "controller"))

        # Two conductors from the head pass through X, then join the X motor
        # and X switch conductors in the Y carrier. The four share its feed.
        attach, dst, _ = ports["motor_z"]
        _, hy, hz = dst
        zy, zz = self.y_beam0 - 46., self.z_beam + 4.
        reach = 63.
        # A shallow height change fits in the long Y leg without a short vertical jog.
        z_rise = ((reach, zy, hz),) if abs(hz - zz) >= min_jog else ()
        wire("wire_motor_z", "Z stepper cable",
             ((NEMA_BODY_HALF, zy, zz), (reach, zy, zz), *z_rise,
              (reach, hy, hz), dst), ("z_motor", attach), diam=motor, group="head",
             witnesses=((NEMA_BODY_HALF, zy, zz), port("motor_z")[1]))

        attach, dst, _ = ports["limit_z"]
        _, hy, hz = dst
        zx, zy, zz = self.endstop("z")["origin"]
        pin = (zx + KW12["pin_size"][2], zy, zz - KW12["pins"][1])
        sx, sy, sz = pin[0], pin[1] - signal / 2, pin[2]
        reach = 48.2
        wire("wire_limit_z", "Z home-switch cable",
             ((sx, sy, sz), (reach, sy, sz), (reach, sy, hz), (reach, hy, hz), dst),
             ("limit_z", attach), group="head", witnesses=(pin, port("limit_z")[1]), bend=4.)

        attach, dst, _ = ports["limit_x"]
        tx, _, tz = dst
        ox, oy, oz = self.endstop("x")["origin"]
        pin = (ox + KW12["pins"][1], oy - KW12["pin_size"][2], oz)
        sx, sy, sz = pin[0], pin[1], pin[2] + signal / 2
        ahead, behind = self.y_g0 - 90., self.y_g0 + 43.
        over_chain = sz + 1.
        wire("wire_limit_x", "X home-switch cable",
             ((sx, sy, sz), (sx, ahead, sz), (tx, ahead, over_chain), (tx, behind, over_chain), (tx, behind, tz), dst),
             ("limit_x", attach), group="gantry", witnesses=(pin, port("limit_x")[1]), bend=4.)

        attach, dst, _ = ports["motor_x"]
        tx, _, tz = dst
        xm, ym, zm = self.x_motor[1], self.y_g0 + self.belt_line + NEMA_BODY_HALF, self.z_xface + 17.
        bend_y = self.y_g0 + 41.6
        middle_z = self.z_gt + 1.
        approach_x = tx + 16.
        wire("wire_motor_x", "X stepper cable",
             ((xm, ym, zm), (xm, bend_y, zm), (xm, bend_y, middle_z), (approach_x, bend_y, middle_z),
              (approach_x, bend_y, tz), (tx, bend_y, tz), dst), ("x_motor", attach), diam=motor, group="gantry",
             witnesses=((xm, ym, zm), port("motor_x", -1)[1]), bend=4.)

        attach, src, _ = ports["bridge_x"]
        target, dst, _ = ports["bridge_y"]
        sx, sy, sz = src
        tx, _, tz = dst
        bend_y = self.y_g0 + 50.
        run_z = max(self.z_gt + 49., self.z_beam + 16.)
        east = sx + 13.
        wire("wire_chain_bridge", "X-to-Y carrier harness",
             (src, (east, sy, sz), (east, sy, run_z), (east, bend_y, run_z),
              (tx, bend_y, run_z), (tx, bend_y, tz), dst),
             (attach, target), diam=7., group="gantry", sizes=(motor, signal),
             witnesses=(port("bridge_x")[1], port("bridge_y")[1]))

        attach, src, feed_od = ports["feed"]
        x, y = crossings["wire_chain_feed"]
        feed_height = bay - 10.
        if abs(x - psu_x) <= (psu_width + feed_od) / 2 + 3.:
            feed_height = max(feed_height, psu_top + feed_od / 2 + 3.5)
        end = (x, y, feed_height)
        sx, sy, sz = src
        # Cross above the hose, then drop between the tube and rear frame rails.
        lift = sz + 18.
        turn_y = sy + 10.
        feed_row, feed_lane = front + 21., x
        if self._adjust_service_clearance:
            if self._electronics["controller_octopus"][2]:
                # The pins on a rotated controller are staggered in Y. Enter
                # the last port from the rear, beyond the other five wires.
                feed_row = controller(5)[1] + min_jog
            else:
                left, right = controller(0)[0], controller(1)[0]
                clearance = (motor + feed_od) / 2 + PAIR_CLEARANCE_MM + 0.1
                if min(abs(x - left), abs(x - right)) < clearance:
                    if x < left:
                        feed_lane = left - clearance
                    elif x > right:
                        feed_lane = right + clearance
                    else:
                        feed_lane = (left + right) / 2
        wire("wire_chain_feed", "Y carrier feed to controller",
             (src, (sx, turn_y, sz), (sx, turn_y, lift), (x, y, lift), end,
              *bay_link(end, controller(5), feed_row, 25., lane_x=feed_lane)),
             (attach, "controller"), diam=9., sizes=(motor, motor, signal, signal),
             witnesses=(port("feed")[1], controller(5)))

        # The deck lead holes follow the tube ends, with the anode drop clear of the exhaust.
        laser_bay_z = max(bay, psu_top + 15.)
        p1 = (psu_x + psu_width / 4, psu_y, psu_top)
        p2 = (psu_x - psu_width / 4, psu_y, psu_top)
        under_bed = (abs(psu_x) + psu_width / 2 <= self.X / 2 - 15.
                     and abs(psu_y) + psu_depth / 2 <= self.Y / 2 - 15.)
        anode_bend = 6.
        under_bed_height = self.z_bf - 20. - hv / 2 - FLEXIBLE_CLEARANCE_MM - 1.
        terminal_z = laser_bay_z
        terminal_approach = ()
        if under_bed and under_bed_height < laser_bay_z:
            laser_bay_z = under_bed_height
            terminal_z = laser_bay_z
            if terminal_z <= psu_top + anode_bend:
                # Stay low past the rear bed rail, then rise enough for the
                # last elbow to seat vertically on the taller power supply.
                terminal_z = psu_top + anode_bend + 1.
                clear_of_rail_y = self.Y / 2 + 17. - hv / 2 - FLEXIBLE_CLEARANCE_MM - anode_bend
                before_psu_y = psu_y + psu_depth / 2 + hv / 2 + anode_bend
                terminal_approach = ((p1[0], clear_of_rail_y, laser_bay_z),
                                     (p1[0], before_psu_y, terminal_z))
        x, y, z = self.anode_drop_x(), self.y_tube + 22., self.z_beam
        # A PSU across the bay needs an aft crossover to clear the other deck drops.
        cross_y = self.y_rear + 4. if p1[0] < self.x_out - 10. < x else y
        short_jog = any(self.electronics_growth) and 0. < abs(p1[0] - x) <= 2 * anode_bend + 1.
        if bypass_psu and not short_jog and abs(p1[0] - right_drop_x) < (hv + motor) / 2 + 3.:
            # Keep the anode in its own lane past the right motor's vertical drop.
            cross_y = p1[1]
        lane_y = cross_y
        if short_jog:
            # A shallow diagonal changes lanes without two tightly spaced elbows.
            lane_y += math.copysign(min(30., abs(p1[1] - cross_y) / 2.), p1[1] - cross_y)
        if front_psu:
            # Crossing to the terminal at the back would put the long run
            # through the hanging bed frame. Use the clear lane between the
            # bed hangers and the right Y drive, and cross in front of the bed.
            lane_x = self.X / 2 + 17. + 28. + hv / 2 + FLEXIBLE_CLEARANCE_MM + 3.
            cross_y = y
            lane_y = y - 25. if abs(lane_x - x) <= 2 * anode_bend + 1. else y
            anode_approach = ((x, cross_y, laser_bay_z), (lane_x, lane_y, laser_bay_z),
                              (lane_x, p1[1], laser_bay_z))
        else:
            anode_approach = ((x, cross_y, laser_bay_z), (p1[0], lane_y, laser_bay_z))
            bracket_bottom = self.z_mid - BRACKET["size"]
            if (psu_x - psu_width / 2 >= self.xR + 30.
                    and (self._adjust_service_clearance or laser_bay_z + hv / 2 + FLEXIBLE_CLEARANCE_MM > bracket_bottom)):
                # The long run to a side PSU passes the rear mid-rail brackets.
                # Shift it outboard of their feet and turn back at the terminal.
                margin = hv / 2 + FLEXIBLE_CLEARANCE_MM + 1.
                lane_x = p1[0]
                feet = sorted(b.footprint() for b in self.brackets if b.corner[2] == self.z_mid and b.v[2] == -1.)
                for bx0, by0, bx1, by1 in feet:
                    if bx0 - margin < lane_x < bx1 + margin and p1[1] - margin < by1 and by0 < cross_y + margin:
                        lane_x = bx1 + margin
                if lane_x != p1[0]:
                    rear_y = cross_y - 25. if abs(lane_x - x) <= 2 * anode_bend + 1. else cross_y
                    front_y = p1[1] + 25. if lane_x - p1[0] <= 2 * anode_bend + 1. else p1[1]
                    anode_approach = ((x, cross_y, laser_bay_z), (lane_x, rear_y, laser_bay_z),
                                      (lane_x, front_y, laser_bay_z))
        wire("wire_laser_anode", "Laser PSU to tube anode",
             ((self.x_hv, self.y_tube, z), (x, self.y_tube, z), (x, y, z), (x, y, laser_bay_z),
              *anode_approach, *terminal_approach, (p1[0], p1[1], terminal_z), p1),
             ("laser_tube", "psu_laser"), diam=hv, bend=anode_bend)

        mx, my, mz = self.meter()["origin"]
        my += METER["case"][2]
        half_pitch = METER["terminal_pitch"] / 2
        meter_in, meter_out = (mx - half_pitch, my, mz), (mx + half_pitch, my, mz)
        x, y = self.x_out - 10., self.y_tube + 22.
        v, w = crossings["wire_laser_return"]
        cathode_y = WATER["od"] + 3.5
        cathode_z = z - math.sqrt(max(0., (self.r / 2)**2 - cathode_y**2))
        wire("wire_laser_return", "Tube cathode to current meter",
             ((self.x_out + 7., self.y_tube + cathode_y, cathode_z), (self.x_out + 7., y, cathode_z),
              (x, y, cathode_z), (x, y, bay + 7.), (x, front - 14., bay + 7.), (v, front - 14., bay + 7.),
              (v, w, bay + 7.), (v, w, mz), meter_in),
             ("laser_tube", "tube_current_meter"), diam=hv, bend=6.)
        v, w = crossings["wire_meter_return"]
        meter_bay_z = max(bay - 7., psu_top + 7.)
        meter_row = front - 22.
        crosses_bay = abs(p2[0] - v) >= min_jog
        # Pass under the cathode lead before rising across the front of the bay.
        drop = bay - 7. if crosses_bay else meter_bay_z
        # When both terminals use the same lane, a diagonal takes up the small offset.
        meter_turn = ((v, meter_row, drop), (p2[0], meter_row, meter_bay_z)) if crosses_bay else ()
        wire("wire_meter_return", "Current meter to laser PSU return",
             (meter_out, (v, w, mz), (v, w, drop), *meter_turn,
              (p2[0], p2[1], meter_bay_z), p2),
             ("tube_current_meter", "psu_laser"), diam=signal)
        return routes

    def service_routes(self) -> list[TubeRoute]:
        """Home-pose paths. Chain interiors carry the unpictured portions of the air hose."""
        routes = []
        wall = (WATER["od"] - WATER["bore"]) / 2
        for side, start in zip(("west", "east"), self.water_ports(), strict=True):
            name = f"water_bulkhead_{side}"
            (x, y, z), _ = self.bulkheads()[name]
            end = (x, y - BULKHEAD["barb"], z)
            path = rounded_path((start, (x, start[1], z), end), WATER["radius"])
            routes.append(TubeRoute(f"water_{side}", f"Cooling water hose, {side} run", path,
                                    WATER["od"], wall, "#3098c9", ("laser_tube", name)))

        chains = self.chains()
        lug = CHAIN["lug"]
        (ax, ay, az), _ = self.bulkheads()["air_bulkhead"]
        yx, yy, yz = chains["y"].fixed
        y_end = (yx, yy + lug, yz)
        y_elbow = yy + lug + 10.5
        air_rear = ((ax, ay - BULKHEAD["barb"], az), (ax, y_elbow, az), (yx, y_elbow, yz), y_end)
        yx, yy, yz = chains["y"].moving
        xx, xy, xz = chains["x"].fixed
        crossover_y, crossover_z, crossover_x = self.y_g0 + 58., xz + 22., xx + 23.
        air_bridge = ((yx, yy + lug, yz), (yx, crossover_y, yz),
                      (yx, crossover_y, crossover_z), (crossover_x, crossover_y, crossover_z),
                      (crossover_x, xy, xz), (xx + lug, xy, xz))
        hx, hy, hz = chains["x"].moving
        nz = self.z_lens0 + AIR["nozzle_z"]
        air_head = ((hx + lug, hy, hz), (hx + 54., hy, hz), (hx + 54., self.y_beam0, hz),
                    (hx + 54., self.y_beam0, nz), (AIR["nozzle_reach"], self.y_beam0, nz))
        for name, points, ends, group in (
            ("air_rear", air_rear, ("air_bulkhead", "chain_y_fixed"), None),
            ("air_bridge", air_bridge, ("chain_y_moving", "chain_x_fixed"), "gantry"),
            ("air_head", air_head, ("chain_x_moving", "nozzle"), "head"),
        ):
            routes.append(TubeRoute(name, "Air-assist hose", rounded_path(points, AIR["radius"]),
                                    AIR["od"], (AIR["od"] - AIR["bore"]) / 2, "#e07f40", ends, group))
        routes.append(TubeRoute("exhaust_duct", "Internal exhaust duct", self.exhaust_path(),
                                self.exhaust_diameter, EXHAUST["wall"], "#9da8b2", ("exhaust_plenum", "exhaust_collar")))
        return [*routes, *self.wire_routes()]

    # ------------------------------------------------------------------ panels
    @property
    def gantry(self) -> Member:
        """The beam itself: the one frame member that moves."""
        return next(m for m in self.members if m.group == "gantry")

    def hanger_y(self) -> list[float]:
        """Stations of the bed hangers along each bed frame Y member."""
        return [0.0, *(sy * (self.Y / 2 - 40.0) for sy in (-1.0, 1.0))] if self.Y >= 200.0 else [0.0]

    def hinge_x(self) -> list[float]:
        """Symmetric hinge centres measured from the ends of the moving door."""
        return [self.door_x0 + HINGE_END_INSET_MM, self.door_x0 + self.door_w - HINGE_END_INSET_MM]

    @property
    def standing_height(self) -> float:
        """Nominal frame height measured up from the feet."""
        return self.H + FOOT["height"]

    def feet(self) -> list[tuple[float, float]]:
        """Spacers just inside the side rails and clear of the four corner brackets."""
        setback = FOOT["spacer_d"] / 2 + 0.5
        x = self.Lx_in / 2 - setback
        end = BRACKET["size"] + setback
        return [(sx * x, y) for sx in (-1, 1) for y in (self.y_front + end, self.y_rear - end)]

    def endstop(self, axis: str) -> dict:
        """World switch origin, axes, bracket boxes and locating holes at the build pose.

        A roller meets a 45 degree lead-in so further travel deflects the
        lever beyond the switch's operating point.
        Bracket boxes are expressed relative to the switch's world origin.
        """
        rx, rz = KW12["roller"]
        cam = STOP_CAM
        inset = ROLLER_INSET
        depth = cam["x_depth"] if axis == "x" else cam["depth"]
        reach = rx - depth + math.sqrt(2) * (KW12["roller_d"] / 2 + cam["free_gap"]) + inset
        w = KW12["size"][1]
        if axis == "x":
            x = -self.X / 2 - self.head_half - self.clamp_depth - reach
            y = self.y_g0 + self.x_clamp_front + inset - rz
            base_t = 5.25
            z = self.z_gt + base_t + w / 2
            # The shoe is inboard of the idler's full adjustment range. Its
            # arm goes forward below the belt and both clamps.
            slot_x, slot_y = x + reach - 6, self.y_g0
            boxes = [((slot_x - x - 3, -w / 2, -base_t - w / 2), (6, slot_y - y + 5 + w / 2, base_t)),
                     ((2, -w / 2 - 1, -base_t - w / 2), (17, w + 2, base_t))]
            return {"origin": (x, y, z), "rot": ((1, 0, 0), (0, 0, -1), (0, 1, 0)),
                    "boxes": boxes, "mount": [(slot_x, slot_y, self.z_gt)], "mount_d": 3.4, "cam_depth": depth}
        if axis in ("y", "yr"):
            right = axis == "yr"
            rail = self.xR if right else self.xL
            x = rail + (27.0 if right else -27.0)
            y = self.y_g0 - self.Y / 2 + self.xy_plate_front - reach
            z = self.z_yblock + inset - rz
            boxes = [((-16, 2, self.z_deck - z), (32, 18, 5)),
                     (((-w / 2 - 5) if right else w / 2, 2, self.z_deck - z), (5, 18, z - self.z_deck + 7))]
            return {"origin": (x, y, z), "rot": "Y", "boxes": boxes,
                    "mount": [(x + dx, y + 10, self.z_deck) for dx in (-12.5, 12.5)], "mount_d": 4.5,
                    "cam_at": x - rail, "cam_depth": depth}
        x = self.carriage_half - inset + rz
        y = self.y_beam0 + 9.0
        z = self.z_lens0 + self.Z + self.carriage_top + reach
        shelf = self.z_deck + self.shelf
        boxes = [((17 - x, -4, shelf - z - 4), (x + 2 - 17, 15, 4)),
                 ((-6, w / 2, -20.5), (8, 5, shelf - z + 20.5))]
        return {"origin": (x, y, z), "rot": ((0, 0, -1), (0, -1, 0), (-1, 0, 0)),
                "boxes": boxes, "mount": [(20, y + dy, shelf - 4) for dy in (-1, 8)], "mount_d": 3.4,
                "cam_at": y - self.y_beam0, "cam_depth": depth}

    def interlock(self) -> dict:
        """The AZ15 front entry faces forward under the top rail at the door's latch edge."""
        a = AZ15
        face_y = self.y_front - 3.0
        x = self.Lx_in / 2 - 62.0
        z = self.H - 30.0
        hinge_y, hinge_z = self.y_front - 31.0, 8.0
        # Align the straight slot with the tangent at the middle of the
        # insertion stroke, to limit the radial error as the tongue withdraws.
        angle = -math.atan2(face_y - hinge_y + a["insertion"] / 2, z - hinge_z)
        c, s = math.cos(angle), math.sin(angle)
        flange = a["insertion"] - a["key_reach"]
        return {
            "body": (x, face_y, z), "rot": ((1, 0, 0), (0, c, s), (0, -s, c)), "angle": angle,
            "key": (x, face_y + flange * c, z + flange * s),
            "rail_z": self.H - 20.0, "rail_y": self.y_front - 10.0,
            "rail_bolts": (-34.5, 34.5), "rail_foot_width": 11.0, "door_y": self.y_front - 20.0,
            "hinge": (hinge_y, hinge_z),
        }

    def meter(self) -> dict:
        """Positions in world coordinates, with the fascia cutout in its own sheet coordinates."""
        m = METER
        x0, panel_y = -self.Lx_o / 2, self.y_front - 20.0
        px, pz = 64.0, self.H - 85.0
        x, outer_y = x0 + px, panel_y - self.panel_t
        trim_t = m["trim"][2]
        cut_w, cut_h = m["cutout"]
        lip_w, lip_gap = 18.0, 0.4  # shims set the overlap behind the door without binding it
        lip_x = self.door_x0 + 5.0 - lip_w
        lips = [(lip_x, panel_y + lip_gap, z, hi - z) for z, hi in (
            (self.z_base, self.z_mid), (self.z_mid + 20, self.H - 20),
        )]
        return {
            "fascia": (x0, panel_y, 0), "origin": (x, outer_y - trim_t, pz),
            "trim": (x, outer_y, pz), "centre": (px, pz),
            "cutout": (px - cut_w / 2, pz - cut_h / 2, px + cut_w / 2, pz + cut_h / 2),
            "studs": [(x + dx, panel_y, pz + m["stud_z"]) for dx in (-m["stud_pitch"] / 2, m["stud_pitch"] / 2)],
            "lips": lips, "lip_w": lip_w, "lip_gap": lip_gap, "lip_screw_x": 5.0, "lip_screw_end": 20.0,
        }

    def window(self) -> dict:
        """The door's window, in the door's own frame (see `parts.panels`): x from its left edge, y from its bottom edge.

        The opening runs nearly the whole width between the meter fascia and
        the right post, in the band between the front mid and top rails, so the bed and
        the head stay in view while the door is shut.  An acrylic pane lies on
        the inside of the door over the opening, held by a ring of plywood
        strips, and the pane stops 2 mm short of every frame member behind
        the door: the posts, the mid rail, and the top rail's corner brackets,
        which stand in the depth of the front.  Each bracket's upright leaf
        lies 4 mm off its post, and its web closes the bracket's corner
        diagonally, so the pane's top edge also drops below the rail.
        """
        ring, clear, t, pane = 20.0, 2.0, self.panel_t, 3.0  # the strips are cut from the panel stock; the pane is 3 mm acrylic
        out = BRACKET["leaf"] + clear  # the pane's edge stands this far beyond the post's face: 2 mm off the brackets' upright leaves
        down = ceil_to(BRACKET_WEB_REACH + clear * math.sqrt(2.0) - out, 1.0)  # and its top this far below the top rail's face: 2 mm across the webs
        x0, x1 = out + ring, self.door_w - 20.0 - out - ring
        y0 = self.z_mid + 20.0 - self.door_z0 + clear + ring  # above the front mid rail
        y1 = self.H - 20.0 - down - self.door_z0 - ring
        if x1 - x0 < 60.0 or y1 - y0 < 60.0:
            raise ValueError(f"no room for a door window: opening {x1 - x0:g} x {y1 - y0:g} mm")
        # screw positions along the strips: at the four corners, then at most 150 mm apart in between
        xs = [x0 - ring / 2, *fill(x0 - ring / 2, x1 + ring / 2, 150.0), x1 + ring / 2]  # door x, along a horizontal strip
        ys = [y0 - ring / 2, *fill(y0 - ring / 2, y1 + ring / 2, 150.0), y1 + ring / 2]  # door y, along a vertical one
        px0, py0, px1, py1 = x0 - ring, y0 - ring, x1 + ring, y1 + ring  # the pane, 20 mm past the opening on every side
        # the screws run along the strips' centre lines: at the four corners, then at most 150 mm apart in between
        screws = {(x, y) for x in xs for y in (ys[0], ys[-1])} | {(x, y) for x in (xs[0], xs[-1]) for y in ys[1:-1]}
        return {
            "opening": (x0, y0, x1, y1),
            "pane": (px0, py0, px1, py1),
            "ring": ring,
            "pane_t": pane,
            "screws": sorted(screws),  # in the door's frame
            "strip_h": [(x - px0, ring / 2) for x in xs],  # a horizontal strip's screws, in the strip's own frame
            "strip_v": [(ring / 2, y - y0) for y in ys[1:-1]],  # a vertical strip's
            "screw_length": ceil_to(2 * t + pane + 5.0, 5.0),  # door + pane + strip, then the nut and 2 mm
        }

    def guard_segments(self) -> list[tuple[float, float]]:
        """The tube guard's x ranges, in front of the tube and clear of what stands before it.

        The main screen runs from beside the Y motor A tower to motor B's; the
        tube's HV end shows east of motor B, behind the right-hand stack, and
        gets a screen of its own when there is room for one.
        """
        main = (self.x_motor[0] + 35.0, self.x_motor[1] - 35.0)  # 3 mm inside the Y motor tower bases
        east = (self.xR + 10.0, min(self.x_hv + 20.0, self.Lx_in / 2 - 10.0))
        return [main] + ([east] if east[1] - east[0] >= 60.0 else [])

    def guard_holders(self) -> list[tuple[int, float]]:
        """(segment, x) of the holders, including a single foot for a short east screen."""
        out = []
        for i, (x0, x1) in enumerate(self.guard_segments()):
            if i and self._adjust_service_clearance and x1 - x0 < 2 * GUARD_HOLDER_WIDTH:
                # A short east screen can sit on one holder. Two end holders
                # on this span would overlap at deck level.
                out.append((i, (x0 + x1) / 2))
                continue
            n = max(2, math.ceil((x1 - x0 - 40.0) / 300.0) + 1)
            for k in range(n):
                x = x0 + 20.0 + (x1 - x0 - 40.0) * k / (n - 1)
                clearance = self.exhaust_diameter / 2 + 27.
                if i == 0 and abs(x - self.exhaust_x) < clearance:
                    x = min(x1 - 20., max(x0 + 20., self.exhaust_x + math.copysign(clearance, x - self.exhaust_x)))
                out.append((i, x))
        return out

    def y_guard(self) -> float:
        """Rear face of the tube guard: its holders stop 2 mm short of the cradles' bases, behind the Y motor towers."""
        return self.y_tube - self.r - 25.0

    def side_grommet_x(self, side: str) -> float:
        """Cable grommet on a side panel (local x: rear to front on the left, front to rear on the right)."""
        return (self.y_rear + 18.0) - (self.y_m - 80.0) if side == "left" else (self.y_m - 80.0) - (self.y_front + 18.0)

    def base_notches(self) -> list[tuple[float, float, float, float]]:
        """Rectangles cut from the base panel where brackets stand on the bottom rails."""
        return [b.footprint() for b in self.brackets if abs(b.corner[2] - 20.0) < 1e-6]

    def electronics(self) -> dict[str, tuple[float, float, bool]]:
        """Where the controller and the two PSUs stand: {part: (x centre, y centre, turned)}."""
        return self._electronics.copy()

    def _fit_electronics(self, width: float, depth: float) -> tuple[float, float, dict[str, tuple[float, float, bool]]]:
        # Rank candidates by total added width and depth, trying more depth first on ties.
        # At minimum Y a side bay has room for the two low-voltage boxes at opposite
        # ends with 10 mm between them. Once wide enough, the other side takes any laser PSU.
        for steps in count():
            for x_steps in range(steps + 1):
                li = width + x_steps * FRAME_STEP_MM
                ly = depth + (steps - x_steps) * FRAME_STEP_MM
                if (placed := self._place_electronics(li, ly, grown=steps > 0)) is not None:
                    return li, ly, placed

    def _place_electronics(self, Li: float, depth: float, *, grown: bool) -> dict[str, tuple[float, float, bool]] | None:
        """Try the existing bay placement at a candidate clear width and depth.

        The bay under the deck has four usable floor areas: the strips left and
        right of the bed, the shallow strip in front of it, and the floor under
        it (less headroom).  Each box takes the first area it fits in, near a
        corner, clear of the boxes placed before it.
        """
        X, Y = self.X, self.Y
        yf, ym = self.y_rear - depth, self.y_m
        free = self.z_mid - (self.z_base + self.panel_t)
        areas = {
            "left": (-Li / 2 + 20, self.xL - 30, yf + 20, ym - 20, free),
            "right": (self.xR + 30, Li / 2 - 20, yf + 20, ym - 20, free),
            "front": (-Li / 2 + 20, Li / 2 - 20, yf + 20, -Y / 2 - 15, free),
            "under": (-X / 2 + 15, X / 2 - 15, -Y / 2 + 15, Y / 2 - 15, (self.z_bf - 20) - (self.z_base + self.panel_t)),
        }
        lp, wp, hp = self.psu_envelope()
        items = [  # (part, size, areas in order of preference, rear corners first?)
            ("controller_octopus", (153.0, 92.0, 17.0), ("left", "right", "under", "front"), False),
            ("psu_24v", (200.0, 110.0, 30.0), ("left", "right", "under", "front"), False),
            ("psu_laser", (lp, wp, hp), ("right", "left", "under", "front"), True),  # near the tube's HV end
        ]
        placed: list[tuple[float, float, float, float]] = []  # x0, x1, y0, y1

        def fits(box):
            return all(box[2] > p[3] + 10 or p[2] > box[3] + 10
                       or box[0] > p[1] + 10 or p[0] > box[1] + 10 for p in placed)

        out: dict[str, tuple[float, float, bool]] = {}
        for name, (a, b, h), order, rear in items:
            for key in order:
                x0, x1, y0, y1, head = areas[key]
                if grown and key == "front" and name == "psu_laser":
                    # Keep cable crossings ahead of the box and the bed's
                    # hanging frame and brackets behind it.
                    y0, y1 = yf + 55., -Y / 2 - 40.
                found = None
                for turned in (False, True):
                    wa, wb = (b, a) if turned else (a, b)
                    if wa > x1 - x0 or wb > y1 - y0 or h > head:
                        continue
                    corners = ((x0, y1 - wb), (x1 - wa, y1 - wb), (x0, y0), (x1 - wa, y0)) if rear else ((x0, y0), (x0, y1 - wb), (x1 - wa, y1 - wb), (x1 - wa, y0))
                    for cx, cy in corners:
                        box = (cx, cx + wa, cy, cy + wb)
                        if fits(box):
                            found = (box, turned)
                            break
                    if found:
                        break
                if found:
                    box, turned = found
                    if grown and key == "front" and name == "psu_laser":
                        # Clear the fore-aft lanes along both sides of the bed
                        # within the first envelope that fits the three boxes.
                        half_x = (box[1] - box[0]) / 2
                        centered = (-half_x, half_x, box[2], box[3])
                        if fits(centered):
                            box = centered
                    placed.append(box)
                    out[name] = ((box[0] + box[1]) / 2, (box[2] + box[3]) / 2, turned)
                    break
            else:
                return None
        return out

    def panel_fixing_rows(self) -> dict[str, list[tuple[float, float]]]:
        """Screw positions (mm from the panel's own edges) fixing each wall to the frame."""
        pitch = 250.0
        rows: dict[str, list[tuple[float, float]]] = {}
        for name, w, h, edge_v in (
            ("left", self.Ly_o - 4.0, self.H, 8.0),  # vertical edges sit over the posts' slots
            ("right", self.Ly_o - 4.0, self.H, 8.0),
            ("rear", self.Lx_o, self.H, 10.0),
            ("top", self.Lx_o, self.Ly_o, 10.0),
        ):
            pts = []
            for x in (edge_v, w - edge_v):
                pts += [(x, y) for y in (10.0, h - 10.0, *fill(10.0, h - 10.0, pitch))]
            for y in (edge_v, h - edge_v):
                pts += [(x, y) for x in fill(10.0, w - 10.0, pitch)]
            rows[name] = pts
        rows["fascia"] = [(10.0, z) for z in (10.0, self.z_mid + 10, self.H - 10.0)]
        rows["fascia"] += [(self.fascia_w - 10, z) for z in (10.0, self.z_mid + 10, self.H - 10.0)]
        return rows

    # ------------------------------------------------------------------ misc
    def psu_envelope(self) -> tuple[float, float, float]:
        return PSU_ENVELOPES[self.spec.tube_power]

    def summary(self) -> dict:
        return {
            "envelope_mm": [self.Lx_o, self.Ly_o, self.standing_height],
            "clear_inside_mm": [self.Lx_in, self.Ly_in, self.H_in],
            "work_area_mm": [self.X, self.Y, self.Z],
            "beam_height_mm": self.z_beam,
            "extrusion_metres": {"2020": round(sum(m.length for m in self.members if m.profile == "2020") / 1000, 2), "2040": round(sum(m.length for m in self.members if m.profile == "2040") / 1000, 2)},
            "members": len(self.members),
            "brackets": len(self.brackets),
            "belt_length_mm": {"X": self.belt_length, "Y": self.belt_length_y},
        }
