"""Every part of the cutter as a SolidCraft design, generated from the layout.

Each builder returns a `Part`: the command script that models it, how it is made
and what is exported for it.  Local frames are documented per part; the assembly
places them (see `assembly.py`).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .dsl import ROT, Script
from .layout import (
    AIR,
    AZ15,
    BRACKET,
    BULKHEAD,
    CHAIN,
    CRADLE_BASE_HALF,
    CRADLE_UPRIGHT_HALF,
    DECK_CABLE_HOLE,
    EXHAUST,
    FOOT,
    GUARD_HOLDER_WIDTH,
    KW12,
    METER,
    MOTOR_TOWER_HALF,
    RAIL_BLOCK_LENGTH,
    STOP_CAM,
    WATER,
    ChainBracket,
    DragChain,
    Layout,
    PathSegment,
    TubeRoute,
)

# Colours (appearance.assign takes "#rrggbb").
PLY = "#d9b98a"
PRINT = "#2f6fb0"
ALU = "#b9c0c7"
STEEL = "#8e979f"
GLASS = "#bfe3ea"
BOUGHT = "#c0392b"
PC = "#9fd3e8"
BRASS = "#c9a227"
BLACK = "#30343a"

# Bought-in parts the printed parts are built around (mm).  Change these to the
# parts you can actually get; the parts and the assembly follow.  The HIWIN
# figures are the MG series catalogue's: the MGN12H carriage is 45.4 long, 27
# wide, 13 tall, with four M3 x 3.5 holes on a 20 x 20 square about its centre;
# the MGN12 rail is 12 wide, 8 tall, drilled every 25 mm.
MGN12H = {"length": RAIL_BLOCK_LENGTH, "across": 27.0, "height": 13.0, "pitch": 20.0, "bolt_across": 20.0}
NEMA17 = {"size": 42.3, "length": 40.0, "pilot": 22.0, "shaft": 5.0, "shaft_len": 24.0}
T8_NUT = {"body": 10.2, "flange": 18.0}
PLA = "PLA/PETG"

KINDS = {
    "extrusion": "a cut length of stock extrusion",
    "panel": "a flat part cut from sheet (DXF)",
    "printed": "a 3D printed part (STL)",
    "purchased": "a bought-in part, modelled for fit (no manufacturing file)",
}


@dataclass
class Part:
    name: str  # file stem
    title: str
    kind: str
    part_number: str
    description: str
    script: dict
    stl: bool = False
    dxf: bool = False
    bbox: tuple | None = None  # expected local bounding box, for the tests
    material: str = ""
    flexible: bool = False

    @property
    def file(self) -> str:
        return f"{self.name}.design.json"


# What each part weighs: its `material` text is matched against these in order,
# and the first hit names the SolidCraft library material it is weighed as.
# Birch plywood and the honeycomb bed are weighed as oak (0.75 g/cm3), the
# closest the library has to either; acrylic as polycarbonate (1.20 against
# 1.18); electronics as ABS.
WEIGHED_AS = (
    ("PLA/PETG", "PLA"),
    ("plywood", "Oak"),
    ("polycarbonate", "Polycarbonate"),
    ("acrylic", "Polycarbonate"),
    ("honeycomb", "Oak"),
    ("aluminium", "Aluminum"),
    ("steel", "Steel"),
    ("brass", "Brass"),
    ("silicon", "Glass"),
    ("glass", "Glass"),
    ("electronics", "ABS Plastic"),
)


def solid_material(material: str) -> str | None:
    """The SolidCraft library material a part is weighed as, if its `material` names one."""
    text = material.lower()
    for needle, lib in WEIGHED_AS:
        if needle.lower() in text:
            return lib
    return None


def _part(name, title, kind, pn, desc, s, body, colour, stl=False, dxf=False, bbox=None, material="", flexible=False) -> Part:
    """Finish a part's script: its body named after the part, weighed, coloured, and its metadata."""
    s.add("body.rename", body=body, name=name)
    lib = solid_material(material)
    if lib:
        s.add("material.assign", bodies=[name], material=lib)
    s.colour([name], colour)
    s.meta(pn, desc)
    return Part(name, title, kind, pn, desc, s.as_dict(), stl=stl, dxf=dxf, bbox=bbox, material=material, flexible=flexible)


# ---------------------------------------------------------------- stock extrusion
def extrusion(length: float, profile: str) -> Part:
    """A length of slotted profile along local X, centred: 2020, or 2040 (40 in Y, 20 in Z)."""
    w, h = (20.0, 20.0) if profile == "2020" else (40.0, 20.0)
    # T-slot per face (simplified): 6.2 mouth, 1.8 deep; an 8.0 channel behind it, 3.0 deep.
    # The 40 mm faces of a 2040 carry two slots; every other face one.
    def tools_for(axis_half: float, centres: list[float]) -> list[tuple]:
        out = []
        for face in (1, -1):
            for c in centres:
                outer = face * (axis_half + 1.0)
                near = outer - (2.8 if face > 0 else 0.0)  # the mouth's box corner
                deep = face * (axis_half - 4.8) - (3.0 if face < 0 else 0.0)  # the channel's box corner
                out += [(near, c - 3.1, 2.8, 6.2), (deep, c - 4.0, 3.0, 8.0)]
        return out

    side = tools_for(w / 2, [0.0])  # the faces normal to Y: (y, z, dy, dz)
    flat = tools_for(h / 2, [-10.0, 10.0] if profile == "2040" else [0.0])
    s = Script(f"{profile} extrusion {length:g}")
    s.param("L", length, "cut length")
    name = f"ext_{profile}_{length:g}"
    pn = f"EXT-{profile}-{length:g}"
    desc = f"{profile} aluminium extrusion, cut {length:g} mm"
    s.box("ext", ("-L / 2", -w / 2, -h / 2), ("L", w, h))
    tools = [(pos, c, thick, wide) for pos, c, thick, wide in side]
    tools += [(c, pos, wide, thick) for pos, c, thick, wide in flat]  # the faces normal to Z
    names = []
    for i, (y, z, sy, sz) in enumerate(tools):
        s.box(f"slot{i}", ("-L / 2 - 1 mm", y, z), ("L + 2 mm", sy, sz))
        names.append(f"slot{i}")
    s.add("solid.combine", target="ext", tools=names, operation="cut")
    return _part(name, f"{profile} x {length:g}", "extrusion", pn, desc, s, "ext", ALU, bbox=((-length / 2, -w / 2, -h / 2), (length / 2, w / 2, h / 2)), material="aluminium 6063")


# ---------------------------------------------------------------- bought, modelled
def corner_bracket() -> Part:
    """Cast inside corner bracket for 2020: in the concave corner at the origin, legs along +X and +Y, 20 tall; a web closes the corner diagonally."""
    b = BRACKET
    s = Script("2020 corner bracket")
    s.box("leaf_x", (0, 0, 0), (b["size"], b["leaf"], b["size"]))  # lies on the plane y = 0
    s.box("leaf_y", (0, 0, 0), (b["leaf"], b["size"], b["size"]))  # lies on the plane x = 0
    s.box("web", (0, 0, 0), (16, b["web"], 16), centre=(0, 0, 0))
    s.move("web", (0, 0, 1), -45.0, translate=(b["web_at"], b["web_at"], b["size"] / 2))  # the web spans the corner, leaf to leaf
    s.join("leaf_x", ["leaf_y", "web"])
    s.cut_cyl("leaf_x", (10, -1, 10), 6.5, 4.4, axis="Y")
    s.cut_cyl("leaf_x", (-1, 10, 10), 6.5, 4.4, axis="X")
    return _part("corner_bracket_2020", "2020 corner bracket", "purchased", "BRK-2020", "Inside corner bracket 2020, cast, 20x20x20", s, "leaf_x", BLACK, bbox=((0, 0, 0), (20, 20, 20)), material="cast aluminium")


def nema17() -> Part:
    """NEMA17 stepper: 42.3 square, 40 long; shaft toward -Z (z in [-24, 0])."""
    n, shaft = NEMA17["size"] / 2, NEMA17["shaft_len"]
    L, desc = NEMA17["length"], "NEMA17 stepper motor, 40 mm body, 5 mm shaft"
    s = Script("NEMA17")
    s.box("body", (-n, -n, 0), (2 * n, 2 * n, L))
    s.cyl("pilot", (0, 0, -2), 2.0, NEMA17["pilot"])
    s.cyl("shaft", (0, 0, -shaft), shaft, NEMA17["shaft"])
    s.join("body", ["pilot", "shaft"])
    for x in (-15.5, 15.5):
        for y in (-15.5, 15.5):
            s.cut_cyl("body", (x, y, -1), 6.0, 3.0)
    return _part("nema17", "NEMA17", "purchased", "PUR-STE17", desc, s, "body", BOUGHT, bbox=((-n, -n, -shaft), (n, n, L)), material="steel")


def gt2_20t(L: Layout, name: str, pn: str, desc: str) -> Part:
    """GT2 20T pulley or toothed idler: axis Z, 9 wide, flanges to +/-4.5, 5 mm bore."""
    r, f = L.belt_pitch_r, L.pulley_flange_d
    half, hub = L.pulley_half_height, L.pulley_half_height - 1.0
    s = Script(desc)
    s.cyl("gear", (0, 0, -hub), 2 * hub, 2 * r)
    s.cyl("fl_lo", (0, 0, -half), 1.0, f)
    s.cyl("fl_hi", (0, 0, hub), 1.0, f)
    s.join("gear", ["fl_lo", "fl_hi"])
    s.cut_cyl("gear", (0, 0, -half - 0.5), 2 * half + 1, 5.2)
    return _part(name, desc, "purchased", pn, desc, s, "gear", STEEL, bbox=((-f / 2, -f / 2, -half), (f / 2, f / 2, half)), material="steel")


def idler_axle(length: int) -> Part:
    """M5 socket head idler axle, with the underside of the head at z = 0."""
    s = Script("M5 idler axle")
    s.cyl("shaft", (0, 0, -length), length, 5)
    s.cyl("head", (0, 0, 0), 5, 8.5)
    s.join("shaft", ["head"])
    name = "idler_axle" if length == 20 else f"idler_axle_{length}"
    return _part(name, "M5 idler axle", "purchased", f"HWR-M5-{length}",
                 f"M5 x {length} socket head screw, idler axle", s, "shaft", STEEL,
                 bbox=((-4.25, -4.25, -length), (4.25, 4.25, 5.0)), material="steel")


def _belt_wrap(s: Script, L: Layout, name: str, x: float, side: int) -> None:
    """The outward half of a belt ring about (x, 0), in the plane z = 0."""
    r, t, w = L.belt_pitch_r, L.belt_t, L.belt_width
    outer = r + t / 2
    s.cyl(name, (x, 0, -w / 2), w, 2 * outer)
    s.cut_cyl(name, (x, 0, -w / 2 - 1), w + 2, 2 * r - t)
    cut_x = x - outer - 1 if side > 0 else x
    s.cut_box(name, (cut_x, -outer - 1, -w / 2 - 1), (outer + 1, 2 * outer + 2, w + 2))


def _belt_run(s: Script, L: Layout, name: str, x0: float, x1: float, side: int) -> None:
    y = side * L.belt_pitch_r - L.belt_t / 2
    s.box(name, (x0, y, -L.belt_width / 2), (x1 - x0, L.belt_t, L.belt_width))


def timing_belt_x(L: Layout) -> Part:
    """X belt centered between its pulleys, rigid in the home pose only.

    The rear run is continuous. The front run includes the seated ends up to
    the gap between the two head clamps.
    """
    half = L.belt_x_span / 2
    end = L.head_half - L.clamp_end_offset
    outer = L.belt_pitch_r + L.belt_t / 2
    w = L.belt_width
    s = Script("X timing belt")
    _belt_wrap(s, L, "west", -half, -1)
    _belt_wrap(s, L, "east", half, 1)
    _belt_run(s, L, "rear", -half, half, 1)
    _belt_run(s, L, "front_w", -half, -end, -1)
    _belt_run(s, L, "front_e", end, half, -1)
    s.join("rear", ["west", "east", "front_w", "front_e"])
    return _part("belt_x", "X timing belt", "purchased", "PUR-BELT6-X",
                 f"GT2 open belt 6 mm, X cut length {L.belt_length:g} mm",
                 s, "rear", BLACK, flexible=True, bbox=((-half - outer, -outer, -w / 2), (half + outer, outer, w / 2)))


def timing_belt_y(L: Layout) -> Part:
    """Y belt from the front idler (local origin) to the rear motor, rigid at home only.

    Local +X points toward the rear after installation. Local +Y maps to the
    clamp's -X strand, where the 3 mm web separates the ends. The other
    strand is continuous through the clamp.
    """
    span = L.belt_y_span
    clamp = L.y_g0 + L.clamp_y - L.y_fid
    half_web = L.y_clamp_web / 2
    outer = L.belt_pitch_r + L.belt_t / 2
    w = L.belt_width
    s = Script("Y timing belt")
    _belt_wrap(s, L, "idler_end", 0.0, -1)
    _belt_wrap(s, L, "motor_end", span, 1)
    _belt_run(s, L, "clamped_front", 0.0, clamp - half_web, 1)
    _belt_run(s, L, "clamped_rear", clamp + half_web, span, 1)
    _belt_run(s, L, "passing", 0.0, span, -1)
    s.join("passing", ["idler_end", "motor_end", "clamped_front", "clamped_rear"])
    return _part("belt_y", "Y timing belt", "purchased", "PUR-BELT6",
                 f"GT2 open belt 6 mm, Y cut length {L.belt_length_y:g} mm each",
                 s, "passing", BLACK, flexible=True, bbox=((-outer, -outer, -w / 2), (span + outer, outer, w / 2)))


def mgn12_rail(length: float) -> Part:
    """MGN12 rail along X, centred: 12 wide (Y), 8 tall (z in [0, 8]), mounting holes from the top."""
    s = Script(f"MGN12 rail {length:g}")
    s.param("L", length, "rail length")
    s.box("rail", ("-L / 2", -6, 0), ("L", 12, 8))
    n = int((length - 20) // 25) + 1
    for i in range(n):
        s.cut_cyl("rail", (-(n - 1) * 12.5 + i * 25.0, 0, 4.5), 4.0, 3.6)
    return _part(f"mgn12_rail_{length:g}", f"MGN12 rail {length:g}", "purchased", f"PUR-MGN12-{length:g}", f"HIWIN MGN12 rail, {length:g} mm", s, "rail", STEEL, bbox=((-length / 2, -6.0, 0.0), (length / 2, 6.0, 8.0)), material="steel")


def mgn12h_block() -> Part:
    """MGN12H carriage: 45.4 (X) x 27 (Z), 13 tall in +Y from the rail seat plane (y = 0), four M3 holes on top."""
    b = MGN12H
    s = Script("MGN12H")
    s.box("block", (-b["length"] / 2, 0, -b["across"] / 2), (b["length"], b["height"], b["across"]))
    s.cut_box("block", (-b["length"] / 2 - 1, -1, -6.2), (b["length"] + 2, 9.3, 12.4))  # the rail's channel
    for x in (-b["pitch"] / 2, b["pitch"] / 2):
        for z in (-b["bolt_across"] / 2, b["bolt_across"] / 2):
            s.cut_cyl("block", (x, b["height"] - 3.5, z), 3.6, 2.5, axis="Y")
    return _part("mgn12h_block", "MGN12H block", "purchased", "PUR-MGN12H", "HIWIN MGN12H carriage block", s, "block", STEEL, bbox=((-b["length"] / 2, 0.0, -b["across"] / 2), (b["length"] / 2, b["height"], b["across"] / 2)), material="steel")


def laser_tube(L: Layout) -> Part:
    """Sealed CO2 tube: envelope of length T and diameter D along +X from the output end; electrodes inside."""
    T, D, w = L.T, L.D, L.spec.tube_power
    desc = f"Sealed CO2 laser tube {w} W, {T:g} x {D:g} mm"
    s = Script("CO2 laser tube")
    s.param("LEN", T, "tube length, output end to HV end")
    s.param("DIA", D, "tube diameter")
    s.cyl("glass", ("20 mm", 0, 0), "LEN - 40 mm", "DIA", axis="X")
    s.cyl("cathode", (0, 0, 0), 21.0, "DIA / 2", axis="X")
    s.cyl("anode", ("LEN - 21 mm", 0, 0), 21.0, "DIA / 2", axis="X")
    s.join("glass", ["cathode", "anode"])
    for label, x in zip(("west", "east"), (p[0] - L.x_out for p in L.water_ports()), strict=True):
        s.cyl(label, (x, 0, L.r - 2.), WATER["port_height"] + 2., WATER["bore"])
    s.join("glass", ["west", "east"])
    return _part(f"laser_tube_{w}w", "CO2 laser tube", "purchased", f"PUR-TUBE-{w}W", desc, s, "glass", GLASS,
                 bbox=((0., -L.r, -L.r), (T, L.r, L.r + WATER["port_height"])), material="glass")



def _turns(name, title, pn, desc, pieces, bores=(), colour=STEEL, material="steel", bbox=None, params=None) -> Part:
    """A part of cylinders along one axis: each piece (body, base, height, diameter, axis), joined, then bored."""
    s = Script(title)
    for pname, (value, note) in (params or {}).items():
        s.param(pname, value, note)
    for n, base, h, d, axis in pieces:
        s.cyl(n, base, h, d, axis=axis)
    s.join(pieces[0][0], [p[0] for p in pieces[1:]])
    for base, h, d, axis in bores:
        s.cut_cyl(pieces[0][0], base, h, d, axis=axis)
    return _part(name, title, "purchased", pn, desc, s, pieces[0][0], colour, bbox=bbox, material=material)


def co2_mirror() -> Part:
    """Silicon mirror 20 x 3: the reflecting face is local z = 0, the body lies behind it (z in [-3, 0])."""
    return _turns("co2_mirror", "CO2 mirror", "PUR-MIR20", "Si mirror 20 x 3 mm for CO2", [("m", (0, 0, -3), 3.0, 20.0, "Z")], colour="#c9cdd2", material="silicon", bbox=((-10.0, -10.0, -3.0), (10.0, 10.0, 0.0)))


def lens_tube() -> Part:
    """Lens tube, OD 19, holding an FL 50.8 lens: z in [-12, 19], 16 mm bore."""
    return _turns("lens_tube", "Lens tube", "PUR-LENSTUBE", "Lens tube OD 19 x 31 with FL 50.8 mm lens", [("t", (0, 0, -12), 31.0, 19.0, "Z")], bores=[((0, 0, -13), 33.0, 16.0, "Z")], colour=ALU, material="aluminium", bbox=((-9.5, -9.5, -12.0), (9.5, 9.5, 19.0)))


def air_nozzle() -> Part:
    """Air-assist nozzle under the lens tube; its tip at z = -47.8, the focal point 50.8 below the lens centre.

    A 15.8 mm spigot reaches 7 mm up into the lens tube's 16 mm bore: the nozzle hangs from the tube.
    """
    reach, z = AIR["nozzle_reach"], AIR["nozzle_z"]
    return _turns(
        "air_nozzle", "Air nozzle", "PUR-NOZZLE", "Air-assist nozzle with 4 mm hose barb",
        [("a", (0, 0, -20), 8.0, 14.0, "Z"), ("s", (0, 0, -13), 7.0, 15.8, "Z"), ("b", (0, 0, -34), 14.0, 8.0, "Z"),
         ("c", (0, 0, -47.8), 13.8, 5.0, "Z"), ("air_barb", (5.0, 0, z), reach - 5.0, AIR["bore"], "X")],
        bores=[((0, 0, -48.5), 38.0, 3.0, "Z"), ((0, 0, z), reach + 1, 2.5, "X")],
        colour=BRASS, material="brass", bbox=((-7.9, -7.9, -47.8), (reach, 7.9, -6.0)),
    )



def t8_screw(L: Layout) -> Part:
    """T8 lead screw along +Z from z = 0, cut to length."""
    return _turns("t8_screw", "T8 lead screw", f"PUR-T8-{L.L_t8:g}", f"T8 x 2 lead screw 8 mm, cut {L.L_t8:g} mm", [("s", (0, 0, 0), "LEN", 8.0, "Z")], params={"LEN": (L.L_t8, "screw length")}, bbox=((-4.0, -4.0, 0.0), (4.0, 4.0, L.L_t8)))


def t8_nut() -> Part:
    """T8 brass nut: body OD 10.2 (z in [-2, 16]), flange OD 18 on top (z in [16, 19])."""
    n = T8_NUT
    return _turns("t8_nut", "T8 nut", "PUR-T8NUT", "T8 brass nut, body 10.2 x 18, flange 18 x 3", [("n", (0, 0, -2), 18.0, n["body"], "Z"), ("f", (0, 0, 16), 3.0, n["flange"], "Z")], bores=[((0, 0, -3), 23.0, 8.2, "Z")], colour=BRASS, material="brass", bbox=((-9.0, -9.0, -2.0), (9.0, 9.0, 19.0)))


def rod_8(L: Layout) -> Part:
    """8 mm linear shaft along +Z from z = 0, cut to length."""
    return _turns("rod_8", "Guide rod", f"PUR-ROD8-{L.L_rod:g}", f"8 mm linear shaft, cut {L.L_rod:g} mm", [("r", (0, 0, 0), "LEN", 8.0, "Z")], params={"LEN": (L.L_rod, "rod length")}, bbox=((-4.0, -4.0, 0.0), (4.0, 4.0, L.L_rod)))


def coupler() -> Part:
    """Rigid shaft coupler 5 x 8: OD 19, z in [0, 25]."""
    return _turns(
        "coupler_5x8", "Shaft coupler", "PUR-CPL5x8", "Rigid coupler 5 x 8 mm, 25 long: 5 mm bore above, 8 mm bore below",
        [("c", (0, 0, 0), 25.0, 19.0, "Z")], bores=[((0, 0, 12.5), 13.0, 5.2, "Z"), ((0, 0, -1), 13.5, 8.2, "Z")], colour=ALU, material="aluminium", bbox=((-9.5, -9.5, 0.0), (9.5, 9.5, 25.0)),
    )


def dowel_pin() -> Part:
    """5 x 65 dowel pin along +X from x = 0 (the door hinge pin)."""
    return _turns("dowel_5x65", "Hinge pin", "PUR-PIN5x65", "Dowel pin 5 x 65 mm (door hinge)", [("p", (0, 0, 0), 65.0, 5.0, "X")], bbox=((0.0, -2.5, -2.5), (65.0, 2.5, 2.5)))


def _box_part(name, title, pn, desc, size, colour, material="electronics", params=None) -> Part:
    """A bought box `size` (X, Y, Z) standing on z = 0, centred in X/Y: an electronics box by default."""
    s = Script(title)
    for pname, value, note in (params or {}).items():
        s.param(pname, value, note)
    if params:
        s.box("box", ("-BX / 2", "-BY / 2", 0), ("BX", "BY", size[2]))
    else:
        s.box("box", (-size[0] / 2, -size[1] / 2, 0), size)
    return _part(name, title, "purchased", pn, desc, s, "box", colour, bbox=((-size[0] / 2, -size[1] / 2, 0.0), (size[0] / 2, size[1] / 2, size[2])), material=material)


def controller() -> Part:
    """BTT Octopus + CB1 stack: 153 x 92 x 17 on z = 0."""
    return _box_part("controller_octopus", "Octopus + CB1", "PUR-OCTO", "BIGTREETECH Octopus V1.1 + CB1 controller stack", (153.0, 92.0, 17.0), BLACK)


def psu_laser(L: Layout) -> Part:
    lp, wp, hp = L.psu_envelope()
    return _box_part("psu_laser", "Laser PSU", f"PUR-LPSU-{L.spec.tube_power}W", f"Laser PSU {L.spec.tube_power} W, {lp:g} x {wp:g} x {hp:g} mm", (lp, wp, hp), BOUGHT)


def psu_24v() -> Part:
    return _box_part("psu_24v", "24 V PSU", "PUR-PSU24", "24 V 350 W PSU (LED strip type), 200 x 110 x 30", (200.0, 110.0, 30.0), BOUGHT)


def honeycomb(L: Layout) -> Part:
    """Honeycomb bed X x Y x 10, modelled solid, on z = 0."""
    s = Script("Honeycomb bed")
    s.param("BX", L.X, "bed X")
    s.param("BY", L.Y, "bed Y")
    s.box("bed", ("-BX / 2", "-BY / 2", 0), ("BX", "BY", 10))
    return _part("honeycomb_bed", "Honeycomb bed", "purchased", "PUR-HONEY", f"Aluminium honeycomb bed, {L.X:g} x {L.Y:g} x 10 mm", s, "bed", ALU, bbox=((-L.X / 2, -L.Y / 2, 0.0), (L.X / 2, L.Y / 2, 10.0)), material="aluminium honeycomb")


# ---------------------------------------------------------------- printed
def _printed(name, title, pn, desc, s, body, bbox=None) -> Part:
    return _part(name, title, "printed", pn, desc, s, body, PRINT, stl=True, bbox=bbox, material=PLA)


def _tower(L: Layout, s: Script, z_plate: float, top_holes, motor_slots: bool, body: str) -> None:
    """A printed pedestal on the deck (z = 0): 64 x 36 base, hollow 36 x 36 column, 50 x 50 top plate."""
    s.box(body, (-MOTOR_TOWER_HALF, -18, 0), (2 * MOTOR_TOWER_HALF, 36, 6))
    s.box("walls", (-18, -18, 6), (36, 36, z_plate - 6))
    s.box("top", (-25, -25, z_plate), (50, 50, 6))
    s.join(body, ["walls", "top"])
    s.cut_box(body, (-14, -14, 6), (28, 28, z_plate - 6 + 0.01))
    for x, y in L.tower_foot_holes:
        s.cut_cyl(body, (x, y, -1), 8.0, 5.5)  # M5 through the deck into the mid rail below
    for x, y, d in top_holes:
        s.cut_cyl(body, (x, y, z_plate - 1), 8.0, d)
    if motor_slots:  # M3 slots along Y: sliding the motor back tensions the belt
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                cx, cy = sx * 15.5, sy * 15.5
                s.cut_box(body, (cx - 1.7, cy - 2.5, z_plate - 1), (3.4, 5.0, 8.0))
                for dy in (-2.5, 2.5):
                    s.cut_cyl(body, (cx, cy + dy, z_plate - 1), 8.0, 3.4)


def motor_tower(L: Layout) -> Part:
    """Pedestal for a Y motor, either side.  The motor's face sits on the top plate, `Layout.motor_lift` above the belt.

    The 2 mm pilot boss and the shaft go down through the plate's bore, and the
    pulley hangs in the column.  The column is open at the front at the belt's
    height, so both of the belt's runs leave it toward the front idler.
    """
    belt = L.z_belt_y - L.z_deck  # the belt's plane above the deck
    z_plate = belt + L.motor_lift - L.motor_plate_t
    s = Script("Y motor tower")
    _tower(L, s, z_plate, [(0.0, 0.0, 24.0)], True, "tower")
    s.cut_box("tower", (-10.5, -18.5, belt - 5.5), (21.0, 5.0, z_plate - (belt - 5.5)))  # the front wall from under the belt up to the plate: an open mouth for both runs
    for x in (-15.5, 15.5):
        for y in (-15.5, 15.5):
            _cut_mount_slot(s, "tower", x, y, -1.0, z_plate + 1.0, 6.5, 5.0, along_x=False)
    for x, y in L.tower_foot_holes:
        s.cut_cyl("tower", (x, y, z_plate - 1.0), 8.0, 6.0)  # tool access to the deck screws
    return _printed("motor_tower", "Y motor tower", "PRN-YTOWER", "Y motor tower: pedestal for a NEMA17 over its belt pulley", s, "tower", bbox=((-float(MOTOR_TOWER_HALF), -25.0, 0.0), (float(MOTOR_TOWER_HALF), 25.0, z_plate + 6.0)))


def m1_tower(L: Layout) -> Part:
    """Pedestal carrying mirror M1: its top plate ends 18 mm under the mirror centre, where the mount's base begins."""
    z_plate = L.z_beam - 18.0 - 6.0 - L.z_deck
    s = Script("M1 tower")
    _tower(L, s, z_plate, [(-15.0, 0.0, 4.2), (15.0, 0.0, 4.2), (0.0, 21.0, 8.0)], False, "tower")
    return _printed("m1_tower", "M1 tower", "PRN-M1TOWER", "Pedestal carrying mirror M1 at beam height", s, "tower", bbox=((-float(MOTOR_TOWER_HALF), -25.0, 0.0), (float(MOTOR_TOWER_HALF), 25.0, z_plate + 6.0)))


def mirror_mount_v() -> Part:
    """Vertical-beam mirror mount, 38 x 38 base: mirror centre at (0, 0, 18), face normal (1,-1,0)/sqrt2 (+X beam -> -Y)."""
    s = Script("Mirror mount, vertical beam")
    s.box("mount", (-19, -19, 0), (38, 38, 6))
    s.box("sail", (0, 0, 0), (26, 5, 28), centre=(0, 0, 0))
    s.move("sail", (0, 0, 1), 45.0, translate=(-4.0305, 4.0305, 20.0))
    s.join("mount", ["sail"])
    for x in (-15.0, 15.0):
        s.cut_cyl("mount", (x, 0, -1), 8.0, 4.2)
    return _printed("mirror_mount_v", "Mirror mount, vertical beam", "PRN-MNT-V", "Mirror mount, vertical beam (M1 on its tower, M2 on the beam)", s, "mount", bbox=((-19.0, -19.0, 0.0), (19.0, 19.0, 34.0)))


def mirror_mount_45() -> Part:
    """Turning mirror mount on the head: mirror centre at (0, 0, 18), face normal (-1,0,-1)/sqrt2 (+X beam -> -Z)."""
    s = Script("Mirror mount, turning mirror")
    s.box("mount", (-20, -22, 0), (40, 44, 6))
    s.box("sail", (0, 0, 0), (5, 24, 36), centre=(0, 0, 0))
    s.move("sail", (0, 1, 0), 135.0, translate=(4.0305, 0.0, 22.0305))
    s.box("foot", (13.0, -12, 0), (7, 24, 11))  # under the sail's lower end, clear of the beam's way down
    s.join("mount", ["sail", "foot"])
    s.cut_cyl("mount", (0, 0, -1), 7.0, 16.0)  # the beam leaves through the base
    for x in (-14.0, 14.0):
        for y in (-17.0, 17.0):
            s.cut_cyl("mount", (x, y, -1), 7.0, 4.2)
    return _printed("mirror_mount_45", "Mirror mount, turning mirror", "PRN-MNT-45", "Mirror mount, turning mirror (M3, on the head)", s, "mount", bbox=((-20.0, -22.0, 0.0), (20.0, 22.0, 36.5262)))


def xy_joint_plate(L: Layout) -> Part:
    """Y carriage to gantry beam, 100 x 50 x 6.  Origin: rail centreline, plate underside.

    The carriage sits on the rail's line, so its four bolts are at +/-10 either
    way.  The beam starts 15 mm inboard of the rail line (the layout's `inset`),
    clear of their heads, and takes two bolts in its bottom slot.
    """
    b = MGN12H
    s = Script("XY joint plate")
    front = L.xy_plate_front
    s.box("plate", (-40, front, 0), (100, -2 * front, 6))
    d, w = L.endstop("y")["cam_depth"], STOP_CAM["width"]
    s.box("home_ramp", (-w / 2, -2 * d, -2 * d), (w, 4 * d, 2 * d))
    s.move("home_ramp", (1, 0, 0), -45, translate=(L.endstop("y")["cam_at"], front + d / 2, d / 2))
    # The same plate is turned end-for-end on the right rail.
    s.box("right_home_ramp", (-w / 2, -2 * d, -2 * d), (w, 4 * d, 2 * d))
    s.move("right_home_ramp", (1, 0, 0), 45, translate=(-L.endstop("yr")["cam_at"], -front - d / 2, d / 2))
    s.add("solid.combine", target="plate", tools=["home_ramp", "right_home_ramp"], operation="cut")
    for x in (-b["pitch"] / 2, b["pitch"] / 2):  # the carriage's bolts, in from above
        for y in (-b["bolt_across"] / 2, b["bolt_across"] / 2):
            s.cut_cyl("plate", (x, y, -1), 8.0, 3.4)
    for x in (25.0, 50.0):
        s.cut_cyl("plate", (x, 0, -1), 8.0, 4.5)  # up into the beam's bottom slot
    for x, y in L.y_clamp_mount_holes:
        s.cut_cyl("plate", (L.y_drive_offset + x, L.clamp_y + y, -1), 5.5, 3.3)  # pilot holes from below
        s.cut_cyl("plate", (L.y_drive_offset + x, -L.clamp_y + y, -1), 5.5, 3.3)  # used on the flipped right plate
    return _printed("xy_joint_plate", "XY joint plate", "PRN-XYJ", "XY joint plate: Y carriage to gantry beam", s, "plate", bbox=((-40.0, front, 0.0), (60.0, -front, 6.0)))


def belt_clamp(L: Layout) -> Part:
    """Toolhead belt clamp, modelled on the head's -X side at the X belt's height.

    Origin at the head's side face on the gantry centreline.  The block (x -10..0)
    holds one belt end in a slot 6.2 wide in the belt's front run (`Layout.run_y`)
    and stops in front of its rear run; the foot (x 0..20, y -23..-17) screws
    to the rear face of the carriage plate. The east clamp is
    the same part turned over (flipY).
    """
    front, back = L.x_clamp_front, L.x_clamp_back
    depth = L.clamp_depth
    width, thickness = L.belt_width + 0.2, L.belt_t + 0.42
    y = L.run_y[0]
    s = Script("Belt clamp")
    s.box("block", (-depth, front, -7), (depth, back - front, 14))
    s.box("foot", (0, front, -7), (20, 6, 14))
    s.join("block", ["foot"])
    d = L.endstop("x")["cam_depth"]
    s.box("home_ramp", (-2 * d, -2 * d, -8), (4 * d, 2 * d, 16))
    s.move("home_ramp", (0, 0, 1), -45, translate=(-depth + d / 2, front + d / 2, 0))
    s.add("solid.combine", target="block", tools=["home_ramp"], operation="cut")
    s.cut_box("block", (-depth - 1, y - thickness / 2, -width / 2),
              (depth + 2, thickness, width))
    # A side screw bears against the standing belt.
    s.cut_cyl("block", (-6.0, y + thickness / 2 - 0.1, 0.0), back - y + 1.0, 3.2, axis="Y")
    for z in (-4.0, 4.0):
        s.cut_cyl("block", (10, -24, z), 8.0, 3.2, axis="Y")
    return _printed("belt_clamp", "Belt clamp", "PRN-CLAMP", "Toolhead belt clamp (GT2 6 mm, one belt end)", s, "block", bbox=((-depth, front, -7.0), (20.0, back, 7.0)))


def y_belt_clamp(L: Layout) -> Part:
    """Both ends of a Y belt, clamped under a joint plate.  Origin: the station's line, gantry centreline + `Layout.clamp_y`, deck top.

    The -X strand ends enter from opposite faces and seat against the
    central web. A screw from below grips each end. The +X strand passes
    freely through one continuous guide.
    The same part serves either side.
    """
    r, plane, top = L.belt_pitch_r, L.z_belt_y - L.z_deck, L.z_yblock - L.z_deck
    s = Script("Y belt clamp")
    depth = L.clamp_depth
    half_web = L.y_clamp_web / 2
    width = L.belt_width + 0.2
    thickness = L.belt_t + 0.42
    s.box("block", (-15, -depth, plane - 6.5), (30, 2 * depth, top - plane + 6.5))
    for y in (-depth - 1, half_web):
        s.cut_box("block", (-r - thickness / 2, y, plane - width / 2),
                  (thickness, depth + 1 - half_web, width))
    s.cut_box("block", (r - width / 2, -depth - 1, plane - width / 2),
              (width, 2 * depth + 2, width))
    for y in (-5.0, 5.0):
        s.cut_cyl("block", (-r, y, plane - 7.5), 4.5, 2.7)  # self-tapped M3 set screws to the channel floor
    for x, y in L.y_clamp_mount_holes:
        s.cut_cyl("block", (x, y, plane - 7.5), top - plane + 7.5, 4.5)  # M4 x 16 into the joint plate
    return _printed("y_belt_clamp", "Y belt clamp", "PRN-YCLAMP", "Y belt clamp: both ends of a Y belt, under the joint plate", s, "block", bbox=((-15.0, -depth, plane - 6.5), (15.0, depth, top)))


def _cut_mount_slot(s: Script, target: str, x: float, y: float, z: float, height: float,
                    diameter: float, travel: float, *, along_x: bool) -> None:
    """Cut a vertical, round-ended slot allowing the screw centre to travel along X or Y."""
    dx, dy = (travel / 2, 0.0) if along_x else (0.0, travel / 2)
    r = diameter / 2
    lo_x, lo_y = (x - dx, y - r) if along_x else (x - r, y - dy)
    size = (travel, diameter, height) if along_x else (diameter, travel, height)
    s.cut_box(target, (lo_x, lo_y, z), size)
    for sign in (-1, 1):
        s.cut_cyl(target, (x + sign * dx, y + sign * dy, z), height, diameter)


def idler_pedestal(L: Layout) -> Part:
    """A printed post on the deck carrying a Y belt's front idler.  Origin: the idler's line, deck top.

    A 30 x 30 base slides along the belt on two longitudinal mounting slots.
    M4 screws through the deck lock the setting. The post rises to
    `Layout.idler_clear` under the idler's lower flange and takes the idler's
    axle, an M5 screw from above.  The same part serves either side.
    """
    top = L.z_belt_y - L.z_deck - L.pulley_half_height - L.idler_clear
    s = Script("Y idler pedestal")
    s.box("base", (-15, -15, 0), (30, 30, 6))
    s.box("post", (-6, -6, 6), (12, 12, top - 6))
    s.join("base", ["post"])
    for x, y in L.pedestal_foot_holes:
        _cut_mount_slot(s, "base", x, y, -1.0, 8.0, 4.5, L.idler_travel, along_x=False)
    s.cut_cyl("base", (0, 0, top - 12.0), 13.0, 5.2)  # the idler's axle
    return _printed("idler_pedestal", "Y idler pedestal", "PRN-YPED", "Y idler pedestal: a Y belt's front idler on the deck", s, "base", bbox=((-15.0, -15.0, 0.0), (15.0, 15.0, top)))


def _x_station(L: Layout) -> tuple[float, float, float]:
    """(plate underside, cheeks' front, cheeks' rear) of an X drive station on the beam's top: z above the beam's top, y about the gantry centreline."""
    under = L.z_xface - L.motor_plate_t - L.z_gt
    clearance = L.belt_t / 2 + 1.2
    return under, L.run_y[0] + clearance, L.run_y[1] - clearance


def _x_station_boxes(L: Layout, s: Script, under: float, half: float, opening: float) -> None:
    """The base and cheeks shared by both X stations: a base screwed into the beam's top slot, two cheeks either side of the pulley's disc."""
    _, y0, y1 = _x_station(L)
    s.box("base", (-half, -5.0, 0), (2 * half, 15.0, 6))  # on the beam's top, 5 mm short of its front edge
    s.box("cheek_w", (-half, y0, 6), (half - opening, y1 - y0, under - 6))
    s.box("cheek_e", (opening, y0, 6), (half - opening, y1 - y0, under - 6))


def x_motor_mount(L: Layout) -> Part:
    """The X motor's mount on the gantry beam's top at the east station.  Origin: the motor's line, gantry centreline, beam top.

    A base screwed into the beam's top slot carries two cheeks that stand
    between the belt's runs, either side of the pulley, and a 50 x 50 plate
    over them. The motor's shaft and pilot boss extend down through the plate,
    and its screws go up through the plate into the motor face.
    """
    under = _x_station(L)[0]
    line = L.belt_line
    s = Script("X motor mount")
    _x_station_boxes(L, s, under, L.mount_half, L.pulley_flange_d / 2 + 2.0)
    s.box("plate", (-25.0, line - 25.0, under), (50.0, 50.0, L.motor_plate_t))
    s.join("base", ["cheek_w", "cheek_e", "plate"])
    for x in (-20.0, 20.0):
        s.cut_cyl("base", (x, 0.0, -1), 8.0, 4.5)  # M4 into T-nuts in the beam's top slot
        s.cut_cyl("base", (x, 0.0, 6.0), under + L.motor_plate_t, 7.5)  # access through the cheek and plate
    s.cut_cyl("base", (0.0, line, 3.0), 4.0, 5.8)  # relief for the last 2.5 mm of motor shaft
    s.cut_cyl("base", (0.0, line, under - 1.0), 8.0, 24.0)  # the pilot boss and the pulley's top flange
    for dx in (-15.5, 15.5):
        for dy in (-15.5, 15.5):
            s.cut_cyl("base", (dx, line + dy, under - 1.0), L.motor_plate_t + 2, 3.4)
    return _printed("x_motor_mount", "X motor mount", "PRN-XMOUNT", "X motor mount: NEMA17 over its belt pulley, on the gantry beam", s, "base", bbox=((-L.mount_half, line - 25.0, 0.0), (L.mount_half, line + 25.0, under + L.motor_plate_t)))


def x_idler_mount(L: Layout) -> Part:
    """The X belt's idler mount on the gantry beam's top at the west station.  Origin: the idler's line, gantry centreline, beam top.

    The base slides along the beam's top slot to set belt tension. Two
    elongated access holes reach the screws and washers below the plate.
    The plate carries the axle and stops 1 mm behind M2's bracket.
    """
    under = _x_station(L)[0]
    half = L.x_idler_mount_half
    s = Script("X idler mount")
    _x_station_boxes(L, s, under, half, L.pulley_flange_d / 2 + 2.0)
    s.box("plate", (-half, -9.0, under), (2 * half, 19.0, L.motor_plate_t))
    s.join("base", ["cheek_w", "cheek_e", "plate"])
    for x in L.x_idler_mount_holes:
        _cut_mount_slot(s, "base", x, 0.0, -1.0, 7.0, 4.5, L.idler_travel, along_x=True)
        _cut_mount_slot(s, "base", x, 0.0, 6.0, under + L.motor_plate_t, 8.5, L.idler_travel, along_x=True)
    s.cut_cyl("base", (0.0, L.belt_line, under - 1.0), 8.0, 5.2)  # the idler's axle
    s.cut_cyl("base", (0.0, L.belt_line, 2.0), 5.0, 5.8)  # clearance for the longer axle tip
    return _printed("x_idler_mount", "X idler mount", "PRN-XIDLER", "X idler mount: the X belt's toothed idler on the gantry beam", s, "base", bbox=((-half, -9.0, 0.0), (half, 10.0, under + L.motor_plate_t)))


def head_carrier(L: Layout) -> Part:
    """The head's printed body.  Origin: gantry centreline, deck plane, lens x.

    Carriage plate on the X block (y -29..-23, z 50 up to the shelf) and the
    shelf carrying the Z stage (y -112..-23); a belt clamp screwed to the
    plate's rear face each side, at the X belt's height.
    """
    b = MGN12H
    sh = round(L.shelf, 2)  # the shelf's underside: the turning mirror's mount stands on it
    s = Script("Head carrier")
    s.param("SH", sh, "shelf underside above the deck")
    s.box("plate", (-23, -29, 50), (46, 6, "SH - 44 mm"))
    s.box("shelf", (-23, -112, "SH"), (46, 89, 6))
    s.join("plate", ["shelf"])
    for x in (-b["pitch"] / 2, b["pitch"] / 2):
        for z in (79.0 - b["bolt_across"] / 2, 79.0 + b["bolt_across"] / 2):
            s.cut_cyl("plate", (x, -30, z), 8.0, 3.4, axis="Y")
    for x, y, d in ((0.0, -50.0, 16.0), (0.0, -96.0, 24.0), (0.0, -79.0, 8.2), (-14.0, -67.0, 4.2), (14.0, -67.0, 4.2), (-14.0, -33.0, 4.2), (14.0, -33.0, 4.2)):
        s.cut_cyl("plate", (x, y, "SH - 1 mm"), 8.0, d)  # through the shelf: beam, Z motor, rod, M3 mount
    for x in (-13.0, 13.0):  # the belt clamps' foot screws, through the plate from the front
        for z in (L.z_belt_x - L.z_deck - 4.0, L.z_belt_x - L.z_deck + 4.0):
            s.cut_cyl("plate", (x, -30, z), 8.0, 3.2, axis="Y")
    for x, y, _ in L.endstop("z")["mount"]:  # pilots from the underside for the stop bracket
        s.cut_cyl("plate", (x, y - L.y_g0, "SH - 1 mm"), 5.0, 2.5)
    return _printed("head_carrier", "Head carrier", "PRN-HEAD", "Head carrier: X carriage plate and shelf for the Z stage", s, "plate", bbox=((-23.0, -112.0, 50.0), (23.0, -23.0, sh + 6.0)))

def lens_carriage(L: Layout) -> Part:
    """Z carriage.  Origin: lens centre.  Block 44 (X) x 76 (Y) x 20 (z -4..16).

    Bores for the lens tube on the axis, the T8 nut 46 behind it and the guide
    rod 29 behind it: both clear of the turning mirror's mount overhead.
    """
    s = Script("Lens carriage")
    half, top = L.carriage_half, L.carriage_top
    s.box("carriage", (-half, -56, -4), (2 * half, 76, top + 4))
    d, w = L.endstop("z")["cam_depth"], STOP_CAM["width"]
    s.box("home_ramp", (0, -w / 2, -2 * d), (2 * d, w, 4 * d))
    s.move("home_ramp", (0, 1, 0), -45, translate=(half - d / 2, L.endstop("z")["cam_at"], top - d / 2))
    s.add("solid.combine", target="carriage", tools=["home_ramp"], operation="cut")
    for y, d in ((0.0, 19.2), (-46.0, 10.6), (-29.0, 8.3)):
        s.cut_cyl("carriage", (0, y, -5), 22.0, d)
    return _printed("lens_carriage", "Lens carriage", "PRN-ZCARR", "Lens carriage (Z axis): lens tube, T8 nut, guide rod", s, "carriage", bbox=((-half, -56.0, -4.0), (half, 20.0, top)))


def m2_bracket(L: Layout) -> Part:
    """Mirror M2's bracket on the beam's front face, at its left end.  Origin: the Y rail line, beam front face, beam underside.

    The beam from M1 to M2 runs along the Y rail line, 24 mm clear of motor A's
    body, so the mirror hangs 5 mm clear of the gantry beam's end.  A leaf on
    the beam's front slot (from under it up past the belts) carries an arm that
    reaches 69 mm forward at the head's shelf height, level with it: the mount's
    base bolts onto the arm, 18 mm under the mirror centre.  The turning idler
    of the left belt station stands inboard of the leaf, 4 mm behind the beam's
    front face.
    """
    a = round(L.z_beam - 24.0 - L.z_gb, 2)  # the arm's underside: level with the head's shelf
    s = Script("M2 bracket")
    s.param("A", a, "arm underside above the beam")
    s.box("leaf", (15, -6, 0), (30, 6, "A"))
    s.box("arm", (-19, -69, "A"), (64, 69, 6))
    s.box("gusset", (0, 0, 0), (12, 3, 80.0), centre=(0, 0, 0))
    s.move("gusset", (1, 0, 0), 45.0, translate=(30.0, -25.28, "A - 25.28 mm"))  # braces the arm's underside on the leaf
    s.cut_box("gusset", (-20.0, 0.0, "A - 60 mm"), (80.0, 5.0, 120.0))  # its lower end, 3 mm into the beam: trimmed flush with the beam's front face
    s.join("leaf", ["arm", "gusset"])
    for x in (22.0, 38.0):
        s.cut_cyl("leaf", (x, -7, 20.0), 8.0, 4.5, axis="Y")  # into the beam's front slot, which the X rail ends short of
    for y in (-35.0, -65.0):
        s.cut_cyl("leaf", (0, y, "A - 1 mm"), 8.0, 4.2)  # the mount base's bolts
    return _printed("m2_bracket", "M2 bracket", "PRN-M2BRK", "Mirror M2 bracket on the gantry beam", s, "leaf", bbox=((-19.0, -69.0, 0.0), (45.0, 0.0, a + 6.0)))

def tube_cradle(L: Layout) -> Part:
    """Tube cradle on the deck.  Origin: cradle station on the tube axis; saddle for the tube at beam height."""
    r, zc = L.r, L.z_beam - L.z_deck
    s = Script("Tube cradle")
    s.box("cradle", (-CRADLE_BASE_HALF, -(r + 18), 0), (2 * CRADLE_BASE_HALF, 2 * r + 36, 6))
    s.box("plate", (-CRADLE_UPRIGHT_HALF, -(r + 8), 0), (2 * CRADLE_UPRIGHT_HALF, 2 * r + 16, zc + r + 4))
    s.join("cradle", ["plate"])
    s.cut_cyl("cradle", (-5, 0, zc), 10.0, 2 * r, axis="X")  # the saddle: the tube's own diameter, so it rests in it
    s.cut_box("cradle", (-5, -r, zc), (10.0, 2 * r, r + 5.0))  # open at the top: the tube drops in, a strap holds it
    for x in (-14.0, 14.0):
        s.cut_cyl("cradle", (x, 0, -1), 8.0, 5.5)
    return _printed(f"tube_cradle_d{L.D:g}", "Tube cradle", f"PRN-CRADLE-{L.D:g}", f"Tube cradle for a {L.D:g} mm tube", s, "cradle", bbox=((-20.0, -(r + 18), 0.0), (20.0, r + 18, zc + r + 4)))


def door_hinge_frame() -> Part:
    """Hinge knuckle on the bottom front rail.  Origin: rail's outer face at floor level; pin axis at (y -11, z 8)."""
    s = Script("Door hinge, frame knuckle")
    s.box("knuckle", (-15, -15, 0), (30, 15, 14))
    s.cut_cyl("knuckle", (-16, -11, 8), 32.0, 5.3, axis="X")
    for x in (-9.0, 9.0):
        s.cut_cyl("knuckle", (x, -16, 10), 17.0, 4.5, axis="Y")  # M4 into the rail's outer slot
    return _printed("door_hinge_frame", "Door hinge, frame knuckle", "PRN-HINGE-F", "Door hinge, frame knuckle", s, "knuckle", bbox=((-15.0, -15.0, 0.0), (15.0, 0.0, 14.0)))


def door_hinge_leaf() -> Part:
    """Door half of the hinge.  Origin: on the pin axis, 5 mm in front of the door's outer face."""
    s = Script("Door hinge, door leaf")
    s.box("tab_l", (-31.5, -5.5, -6), (16, 11, 15))
    s.box("tab_r", (15.5, -5.5, -6), (16, 11, 15))
    s.box("riser", (-31.5, -1, 9), (63, 6, 41))
    s.join("riser", ["tab_l", "tab_r"])
    s.cut_cyl("riser", (-32.5, 0, 0), 17.0, 5.3, axis="X")
    s.cut_cyl("riser", (14.5, 0, 0), 17.0, 5.3, axis="X")
    for x in (-23.5, 23.5):
        for z in (30.0, 44.0):
            s.cut_cyl("riser", (x, -2, z), 8.0, 3.2, axis="Y")  # screws into the door's face
    return _printed("door_hinge_leaf", "Door hinge, door leaf", "PRN-HINGE-D", "Door hinge, door leaf (lift-off)", s, "riser", bbox=((-31.5, -5.5, -6.0), (31.5, 5.5, 50.0)))


def bed_hanger(L: Layout) -> Part:
    """Hangs a bed frame Y member from the deck.  Origin: member's outer face, at the frame's bottom.

    A Z: a foot bolted to the member's side slot under the tray's overhang, a
    web 4 mm outside it, and a flange screwed up into the deck.
    """
    hh = (L.z_deck - L.panel_t) - (L.z_bf - 20.0)
    s = Script("Bed hanger")
    s.param("HH", round(hh, 2), "deck underside above the frame bottom")
    s.box("web", (-8, -15, 0), (4, 30, "HH"))
    s.box("foot", (-4, -15, 0), (4, 30, 18.0))
    s.box("flange", (-28, -15, "HH - 4 mm"), (24, 30, 4.0))
    s.join("web", ["foot", "flange"])
    for y in (-8.0, 8.0):
        s.cut_cyl("web", (-9, y, 9.0), 10.0, 4.5, axis="X")
    for x in (-24.0, -14.0):
        s.cut_cyl("web", (x, 0, "HH - 5 mm"), 6.0, 4.5)
    return _printed(f"bed_hanger_{round(hh):d}", "Bed hanger", f"PRN-HANGER-{round(hh):d}", "Bed hanger: deck to bed frame", s, "web", bbox=((-28.0, -15.0, 0.0), (0.0, 15.0, hh)))


def panel_holder() -> Part:
    """Holds the bottom edge of the tube guard: 40 x 16 x 20 with a 6.4 slot, bolted to the deck."""
    s = Script("Panel holder")
    s.box("holder", (-GUARD_HOLDER_WIDTH // 2, -8, 0), (GUARD_HOLDER_WIDTH, 16, 20))
    s.cut_box("holder", (-GUARD_HOLDER_WIDTH / 2 - 0.5, -3.2, 4), (GUARD_HOLDER_WIDTH + 1, 6.4, 16.5))
    for x in (-14.0, 14.0):
        s.cut_cyl("holder", (x, 0, -1), 5.0, 4.5)
    s.cut_cyl("holder", (0, -9, 14), 18.0, 3.2, axis="Y")  # a screw into the guard's face
    return _printed("panel_holder", "Panel holder", "PRN-HOLDER", "Panel holder (tube guard foot)", s, "holder", bbox=((-20.0, -8.0, 0.0), (20.0, 8.0, 20.0)))


def kw12_switch(piece: str = "switch") -> Part:
    """Local X points towards the roller and local Z away from the terminals."""
    m = KW12
    length, width, height = m["size"]
    pin_w, pin_t, pin_h = m["pin_size"]
    rx, rz = m["roller"]
    r = m["roller_d"] / 2
    lw, lt = m["lever_w"], m["lever_t"]
    s = Script("KW12-3 home switch")
    if piece != "lever":
        s.box("housing", (0, -width / 2, 0), (length, width, height))
        for x in m["holes"]:
            s.cut_cyl("housing", (x, -width / 2 - 1, m["hole_z"]), width + 2, m["hole_d"], axis="Y")
        pins = []
        for i, x in enumerate(m["pins"]):
            pin = f"pin_{i}"
            s.box(pin, (x - pin_w / 2, -pin_t / 2, -pin_h), (pin_w, pin_t, pin_h))
            pins.append(pin)
        if piece == "housing":
            s.join("housing", pins)
            return _part("kw12_housing", s.title, "purchased", "PUR-KW12-3", s.title, s, "housing", BLACK)
    start = m["lever_start"]
    s.box("pivot", (start, -lw / 2, height), (2, lw, 1))
    s.box("lever", (start, -lw / 2, height + 1), (rx - start + lt, lw, lt))
    s.box("roller_fork", (rx - lt, -lw / 2, height + 1 + lt), (2 * lt, lw, rz - height - 1 - lt))
    s.cyl("roller", (rx, -lw / 2, rz), lw, 2 * r, axis="Y")
    if piece == "lever":
        s.join("pivot", ["lever", "roller_fork", "roller"])
        return _part("kw12_lever", s.title, "purchased", "PUR-KW12-3", s.title, s, "pivot", STEEL)
    s.join("housing", [*pins, "pivot", "lever", "roller_fork", "roller"])
    return _part("kw12_switch", "KW12-3 home switch", "purchased", "PUR-KW12-3",
                 "KW12-3 SPDT microswitch with straight roller lever", s, "housing", BLACK,
                 bbox=((0, -width / 2, -pin_h), (rx + r, width / 2, rz + r)), material="electronics")


def endstop_bracket(L: Layout, axis: str) -> Part:
    """Printed switch bracket, in world directions relative to the switch's origin."""
    m = L.endstop(axis)
    title = {"y": "Left Y home switch bracket", "yr": "Right Y home switch bracket"}.get(axis, f"{axis.upper()} home switch bracket")
    s = Script(title)
    bodies = []
    for i, (lo, size) in enumerate(m["boxes"]):
        name = f"leaf_{i}"
        s.box(name, lo, size)
        bodies.append(name)
    body = bodies[0]
    s.join(body, bodies[1:])
    ox, oy, oz = m["origin"]
    for x, y, z in m["mount"]:
        s.cut_cyl(body, (x - ox, y - oy, z - oz - 1), 8, m["mount_d"])
    rot = m["rot"]
    ux, _, uz = ROT[rot] if isinstance(rot, str) else rot
    normal = "Z" if axis == "x" else "Y" if axis == "z" else "X"
    i = "XYZ".index(normal)
    for x in KW12["holes"]:
        hole = [x * ux[j] + KW12["hole_z"] * uz[j] for j in range(3)]
        half = KW12["size"][1] / 2
        hole[i] = -half - 5 if axis == "x" else -half - 6 if axis == "yr" else half - 1
        if axis == "x":
            s.cut_cyl(body, tuple(hole), 6, 1.7, axis=normal)
        else:
            travel = STOP_CAM["adjust"]
            far = tuple(hole[j] + travel * ux[j] for j in range(3))
            s.cut_cyl(body, tuple(hole), 7, KW12["hole_d"], axis=normal)
            s.cut_cyl(body, far, 7, KW12["hole_d"], axis=normal)
            radius = KW12["hole_d"] / 2
            if axis in ("y", "yr"):
                s.cut_box(body, (hole[0], hole[1], hole[2] - radius), (7, travel, 2 * radius))
            else:
                s.cut_box(body, (hole[0] - radius, hole[1], far[2]), (2 * radius, 7, travel))
    lo = tuple(min(p[i] for p, _ in m["boxes"]) for i in range(3))
    hi = tuple(max(p[i] + size[i] for p, size in m["boxes"]) for i in range(3))
    return _printed(f"limit_bracket_{axis}", title, f"PRN-LIMIT-{axis.upper()}", title, s, body, (lo, hi))


def az15_body() -> Part:
    """AZ15 housing. Local Y is the key insertion direction, origin at the slot."""
    a = AZ15
    w, length, h, top = a["width"], a["length"], a["height"], a["slot_from_top"]
    s = Script("AZ15 door interlock switch")
    s.box("housing", (-w / 2, 0, top - h), (w, length, h))
    sw, sh = a["slot_width"], a["slot_height"]
    s.cut_box("housing", (-sw / 2, -1, -sh / 2), (sw, a["insertion"] + a["tip_clearance"] + 1, sh))
    for x in (-a["mount_x"], a["mount_x"]):
        s.cut_cyl("housing", (x, a["mount_y"], top - h - 1), h + 2, a["hole_d"])
    return _part("az15_body", "AZ15 door interlock switch", "purchased", "PUR-AZ15",
                 "Schmersal AZ 15 ZVK-M16 guard switch", s, "housing", BLACK,
                 bbox=((-w / 2, 0, top - h), (w / 2, length, top)), material="electronics")


def az15_key() -> Part:
    """B1 actuator key, with the tongue along local +Y and the flange behind its origin."""
    a = AZ15
    w, h, t = a["flange_width"], a["flange_height"], a["flange_t"]
    kw, kt, reach = a["key_width"], a["key_t"], a["key_reach"]
    s = Script("AZ15/16 B1 actuator")
    s.box("flange", (-w / 2, -t, -h / 2), (w, t, h))
    s.box("tongue", (-kw / 2, 0, -kt / 2), (kw, reach, kt))
    s.join("flange", ["tongue"])
    for x in (-a["mount_x"], a["mount_x"]):
        s.cut_cyl("flange", (x, -t - 1, 0), t + 2, a["hole_d"], axis="Y")
    s.cut_box("flange", (-1.5, 10, -2), (3, reach, 4))
    for x in (-10, 4):
        s.cut_box("flange", (x, 7, -2), (6, 11, 4))
    return _part("az15_key", "AZ15/16 B1 actuator", "purchased", "PUR-AZ15-B1",
                 "Schmersal AZ 15/16 B1 straight actuator key", s, "flange", STEEL,
                 bbox=((-w / 2, -t, -h / 2), (w / 2, reach, h / 2)), material="steel")


def interlock_brackets(L: Layout) -> list[Part]:
    """Two mounting wedges, each expressed in world directions about its interlock half."""
    a, m = AZ15, L.interlock()
    angle = math.degrees(m["angle"])
    c, s = math.cos(m["angle"]), math.sin(m["angle"])
    _, by, bz = m["body"]
    _, ky, _ = m["key"]
    rail = m["rail_y"] - by
    roof = m["rail_z"] - bz
    top = a["slot_from_top"]
    ear = m["rail_foot_width"] / 2
    width = max(m["rail_bolts"]) + ear
    rear = a["mount_y"] + 10
    frame = Script("Interlock frame bracket")
    frame.box("shoe", (-width, rail - 5, 0), (2 * width, rear - rail + 5, roof))
    frame.box("slope", (-width - 1, rail - 20, -35), (2 * width + 2, rear - rail + 40, 35 + top))
    frame.move("slope", (1, 0, 0), angle)
    frame.add("solid.combine", target="shoe", tools=["slope"], operation="cut")
    feet = []
    for x in m["rail_bolts"]:
        foot = f"rail_foot_{x:g}"
        frame.box(foot, (x - ear, rail - 5, roof - 7), (2 * ear, rear - rail + 5, 7))
        feet.append(foot)
    frame.join("shoe", feet)
    flange = a["flange_width"] / 2 + a["flange_clearance"]
    frame.box("key_relief", (-flange, -24, -2), (2 * flange, 23, a["flange_height"] / 2 + a["flange_clearance"] + 2))
    frame.move("key_relief", (1, 0, 0), angle)
    frame.add("solid.combine", target="shoe", tools=["key_relief"], operation="cut")
    for x in m["rail_bolts"]:
        frame.cut_cyl("shoe", (x, rail, 0), roof + 1, 4.5)
    for x in (-a["mount_x"], a["mount_x"]):
        frame.cyl(f"bore_{x:g}", (x, a["mount_y"], top - 4), 12, a["hole_d"])
        frame.move(f"bore_{x:g}", (1, 0, 0), angle)
        frame.add("solid.combine", target="shoe", tools=[f"bore_{x:g}"], operation="cut")
    foot_z = (top + s * rear) / c
    # Keep the whole shoe under the rail, and the slot facing the door.
    frame_part = _printed("interlock_frame_bracket", frame.title, "PRN-AZ15-FRAME", frame.title,
                          frame, "shoe", ((-width, rail - 5, min(roof - 7, foot_z)), (width, rear, roof)))

    h = a["flange_height"] / 2
    hw = a["flange_width"] / 2
    back = m["door_y"] - ky
    t = a["flange_t"]
    door = Script("Interlock actuator bracket")
    door.box("shoe", (-hw, back, -h), (2 * hw, -back, 2 * h))
    door.box("slope", (-hw - 1, -t, -2 * h), (2 * hw + 2, 20, 4 * h))
    door.move("slope", (1, 0, 0), angle)
    door.add("solid.combine", target="shoe", tools=["slope"], operation="cut")
    for x in (-a["mount_x"], a["mount_x"]):
        door.cut_cyl("shoe", (x, back - 1, 0), -back + 2, 4.5, axis="Y")
    ymax = (-t - s * h) / c
    door_part = _printed("interlock_key_bracket", door.title, "PRN-AZ15-KEY", door.title,
                         door, "shoe", ((-hw, back, -h), (hw, ymax, h)))
    return [frame_part, door_part]


def feet_parts(L: Layout) -> list[Part]:
    f = FOOT
    r, h = f["diameter"] / 2, f["height"]
    foot = Script("Studded rubber foot")
    foot.cyl("rubber", (0, 0, -h), h, 2 * r)
    foot.cyl("stud", (0, 0, 0), f["stud_length"], f["stud_d"])
    foot.join("rubber", ["stud"])
    parts = [_part("rubber_foot", foot.title, "purchased", "PUR-FOOT-M8",
                   "Rubber foot Ø40 x 15 mm with M8 x 40 stud", foot, "rubber", BLACK,
                   bbox=((-r, -r, -h), (r, r, f["stud_length"])), material="rubber")]
    for name, pn, desc, d, height in (
        ("foot_spacer", "HWR-M8-FOOT-SPACER", "Steel foot spacer, 20 mm long, Ø22 OD, Ø9 bore", f["spacer_d"], L.z_base),
        ("foot_washer", "HWR-M8-WASHER", "M8 flat washer, Ø16 x 1.6 mm", f["washer_d"], f["washer_t"]),
    ):
        parts.append(_turns(name, desc, pn, desc, [("ring", (0, 0, 0), height, d, "Z")],
                           [((0, 0, -1), height + 2, f["bore"], "Z")],
                           bbox=((-d / 2, -d / 2, 0), (d / 2, d / 2, height))))
    parts.append(_hex_nut("foot_nut", "HWR-M8-THIN", "M8 thin hex nut, 13 mm across flats",
                          f["nut_flats"], f["nut_t"], f["stud_d"]))
    return parts


def _hex_nut(name: str, pn: str, title: str, flats: float, thickness: float, bore: float) -> Part:
    s = Script(title)
    half = flats / 2
    radius = half / math.cos(math.pi / 6)
    s.add("sketch.create", plane="XY", name="hex")
    s.add("sketch.line", points=[(radius * math.cos(i * math.pi / 3), radius * math.sin(i * math.pi / 3))
                                 for i in range(6)], closed=True)
    s.add("sketch.finish")
    s.add("solid.extrude", distance=thickness, body_name="nut", sketch="hex")
    s.cut_cyl("nut", (0, 0, -1), thickness + 2, bore)
    return _part(name, title, "purchased", pn, title, s, "nut", STEEL, material="steel",
                 bbox=((-radius, -half, 0), (radius, half, thickness)))


def _meter_dial(s: Script, z: float) -> tuple[list, list]:
    """Keep the ink and pointer slightly proud so the renderer resolves their face colours."""
    mark_t, needle_t = 0.18, 0.45
    s.add("sketch.create", plane="XY", offset=z, name="dial_scale")
    marks: list = []

    def label_rect(x, y, w, h):
        s.sketch_rect((x - w / 2, y - h / 2), (x + w / 2, y + h / 2))
        marks.append((x, y, z + mark_t))

    def radial(r, theta, offset=0):
        return (r * math.sin(theta) + offset * math.cos(theta),
                -15 + r * math.cos(theta) - offset * math.sin(theta))

    for i in range(31):
        angle = math.radians(-48 + 96 * i / 30)
        major = i % 5 == 0
        inside, width = (29.0, 0.30) if major else (30.4, 0.16)
        s.add("sketch.line", closed=True, points=[
            radial(inside, angle, -width), radial(32, angle, -width),
            radial(32, angle, width), radial(inside, angle, width),
        ])
        marks.append((*radial((inside + 32) / 2, angle), z + mark_t))
        if major:
            x, y = radial(36, angle)
            digits = str(i)
            for j, digit in enumerate(digits):
                dx = x + (j - (len(digits) - 1) / 2) * 2.2
                segments = ((0, 1.4, 1.22, 0.28), (0.79, 0.71, 0.28, 1.03),
                            (0.79, -0.71, 0.28, 1.03), (0, -1.4, 1.22, 0.28),
                            (-0.79, -0.71, 0.28, 1.03), (-0.79, 0.71, 0.28, 1.03),
                            (0, 0, 1.22, 0.28))
                for k in {"0": "012345", "1": "12", "2": "01346", "3": "01236", "5": "02356"}[digit]:
                    sx, sy, w, h = segments[int(k)]
                    label_rect(dx + sx, y + sy, w, h)

    # Two filled letter shapes below the pointer's pivot.
    for points, mark in (
        ([(-4.5, -22), (-4.5, -18), (0, -18), (0, -22), (-0.55, -22), (-0.55, -18.55),
          (-1.9, -18.55), (-1.9, -22), (-2.45, -22), (-2.45, -18.55), (-3.95, -18.55), (-3.95, -22)], (-2.2, -18.25)),
        ([(1, -22), (2.65, -17.5), (3.45, -17.5), (5.1, -22), (4.4, -22),
          (3.9, -20.6), (2.2, -20.6), (1.7, -22)], (3, -18)),
    ):
        s.add("sketch.line", closed=True, points=points)
        marks.append((*mark, z + mark_t))
    s.add("sketch.finish")
    s.add("solid.extrude", distance=mark_t, targets=["bezel"], sketch="dial_scale", operation="join")
    s.add("sketch.create", plane="XY", offset=z, name="dial_pointer")
    s.add("sketch.line", closed=True, points=[(-0.65, -16), (0.65, -16), (0.35, 13), (-0.35, 13)])
    s.add("sketch.finish")
    s.add("solid.extrude", distance=needle_t, targets=["bezel"], sketch="dial_pointer", operation="join")
    return marks, [(0, -5, z + needle_t)]


def tube_current_meter() -> Part:
    """An 85C1-A panel meter, local Z outwards and origin at the back of the bezel."""
    m = METER
    w, h, t = m["bezel"]
    cw, ch, depth = m["case"]
    s = Script("85C1-A tube current meter")
    s.box("bezel", (-w / 2, -h / 2, 0), (w, h, t))
    s.box("case", (-cw / 2, -ch / 2, -depth), (cw, ch, depth))
    for i, x in enumerate((-m["stud_pitch"] / 2, m["stud_pitch"] / 2)):
        clearance = m["clamp"][0] / 2 + 0.5
        slot_top = m["stud_z"] + 3.5
        s.cut_box("case", (x - clearance, -ch / 2 - 1, -depth - 1),
                  (2 * clearance, slot_top + ch / 2 + 1, depth + 2))
        s.cyl(f"mount_{i}", (x, m["stud_z"], -m["stud_length"]), m["stud_length"], m["stud_d"])
    well_d, well_depth = m["terminal_well"]
    terminals = []
    for i, x in enumerate((-m["terminal_pitch"] / 2, m["terminal_pitch"] / 2)):
        s.cut_cyl("case", (x, 0, -depth - 1), well_depth + 1, well_d)
        terminal = f"terminal_{i}"
        s.cyl(terminal, (x, 0, -depth), well_depth, m["terminal_d"])
        terminals.append(terminal)
    s.join("bezel", ["case", "mount_0", "mount_1", *terminals])
    dial = t - 0.6
    s.cut_box("bezel", (-29, -24, dial), (58, 48, 1.6))
    marks, red = _meter_dial(s, dial)
    part = _part("tube_current_meter", s.title, "purchased", "PUR-85C1-A",
                 "85C1-A analogue DC milliammeter, 0-30 mA, class 2.5", s, "bezel", BLACK,
                 bbox=((-w / 2, -h / 2, -depth), (w / 2, h / 2, t)), material="electronics")
    look = Script("Dial appearances")
    look.add("appearance.assign", body=part.name, faces=[(10, -6, dial)], color="#f7f7f5")
    look.add("appearance.assign", body=part.name, faces=marks, color="#17191c")
    look.add("appearance.assign", body=part.name, faces=red, color="#d62828")
    look.add("appearance.assign", body=part.name,
             faces=[(x, 0, -depth) for x in (-m["terminal_pitch"] / 2, m["terminal_pitch"] / 2)], color=BRASS)
    part.script["commands"][-1:-1] = look.commands
    return part


# ---------------------------------------------------------------- services
def bulkhead(L: Layout, service: str) -> Part:
    """Straight through-panel union, origin on the inner sheet face, Y out."""
    f, t = BULKHEAD, L.panel_t
    hose = WATER if service == "water" else AIR
    b, flange, d = f["barb"], f["flange_t"], f["flange"]
    span = t + 2 * b
    return _turns(
        f"{service}_bulkhead", f"{service.capitalize()} bulkhead union", f"PUR-{service.upper()}-BULKHEAD",
        f"Brass bulkhead union for {hose['bore']:g} mm bore hose, {f['hole']:g} mm hole",
        [("shank", (0, 0, 0), t, f["shank"], "Y"),
         ("inner_flange", (0, -flange, 0), flange, d, "Y"),
         ("outer_flange", (0, t, 0), flange, d, "Y"),
         ("inner_barb", (0, -b, 0), b - flange, hose["bore"], "Y"),
         ("outer_barb", (0, t + flange, 0), b - flange, hose["bore"], "Y")],
        bores=[((0, -b - 1, 0), span + 2, hose["bore"] - 2., "Y")],
        colour=BRASS, material="brass", bbox=((-d / 2, -b, -d / 2), (d / 2, t + b, d / 2)),
    )


def service_tube(route: TubeRoute) -> Part:
    """One visible length of flexible tubing, laid out in world coordinates."""
    s = Script(route.description)
    path = s.path3d("route", route.path)
    s.add("solid.pipe", path_sketch="route", path=path, diameter=route.diameter,
          wall=route.wall, body_name="tube")
    desc = f"{route.description}, {route.diameter:g} mm OD, {route.length / 1000:.3f} m modelled"
    return _part(route.name, s.title, "purchased", f"ROUTE-{route.name.upper().replace('_', '-')}",
                 desc, s, "tube", route.colour, flexible=True)


def sweep_drag_chain(s: Script, axis: str, segments: tuple[PathSegment, ...], body: str) -> None:
    """Sweep the hollow chain envelope along its posed straight runs and return."""
    route, section = f"{body}_route", f"{body}_section"
    path = s.path3d(route, segments)
    w, h = CHAIN["width"] / 2, CHAIN["height"] / 2
    wi, hi = CHAIN["inside_width"] / 2, CHAIN["inside_height"] / 2
    across = (0, 1, 0) if axis == "x" else (-1, 0, 0)
    s.add("sketch.create", name=section, plane={"origin": segments[0].start, "x_dir": across, "y_dir": (0, 0, 1)})
    s.sketch_rect((-w, -h), (w, h))
    s.sketch_rect((-wi, -hi), (wi, hi))
    s.add("sketch.finish")
    s.add("solid.sweep", sketch=section, path_sketch=route, path=path, profiles=[{"point": (w - 1, 0)}],
          body_name=body)


def drag_chain(axis: str, chain: DragChain) -> Part:
    """Draw the chain at the modelled pose and describe its exact stock length."""
    name = f"chain_{axis}"
    links = round(chain.length / CHAIN["pitch"])
    desc = f"{axis.upper()} drag chain, 15 x 20 mm inside, R38, {links} links, {chain.length:g} mm"
    s = Script(desc)
    sweep_drag_chain(s, axis, chain.path, "chain")
    return _part(name, s.title, "purchased", f"PUR-CHAIN-{axis.upper()}", desc, s, "chain", BLACK,
                 material="electronics", flexible=True)


def chain_bracket(bracket: ChainBracket) -> Part:
    """Printed end bracket with a cable exit and a hole on its mounting face."""
    title = bracket.name.replace("_", " ").capitalize() + " bracket"
    s = Script(title)
    for i, (start, size) in enumerate(bracket.boxes):
        s.box(f"pad_{i}", start, size)
    s.join("pad_0", [f"pad_{i}" for i in range(1, len(bracket.boxes))])
    for start, depth, bore, axis in bracket.holes:
        s.cut_cyl("pad_0", start, depth, bore, axis=axis)
    lo = tuple(min(p[i] for p, _ in bracket.boxes) for i in range(3))
    hi = tuple(max(p[i] + size[i] for p, size in bracket.boxes) for i in range(3))
    return _printed(bracket.name, title, f"PRN-{bracket.name.upper().replace('_', '-')}", title, s, "pad_0", (lo, hi))


def _duct_section(s: Script, name: str, origin, diameter: float, bore: float) -> dict:
    """A concentric ring section in a Y-normal plane."""
    s.add("sketch.create", name=name, plane={"origin": origin, "x_dir": (1, 0, 0), "y_dir": (0, 0, 1)})
    s.sketch_circle((0., 0.), diameter)
    s.sketch_circle((0., 0.), bore)
    s.add("sketch.finish")
    return {"sketch": name, "profiles": [{"point": ((diameter + bore) / 4, 0.)}]}


def exhaust_plenum(L: Layout) -> Part:
    """Folded sheet intake with a flat outlet plate for the round duct."""
    title = "Bed tray exhaust plenum"
    s = Script(title)
    e = EXHAUST
    stations = L.exhaust_plenum()
    half, wall = L.exhaust_plenum_width / 2, e["plenum_wall"]
    last, up, _ = stations[-1]
    normal = (0., up[2], -up[1])
    lip = e["plenum_plate"]

    def profile(rows, shrink):
        return [(p[1] + sign * v[1] * (h / 2 - shrink), p[2] + sign * v[2] * (h / 2 - shrink))
                for sign, ordered in ((1, rows), (-1, rows[::-1])) for p, v, h in ordered]

    first, first_up, first_height = stations[0]
    mouth = ((first[0], first[1] - 1., first[2]), first_up, first_height)
    inner_end = tuple(p - v * lip for p, v in zip(last, normal, strict=True))
    outer = L.exhaust_plenum_outline()
    inner = profile((mouth, *stations[1:-1], (inner_end, up, stations[-1][2])), wall)
    for name, points, breadth in (("plenum", outer, 2 * half), ("inside", inner, 2 * (half - wall))):
        s.add("sketch.create", name=name, plane={
            "origin": (L.exhaust_x - breadth / 2, 0., 0.), "x_dir": (0., 1., 0.), "y_dir": (0., 0., 1.),
        })
        s.add("sketch.line", points=points, closed=True)
        s.add("sketch.finish")
        s.add("solid.extrude", sketch=name, body_name=name, distance=breadth)
    s.add("solid.combine", target="plenum", tools=["inside"], operation="cut")
    tool = tuple(p - v for p, v in zip(inner_end, normal, strict=True))
    s.add("solid.cylinder", body_name="outlet", base=tool, axis=normal,
          height=lip + 2., diameter=e["collar_bore"] - L.exhaust_reduction)
    s.add("solid.combine", target="plenum", tools=["outlet"], operation="cut")
    lo = (L.exhaust_x - half, min(y for y, _ in outer), min(z for _, z in outer))
    hi = (L.exhaust_x + half, max(y for y, _ in outer), max(z for _, z in outer))
    return _part("exhaust_plenum", title, "purchased", "PUR-EXHAUST-PLENUM",
                 "Formed 1 mm sheet exhaust intake from the bed tray", s, "plenum", ALU,
                 material="aluminium", bbox=(lo, hi))


def exhaust_collar(L: Layout) -> Part:
    """A short eccentric collar seated through the existing rear panel opening."""
    e = EXHAUST
    title = "Rear exhaust collar"
    s = Script(title)
    _, inside, zin = L.exhaust_path()[-1].end
    x, y, zout = L.exhaust_outlet()
    d, bore = e["collar_od"], e["collar_bore"]
    reduction = L.exhaust_reduction
    sections = [_duct_section(s, "duct", (x, inside, zin), d - reduction, bore - reduction),
                _duct_section(s, "sheet", (x, y, zout), d, bore)]
    s.add("solid.loft", sections=sections, body_name="collar")
    t = L.panel_t
    s.cyl("neck", (x, y, zout), t + 21., d, "Y")
    s.cut_cyl("neck", (x, y - 1., zout), t + 23., bore, "Y")
    s.cyl("flange", (x, y + t, zout), 2., 118., "Y")
    s.cut_cyl("flange", (x, y + t - 1., zout), 4., bore, "Y")
    s.join("collar", ["neck", "flange"])
    return _part("exhaust_collar", title, "purchased", "PUR-EXHAUST-COLLAR",
                 "100 mm exhaust collar with offset inner seat", s, "collar", ALU, material="aluminium",
                 bbox=((x - 59., inside, zout - 59.), (x + 59., y + t + 21., max(zout + 59., zin + (d - reduction) / 2))))


# ---------------------------------------------------------------- sheet parts
def merge_rects(rects: list, eps: float = 1e-6) -> list:
    """Bounding boxes of the clusters of rectangles that overlap or touch (solidcraft-cli needs disjoint openings)."""
    rects = [tuple(map(float, r)) for r in rects]
    merged = True
    while merged:
        merged = False
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                a, b = rects[i], rects[j]
                if a[0] <= b[2] + eps and b[0] <= a[2] + eps and a[1] <= b[3] + eps and b[1] <= a[3] + eps:
                    rects[i] = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
                    del rects[j]
                    merged = True
                    break
            if merged:
                break
    return rects


def _number(coord, w: float, h: float) -> float:
    """A sketch coordinate as a number, for the checks in `outline` (its expressions name W and H)."""
    if isinstance(coord, (int, float)):
        return float(coord)
    base, _, delta = coord.replace("mm", "").strip().partition("-")
    value = w if base.strip() == "W" else h
    return value - float(delta) if delta else value


def outline(w: float, h: float, notches=()) -> tuple[list, list]:
    """The corner points of a w x h sheet, counter-clockwise from the origin, with its edge notches cut in.

    `notches` are rectangles in the sheet's coordinates (merged first where they
    touch).  One that reaches an edge becomes a notch in the outline, at a
    corner a cut; any other is returned separately, to be opened through.
    """
    eps = 1e-6
    W, H = "W", "H"
    # Each edge lists its notches as (start, end, depth, reaches the edge's far corner, reaches its near corner).
    edge: dict[str, list] = {"bottom": [], "right": [], "top": [], "left": []}
    openings = []
    for x0, y0, x1, y1 in merge_rects(list(notches)):
        if (y0 <= eps and y1 >= h - eps) or (x0 <= eps and x1 >= w - eps):
            raise ValueError(f"a notch {x0, y0, x1, y1} would cut the sheet in two")
        bottom, right, top, left = y0 <= eps, x1 >= w - eps, y1 >= h - eps, x0 <= eps
        if not (bottom or right or top or left):
            openings.append((x0, y0, x1, y1))
            continue
        if bottom:
            edge["bottom"].append((x0, x1, y1, right, left))
        if right:
            edge["right"].append((y0, y1, w - x0, top, bottom))
        if top:
            edge["top"].append((x0, x1, h - y0, left, right))
        if left:
            edge["left"].append((y0, y1, x1, bottom, top))
    far = {name: any(n[3] for n in ns) for name, ns in edge.items()}
    near = {name: any(n[4] for n in ns) for name, ns in edge.items()}
    pts: list = []
    if not near["bottom"]:
        pts.append((0.0, 0.0))
    for x0, x1, d, to_far, from_near in sorted(edge["bottom"]):  # runs +x along y = 0
        pts += [] if from_near else [(x0, 0.0), (x0, d)]
        pts += [] if to_far else [(x1, d), (x1, 0.0)]
    if not (far["bottom"] or near["right"]):
        pts.append((W, 0.0))
    for y0, y1, d, to_far, from_near in sorted(edge["right"]):  # runs +y along x = w
        pts += [] if from_near else [(W, y0), (f"{W} - {d:g} mm", y0)]
        pts += [] if to_far else [(f"{W} - {d:g} mm", y1), (W, y1)]
    if not (far["right"] or near["top"]):
        pts.append((W, H))
    for x0, x1, d, to_far, from_near in sorted(edge["top"], reverse=True):  # runs -x along y = h
        pts += [] if from_near else [(x1, H), (x1, f"{H} - {d:g} mm")]
        pts += [] if to_far else [(x0, f"{H} - {d:g} mm"), (x0, H)]
    if not (far["top"] or near["left"]):
        pts.append((0.0, H))
    for y0, y1, d, to_far, from_near in sorted(edge["left"], reverse=True):  # runs -y along x = 0
        pts += [] if from_near else [(0.0, y1), (d, y1)]
        pts += [] if to_far else [(d, y0), (0.0, y0)]
    return _tidy(pts, w, h), openings


def _tidy(pts: list, w: float, h: float) -> list:
    """Drop repeated points and points that lie on the straight run between their neighbours."""
    changed = True
    while changed and len(pts) > 3:
        changed = False
        for i, q in enumerate(pts):
            p, r = pts[i - 1], pts[(i + 1) % len(pts)]
            pp, pq, rr = ((_number(c[0], w, h), _number(c[1], w, h)) for c in (p, q, r))
            u = (rr[0] - pp[0], rr[1] - pp[1])
            v = (pq[0] - pp[0], pq[1] - pp[1])
            if pq in (pp, rr) or (abs(u[0] * v[1] - u[1] * v[0]) < 1e-6 and 1e-6 < u[0] * v[0] + u[1] * v[1] < (u[0] ** 2 + u[1] ** 2) - 1e-6):
                del pts[i]
                changed = True
                break
    return pts


def panel(name: str, title: str, pn: str, desc: str, w: float, h: float, holes=(), notches=(), t: float = 6.0, colour: str = PLY, material: str = "plywood") -> Part:
    """A flat part in local XY (x 0..w, y 0..h), `t` thick in +Z.

    `holes` are through holes (x, y, diameter); `notches` rectangles that are
    opened at an edge, or cut through when they lie inside (see `outline`).
    """
    pts, openings = outline(w, h, notches)
    s = Script(title)
    s.param("W", w, "width")
    s.param("H", h, "height")
    s.param("T", t, "thickness")
    s.add("sketch.create", plane="XY", name="outline")
    s.add("sketch.line", points=pts, closed=True)
    for x0, y0, x1, y1 in openings:
        s.sketch_rect((x0, y0), (x1, y1))
    for x, y, d in holes:
        s.sketch_circle((x, y), d)
    s.add("sketch.finish")
    s.add("solid.extrude", distance="T", body_name="panel", sketch="outline")
    s.add("sketch.export_dxf", sketch="outline", path=f"../dxf/{name}.dxf", join=True, layers="roles")
    return _part(name, title, "panel", pn, desc, s, "panel", colour, dxf=True, bbox=((0.0, 0.0, 0.0), (w, h, t)), material=material)


def panels(L: Layout) -> list[Part]:
    """The sheet parts, each drawn in the frame `assembly.py` places it in."""
    t, X, Y = L.panel_t, L.X, L.Y
    Li, Lo, H, zd = L.Lx_in, L.Lx_o, L.H, L.z_deck
    yf = L.y_front
    fix = L.panel_fixing_rows()
    out: list[Part] = []

    # Base and deck: local x = world x + Li/2 + 6, local y = world y - y_front + 6.
    # Both reach 6 mm over the rails they rest on, so the posts' corners and the
    # brackets standing on the bottom rails are notched out of them.
    ox, oy = Li / 2 + 6.0, yf - 6.0
    bw, bh = Li + 12, L.Ly_in + 12
    corners = [(0, 0, 6, 6), (bw - 6, 0, bw, 6), (0, bh - 6, 6, bh), (bw - 6, bh - 6, bw, bh)]
    base_notches = corners + [(n[0] + ox, n[1] - oy, n[2] + ox, n[3] - oy) for n in L.base_notches()]
    foot_holes = [(x + ox, y - oy, FOOT["bore"]) for x, y in L.feet()]
    out.append(panel("base_panel", "Base panel", "PNL-BASE", "Base panel: floor of the electronics bay", bw, bh,
                     holes=foot_holes, notches=base_notches, t=t, material=f"{t:g} mm plywood"))

    holes = []
    for axis in ("y", "yr"):
        stop = L.endstop(axis)
        holes.extend((x + ox, y - oy, stop["mount_d"]) for x, y, _ in stop["mount"])
    for x in L.x_motor:
        for dx, dy in L.tower_foot_holes:
            holes.append((x + dx + ox, L.y_m + dy - oy, 5.5))
        for dx, dy in L.pedestal_foot_holes:
            holes.append((x + dx + ox, L.y_fid + dy - oy, 4.5))
    for dx, dy in L.tower_foot_holes:
        holes.append((L.xL + dx + ox, L.y_tube + dy - oy, 5.5))  # M1 tower
    for cx in L.cradles:
        for x in (cx - 14.0, cx + 14.0):
            holes.append((x + ox, L.y_tube - oy, 5.5))
    ys0, ys1 = L.stack_y
    for x in (L.xL, L.xR):
        for y in (ys0 + 20.0, ys0 + 60.0, ys1 - 60.0, ys1 - 20.0):
            holes.append((x + ox, y - oy, 5.5))  # stack through-bolts
    for sx in (-1.0, 1.0):  # bed hangers: two screws each, into the flange under the deck
        for y in L.hanger_y():
            for x in (X / 2 + 31.0, X / 2 + 41.0):
                holes.append((sx * x + ox, y - oy, 4.5))
    for _seg, x in L.guard_holders():
        for dx in (-14.0, 14.0):
            holes.append((x + dx + ox, L.y_guard() - 3.0 - oy, 4.5))
    for x in (L.x_out - 12.0, L.x_hv + 12.0):  # water and HV leads
        for y in (L.y_tube - 22.0, L.y_tube + 22.0):
            holes.append(((L.anode_drop_x() if x > L.x_out and y > L.y_tube else x) + ox, y - oy, 20.0))
    for x, y in ((Li / 2 - 60.0, L.y_m - 60.0), (L.xL + 70.0, L.y_m - 70.0), (0.0, L.y_m + 40.0)):  # cable grommets
        holes.append((x + ox, y - oy, 30.0))
    holes.extend((x + ox, y - oy, DECK_CABLE_HOLE) for x, y in L.deck_cable_crossings().values())
    cx, cy = L.deck_open_half
    out.append(panel("deck_panel", "Deck panel", "PNL-DECK", "Deck panel: floor of the cutting chamber, with the bed opening", bw, bh, holes=holes, notches=[*corners, (-cx + ox, -cy - oy, cx + ox, cy - oy)], t=t, material=f"{t:g} mm plywood"))

    # The static fascia is flush with the door and covers the left post.
    m = L.meter()
    px, pz = m["centre"]
    face_holes = [(x, z, 4.5) for x, z in fix["fascia"]]
    face_holes += [(px + dx, pz + dz, 3.4) for dx, dz in METER["trim_screws"]]
    for i, (x, _, z, height) in enumerate(m["lips"], 1):
        pitch = m["lip_screw_end"]
        holes = [(m["lip_screw_x"], v, 3.4) for v in (pitch, height - pitch)]
        face_holes += [(x - m["fascia"][0] + hx, z + hz, d) for hx, hz, d in holes]
        out.append(panel(f"fascia_lip_{i}", "Fascia overlap strip", f"PNL-FASCIA-LIP-{i}",
                         "Covers the fascia-to-door seam behind the door", m["lip_w"], height,
                         holes=holes, t=t, material=f"{t:g} mm plywood"))
    out.append(panel("front_fascia", "Front meter fascia", "PNL-FASCIA", "Fixed front strip with milliammeter cutout",
                     L.fascia_w, H, holes=face_holes, notches=[m["cutout"]], t=t, material=f"{t:g} mm plywood"))
    tw, th, tt = METER["trim"]
    ow, oh = METER["trim_opening"]
    trim_holes = [(tw / 2 + dx, th / 2 + dz, 3.4) for dx, dz in METER["trim_screws"]]
    out.append(panel("meter_trim", "Meter trim plate", "PNL-AMM-TRIM", "Aluminium trim plate for the meter bezel",
                     tw, th, holes=trim_holes, notches=[((tw - ow) / 2, (th - oh) / 2, (tw + ow) / 2, (th + oh) / 2)],
                     t=tt, material=f"{tt:g} mm aluminium", colour=BLACK))
    cw, ch, ct = METER["clamp"]
    out.append(panel("meter_clamp", "Meter clamp", "PNL-AMM-CLAMP", "Steel rear clamp plate on the meter's M3 stud",
                     cw, ch, holes=[METER["clamp_hole"]], t=ct, material=f"{ct:g} mm steel sheet", colour=STEEL))

    # Door: local x = world x - door_x0, local y = world z - door_z0.
    win = L.window()
    dh = [(xh + dx - L.door_x0, z - L.door_z0, 3.2) for xh in L.hinge_x() for dx in (-23.5, 23.5) for z in (30.0, 44.0)]
    kx, _, kz = L.interlock()["key"]
    dh += [(kx + dx - L.door_x0, kz - L.door_z0, 4.5) for dx in (-AZ15["mount_x"], AZ15["mount_x"])]
    out.append(
        panel(
            "door", "Door", "PNL-DOOR", "Front door on a lift-off hinge, opening forward", L.door_w, H - L.door_z0,
            holes=[*dh, *((x, y, 4.5) for x, y in win["screws"])], notches=[win["opening"]], t=t, material=f"{t:g} mm plywood, acrylic window",
        )
    )
    # The window: a pane on the inside of the door over the opening, clamped by two horizontal and two vertical strips.
    # Each sheet is drawn from its lower-left corner, all in the door's frame.
    px0, py0, px1, py1 = win["pane"]
    _x0, y0, _x1, y1 = win["opening"]
    ring = win["ring"]
    out.append(
        panel(
            "door_window", "Door window", "PNL-DOOR-GLASS", "Door window: acrylic pane on the inside of the door, over the opening", px1 - px0, py1 - py0,
            holes=[(x - px0, y - py0, 4.5) for x, y in win["screws"]], t=win["pane_t"], colour=GLASS, material=f"{win['pane_t']:g} mm acrylic",
        )
    )
    # The horizontal strips run the pane's full width; the vertical ones fill the height between them.
    out.append(
        panel(
            "window_strip_h", "Window strip, horizontal", "PNL-WIN-H", "Door window strip: clamps the pane's bottom and top edges", px1 - px0, ring,
            holes=[(x, y, 4.5) for x, y in win["strip_h"]], t=t, material=f"{t:g} mm plywood",
        )
    )
    out.append(
        panel(
            "window_strip_v", "Window strip, vertical", "PNL-WIN-V", "Door window strip: clamps the pane's left and right edges", ring, y1 - y0,
            holes=[(x, y, 4.5) for x, y in win["strip_v"]], t=t, material=f"{t:g} mm plywood",
        )
    )

    # Rear: local x runs against world x; local y = world z.
    rh = [(x, y, 4.5) for x, y in fix["rear"]]
    exhaust_x, _, exhaust_z = L.exhaust_outlet()
    rh.append((Lo / 2 - exhaust_x, exhaust_z, EXHAUST["opening"]))
    rh.append((Lo - Li / 2 - 80.0, 60.0, 30.0))  # mains gland
    rh += [(Lo / 2 - x, z, BULKHEAD["hole"]) for (x, _, z), _ in L.bulkheads().values()]
    out.append(panel("rear_panel", "Rear panel", "PNL-REAR", "Rear panel with the exhaust flange", Lo, H, holes=rh, t=t, material=f"{t:g} mm plywood"))

    # Sides: local x runs rear to front (left) or front to rear (right); local y = world z.
    for side in ("left", "right"):
        hs = [(x, y, 4.5) for x, y in fix[side]]
        hs.append((L.side_grommet_x(side), 80.0, 30.0))
        out.append(panel(f"{side}_panel", f"{side.capitalize()} panel", f"PNL-{side.upper()}", f"{side.capitalize()} side panel", L.Ly_o - 4.0, H, holes=hs, t=t, material=f"{t:g} mm plywood"))
    out.append(panel("top_panel", "Lid", "PNL-TOP", "Lid", Lo, L.Ly_o, holes=[(x, y, 4.5) for x, y in fix["top"]], t=3.0, colour=PC, material="3 mm polycarbonate"))

    # Tube guard: local x = world x - the segment's west end, local y = world z - (deck + 4).
    holders = L.guard_holders()
    for i, (gx0, gx1) in enumerate(L.guard_segments()):
        notches = []
        if i == 0:
            x0, z0, x1, z1 = L.exhaust_guard_opening()
            notches.append((x0 - gx0, z0 - zd - 4., x1 - gx0, z1 - zd - 4.))
        out.append(
            panel(
                "tube_guard" if i == 0 else f"tube_guard_{i + 1}", "Tube guard", f"PNL-GUARD-{i + 1}",
                "Tube guard: screen between the working area and the laser tube", gx1 - gx0, L.z_beam + L.r + 15.0 - zd - 4.0,
                holes=[(x - gx0, 10.0, 3.2) for seg, x in holders if seg == i], notches=notches, t=t, material=f"{t:g} mm plywood",
            )
        )
    out.append(panel("bed_tray", "Bed tray", "PNL-TRAY", "Bed tray", X + 40.0, Y + 40.0, t=1.5, colour=STEEL, material="1.5 mm steel sheet"))
    return out


# ---------------------------------------------------------------- the lot
def all_parts(L: Layout) -> dict[str, Part]:
    """Every part the machine uses, keyed by part name."""
    parts: dict[str, Part] = {}
    lengths: set[tuple[str, float]] = set()
    made = []
    for m in L.members:
        if (m.profile, m.length) not in lengths:
            lengths.add((m.profile, m.length))
            made.append(extrusion(m.length, m.profile))
    made += [
        corner_bracket(), nema17(),
        gt2_20t(L, "gt2_pulley_20t", "PUR-PUL20", "GT2 pulley 20T, 5 mm bore"),
        gt2_20t(L, "gt2_idler_20t", "PUR-IDL20", "GT2 toothed idler 20T, 5 mm bore"),
        timing_belt_x(L), timing_belt_y(L), idler_axle(20), idler_axle(25),
        mgn12_rail(L.Lr_y), mgn12_rail(L.Lr_x), mgn12h_block(),
        laser_tube(L), co2_mirror(), lens_tube(), air_nozzle(), t8_screw(L), t8_nut(), rod_8(L), coupler(), dowel_pin(),
        controller(), psu_laser(L), psu_24v(), honeycomb(L),
        kw12_switch(), *(endstop_bracket(L, axis) for axis in ("x", "y", "yr", "z")),
        az15_body(), az15_key(), *interlock_brackets(L), *feet_parts(L),
        tube_current_meter(), _hex_nut("meter_nut", "HWR-AMM-M3", "M3 meter mounting nut",
                                      METER["nut_flats"], METER["nut_t"], METER["stud_d"]),
        xy_joint_plate(L),
        x_motor_mount(L), x_idler_mount(L), idler_pedestal(L),
        belt_clamp(L), y_belt_clamp(L), motor_tower(L), m1_tower(L),
        mirror_mount_v(), mirror_mount_45(), head_carrier(L), lens_carriage(L), m2_bracket(L),
        tube_cradle(L), door_hinge_frame(), door_hinge_leaf(), bed_hanger(L), panel_holder(),
        bulkhead(L, "water"), bulkhead(L, "air"), exhaust_plenum(L), exhaust_collar(L),
        *(drag_chain(axis, chain) for axis, chain in L.chains().items()),
        *(chain_bracket(bracket) for bracket in L.chain_brackets()),
        *(service_tube(route) for route in L.service_routes()),
        *panels(L),
    ]
    for p in made:
        if p.name in parts:
            continue  # the same stock length twice over (equal X and Y rails, say)
        parts[p.name] = p
    return parts
