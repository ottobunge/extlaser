"""A machine built with solidcraft-cli, and what the CAD kernel says about it.  Marked `cad`: minutes, not seconds."""
import glob
import json
import math
import os
import shutil
import struct
from dataclasses import replace

import pytest

from extlaser import cad
from extlaser.build import Machine
from extlaser.chain_verify import chain_travel, obstacles
from extlaser.dsl import Script
from extlaser.layout import CHAIN, HOME_ROOM_MM, LEVER_TRAVEL_MM, Spec
from extlaser.verify import HOME_STRIKERS, flexible_clearance, flexible_pairs, flexible_placements, placements, ranges

pytestmark = pytest.mark.cad

_CANDIDATES = ("/nix/store/*-solidcraft-*/bin/solidcraft-cli", "/nix/store/*-solidcraft-*/usr/bin/solidcraft-cli")
HAS_CLI = bool(os.environ.get("SOLIDCRAFT_CLI") or shutil.which("solidcraft-cli") or any(glob.glob(p) for p in _CANDIDATES))
needs_cli = pytest.mark.skipif(not HAS_CLI, reason="solidcraft-cli not found: run inside `nix develop`")


def stl_volume(path) -> float:
    """The volume a binary STL encloses, by the divergence theorem over its triangles."""
    data = path.read_bytes()
    count = struct.unpack("<I", data[80:84])[0]
    volume = 0.0
    for i in range(count):
        values = struct.unpack("<12f", data[84 + 50 * i : 84 + 50 * i + 48])
        a, b, c = values[3:6], values[6:9], values[9:12]
        volume += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6
    return abs(volume)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """The smallest machine, built once for this module: its parts, its assembly, its verification."""
    if not HAS_CLI:
        pytest.skip("solidcraft-cli not found: run inside `nix develop`")
    machine = Machine(Spec(150, 150, 20, tube_power=40), tmp_path_factory.mktemp("extlaser"))
    return machine, machine.build(jobs=4, verify=True, renders=False)


@needs_cli
def test_every_part_has_closed_solids_of_the_intended_size(built):
    machine, _ = built
    for name, part in machine.parts.items():
        info = machine.part_info[name]
        assert (machine.dir / "designs" / part.file).exists(), name
        assert (machine.dir / "step" / f"{name}.step").stat().st_size > 500, name
        assert (machine.dir / "stl" / f"{name}.stl").exists() == part.stl, name
        assert (machine.dir / "dxf" / f"{name}.dxf").exists() == part.dxf, name
        assert info["volume_cm3"] > 0
        assert info["bodies"] == 1
        if part.bbox is not None:
            assert all(abs(a - b) < 0.05 for a, b in zip(info["size_mm"], (part.bbox[1][i] - part.bbox[0][i] for i in range(3)), strict=True)), name
        else:
            assert part.flexible, name


@needs_cli
def test_the_y_belt_is_one_band_with_the_web_removed(built):
    machine, _ = built
    L = machine.layout
    length = 2 * L.belt_y_span + 2 * math.pi * L.belt_pitch_r - L.y_clamp_web
    assert machine.part_info["belt_y"]["volume_cm3"] == pytest.approx(length * L.belt_width * L.belt_t / 1000, abs=0.0051)


@needs_cli
def test_printed_parts_mesh_to_the_solid_they_were_modelled_as(built):
    """An STL for printing must enclose the same solid the kernel measured: within a half per cent."""
    machine, _ = built
    printed = 0
    for name, part in machine.parts.items():
        if part.stl and machine.part_info[name]["volume_cm3"] > 0.5:  # a pin or a thin ring is all chord error
            assert stl_volume(machine.dir / "stl" / f"{name}.stl") == pytest.approx(machine.part_info[name]["volume_cm3"] * 1000, rel=0.005), name
            printed += 1
    assert printed >= 15


@needs_cli
def test_assembly_has_four_joints_and_nothing_loose(built):
    machine, summary = built
    assert len(machine.assembly.joints()) == 4
    assert machine.free == []
    assert (machine.dir / "step" / f"{machine.id}.step").stat().st_size > 100_000
    assert summary["summary"]["verification"]["ok"]


@needs_cli
def test_bill_of_materials_counts_what_the_assembly_places(built):
    """SolidCraft's own bill of materials agrees with the generator placement by placement."""
    machine, _ = built
    counted = {}
    for row in machine.bom:
        counted[row["part_number"]] = counted.get(row["part_number"], 0) + float(row["count"])
    for part, count in machine.assembly.counts().items():
        assert counted[machine.parts[part].part_number] == count
    for pn, _desc, qty, _note in machine.assembly.virtuals():
        assert counted[pn] == 1 and float(next(r["quantity"] for r in machine.bom if r["part_number"] == pn)) == float(qty)


@needs_cli
def test_every_axis_reaches_its_ends_and_nothing_touches_on_the_way(built):
    machine, summary = built
    report = summary["summary"]["verification"]
    assert report["poses"] == 14 and report["sweeps"] == 4
    assert report["interferencing_poses"] == [] and report["sweeps_with_contacts"] == []
    detail = json.loads((machine.folder("reports") / "verification.json").read_text())
    assert detail["excluded_from_checks"] == machine.assembly.excluded_from_checks()
    assert summary["summary"]["excluded_from_checks"] == detail["excluded_from_checks"]
    assert detail["support"]["floating"] == []
    assert detail["support"]["bodies"] == sum(machine.assembly.counts().values()) - len(detail["excluded_from_checks"])
    homing = detail["homing_room"]
    assert homing["required_mm"] == HOME_ROOM_MM and homing["lever_travel_mm"] == LEVER_TRAVEL_MM
    for axis in "XYZ":
        assert homing[axis]["home"]["room_mm"] >= HOME_ROOM_MM
        assert all(end["complete"] and end["ok"] for end in homing[axis].values())
    assert homing["Z"]["home"]["nearest_pair"] == ["z_nut", "z_coupler"]
    assert homing["Z"]["far"]["room_mm"] == pytest.approx(3, abs=0.03)
    assert machine.assembly.counts()["kw12_switch"] == 4
    assert all(machine.assembly.counts()[name] == 1 for name in ("limit_bracket_y", "limit_bracket_yr"))
    travel = {(name, joint): value for name, entry in detail["poses"].items() for joint, value in entry.get("travel_mm", {}).items()}
    L = machine.layout
    assert travel[("x_right", "X")] == pytest.approx(L.X / 2) and travel[("x_left", "X")] == pytest.approx(-L.X / 2)
    assert travel[("y_rear", "Y")] == pytest.approx(L.Y / 2) and travel[("y_front", "Y")] == pytest.approx(-L.Y / 2)
    assert travel[("z_top", "Z")] == pytest.approx(L.Z)


@needs_cli
def test_flexible_routes_seat_and_clear_the_rigid_parts(built):
    machine, _ = built
    detail = json.loads((machine.folder("reports") / "verification.json").read_text())
    flexible = detail["flexible_clearance"]
    assert flexible["ok"]
    assert set(flexible["occurrences"]) == set(detail["excluded_from_checks"])
    for name, result in flexible["occurrences"].items():
        assert result["nearest"]["distance_mm"] >= flexible["required_mm"] - 1e-6, name
        assert all(end["seated"] for end in result["ends"]), name
        if name.startswith("wire_"):
            assert result["optical"]["distance_mm"] >= flexible["optical_required_mm"], name
    for route in machine.layout.service_routes():
        outer = route.diameter / 2
        inner = outer - route.wall if route.wall else 0
        volume = route.length * math.pi * (outer**2 - inner**2) / 1000
        assert machine.part_info[route.name]["volume_cm3"] == pytest.approx(volume, abs=0.01, rel=0.002), route.name


@needs_cli
def test_flexible_clearance_fails_when_a_hose_is_misplaced(built, monkeypatch):
    machine, _ = built
    frame = [replace(o, translate=(0, 0, -25)) if o.name == "water_west" else o for o in machine.assembly.frame]
    monkeypatch.setattr(machine.assembly, "frame", frame)
    script = machine.folder("scripts") / "misplaced_hose.json"
    d = machine.design("misplaced_hose")
    script.write_text(json.dumps(machine.assembly_script(reports=False)))
    cad.run_script(script, label="misplaced hose", save=d)
    report = flexible_clearance(machine, d)
    assert not report["ok"]
    result = report["occurrences"]["water_west"]
    assert not result["ok"] and not any(end["seated"] for end in result["ends"])


@needs_cli
def test_home_rollers_and_interlock_have_their_nominal_clearances(built):
    machine, _ = built
    L = machine.layout
    script = machine.folder("scripts") / "switch_clearances.json"
    commands = []
    bodies = {occurrence: body for body, occurrence in placements(machine, include_flexible=True).items()}
    home_tests = [(axis, value, bodies[switch], bodies[striker])
                  for axis, pairs in HOME_STRIKERS.items()
                  for striker, switch in pairs
                  for value in (ranges(L)[axis][int(axis == "Z")], 0)]
    for joint, position, a, b in (*home_tests,
        ("door", 0, "az15_body", "az15_key"),
        ("door", 0, "interlock_frame_bracket", "az15_key"),
        ("door", 1, "az15_body", "az15_key"),
        ("door", 2, "az15_body", "az15_key"),
    ):
        commands.append({"command": "joint.drive", "params": {"joint": joint, "value": position}})
        commands.append({"command": "inspect.clearance", "params": {"pairs": [[a, b]], "nearest": 1}})
    script.write_text(json.dumps({"commands": commands}))
    results = cad.run_script(script, label="switch clearances", inp=machine.design(machine.id))["results"]
    distances = []
    for result in results[1::2]:
        assert not result["overlaps"] and not result["unchecked"]
        distances.append(next(iter(result["nearest"].values()))[0]["distance_mm"])
    roller_gaps, door_gaps = distances[:len(home_tests)], distances[len(home_tests):]
    assert all(0 <= distance <= 0.02 for distance in roller_gaps[::2])
    assert all(distance > 0.6 for distance in roller_gaps[1::2])
    assert door_gaps[0] == pytest.approx(0.5)
    assert min(door_gaps[1:]) > 0


@needs_cli
def test_reports_are_written(built):
    machine, _ = built
    reports = machine.folder("reports")
    assert (reports / "bom.md").read_text().startswith(f"# Bill of materials: {machine.id}")
    assert (reports / "cut-list.md").read_text().startswith(f"# Cut list: {machine.id}")
    assert (reports / "summary.json").exists() and (reports / "verification.json").exists()


@needs_cli
def test_every_picture_holds_its_whole_subject(built):
    """Each picture's camera comes from what the kernel measures of its design, and what was drawn is read back from the pixels."""
    from extlaser import renders

    machine, _ = built
    shots = renders.render(machine, width=800, height=550)
    assert [shot["name"] for shot in shots] == ["iso", "front", "top_open", "open", "cutaway_front", "cutaway_side", "beam_path", "bay", "sub_gantry", "sub_head"]
    for shot in shots:
        frame = shot["frame"]
        assert frame["touching"] == [] and frame["ink"] > 0, shot["name"]
        assert 0.5 <= max(frame["width"], frame["height"]) <= 0.92, shot["name"]  # as full as asked, and no further
        assert (machine.dir / shot["file"]).stat().st_size > 10_000, shot["name"]
    assert shots[0]["camera"]["fov"] > 0 and shots[1]["camera"]["fov"] == 0  # the corner pictures in perspective, the flat ones measured from
    assert "section" not in shots[0] and shots[5]["section"] == "x=20.0"  # the cut that keeps the left of the machine
    assert shots[7]["section"] == f"z={machine.layout.z_mid:.1f}"  # the bay: cut across the underside of the mid rails, so the deck and all above it are gone
    assert all(shot["camera"]["fov"] == 0 for shot in shots if shot["name"] in ("front", "top_open", "cutaway_side", "beam_path", "bay"))  # measured pictures
    assert not list((machine.dir / "designs").glob("display*.design.json"))  # the models made only for pictures are not kept


@needs_cli
def test_flexible_pair_report_measures_all_pairs(built):
    machine, _ = built
    detail = json.loads((machine.folder("reports") / "verification.json").read_text())
    report = detail["flexible_pairs"]
    assert report["ok"] and report["unchecked_count"] == 0
    assert report["pair_count"] == math.comb(len(detail["excluded_from_checks"]), 2)
    assert len(report["pairs"]) == report["pair_count"]
    assert report["minimum"]["distance_mm"] >= report["required_mm"]


@needs_cli
@pytest.mark.parametrize(("offset", "overlap"), [(-2., False), (-5.5, True)])
def test_chain_clearance_rejects_a_misplaced_wire(built, monkeypatch, offset, overlap):
    machine, _ = built
    frame = [replace(o, translate=(offset, 0., 0.)) if o.name == "wire_limit_y" else o for o in machine.assembly.frame]
    monkeypatch.setattr(machine.assembly, "frame", frame)
    script = machine.folder("scripts") / "misplaced_switch_wire.json"
    d = machine.design("misplaced_switch_wire")
    script.write_text(json.dumps(machine.assembly_script(reports=False)))
    cad.run_script(script, label="misplaced switch wire", save=d)
    pairs = flexible_pairs(machine, d)
    row, = (r for r in pairs["pairs"] if r["occurrences"] == ["chain_y", "wire_limit_y"])
    if overlap:
        assert not pairs["ok"] and not row["ok"] and row["overlap_mm3"] > 0.
    else:
        assert pairs["ok"] and 0.5 <= row["distance_mm"] < 3.
        original = json.loads((machine.folder("reports") / "verification.json").read_text())
        rigid = obstacles(machine, d, placements(machine))
        report, room = chain_travel(machine, rigid, original["homing_room"], pairs, flexible_placements(machine), design=d)
        assert not report["ok"] and room == original["homing_room"]
        entry = report["chains"]["chain_y"]
        assert entry["flexible_complete"] and not entry["ok"]
        assert entry["minimum_flexible"] == {"distance_mm": row["distance_mm"], "occurrence": "wire_limit_y"}


@needs_cli
def test_chain_travel_rejects_wire_clear_at_home(built):
    machine, _ = built
    detail = json.loads((machine.folder("reports") / "verification.json").read_text())
    chain = machine.layout.chains()["y"]
    low, _ = detail["chain_travel"]["chains"]["chain_y"]["own_interval_mm"]
    x, y, z = chain.path_at(low)[1].through
    s = Script("Wire close to the Y chain only at overtravel")
    s.add("body.rename", body="wire_laser_return", name="original_wire_laser_return")
    radius = 2.
    s.cyl("wire_laser_return", (x - CHAIN["width"] / 2 - radius - 2., y, z - 2.), 4., 2 * radius)
    script = machine.folder("scripts") / "wire_close_at_overtravel.json"
    script.write_text(json.dumps(s.as_dict()))
    design = machine.design("wire_close_at_overtravel")
    cad.run_script(script, label=s.title, inp=machine.design(machine.id), save=design)
    pairs = flexible_pairs(machine, design)
    row, = (r for r in pairs["pairs"] if r["occurrences"] == ["chain_y", "wire_laser_return"])
    assert row["distance_mm"] >= detail["chain_travel"]["required_mm"]
    rigid = obstacles(machine, design, placements(machine))
    report, room = chain_travel(machine, rigid, detail["homing_room"], pairs, flexible_placements(machine), design=design)
    entry = report["chains"]["chain_y"]
    assert room == detail["homing_room"]
    assert entry["flexible_complete"] and entry["minimum_flexible"]["distance_mm"] >= report["required_mm"]
    assert entry["minimum_flexible_over_travel"] == {
        "occurrence": "wire_laser_return", "distance_mm": 2., "pose_mm": {"X": 0., "Y": low},
    }
    assert not entry["ok"] and not report["ok"]


@needs_cli
@pytest.mark.parametrize("spec", [(150, 150, 20, 40), (400, 300, 50, 50), (1500, 1500, 80, 50)])
def test_chain_flexible_travel_on_reference_machines(built, spec, tmp_path):
    machine, summary = built
    if spec != (150, 150, 20, 40):
        machine = Machine(Spec(*spec), tmp_path)
        summary = machine.build(renders=False)
    assert summary["summary"]["verification"]["ok"]
    detail = json.loads((machine.folder("reports") / "verification.json").read_text())
    report = detail["chain_travel"]
    assert report["ok"]
    for entry in report["chains"].values():
        assert entry["flexible_complete"]
        span = entry["own_interval_mm"][1] - entry["own_interval_mm"][0]
        assert entry["stations_flexible"] >= 1 + math.ceil(span / 100.)
        for field in ("minimum_flexible", "minimum_flexible_over_travel"):
            assert entry[field]["distance_mm"] >= report["required_mm"]


def _posed_chain(machine, axis, report):
    """Build the same envelope as the home model, posed at the reported minimum."""
    from extlaser.parts import sweep_drag_chain

    chain = machine.layout.chains()[axis]
    name = f"posed_chain_{axis}"
    station = report["minimum"]["pose_mm"]
    s = Script(name)
    for joint in "XY":
        interval = report["own_interval_mm"] if joint.lower() == axis else report["cross_interval_mm"]
        s.add("joint.limits", joint=joint, min=interval[0], max=interval[1])
        s.add("joint.drive", joint=joint, value=station[joint])
    other = "YX"[chain.axis]
    sweep_drag_chain(s, axis, chain.path_at(station[axis.upper()], station[other]), name)
    return s, name


@needs_cli
@pytest.mark.parametrize("axis", ["x", "y"])
def test_chain_clearance_bound_agrees_with_a_posed_kernel_sweep(built, axis):
    machine, _ = built
    detail = json.loads((machine.folder("reports") / "verification.json").read_text())
    report = detail["chain_travel"]
    assert report["ok"]
    entry = report["chains"][f"chain_{axis}"]
    assert entry["flexible_complete"]
    assert entry["minimum_flexible"]["distance_mm"] >= report["required_mm"]
    minimum = entry["minimum_flexible"]
    pair, = (row for row in detail["flexible_pairs"]["pairs"]
             if set(row["occurrences"]) == {f"chain_{axis}", minimum["occurrence"]})
    assert pair["distance_mm"] == minimum["distance_mm"]
    s, name = _posed_chain(machine, axis, entry)
    ignore = {f"chain_{axis}_{end}" for end in ("fixed", "moving")}
    against = [body for body, occurrence in placements(machine, include_flexible=True).items()
               if occurrence not in machine.assembly.flexible_routes().keys() | ignore]
    s.add("inspect.clearance", bodies=[name], against=against, nearest=1)
    script = machine.folder("scripts") / f"{name}.json"
    script.write_text(json.dumps(s.as_dict()))
    r = cad.run_script(script, label=name, inp=machine.design(machine.id))["results"][-1]
    assert not r["unchecked"] and not r["overlaps"]
    exact, = r["nearest"][name]
    gap = entry["minimum"]["distance_mm"]
    assert exact["distance_mm"] >= gap - 1e-6
    assert exact["distance_mm"] - gap < 1.5


@needs_cli
def test_chain_travel_fails_on_kernel_measured_obstacle(built):
    machine, _ = built
    detail = json.loads((machine.folder("reports") / "verification.json").read_text())
    entry = detail["chain_travel"]["chains"]["chain_y"]
    s, name = _posed_chain(machine, "y", entry)
    chain = machine.layout.chains()["y"]
    y = entry["minimum"]["pose_mm"]["Y"]
    start, end = chain.path_at(y)[0].start, chain.path_at(y)[0].end
    s.box("test_obstacle", (start[0] + 11., (start[1] + end[1]) / 2, start[2] - 2.), (6., 6., 4.))
    s.add("inspect.clearance", pairs=[[name, "test_obstacle"]], nearest=1)
    script = machine.folder("scripts") / "blocked_chain.json"
    script.write_text(json.dumps(s.as_dict()))
    design = machine.design("blocked_chain")
    result = cad.run_script(script, label="blocked chain", inp=machine.design(machine.id), save=design)["results"][-1]
    assert result["overlaps"] and not result["unchecked"]
    # This additional obstacle is a grounded rigid block.
    from extlaser.assembly import Occ

    machine.assembly.frame.append(Occ("test_obstacle", "test_obstacle", (0., 0., 0.)))
    try:
        rigid = obstacles(machine, design, {"test_obstacle": "test_obstacle"})
        report, room = chain_travel(machine, rigid, detail["homing_room"], detail["flexible_pairs"],
                                    flexible_placements(machine))
    finally:
        machine.assembly.frame.pop()
    assert not report["ok"] and report["chains"]["chain_y"]["minimum"]["distance_mm"] == 0.
    assert room["Y"]["home"]["limiter"] == "chain_y"
