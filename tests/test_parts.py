"""The parts and where they go, as data: no CAD kernel needed."""
import json
import math

import pytest

from extlaser.assembly import SUBS, Assembly, rotation
from extlaser.build import machine_id
from extlaser.layout import Spec
from extlaser.parts import all_parts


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
    assert {"beam", "joint_plate_l", "joint_plate_r", "xrail", "idler_l1", "idler_r2", "m2_mirror"} <= {o.name for o in assembly.groups["gantry"]}
    assert {"carrier", "xblock", "clamp_a", "clamp_b", "z_motor", "z_screw", "z_rod", "m3_mirror"} <= {o.name for o in assembly.groups["head"]}
    assert {"carriage", "lens_tube", "nozzle", "z_nut"} == {o.name for o in assembly.groups["lens"]}
    assert {"door_panel", "hinge_leaf_1", "hinge_leaf_2"} == {o.name for o in assembly.groups["door"]}
    assert {"base", "deck", "wall_left", "wall_right", "wall_rear", "lid", "laser_tube", "m1_mirror", "motor_A", "motor_B", "psu_laser", "hinge_frame_1", "hinge_pin_2"} <= {o.name for o in assembly.frame}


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
    assert quantity["PUR-BELT6"] == 2  # one belt per Y station
    assert quantity["HWR-FEET"] == 4
    assert quantity["HWR-M5-10"] == 2 * assembly.L.n_brackets  # two screws per corner bracket


def test_machine_names_follow_the_inputs():
    assert machine_id(Spec(400, 300, 50)) == "lc400x300x50-50w"
    assert machine_id(Spec(900, 600, 80, tube_power=100)) == "lc900x600x80-100w"
