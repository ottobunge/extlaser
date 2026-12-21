"""Every part of the cutter as a SolidCraft design, generated from the layout.

Each builder returns a `Part`: the command script that models it, how it is made
and what is exported for it.  Local frames are documented per part; the assembly
places them (see `assembly.py`).
"""
from __future__ import annotations

from dataclasses import dataclass

from .dsl import Script
from .layout import BRACKET, Layout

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
MGN12H = {"length": 45.4, "across": 27.0, "height": 13.0, "pitch": 20.0, "bolt_across": 20.0}
NEMA17 = {"size": 42.3, "length": 40.0, "pilot": 22.0, "shaft": 5.0, "shaft_len": 24.0}
GT2_20T = {"pitch_r": 6.1, "flange": 18.0, "width": 9.0}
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

    @property
    def file(self) -> str:
        return f"{self.name}.design.json"


def _finish(s: Script, part_number: str, description: str, colour: str, body: str = "part", **more) -> Script:
    s.colour([body], colour)
    s.meta(part_number, description, **more)
    return s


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


def _part(name, title, kind, pn, desc, s, body, colour, stl=False, dxf=False, bbox=None, material="") -> Part:
    """Finish a part's script: its body named after the part, weighed, coloured, and its metadata."""
    s.add("body.rename", body=body, name=name)
    lib = solid_material(material)
    if lib:
        s.add("material.assign", bodies=[name], material=lib)
    _finish(s, pn, desc, colour, name)
    return Part(name, title, kind, pn, desc, s.as_dict(), stl=stl, dxf=dxf, bbox=bbox, material=material)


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


def gt2_20t(name: str, pn: str, desc: str) -> Part:
    """GT2 20T pulley or toothed idler: axis Z, 9 wide, flanges to +/-4.5, 5 mm bore."""
    r, f = GT2_20T["pitch_r"], GT2_20T["flange"]
    s = Script(desc)
    s.cyl("gear", (0, 0, -3.5), 7.0, 2 * r)
    s.cyl("fl_lo", (0, 0, -4.5), 1.0, f)
    s.cyl("fl_hi", (0, 0, 3.5), 1.0, f)
    s.join("gear", ["fl_lo", "fl_hi"])
    s.cut_cyl("gear", (0, 0, -5), 10.0, 5.2)
    return _part(name, desc, "purchased", pn, desc, s, "gear", STEEL, bbox=((-f / 2, -f / 2, -4.5), (f / 2, f / 2, 4.5)), material="steel")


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
    return _part(f"laser_tube_{w}w", "CO2 laser tube", "purchased", f"PUR-TUBE-{w}W", desc, s, "glass", GLASS, bbox=((0.0, -D / 2, -D / 2), (T, D / 2, D / 2)), material="glass")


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
    return _turns(
        "air_nozzle", "Air nozzle", "PUR-NOZZLE", "Air-assist nozzle, tip 47.8 mm below the lens centre",
        [("a", (0, 0, -20), 8.0, 14.0, "Z"), ("s", (0, 0, -13), 7.0, 15.8, "Z"), ("b", (0, 0, -34), 14.0, 8.0, "Z"), ("c", (0, 0, -47.8), 13.8, 5.0, "Z")],
        bores=[((0, 0, -48.5), 38.0, 3.0, "Z")], colour=BRASS, material="brass", bbox=((-7.9, -7.9, -47.8), (7.9, 7.9, -6.0)),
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


def _tower(s: Script, z_plate: float, top_holes, motor_slots: bool, body: str) -> None:
    """A printed pedestal on the deck (z = 0): 64 x 36 base, hollow 36 x 36 column, 50 x 50 top plate."""
    s.box(body, (-32, -18, 0), (64, 36, 6))
    s.box("walls", (-18, -18, 6), (36, 36, z_plate - 6))
    s.box("top", (-25, -25, z_plate), (50, 50, 6))
    s.join(body, ["walls", "top"])
    s.cut_box(body, (-14, -14, 6), (28, 28, z_plate - 6 + 0.01))
    for x in (-25.0, 25.0):
        s.cut_cyl(body, (x, 0, -1), 8.0, 5.5)  # M5 through the deck into the mid rail below
    for x, y, d in top_holes:
        s.cut_cyl(body, (x, y, z_plate - 1), 8.0, d)
    if motor_slots:  # M3 slots along Y: sliding the motor back tensions the belt
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                cx, cy = sx * 15.5, sy * 15.5
                s.cut_box(body, (cx - 1.7, cy - 2.5, z_plate - 1), (3.4, 5.0, 8.0))
                for dy in (-2.5, 2.5):
                    s.cut_cyl(body, (cx, cy + dy, z_plate - 1), 8.0, 3.4)


def motor_tower(L: Layout, index: int) -> Part:
    """Pedestal for Y motor A (index 0) or B (1): the motor's face sits on the plate, 7 mm above the belt.

    The 2 mm pilot boss and the shaft go down through the plate's bore; the pulley's top stays inside it.
    """
    tag = "AB"[index]
    z_plate = (L.z_belt_a if index == 0 else L.z_belt_b) - L.z_deck + 1.0  # plate 6 thick: its top at the motor's face
    s = Script(f"Y motor tower {tag}")
    _tower(s, z_plate, [(0.0, 0.0, 24.0)], True, "tower")
    return _printed(f"motor_tower_{tag}", f"Y motor tower {tag}", f"PRN-YTOWER-{tag}", f"Y motor tower {tag}: pedestal for a NEMA17 at belt {tag} height", s, "tower", bbox=((-32.0, -25.0, 0.0), (32.0, 25.0, z_plate + 6.0)))


def m1_tower(L: Layout) -> Part:
    """Pedestal carrying mirror M1: its top plate ends 18 mm under the mirror centre, where the mount's base begins."""
    z_plate = L.z_beam - 18.0 - 6.0 - L.z_deck
    s = Script("M1 tower")
    _tower(s, z_plate, [(-15.0, 0.0, 4.2), (15.0, 0.0, 4.2), (0.0, 21.0, 8.0)], False, "tower")
    return _printed("m1_tower", "M1 tower", "PRN-M1TOWER", "Pedestal carrying mirror M1 at beam height", s, "tower", bbox=((-32.0, -25.0, 0.0), (32.0, 25.0, z_plate + 6.0)))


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


def xy_joint_plate() -> Part:
    """Y carriage to gantry beam, 100 x 50 x 6.  Origin: rail centreline, plate underside.

    The carriage sits on the rail's line, so its four bolts are at +/-10 either
    way.  The beam starts 15 mm inboard of the rail line (the layout's `inset`),
    clear of their heads, and takes two bolts in its bottom slot.
    """
    b = MGN12H
    s = Script("XY joint plate")
    s.box("plate", (-40, -25, 0), (100, 50, 6))
    for x in (-b["pitch"] / 2, b["pitch"] / 2):  # the carriage's bolts, in from above
        for y in (-b["bolt_across"] / 2, b["bolt_across"] / 2):
            s.cut_cyl("plate", (x, y, -1), 8.0, 3.4)
    for x in (25.0, 50.0):
        s.cut_cyl("plate", (x, 0, -1), 8.0, 4.5)  # up into the beam's bottom slot
    return _printed("xy_joint_plate", "XY joint plate", "PRN-XYJ", "XY joint plate: Y carriage to gantry beam", s, "plate", bbox=((-40.0, -25.0, 0.0), (60.0, 25.0, 6.0)))


def idler_post(height: float, L: Layout) -> Part:
    """A belt station's post on the beam's top (z = 0), carrying both its idlers.  Origin: the station's motor line, beam centreline.

    One printed block for either end of the beam, twice `Layout.post_half` wide.
    It reaches to 1 mm short of the beam's front face (M2's bracket stands on
    it, in front of the left station) and to the rear idler's back edge.  Its two
    screws go down into the beam's top slot.  A station uses the two of its six
    axle holes that suit its side: the one in line with the motor and the one
    a pulley diameter inboard of it.
    """
    w, d = L.post_half, L.idler_back
    front, back = L.post_y
    s = Script("Belt idler post")
    s.box("post", (-w, front, 0), (2 * w, back - front, height))
    for x in (-d, 0.0, d):
        for y in L.idler_y:
            s.cut_box("post", (x - 4.3, y - 4.3, -1), (8.6, 8.6, 5.8))  # M5 nut pocket, from below
            s.cut_cyl("post", (x, y, -1), height + 2, 5.4)
    for x in (-L.post_screw, L.post_screw):
        s.cut_cyl("post", (x, 0.0, -1), height + 2, 4.5)  # M4 into t-nuts in the beam's top slot
    return _printed(f"idler_post_h{height:g}", "Belt idler post", f"PRN-IDLER-{height:g}", f"Belt idler post, {height:g} tall: carries both idlers of one belt", s, "post", bbox=((-w, front, 0.0), (w, back, height)))


def belt_clamp(L: Layout) -> Part:
    """Toolhead belt clamp for one belt, modelled on the head's -X side at belt height.

    Origin at the head's side face on the gantry centreline.  The block (x -10..0)
    holds both belt ends in slots 6.2 wide at the belt's runs (`Layout.run_y`); the
    foot (x 0..20, y -23..-17) lies on the head's carriage plate and is screwed to it.
    """
    back = L.run_y[1] + 7.1  # the block's rear face: 4 mm behind the rear slot
    s = Script("Belt clamp")
    s.box("block", (-10, -23, -7), (10, back + 23, 14))
    s.box("foot", (0, -23, -7), (20, 6, 14))
    s.join("block", ["foot"])
    for y in L.run_y:
        s.cut_box("block", (-10.5, y - 3.1, -0.9), (7.6, 6.2, 1.8))
        s.cut_cyl("block", (-6.5, y, -8), 16.0, 3.2)  # the clamp screw bears on the belt
    for z in (-4.0, 4.0):
        s.cut_cyl("block", (10, -24, z), 8.0, 3.2, axis="Y")  # through the foot, from behind, into the carriage plate
    return _printed("belt_clamp", "Belt clamp", "PRN-CLAMP", "Toolhead belt clamp (GT2 6 mm, both ends of one belt)", s, "block", bbox=((-10.0, -23.0, -7.0), (20.0, back, 7.0)))


def head_carrier(L: Layout) -> Part:
    """The head's printed body.  Origin: gantry centreline, deck plane, lens x.

    Carriage plate on the X block (y -29..-23, z 50 up to the shelf) and the
    shelf carrying the Z stage (y -112..-23); belt clamps on the plate's rear
    face at z 114 (belt A, west) and z 124 (belt B, east).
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
    for x, zc in ((-13.0, 114.0), (13.0, 124.0)):  # clamp foot screws, through the plate from the front
        for z in (zc - 4.0, zc + 4.0):
            s.cut_cyl("plate", (x, -30, z), 8.0, 3.2, axis="Y")
    return _printed("head_carrier", "Head carrier", "PRN-HEAD", "Head carrier: X carriage plate and shelf for the Z stage", s, "plate", bbox=((-23.0, -112.0, 50.0), (23.0, -23.0, sh + 6.0)))

def lens_carriage() -> Part:
    """Z carriage.  Origin: lens centre.  Block 44 (X) x 76 (Y) x 20 (z -4..16).

    Bores for the lens tube on the axis, the T8 nut 46 behind it and the guide
    rod 29 behind it: both clear of the turning mirror's mount overhead.
    """
    s = Script("Lens carriage")
    s.box("carriage", (-22, -56, -4), (44, 76, 20))
    for y, d in ((0.0, 19.2), (-46.0, 10.6), (-29.0, 8.3)):
        s.cut_cyl("carriage", (0, y, -5), 22.0, d)
    return _printed("lens_carriage", "Lens carriage", "PRN-ZCARR", "Lens carriage (Z axis): lens tube, T8 nut, guide rod", s, "carriage", bbox=((-22.0, -56.0, -4.0), (22.0, 20.0, 16.0)))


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
    s.box("cradle", (-20, -(r + 18), 0), (40, 2 * r + 36, 6))
    s.box("plate", (-3, -(r + 8), 0), (6, 2 * r + 16, zc + r + 4))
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
    s.box("holder", (-20, -8, 0), (40, 16, 20))
    s.cut_box("holder", (-20.5, -3.2, 4), (41, 6.4, 16.5))
    for x in (-14.0, 14.0):
        s.cut_cyl("holder", (x, 0, -1), 5.0, 4.5)
    s.cut_cyl("holder", (0, -9, 14), 18.0, 3.2, axis="Y")  # a screw into the guard's face
    return _printed("panel_holder", "Panel holder", "PRN-HOLDER", "Panel holder (tube guard foot)", s, "holder", bbox=((-20.0, -8.0, 0.0), (20.0, 8.0, 20.0)))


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
    out.append(panel("base_panel", "Base panel", "PNL-BASE", "Base panel: floor of the electronics bay", bw, bh, notches=base_notches, t=t, material=f"{t:g} mm plywood"))

    holes: list[tuple[float, float, float]] = []
    for x in L.x_motor:
        for dx in (-25.0, 25.0):
            holes.append((x + dx + ox, L.y_m - oy, 5.5))  # motor towers
    for x in (L.xL - 25.0, L.xL + 25.0):
        holes.append((x + ox, L.y_tube - oy, 5.5))  # M1 tower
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
            holes.append((x + ox, y - oy, 20.0))
    for x, y in ((Li / 2 - 60.0, L.y_m - 60.0), (L.xL + 70.0, L.y_m - 70.0), (0.0, L.y_m + 40.0)):  # cable grommets
        holes.append((x + ox, y - oy, 30.0))
    cx, cy = X / 2 + 4.0, Y / 2 + 38.0  # the bed opening
    out.append(panel("deck_panel", "Deck panel", "PNL-DECK", "Deck panel: floor of the cutting chamber, with the bed opening", bw, bh, holes=holes, notches=[*corners, (-cx + ox, -cy - oy, cx + ox, cy - oy)], t=t, material=f"{t:g} mm plywood"))

    # Door: local x = world x + Lo/2, local y = world z - 17.
    win = L.window()
    dh = [(xh + dx + Lo / 2, z - L.door_z0, 3.2) for xh in L.hinge_x() for dx in (-23.5, 23.5) for z in (30.0, 44.0)]
    out.append(
        panel(
            "door", "Door", "PNL-DOOR", "Front door on a lift-off hinge, opening forward", Lo, H - L.door_z0,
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

    # Rear: local x runs with world x; local y = world z.
    rh = [(x, y, 4.5) for x, y in fix["rear"]]
    rh.append((Lo / 2, zd + 45.0, 102.0))  # exhaust flange
    rh.append((Lo - Li / 2 - 80.0, 60.0, 30.0))  # mains gland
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
        out.append(
            panel(
                "tube_guard" if i == 0 else f"tube_guard_{i + 1}", "Tube guard", f"PNL-GUARD-{i + 1}",
                "Tube guard: screen between the working area and the laser tube", gx1 - gx0, L.z_beam + L.r + 15.0 - zd - 4.0,
                holes=[(x - gx0, 10.0, 3.2) for seg, x in holders if seg == i], t=t, material=f"{t:g} mm plywood",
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
        gt2_20t("gt2_pulley_20t", "PUR-PUL20", "GT2 pulley 20T, 5 mm bore"),
        gt2_20t("gt2_idler_20t", "PUR-IDL20", "GT2 toothed idler 20T, 5 mm bore"),
        mgn12_rail(L.Lr_y), mgn12_rail(L.Lr_x), mgn12h_block(),
        laser_tube(L), co2_mirror(), lens_tube(), air_nozzle(), t8_screw(L), t8_nut(), rod_8(L), coupler(), dowel_pin(),
        controller(), psu_laser(L), psu_24v(), honeycomb(L),
        xy_joint_plate(),
        idler_post(10.0, L), idler_post(20.0, L),
        belt_clamp(L), motor_tower(L, 0), motor_tower(L, 1), m1_tower(L),
        mirror_mount_v(), mirror_mount_45(), head_carrier(L), lens_carriage(), m2_bracket(L),
        tube_cradle(L), door_hinge_frame(), door_hinge_leaf(), bed_hanger(L), panel_holder(),
        *panels(L),
    ]
    for p in made:
        if p.name in parts:
            continue  # the same stock length twice over (equal X and Y rails, say)
        parts[p.name] = p
    return parts
