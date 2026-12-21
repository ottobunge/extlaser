"""The parts and where they go, as data: no CAD kernel needed."""
import json
import math

import pytest

from extlaser.assembly import SUBS, Assembly, Occ, rotation
from extlaser.boxes import frame_boxes, overlaps
from extlaser.build import machine_id
from extlaser.dsl import ROT
from extlaser.layout import Spec
from extlaser.parts import Part, all_parts


@pytest.fixture
def machine(layout):
    return all_parts(layout), Assembly(layout)


def test_every_part_is_placed_and_every_placement_has_a_part(machine):
    parts, assembly = machine
    counts = assembly.counts()
    assert set(counts) == set(parts)
    assert all(n > 0 for n in counts.values())


def test_each_part_is_one_script_with_one_part_number_and_a_body_named_after_it(machine):
    parts, _ = machine
    numbers = []
    for name, part in parts.items():
        commands = part.script["commands"]
        numbers.append(part.part_number)
        assert commands[-1]["command"] == "document.metadata.set", name
        assert commands[-1]["params"]["values"]["part_number"] == part.part_number
        assert any(c["command"] == "body.rename" and c["params"]["name"] == name for c in commands), name
        assert part.kind in ("extrusion", "panel", "printed", "purchased")
        assert part.stl == (part.kind == "printed")  # what is printed gets an STL
        assert part.dxf == (part.kind == "panel")  # what is cut from sheet gets a DXF
        json.dumps(part.script)
    assert len(numbers) == len(set(numbers))


def test_subassemblies_hold_the_moving_parts_and_the_frame_the_rest(machine):
    _, assembly = machine
    placed = [o.name for o in assembly.frame] + [o.name for g in assembly.groups.values() for o in g]
    assert len(placed) == len(set(placed))
    assert [name for name, *_ in SUBS] == list(assembly.groups)
    assert {
        "beam", "joint_plate_l", "joint_plate_r", "yblock_l", "yblock_r", "xrail",
        "x_idler_mount", "x_motor_mount", "x_idler", "x_pulley", "x_motor",
        "yclamp_l", "yclamp_r", "m2_mirror", "belt_x",
    } <= {o.name for o in assembly.groups["gantry"]}
    assert {"carrier", "xblock", "clamp_w", "clamp_e", "z_motor", "z_screw", "z_rod", "m3_mirror"} <= {o.name for o in assembly.groups["head"]}
    assert {"carriage", "lens_tube", "nozzle", "z_nut"} == {o.name for o in assembly.groups["lens"]}
    assert {"door_panel", "hinge_leaf_1", "hinge_leaf_2", "window", "strip_bottom", "strip_top", "strip_left", "strip_right"} == {o.name for o in assembly.groups["door"]}
    assert {
        "base", "deck", "wall_left", "wall_right", "wall_rear", "lid", "laser_tube", "m1_mirror",
        "tower_l", "tower_r", "motor_l", "motor_r", "pulley_l", "pulley_r",
        "pedestal_l", "pedestal_r", "idler_l", "idler_r", "belt_yl", "belt_yr",
        "psu_laser", "hinge_frame_1", "hinge_pin_2",
    } <= {o.name for o in assembly.frame}
    assert {"motor_A", "motor_B", "idler_post_A", "idler_post_B"}.isdisjoint(placed)


def test_every_placement_turns_by_a_real_rotation(machine):
    _, assembly = machine
    for o in [*assembly.frame, *(x for g in assembly.groups.values() for x in g)]:
        axis, angle = rotation(o.rot)
        assert abs(sum(a * a for a in axis) - 1.0) < 1e-9
        assert -1e-9 <= angle <= 2 * math.pi + 1e-9


def test_one_joint_per_moving_part(machine):
    _, assembly = machine
    joints = {j["name"]: j for j in assembly.joints()}
    assert set(joints) == {"X", "Y", "Z", "door"}
    assert joints["Z"]["limits"] == [[0, assembly.L.Z]]  # 0: the focal point on the bed
    assert joints["X"]["limits"] == [[-assembly.L.X / 2, assembly.L.X / 2]]
    assert joints["Y"]["limits"] == [[-assembly.L.Y / 2, assembly.L.Y / 2]]
    assert joints["door"]["limits"] == [[0, 95]]
    assert [(j["a"], j["b"]) for j in assembly.joints()] == [("base", "gantry"), ("gantry", "head"), ("head", "lens"), ("base", "door")]


def test_what_is_bought_but_not_modelled_is_listed_once(machine):
    _, assembly = machine
    items = assembly.virtuals()
    assert len({pn for pn, *_ in items}) == len(items)
    quantity = {pn: float(q) for pn, _desc, q, _note in items}
    assert quantity["HWR-FEET"] == 4
    assert quantity["HWR-M5-10"] == 2 * assembly.L.n_brackets  # two screws per corner bracket


def test_machine_names_follow_the_inputs():
    assert machine_id(Spec(400, 300, 50)) == "lc400x300x50-50w"
    assert machine_id(Spec(900, 600, 80, tube_power=100)) == "lc900x600x80-100w"


def _world(o: Occ, part: Part) -> tuple[tuple, tuple]:
    """Where an occurrence's part lands, as (min corner, max corner) in world coordinates."""
    axes = ROT[o.rot] if isinstance(o.rot, str) else o.rot
    lo, hi = part.bbox
    corners = [tuple(o.translate[i] + sum(k * a[i] for k, a in zip((p, q, r), axes, strict=True)) for i in range(3)) for p in (lo[0], hi[0]) for q in (lo[1], hi[1]) for r in (lo[2], hi[2])]
    return tuple(min(c[i] for c in corners) for i in range(3)), tuple(max(c[i] for c in corners) for i in range(3))


def _circles(part: Part) -> list[tuple[float, float, float]]:
    """(x, y, diameter) of every circle a part's script draws."""
    return [(*c["params"]["center"], c["params"]["diameter"]) for c in part.script["commands"] if c["command"] == "sketch.circle.center"]


def test_drive_pulleys_align_with_the_belts_and_their_clamps(machine):
    parts, assembly = machine
    L = assembly.L
    frame = {o.name: o for o in assembly.frame}
    gantry = {o.name: o for o in assembly.groups["gantry"]}
    head = {o.name: o for o in assembly.groups["head"]}
    for i, side in enumerate("lr"):
        x = L.x_motor[i]
        assert frame[f"pulley_{side}"].translate == pytest.approx((x, L.y_m, L.z_belt_y))
        assert frame[f"idler_{side}"].translate == pytest.approx((x, L.y_fid, L.z_belt_y))
        lo, hi = _world(frame[f"belt_y{side}"], parts["belt_y"])
        assert (lo[1], hi[1]) == pytest.approx((L.y_fid - 6.79, L.y_m + 6.79))
        assert gantry[f"yclamp_{side}"].translate == pytest.approx((x, L.y_g0 + L.clamp_y, L.z_deck))
    for name in ("x_idler", "x_pulley"):
        assert gantry[name].translate[1:] == pytest.approx((L.y_g0 + L.belt_line, L.z_belt_x))
    for sign, side in ((-1, "w"), (1, "e")):
        occ = head[f"clamp_{side}"]
        assert occ.translate == pytest.approx((sign * L.head_half, L.y_g0, L.z_belt_x))
        assert occ.rot == ("X" if sign == -1 else "flipY")
        lo, hi = _world(occ, parts[occ.part])
        assert lo[1] < L.y_g0 + L.run_y[0] < hi[1] < L.y_g0 + L.run_y[1] - L.belt_t / 2
    [slot] = [c["params"] for c in parts["belt_clamp"].script["commands"]
              if c["command"] == "solid.box" and c["params"]["body_name"].startswith("cut")]
    sx, sy, sz = slot["corner"]
    assert sx < -L.clamp_depth and sx + slot["length"] > 0
    assert sy + slot["width"] / 2 == pytest.approx(L.run_y[0])
    assert slot["width"] > L.belt_t
    assert sz + slot["height"] / 2 == pytest.approx(0)
    assert slot["height"] == pytest.approx(L.belt_width + 0.2)
    counts = assembly.counts()
    for name, count, length in (("belt_x", 1, L.belt_length), ("belt_y", 2, L.belt_length_y)):
        assert counts[name] == count
        assert parts[name].kind == "purchased"
        assert f"{length:g} mm" in parts[name].description
        assert parts[name].part_number not in {pn for pn, *_ in assembly.virtuals()}


def test_drive_mounting_holes_match_in_the_prints_and_the_deck(machine):
    parts, assembly = machine
    frame = {o.name: o for o in assembly.frame}
    ox, oy, _ = frame["deck"].translate
    deck_holes = {(round(x, 4), round(y, 4), d) for x, y, d in _circles(parts["deck_panel"])}
    for side in "lr":
        for item, diameter in (("tower", 5.5), ("pedestal", 4.5)):
            occ = frame[f"{item}_{side}"]
            x, y, _ = occ.translate
            cuts = [c["params"] for c in parts[occ.part].script["commands"] if c["command"] == "solid.cylinder"]
            foot_holes = [c["base"][:2] for c in cuts if c["diameter"] == diameter and c["base"][2] == -1]
            if item == "pedestal":
                assert len(foot_holes) == 4  # two end radii per slot
                foot_holes.sort()
                foot_holes = [(a[0], (a[1] + b[1]) / 2) for a, b in zip(foot_holes[::2], foot_holes[1::2], strict=True)]
            assert len(foot_holes) == 2
            assert {(round(x + dx - ox, 4), round(y + dy - oy, 4), diameter) for dx, dy in foot_holes} <= deck_holes


def test_y_clamp_channels_and_belt_gap_share_a_strand(machine):
    parts, assembly = machine
    L = assembly.L
    r, depth, half_web = L.belt_pitch_r, L.clamp_depth, L.y_clamp_web / 2
    assert half_web == pytest.approx(1.5)
    width = L.belt_width + 0.2
    commands = parts["y_belt_clamp"].script["commands"]
    channels = [c["params"] for c in commands if c["command"] == "solid.box" and c["params"]["body_name"].startswith("cut")]
    assert len(channels) == 3
    spans = {}
    for channel in channels:
        x, y, z = channel["corner"]
        assert channel["height"] == pytest.approx(width)
        assert z + width / 2 == pytest.approx(L.z_belt_y - L.z_deck)
        side = -1 if x < 0 else 1
        assert x + channel["length"] / 2 == pytest.approx(side * r)
        spans.setdefault(side, []).append((max(-depth, y), min(depth, y + channel["width"])))
    assert sorted(spans[-1]) == [(-depth, -half_web), (half_web, depth)]
    assert spans[1] == [(-depth, depth)]
    screws = [c["params"]["base"][:2] for c in commands
              if c["command"] == "solid.cylinder" and c["params"]["diameter"] == 2.7]
    assert screws == [[-r, -5.0], [-r, 5.0]]

    clamp = L.y_g0 + L.clamp_y - L.y_fid
    expected = {"clamped_front": (0.0, clamp - half_web, r),
                "clamped_rear": (clamp + half_web, L.belt_y_span, r),
                "passing": (0.0, L.belt_y_span, -r)}
    for c in parts["belt_y"].script["commands"]:
        p = c["params"]
        if c["command"] == "solid.box" and p["body_name"] in expected:
            x, y, _ = p["corner"]
            assert (x, x + p["length"], y + p["width"] / 2) == pytest.approx(expected.pop(p["body_name"]))
    assert not expected


def test_idler_mounts_have_longitudinal_slots(machine):
    parts, assembly = machine
    L = assembly.L
    travel = L.idler_travel
    assert travel >= 6.0
    for name, axis, centres in (
        ("idler_pedestal", 1, L.pedestal_foot_holes),
        ("x_idler_mount", 0, [(x, 0.0) for x in L.x_idler_mount_holes]),
    ):
        commands = parts[name].script["commands"]
        ends = {tuple(c["params"]["base"][:2]) for c in commands
                if c["command"] == "solid.cylinder" and c["params"]["diameter"] == 4.5 and c["params"]["base"][2] == -1}
        assert ends == {
            tuple(value + direction * travel / 2 if coord == axis else value for coord, value in enumerate(centre))
            for centre in centres for direction in (-1, 1)
        }
        slots = [c["params"] for c in commands if c["command"] == "solid.box" and c["params"]["corner"][2] == -1]
        assert len(slots) == 2
        assert all((slot["length"], slot["width"]) == ((travel, 4.5) if axis == 0 else (4.5, travel)) for slot in slots)


def test_the_window_is_a_pane_on_the_inside_of_the_door_clamped_by_four_strips(layout):
    """In the door's frame: the pane covers the opening and 20 mm more on every side; two horizontal and two vertical strips cover the rest of it, edge to edge."""
    win, t = layout.window(), layout.panel_t
    parts, assembly = all_parts(layout), Assembly(layout)
    door = {o.name: o for o in assembly.groups["door"]}
    x0, y0, x1, y1 = win["opening"]
    ring, pane = win["ring"], win["pane_t"]
    ox, oy, oz = door["door_panel"].translate  # the door's lower-left corner, on its inner face
    sheets = {  # name: (rectangle in the door's frame, how far its near face stands off the door's inner face)
        "window": (win["pane"], 0.0),
        "strip_bottom": ((x0 - ring, y0 - ring, x1 + ring, y0), pane),
        "strip_top": ((x0 - ring, y1, x1 + ring, y1 + ring), pane),
        "strip_left": ((x0 - ring, y0, x0, y1), pane),
        "strip_right": ((x1, y0, x1 + ring, y1), pane),
    }
    for name, ((sx0, sy0, sx1, sy1), stand) in sheets.items():
        lo, hi = _world(door[name], parts[door[name].part])
        thick = pane if name == "window" else t
        assert door[name].rot == "XZ"
        assert (*lo, *hi) == pytest.approx((ox + sx0, oy + stand, oz + sy0, ox + sx1, oy + stand + thick, oz + sy1)), name
    covered = sum((r[2] - r[0]) * (r[3] - r[1]) for n, (r, _s) in sheets.items() if n != "window")
    assert covered == pytest.approx((x1 - x0 + 2 * ring) * (y1 - y0 + 2 * ring) - (x1 - x0) * (y1 - y0))  # the strips fill the pane minus the opening
    # the opening is cut through the door, and nothing else is
    rects = [(c["params"]["p0"], c["params"]["p1"]) for c in parts["door"].script["commands"] if c["command"] == "sketch.rectangle.two_point"]
    assert rects == [([x0, y0], [x1, y1])]
    # every screw goes through the door, the pane and exactly one strip, 10 mm in from the strip's edges
    holes = {name: {(round(x, 4), round(y, 4)) for x, y, _d in _circles(parts[door[name].part])} for name in sheets}
    assert len(win["screws"]) == len(holes["window"]) == 4 + 2 * (len(win["strip_h"]) - 2) + 2 * len(win["strip_v"])
    for x, y in win["screws"]:
        assert (round(x, 4), round(y, 4)) in {(round(hx, 4), round(hy, 4)) for hx, hy, _d in _circles(parts["door"])}
        assert (round(x - win["pane"][0], 4), round(y - win["pane"][1], 4)) in holes["window"]
        through = [name for name, ((sx0, sy0, sx1, sy1), _s) in sheets.items() if name != "window" and sx0 + 9.0 < x < sx1 - 9.0 + 1e-6 and sy0 + 9.0 < y < sy1 - 9.0 + 1e-6]
        assert len(through) == 1, (x, y)
        assert (round(x - sheets[through[0]][0][0], 4), round(y - sheets[through[0]][0][1], 4)) in holes[through[0]]


def test_the_window_stays_clear_of_the_frame_behind_the_door(layout):
    """The pane and its strips stand inside the front rails' depth, 2 mm short of every member there: the posts, the mid rail, the top rail and the corner brackets' leaves."""
    parts, assembly = all_parts(layout), Assembly(layout)
    door = {o.name: o for o in assembly.groups["door"]}
    frame = frame_boxes(layout)
    for name in ("window", "strip_bottom", "strip_top", "strip_left", "strip_right"):
        lo, hi = _world(door[name], parts[door[name].part])
        assert layout.y_front - 20.0 - 1e-6 <= lo[1] and hi[1] <= layout.y_front - 10.0, name  # within the depth of the front rails
        for inset in (0.0, 2.0):  # touching nothing; then 2 mm short of it, across and up
            box = (name, (lo[0] + inset - 1e-6, lo[1], lo[2] + inset - 1e-6), (hi[0] - inset + 1e-6, hi[1], hi[2] - inset + 1e-6))
            near = [(a, b, v) for a, b, v in overlaps([box, *frame]) if name in (a, b)]
            assert near == [], (name, near)


def test_the_window_screws_are_on_the_shopping_list(machine):
    _parts, assembly = machine
    win = assembly.L.window()
    bought = {pn: (float(q), note) for pn, _desc, q, note in assembly.virtuals()}
    [pn] = [p for p in bought if p.endswith("-WIN")]
    assert bought[pn][0] == len(win["screws"]) and bought[pn][1].startswith("door window")
    assert pn == f"HWR-M4-{win['screw_length']:g}-WIN"
