"""The assembly: where every part goes, how the subassemblies are jointed, and what else is bought.

Everything is placed in world coordinates at the home pose (X = Y = Z = 0, door
shut).  The four moving groups are each built as their own design (a subassembly
whose parts are all grounded inside it) and linked rigidly into the main
assembly, where one joint moves each: the gantry (Y), the head (X), the lens
carriage (Z) and the door.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .dsl import ROT, axis_angle
from .layout import AIR, AZ15, CHAIN, EXHAUST, FOOT, LASER_LEAD_OD, METER, MOTOR_CABLE_OD, SIGNAL_CABLE_OD, WATER, Layout, Point, ceil_to

C45 = math.sqrt(0.5)


@dataclass(frozen=True)
class Occ:
    """One placement of a part in a design.

    `rot` is a dsl.ROT key, or the part's local x, y, z axes given as world
    vectors.  `translate` is the part's origin in the design's frame.
    """

    name: str
    part: str
    translate: tuple[float, float, float]
    rot: str | tuple = "X"


def rotation(rot: str | tuple) -> tuple[list, float]:
    """(axis, angle in radians) for a placement's rotation, as component.insert_design takes them."""
    axes = ROT[rot] if isinstance(rot, str) else rot
    return axis_angle(*axes)


def _mirror_v(nx: float, ny: float) -> tuple:
    """A vertical-beam mirror's axes for a face normal (nx, ny, 0)."""
    n = (nx * C45, ny * C45, 0.0)
    return ((0.0, 0.0, -1.0), (-n[1], n[0], 0.0), n)


MIRROR_M3 = ((-C45, 0.0, C45), (0.0, 1.0, 0.0), (-C45, 0.0, -C45))  # face normal (-1, 0, -1)/sqrt2: +X beam turned down

# The moving groups, each its own design: (name, part number, description).
SUBS = (
    ("gantry", "ASM-Y", "Gantry: Y carriage blocks and belt clamps, beam, X belt drive and rail, mirror M2"),
    ("head", "ASM-X", "Head: X carriage and belt clamps, Z-stage drive, mirror M3"),
    ("lens", "ASM-Z", "Lens carriage: lens tube, air nozzle, Z nut"),
    ("door", "ASM-DOOR", "Door with its window and hinge leaves"),
)

FLEXIBLE_REASON = "flexible or compliant part: representative home-pose route"


@dataclass(frozen=True)
class FlexibleRoute:
    """End witnesses on the material of the route, and other drive mates it runs on."""
    ends: tuple[tuple[str, Point], tuple[str, Point]]
    drive_mates: tuple[str, ...] = ()
    exclusion_reason: str = FLEXIBLE_REASON

    @property
    def attached(self) -> set[str]:
        return {name for name, _ in self.ends}.union(self.drive_mates)


class Assembly:
    """Every placement of one machine, derived from its layout."""

    def __init__(self, L: Layout) -> None:
        self.L = L
        self.frame: list[Occ] = []
        self.groups: dict[str, list[Occ]] = {name: [] for name, *_ in SUBS}
        self._names: set[str] = set()
        self._place()

    def _add(self, group: str | None, part: str, name: str, xyz, rot="X") -> Occ:
        if name in self._names:
            raise ValueError(f"duplicate occurrence name {name}")
        self._names.add(name)
        occ = Occ(name, part, tuple(round(v, 4) for v in xyz), rot)
        (self.frame if group is None else self.groups[group]).append(occ)
        return occ

    def counts(self) -> dict[str, int]:
        """How many times each part is placed, over every design."""
        out: dict[str, int] = {}
        for o in [*self.frame, *(x for g in self.groups.values() for x in g)]:
            out[o.part] = out.get(o.part, 0) + 1
        return out

    def flexible_routes(self) -> dict[str, FlexibleRoute]:
        """Every flexible occurrence, its end seats and any drive assembly it engages."""
        L = self.L
        x_edge = L.head_half - L.clamp_end_offset
        x_y, x_z = L.y_g0 + L.run_y[0], L.z_belt_x
        routes = {"belt_x": FlexibleRoute(
            (("clamp_w", (-x_edge, x_y, x_z + L.belt_width / 2)),
             ("clamp_e", (x_edge, x_y, x_z + L.belt_width / 2))),
            ("x_idler", "x_idler_axle", "x_idler_mount", "x_pulley", "x_motor", "x_motor_mount"),
        )}
        clamp_y = L.y_g0 + L.clamp_y
        for side, x in zip("lr", L.x_motor, strict=True):
            ends = tuple((f"yclamp_{side}", (x - L.belt_pitch_r, clamp_y + sign * L.y_clamp_web / 2, L.z_belt_y))
                         for sign in (-1, 1))
            routes[f"belt_y{side}"] = FlexibleRoute(
                ends, tuple(f"{part}_{side}" for part in ("idler", "idler_axle", "pedestal", "pulley", "motor", "tower")),
            )
        for axis, chain in L.chains().items():
            ends = tuple((f"chain_{axis}_{end}", (x, y, z + (CHAIN["height"] + CHAIN["inside_height"]) / 4))
                         for end, (x, y, z) in (("fixed", chain.fixed), ("moving", chain.moving)))
            routes[f"chain_{axis}"] = FlexibleRoute(ends, exclusion_reason="drag chain: covered by chain_travel")
        for route in L.service_routes():
            start, end = route.path[0].start, route.path[-1].end
            # At a barb the bore edge seats against the barb tip. At a chain
            # bracket the outside edge seats against the cable exit bore.
            if route.wire_sizes:
                points = route.witnesses or (start, end)
            elif route.name.startswith("water_"):
                offset = WATER["bore"] / 2
                points = ((start[0] + offset, start[1], start[2]), (end[0] + offset, end[1], end[2]))
            elif route.name == "exhaust_duct":
                r = (EXHAUST["od"] - EXHAUST["wall"]) / 2
                points = ((start[0] + r, start[1], start[2]), (end[0] + r, end[1], end[2]))
            else:
                start_r = AIR["bore"] / 2 if route.ends[0] == "air_bulkhead" else AIR["od"] / 2
                end_r = AIR["bore"] / 2 if route.ends[1] == "nozzle" else AIR["od"] / 2
                points = ((start[0], start[1], start[2] + start_r), (end[0], end[1], end[2] + end_r))
            routes[route.name] = FlexibleRoute(tuple(zip(route.ends, points, strict=True)))
        return routes

    def excluded_from_checks(self) -> dict[str, str]:
        return {name: route.exclusion_reason for name, route in self.flexible_routes().items()}

    # ------------------------------------------------------------------ placements
    def _place(self) -> None:
        L, A = self.L, self._add
        zd, ym, yt, yg, yb = L.z_deck, L.y_m, L.y_tube, L.y_g0, L.y_beam0
        X, Y, Li, Lo, H, t = L.X, L.Y, L.Lx_in, L.Lx_o, L.H, L.panel_t
        yf, yr = L.y_front, L.y_rear

        # --- the static frame.  The base panel is first: every joint on the frame refers to it.
        A(None, "base_panel", "base", (-(Li / 2 + 6), yf - 6, L.z_base))
        A(None, "deck_panel", "deck", (-(Li / 2 + 6), yf - 6, zd - t))
        for i, (x, y) in enumerate(L.feet(), 1):
            A(None, "rubber_foot", f"foot_{i}", (x, y, 0))
            A(None, "foot_spacer", f"foot_spacer_{i}", (x, y, 0))
            A(None, "foot_washer", f"foot_washer_{i}", (x, y, L.z_base + t))
            A(None, "foot_nut", f"foot_nut_{i}", (x, y, L.z_base + t + FOOT["washer_t"]))
        for m in L.members:  # the gantry beam is the one member that moves: it is in its own group below
            if m.group == "frame":
                A(None, f"ext_{m.profile}_{m.length:g}", m.name, m.centre, m.rot)
        for b in L.brackets:
            A(None, "corner_bracket_2020", b.name, b.corner, (b.u, b.v, b.w))
        # walls, outside the frame and flush with its outer faces
        A(None, "left_panel", "wall_left", (-Lo / 2, yr + 18, 0), "YZm")
        A(None, "right_panel", "wall_right", (Lo / 2, yf - 18, 0), "YZ")
        A(None, "rear_panel", "wall_rear", (Lo / 2, yr + 20, 0), "XZm")
        A(None, "top_panel", "lid", (-Lo / 2, yf - 20, H))
        plate = L.meter()
        A(None, "front_fascia", "front_fascia", plate["fascia"], "XZ")
        for i, (x, y, z, height) in enumerate(plate["lips"], 1):
            name = f"fascia_lip_{i}"
            A(None, name, name, (x, y, z + height), ((1, 0, 0), (0, 0, -1), (0, 1, 0)))
        tx, ty, tz = plate["trim"]
        tw, th, _ = METER["trim"]
        A(None, "meter_trim", "meter_trim", (tx - tw / 2, ty, tz - th / 2), "XZ")
        A(None, "tube_current_meter", "tube_current_meter", plate["origin"], "XZ")
        cx, cz, _ = METER["clamp_hole"]
        for i, (x, y, z) in enumerate(plate["studs"], 1):
            A(None, "meter_clamp", f"meter_clamp_{i}", (x + cx, y, z - cz), "XZm")
            A(None, "meter_nut", f"meter_nut_{i}", (x, y + METER["clamp"][2], z), "XZm")
        # the door's hinges: knuckles and pins on the bottom front rail
        for i, xh in enumerate(L.hinge_x()):
            A(None, "door_hinge_frame", f"hinge_frame_{i + 1}", (xh, yf - 20, 0))
            A(None, "dowel_5x65", f"hinge_pin_{i + 1}", (xh - 32.5, yf - 31, 8))
        # the tube guard on its holders
        for i, (_seg, x) in enumerate(L.guard_holders()):
            A(None, "panel_holder", f"guard_holder_{i + 1}", (x, L.y_guard() - 3, zd))
        for i, (x0, _x1) in enumerate(L.guard_segments()):
            A(None, "tube_guard" if i == 0 else f"tube_guard_{i + 1}", "tube_guard" if i == 0 else f"tube_guard_{i + 1}", (x0, L.y_guard(), zd + 4), "XZ")
        # the electronics bay, on the base panel
        for part, (x, y, turned) in L.electronics().items():
            A(None, part, part.removesuffix("_octopus"), (x, y, L.z_base + t), "Y" if turned else "X")
        # the bed: a frame hanging from the deck, the tray, the honeycomb
        hh = f"bed_hanger_{round((zd - t) - (L.z_bf - 20)):d}"
        for i, y in enumerate(L.hanger_y()):
            A(None, hh, f"hanger_l{i + 1}", (-(X / 2 + 17), y, L.z_bf - 20))
            A(None, hh, f"hanger_r{i + 1}", (X / 2 + 17, y, L.z_bf - 20), "flipZ")
        A(None, "bed_tray", "bed_tray", (-(X / 2 + 20), -(Y / 2 + 20), L.z_bf))
        A(None, "honeycomb_bed", "honeycomb", (0, 0, L.z_bed - 10))
        # the laser: the tube on its cradles, M1 on its tower, the two Y drive stations
        A(None, f"laser_tube_{L.spec.tube_power}w", "laser_tube", (L.x_out, yt, L.z_beam))
        A(None, "m1_tower", "m1_tower", (L.xL, yt, zd))
        A(None, "mirror_mount_v", "m1_mount", (L.xL, yt, L.z_beam - L.mount_h))
        A(None, "co2_mirror", "m1_mirror", (L.xL, yt, L.z_beam), _mirror_v(1, -1))
        for i, c in enumerate(L.cradles):
            A(None, f"tube_cradle_d{L.D:g}", f"cradle_{i + 1}", (c, yt, zd))
        for i, side in enumerate("lr"):  # each Y drive: its motor on a tower, its idler on a pedestal, forward of it
            A(None, "motor_tower", f"tower_{side}", (L.x_motor[i], ym, zd))
            A(None, "nema17", f"motor_{side}", (L.x_motor[i], ym, L.z_belt_y + L.motor_lift))  # on the tower, shaft down
            A(None, "gt2_pulley_20t", f"pulley_{side}", (L.x_motor[i], ym, L.z_belt_y))
            A(None, "idler_pedestal", f"pedestal_{side}", (L.x_motor[i], L.y_fid, zd))
            A(None, "gt2_idler_20t", f"idler_{side}", (L.x_motor[i], L.y_fid, L.z_belt_y))
            A(None, "idler_axle", f"idler_axle_{side}", (L.x_motor[i], L.y_fid, L.z_belt_y + L.pulley_half_height + L.idler_race_washer))
            A(None, "belt_y", f"belt_y{side}", (L.x_motor[i], L.y_fid, L.z_belt_y), "Y")
        for side, x in (("l", L.xL), ("r", L.xR)):
            A(None, f"mgn12_rail_{L.Lr_y:g}", f"yrail_{side}", (x, yg, L.z_yrail), "Y")

        # --- gantry: moves in Y on the rails
        A("gantry", f"ext_2040_{L.gantry.length:g}", "beam", L.gantry.centre, "edgeX")
        A("gantry", "xy_joint_plate", "joint_plate_l", (L.xL, yg, L.z_yblock))
        A("gantry", "xy_joint_plate", "joint_plate_r", (L.xR, yg, L.z_yblock), "flipZ")
        A("gantry", "mgn12h_block", "yblock_l", (L.xL, yg, L.z_yrail), "edgeY")  # on the rail, under the plate
        A("gantry", "mgn12h_block", "yblock_r", (L.xR, yg, L.z_yrail), "edgeY")
        A("gantry", f"mgn12_rail_{L.Lr_x:g}", "xrail", (0, yg - 10, L.z_xrail), "XZ")  # on the beam's front face
        for side, i in (("l", 0), ("r", 1)):  # both ends of each Y belt, clamped under its joint plate
            A("gantry", "y_belt_clamp", f"yclamp_{side}", (L.x_motor[i], yg + L.clamp_y, zd))
        xl = yg + L.belt_line  # the X pulleys' line, just behind the gantry centreline
        A("gantry", "x_idler_mount", "x_idler_mount", (L.x_motor[0], yg, L.z_gt))  # on the beam's top, near its left end
        A("gantry", "gt2_idler_20t", "x_idler", (L.x_motor[0], xl, L.z_belt_x))
        A("gantry", "idler_axle_25", "x_idler_axle", (L.x_motor[0], xl, L.z_xface))
        A("gantry", "x_motor_mount", "x_motor_mount", (L.x_motor[1], yg, L.z_gt))  # on the beam's top, near its right end
        A("gantry", "nema17", "x_motor", (L.x_motor[1], xl, L.z_xface))  # shaft down through the mount's plate
        A("gantry", "gt2_pulley_20t", "x_pulley", (L.x_motor[1], xl, L.z_belt_x))
        A("gantry", "belt_x", "belt_x", (0, xl, L.z_belt_x))
        A("gantry", "m2_bracket", "m2_bracket", (L.xL, yg - 10, L.z_gb))
        A("gantry", "mirror_mount_v", "m2_mount", (L.xL, yb, L.z_beam - L.mount_h), "Y")  # on the bracket's arm
        A("gantry", "co2_mirror", "m2_mirror", (L.xL, yb, L.z_beam), _mirror_v(1, 1))

        # --- head: moves in X on the gantry's rail
        A("head", "head_carrier", "carrier", (0, yg, zd))
        A("head", "mgn12h_block", "xblock", (0, yg - 10, L.z_xrail), "flipZ")
        A("head", "belt_clamp", "clamp_w", (-L.head_half, yg, L.z_belt_x))  # one end of the X belt each, both in its front run
        A("head", "belt_clamp", "clamp_e", (L.head_half, yg, L.z_belt_x), "flipY")
        A("head", "nema17", "z_motor", (0, yb - 46, L.z_beam - 18))  # face down on the shelf, shaft through it
        A("head", "coupler_5x8", "z_coupler", (0, yb - 46, L.z_beam - 50))
        A("head", "t8_screw", "z_screw", (0, yb - 46, L.z_beam - 42.8 - L.L_t8))
        A("head", "rod_8", "z_rod", (0, yb - 29, L.z_beam - 18), "flipX")  # standing on the shelf, reaching down
        A("head", "mirror_mount_45", "m3_mount", (0, yb, L.z_beam - 18))
        A("head", "co2_mirror", "m3_mirror", (0, yb, L.z_beam), MIRROR_M3)

        # --- lens carriage: moves in Z on the head
        A("lens", "lens_carriage", "carriage", (0, yb, L.z_lens0))  # Z = 0: the focal point on the bed
        A("lens", "lens_tube", "lens_tube", (0, yb, L.z_lens0))
        A("lens", "air_nozzle", "nozzle", (0, yb, L.z_lens0))
        A("lens", "t8_nut", "z_nut", (0, yb - 46, L.z_lens0))

        # --- door: turns down and forward about the hinge axis.  Its window rides with it:
        # the pane on the door's inside, past the opening all round, and the strips clamping the pane's edges.
        A("door", "door", "door_panel", (L.door_x0, yf - 20, L.door_z0), "XZ")
        x0, y0, x1, y1 = L.window()["opening"]
        ring = L.window()["ring"]
        yd, zw = yf - 20 + L.window()["pane_t"], L.door_z0  # the pane's near face; the opening's lower edge
        A("door", "door_window", "window", (x0 - ring + L.door_x0, yd, zw + y0 - ring), "XZ")
        A("door", "window_strip_h", "strip_bottom", (x0 - ring + L.door_x0, yd + t, zw + y0 - ring), "XZ")
        A("door", "window_strip_h", "strip_top", (x0 - ring + L.door_x0, yd + t, zw + y1), "XZ")
        A("door", "window_strip_v", "strip_left", (x0 - ring + L.door_x0, yd + t, zw + y0), "XZ")
        A("door", "window_strip_v", "strip_right", (x1 + L.door_x0, yd + t, zw + y0), "XZ")
        for i, xh in enumerate(L.hinge_x()):
            A("door", "door_hinge_leaf", f"hinge_leaf_{i + 1}", (xh, yf - 31, 8))

        for axis, group in (("x", "gantry"), ("y", None), ("yr", None), ("z", "head")):
            stop = L.endstop(axis)
            bracket = f"limit_bracket_{axis}"
            A(group, bracket, bracket, stop["origin"])
            A(group, "kw12_switch", f"limit_{axis}", stop["origin"], stop["rot"])
        interlock = L.interlock()
        A(None, "interlock_frame_bracket", "interlock_frame_bracket", interlock["body"])
        A(None, "az15_body", "interlock_body", interlock["body"], interlock["rot"])
        A("door", "interlock_key_bracket", "interlock_key_bracket", interlock["key"])
        A("door", "az15_key", "interlock_key", interlock["key"], interlock["rot"])

        for name in ("exhaust_plenum", "exhaust_collar"):
            A(None, name, name, (0., 0., 0.))
        for name, (point, service) in L.bulkheads().items():
            A(None, f"{service}_bulkhead", name, point)
        for bracket in L.chain_brackets():
            A(bracket.group, bracket.name, bracket.name, (0., 0., 0.))
        for axis, group in (("x", "gantry"), ("y", None)):
            A(group, f"chain_{axis}", f"chain_{axis}", (0., 0., 0.))
        for route in L.service_routes():
            A(route.group, route.name, route.name, (0., 0., 0.))

    # ------------------------------------------------------------------ joints
    def joints(self) -> list[dict]:
        """One joint per moving group; frames are given in world coordinates at the home pose."""
        L = self.L
        return [
            {"type": "slider", "name": "Y", "a": "base", "b": "gantry", "point": (0.0, L.y_g0, L.z_gb), "z": (0, 1, 0), "x": (1, 0, 0), "limits": [[-L.Y / 2, L.Y / 2]]},
            {"type": "slider", "name": "X", "a": "gantry", "b": "head", "point": (0.0, L.y_g0, L.z_xrail), "z": (1, 0, 0), "x": (0, 1, 0), "limits": [[-L.X / 2, L.X / 2]]},
            {"type": "slider", "name": "Z", "a": "head", "b": "lens", "point": (0.0, L.y_beam0, L.z_lens0), "z": (0, 0, 1), "x": (1, 0, 0), "limits": [[0, L.Z]]},  # 0: focused on the bed
            {"type": "revolute", "name": "door", "a": "base", "b": "door", "point": (L.hinge_x()[0], L.y_front - 31, 8), "z": (1, 0, 0), "x": (0, 1, 0), "limits": [[0, 95]]},
        ]

    # ------------------------------------------------------------------ what else is bought
    def virtuals(self) -> list[tuple[str, str, str, str]]:
        """(part number, description, quantity, note) for what is bought but not modelled."""
        L = self.L
        n_h, n_guard = 2 * len(L.hanger_y()), len(L.guard_holders())
        rails = rail_holes(L.Lr_y) * 2 + rail_holes(L.Lr_x)
        m4_tnuts = 2 * 2 + 4 + 2 + 2 * len(L.hinge_x()) + 2 * n_h + L.n_panel_screws + 2 * n_guard + 4
        pedestal_screw_length = math.ceil((L.panel_t + 12) / 5) * 5
        win = L.window()
        routes = L.service_routes()
        water_m = sum(route.length for route in routes if route.name.startswith("water_")) / 1000
        air_m = (sum(route.length for route in routes if route.name.startswith("air_"))
                 + sum(chain.length for chain in L.chains().values())) / 1000
        wire_m = {size: sum(route.length * route.wire_sizes.count(size) for route in routes) / 1000
                  for size in (MOTOR_CABLE_OD, SIGNAL_CABLE_OD, LASER_LEAD_OD)}
        chains = L.chains()
        for size in (MOTOR_CABLE_OD, SIGNAL_CABLE_OD):
            wire_m[size] += (chains["x"].length + 2 * chains["y"].length) / 1000
        return [
            ("HWR-TNUT-M5", "M5 T-nut for 2020", str(2 * L.n_brackets + 18), "brackets, end stacks, towers, cradles"),
            ("HWR-M5-10", "M5 x 10 button head screw", str(2 * L.n_brackets), "brackets"),
            ("HWR-M5-16", "M5 x 16 button head screw", "10", "motor and M1 towers (6), tube cradles (4)"),
            ("HWR-M5-80", "M5 x 80 socket head screw", "8", "end stacks through the deck"),
            ("HWR-TNUT-M4", "M4 T-nut for 2020", str(m4_tnuts), "X drive mounts, joint plates, M2 bracket, hinges, hangers, walls, guard, interlock frame bracket, two chain anchors"),
            ("HWR-M4-10", "M4 x 10 button head screw", str(m4_tnuts - L.n_panel_screws - 2 * n_guard), "into the T-nuts"),
            ("HWR-M4-12", "M4 x 12 countersunk screw", str(L.n_panel_screws + 2 * n_guard + 3), "walls and lid to the frame, guard holders, guard"),
            ("HWR-M4-16", "M4 x 16 countersunk screw and M4 nut", str(2 * n_h), "hanger flanges, up into the deck"),
            ("HWR-M4-16-CLAMP", "M4 x 16 socket head screw", "4", "Y belt clamps to joint plates"),
            (f"HWR-M4-{pedestal_screw_length}-PED", f"M4 x {pedestal_screw_length} socket head screw and M4 nut", "4", "Y idler pedestals through the deck"),
            ("HWR-M4-W8", "M4 washer, 8 mm outside diameter", "6", "Y pedestal and X idler mount slots"),
            ("HWR-TNUT-M3", "M3 T-nut for 2020", str(rails + 1), "rail mounting and X home switch bracket"),
            ("HWR-M3-6", "M3 x 6 socket head screw", str(rails), "rail mounting"),
            ("HWR-M3-8", "M3 x 8 socket head screw", "28", "carriage blocks (12), motors (16)"),
            ("HWR-M3-16", "M3 x 16 socket head screw and M3 nut", "4", "X belt clamp feet to the head"),
            ("HWR-M3-6-SET", "M3 x 6 flat-point set screw", "4", "two belt grip screws per Y clamp"),
            ("HWR-M3-10", "M3 x 10 set screw", "2", "X belt clamp screws"),
            ("HWR-M5-SPACER", f"M5 idler bearing spacer, {L.idler_clear:g} mm, and M5 threaded insert", "2", "Y idler pedestals"),
            ("HWR-M5-SPACER-X", "M5 idler bearing spacer, 2 mm, and thin M5 nut", "1", "X idler clearance below its mount"),
            ("HWR-M5-RACE-W", f"M5 inner-race washer, {L.idler_race_washer:g} mm", "3", "under the Y axle heads and above the X axle nut; size OD to the bearing inner race"),
            (f"HWR-M4-{win['screw_length']:g}-WIN", f"M4 x {win['screw_length']:g} button head screw and M4 nut", str(len(win["screws"])), "door window: through the door, the pane and its strips"),
            ("HWR-M4-12-MNT", "M4 x 12 socket head screw and M4 nut", "8", "mirror mounts M1, M2 (2 each) and M3 (4)"),
            ("HWR-M2-10-LIMIT", "M2 x 10 pan head screw", "2", "X switch to its printed bracket"),
            ("HWR-M2-16-LIMIT", "M2 x 16 pan head screw, washer and nut", "6", "Y and Z switches to their slotted brackets"),
            ("HWR-M3-10-LIMIT", "M3 x 10 socket head screw", "1", "X home switch bracket into the beam's top slot"),
            ("HWR-M3-8-LIMIT", "M3 x 8 pan head screw", "2", "Z home switch bracket to the shelf"),
            (f"HWR-M4-{ceil_to(L.panel_t + 10, 5):g}-LIMIT", f"M4 x {ceil_to(L.panel_t + 10, 5):g} screw, nut and washer", "4", "Y home switch brackets through the deck"),
            ("HWR-M5-45-AZ15", "M5 x 45 screw, nut and washer", "2", f"through the {AZ15['height']:g} mm interlock body into the frame bracket"),
            ("HWR-M4-AZ15-KEY", "Tamper-resistant M4 through-screw, washer and locknut", "2", "actuator and its wedge to the door"),
            ("HWR-M3-AMM-TRIM", "M3 through-screw, washer and nut", "4", "aluminium meter trim plate to the front fascia"),
            ("HWR-M3-FASCIA-LIP", "M3 through-screw, shim and locknut", "4", f"seam strips, with {L.meter()['lip_gap']:g} mm shims at the fascia"),
            ("PUR-STEPPER-CABLE", "Stepper cable, 5.5 mm OD, metres", f"{wire_m[MOTOR_CABLE_OD]:.3f}", "four motors, including chain runs"),
            ("PUR-SIGNAL-CABLE", "Signal cable, 3.5 mm OD, metres", f"{wire_m[SIGNAL_CABLE_OD]:.3f}", "four switches, interlock, meter return and chain runs"),
            ("PUR-LASER-LEAD", "Laser leads, 10 mm envelope OD, metres", f"{wire_m[LASER_LEAD_OD]:.3f}", "anode and tube return; size and terminate per the manufacturer"),
            ("HWR-CHAIN-MOVING", "M3 x 10 screw and insert", "2", "moving chain bracket mounts"),
            ("PUR-WATER-HOSE", "Silicone coolant hose, 6 mm bore x 9 mm OD, metres", f"{water_m:.3f}", "internal routes only"),
            ("PUR-AIR-HOSE", "Air hose, 4 mm bore x 6 mm OD, metres", f"{air_m:.3f}", "free ends and both chain interiors"),
            ("PUR-CHILLER", "Water chiller for the tube with adapters for 6 mm bore hose", "1", "chiller and external hose"),
            ("PUR-AIRPUMP", "Air pump and valve for 4 mm bore x 6 mm OD hose", "1", "pump, valve and external hose"),
            ("PUR-EXHAUST", "Extractor blower and 100 mm external duct", "1", "blower and 2 m of duct outside the machine"),
            ("PUR-STRAPS", "Tube strap (nylon loop)", "2", "hold the tube on its cradles"),
            ("HWR-WIRING", "Mains inlet, switch, cable, ties", "1", "set"),
        ]


def rail_holes(length: float) -> int:
    """Mounting holes in an MGN12 rail of `length` (every 25 mm, 12.5 from each end)."""
    return int((length - 20) // 25) + 1
