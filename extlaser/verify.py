"""Checks on the built assembly: does each axis travel its full range, and does anything hit anything on the way.

The CAD kernel answers each check using the modelled solids:

* travel: driven to each end, does a moving group move exactly as far as the
  joint says, and no further (no contact stopping it short)?
* sweep: driven through its whole range in small steps, does a moving group
  ever overlap anything (`inspect.sweep_clearance`)?
* poses: at the corners of the work envelope and with the door open, does any
  pair of parts overlap (`inspect.interference`)?
* support: is every body fastened to the machine?  Parts that never overlap
  can still float: a motor 2 mm above its tower passes the other checks.
  `inspect.clearance` lists every pair of bodies nearer than a washer, and
  a body joined to nothing by that list hangs in the air.
* flexible clearance: are the modelled ends seated and clear of rigid parts at home?
* flexible pairs: are all flexible bodies separated at home?
* chain travel: do both chains clear rigid bounds and flexible solids through overtravel?
"""
from __future__ import annotations

import json
from itertools import combinations
from pathlib import Path
from typing import TYPE_CHECKING

from . import cad
from .assembly import SUBS
from .chain_verify import chain_travel, obstacles
from .layout import HOME_ROOM_MM, LEVER_TRAVEL_MM
from .parts import kw12_switch

if TYPE_CHECKING:
    from .build import Machine

# The axis each moving group travels along (x, y, z of the world frame).
AXIS = {"Y": 1, "X": 0, "Z": 2}
GROUP = {"Y": "gantry", "X": "head", "Z": "lens", "door": "door"}

# How finely each joint is swept: a distance in mm, an angle in degrees.
STEP = {"Y": 10.0, "X": 10.0, "Z": 5.0, "door": 5.0}

# Two bodies this close, or nearer, are taken to be fastened together.  Nothing
# that joins two modelled bodies is thicker than the washer under an idler.
CONTACT_MM = 0.6
FLEXIBLE_CLEARANCE_MM = 3.0
PAIR_CLEARANCE_MM = 0.5
OPTICAL_CLEARANCE_MM = 10.0
END_PROBE_RADIUS_MM = 0.02
BEAM_PROBE_DIAMETER_MM = 0.02  # The kernel rejects thinner cylinders on long beam segments.
CAD_TOLERANCE_MM = 1e-6
ROOM_SEARCH_MM = 60.0
HOME_STRIKERS = {
    "X": [("clamp_w", "limit_x")], "Y": [("joint_plate_l", "limit_y"), ("joint_plate_r", "limit_yr")],
    "Z": [("carriage", "limit_z")],
}


def placements(machine: Machine, *, include_flexible: bool = False) -> dict[str, str]:
    """The kernel's body name for each placement: a part's own name for its first placement, then "name (k)".

    Bodies are numbered in the order the assembly places them: the frame first, then each moving group.
    """
    asm = machine.assembly
    out: dict[str, str] = {}
    seen: dict[str, int] = {}
    omit = () if include_flexible else asm.flexible_routes()
    for occ in [*asm.frame, *(o for name, *_ in SUBS for o in asm.groups[name])]:
        if occ.name in omit:
            continue
        k = seen[occ.part] = seen.get(occ.part, 0) + 1
        out[occ.part if k == 1 else f"{occ.part} ({k})"] = occ.name
    return out


def _components(result: dict) -> list[list[str]]:
    """Groups of bodies joined to each other by the clearance result's pairs, largest first."""
    parent = {name: name for name in result["nearest"]}

    def find(name: str) -> str:
        while parent[name] != name:
            parent[name] = parent[parent[name]]  # halve the path
            name = parent[name]
        return name
    for pair in result["near"] + result["overlaps"]:
        a, b = find(pair["a"]), find(pair["b"])
        if a != b:
            parent[a] = b
    groups: dict[str, list[str]] = {}
    for name in parent:
        groups.setdefault(find(name), []).append(name)
    return sorted(groups.values(), key=len, reverse=True)


def poses(L) -> list[tuple[str, dict[str, float]]]:
    """(name, joint values) for the corners of the work envelope and the open door."""
    hx, hy = L.X / 2, L.Y / 2
    return [
        ("home", {}),
        ("x_right", {"X": hx}),
        ("x_left", {"X": -hx}),
        ("y_rear", {"Y": hy}),
        ("y_front", {"Y": -hy}),
        ("z_top", {"Z": L.Z}),
        ("corner_right_rear", {"X": hx, "Y": hy}),
        ("corner_left_rear", {"X": -hx, "Y": hy}),
        ("corner_right_front", {"X": hx, "Y": -hy}),
        ("corner_left_front", {"X": -hx, "Y": -hy}),
        ("corner_right_front_z", {"X": hx, "Y": -hy, "Z": L.Z}),
        ("corner_left_rear_z", {"X": -hx, "Y": hy, "Z": L.Z}),
        ("door_open", {"door": 90.0}),
        ("door_half", {"door": 45.0}),
    ]


def ranges(L) -> dict[str, tuple[float, float]]:
    return {"Y": (-L.Y / 2, L.Y / 2), "X": (-L.X / 2, L.X / 2), "Z": (0.0, L.Z), "door": (0.0, 95.0)}


def _group_box(result: dict) -> list:
    lo = [min(b["bbox"]["min"][i] for b in result["bodies"]) for i in range(3)]
    hi = [max(b["bbox"]["max"][i] for b in result["bodies"]) for i in range(3)]
    return [round(v, 3) for v in lo + hi]


def _pose_script(name: str, values: dict, budget_s: int) -> dict:
    commands = [{"command": "joint.drive", "params": {"joint": joint, "value": value}} for joint, value in values.items()]
    commands += [{"command": "occurrence.properties", "params": {"occurrence": group}} for group in ("gantry", "head", "lens", "door")]
    commands.append({"command": "inspect.interference", "params": {"skip_within": "occurrence", "budget_s": budget_s}})
    return {"title": f"pose_{name}", "commands": commands}


def _room_assembly(script: dict) -> dict:
    """Split each free lever from its housing so only the intentional roller pair can be ignored."""
    commands = []
    for command in script["commands"]:
        params = command["params"]
        if command["command"] != "component.insert_design":
            commands.append(command)
            continue
        path = Path(params["path"])
        if path.name == "kw12_switch.design.json":
            lever = f"{params['name']}_lever"
            commands.extend([
                {**command, "params": {**params, "path": str(path.with_name("kw12_housing.design.json"))}},
                {**command, "params": {**params, "name": lever, "path": str(path.with_name("kw12_lever.design.json"))}},
                {"command": "occurrence.ground", "params": {"occurrence": lever}},
            ])
        elif path.name == "sub_head.design.json":
            commands.append({**command, "params": {**params, "path": str(path.with_name("sub_head_room.design.json"))}})
        else:
            commands.append(command)
    return {**script, "commands": commands}


def _flexible_result(nearest: dict | None, ends: list[dict], complete: bool) -> dict:
    """Apply the clearance and seating criteria to one route's measurements."""
    for end in ends:
        end["seated"] = (end["gap_mm"] is not None and end["gap_mm"] <= CONTACT_MM + CAD_TOLERANCE_MM
                         and end["probe_on_end"])
    ok = (complete and nearest is not None
          and nearest["distance_mm"] >= FLEXIBLE_CLEARANCE_MM - CAD_TOLERANCE_MM
          and all(end["seated"] for end in ends))
    if nearest is not None:
        nearest = {**nearest, "distance_mm": round(nearest["distance_mm"], 6)}
    for end in ends:
        if end["gap_mm"] is not None:
            end["gap_mm"] = round(end["gap_mm"], 6)
    return {"ok": ok, "complete": complete, "nearest": nearest, "ends": ends}


def flexible_clearance(machine: Machine, design: Path | None = None) -> dict:
    """Measure each flexible route against rigid parts in the complete home-pose design.

    A small witness at each end is checked both against the actual route and
    against its seat. This distinguishes the two ends of a Y belt in one
    clamp, or a mid-route contact with a fitting, from an end seated there.
    """
    routes = machine.assembly.flexible_routes()
    bodies = placements(machine, include_flexible=True)
    by_occurrence = {o: b for b, o in bodies.items()}
    rigids = set(by_occurrence) - routes.keys()
    commands = []
    for name, route in routes.items():
        body = by_occurrence[name]
        against = [by_occurrence[o] for o in sorted(rigids - route.attached)]
        commands.append({"command": "inspect.clearance", "params": {"bodies": [body], "against": against, "nearest": 1}})
    pairs = []
    for name, route in routes.items():
        for i, (attachment, point) in enumerate(route.ends):
            probe = f"witness_{name}_{i}"
            commands.append({"command": "solid.sphere", "params": {
                "body_name": probe, "center": point, "radius": END_PROBE_RADIUS_MM,
            }})
            pairs.extend(([probe, by_occurrence[attachment]], [probe, by_occurrence[name]]))
    commands.append({"command": "inspect.clearance", "params": {"pairs": pairs, "nearest": 2}})
    witness_result = len(commands) - 1
    wires = [route.name for route in machine.layout.wire_routes()]
    beam = machine.layout.beam_segments()
    for name, (start, length, axis) in beam.items():
        commands.append({"command": "solid.cylinder", "params": {
            "body_name": name, "base": start, "height": length, "axis": axis, "diameter": BEAM_PROBE_DIAMETER_MM,
        }})
    mirrors = {by_occurrence[f"m{i}_mirror"]: f"m{i}_mirror" for i in range(1, 4)}
    commands.append({"command": "inspect.clearance", "params": {
        "bodies": [by_occurrence[name] for name in wires], "against": [*beam, *mirrors], "nearest": 1,
    }})
    script = machine.folder("scripts") / "flexible_clearance.json"
    script.write_text(json.dumps({"title": "Flexible clearance at home", "commands": commands}))
    results = cad.run_script(script, label="flexible clearance", inp=design or machine.design(machine.id))["results"]
    if len(results) != len(commands):
        raise RuntimeError("flexible clearance: missing CAD results")
    witnesses = results[witness_result]
    measured = {}
    for (name, route), result in zip(routes.items(), results[:len(routes)], strict=True):
        nearest = next(iter(result["nearest"].get(by_occurrence[name], [])), None)
        closest = {"occurrence": bodies[nearest["body"]], "distance_mm": nearest["distance_mm"]} if nearest else None
        complete = not any(r["unchecked_count"] or r["truncated"] for r in (result, witnesses))
        ends = []
        for i, (attachment, _) in enumerate(route.ends):
            neighbors = {n["body"]: n["distance_mm"] for n in witnesses["nearest"].get(f"witness_{name}_{i}", [])}
            gap = neighbors.get(by_occurrence[attachment])
            ends.append({"occurrence": attachment, "gap_mm": None if gap is None else gap + END_PROBE_RADIUS_MM,
                         "probe_on_end": neighbors.get(by_occurrence[name], float("inf")) <= CAD_TOLERANCE_MM})
        measured[name] = _flexible_result(closest, ends, complete)
    optics = results[-1]
    optical_complete = not (optics["unchecked_count"] or optics["truncated"])
    for name in wires:
        entry = measured[name]
        nearest = next(iter(optics["nearest"].get(by_occurrence[name], [])), None)
        entry["optical"] = None if nearest is None else {
            "occurrence": mirrors.get(nearest["body"], nearest["body"]),
            "distance_mm": round(nearest["distance_mm"], 6),
        }
        entry["ok"] &= optical_complete and nearest is not None and nearest["distance_mm"] >= OPTICAL_CLEARANCE_MM - CAD_TOLERANCE_MM
    return {"ok": all(entry["ok"] for entry in measured.values()),
            "required_mm": FLEXIBLE_CLEARANCE_MM, "seat_within_mm": CONTACT_MM,
            "optical_required_mm": OPTICAL_CLEARANCE_MM, "occurrences": measured}


def pair_clearance_result(bodies: dict[str, str], result: dict) -> dict:
    """Check that the kernel supplied a usable measurement for every requested pair."""
    expected = {tuple(sorted(pair)) for pair in combinations(bodies.values(), 2)}
    distances = {}
    overlaps = {}
    unchecked = {}
    for body, neighbors in result["nearest"].items():
        for item in neighbors:
            pair = tuple(sorted((bodies[body], bodies[item["body"]])))
            distances[pair] = item["distance_mm"]
    for row in result["overlaps"]:
        pair = tuple(sorted((bodies[row["a"]], bodies[row["b"]])))
        overlaps[pair] = row["volume_mm3"]
        distances[pair] = 0.
    for row in result["unchecked"]:
        if row["b"] is not None:
            pair = tuple(sorted((bodies[row["a"]], bodies[row["b"]])))
            unchecked[pair] = row["reason"]
    rows = []
    for pair in sorted(expected):
        distance = distances.get(pair)
        complete = distance is not None and pair not in unchecked
        row = {
            "occurrences": list(pair),
            "distance_mm": round(distance, 6) if distance is not None else None,
            "ok": complete and pair not in overlaps and distance >= PAIR_CLEARANCE_MM - CAD_TOLERANCE_MM,
        }
        if pair in overlaps:
            row["overlap_mm3"] = overlaps[pair]
        if not complete:
            row["reason"] = unchecked.get(pair, "missing clearance measurement")
        rows.append(row)
    minimum = min((row for row in rows if row["distance_mm"] is not None),
                  key=lambda row: row["distance_mm"], default=None)
    return {
        "ok": not (result["truncated"] or result["unchecked_count"]) and all(row["ok"] for row in rows),
        "truncated": result["truncated"],
        "unchecked_count": result["unchecked_count"],
        "required_mm": PAIR_CLEARANCE_MM,
        "pair_count": len(expected),
        "minimum": minimum,
        "pairs": rows,
    }


def flexible_placements(machine: Machine) -> dict[str, str]:
    """Map the kernel's body names to all flexible occurrences."""
    routes = machine.assembly.flexible_routes()
    return {body: name for body, name in placements(machine, include_flexible=True).items() if name in routes}


def flexible_pairs(machine: Machine, design: Path | None = None) -> dict:
    """Measure all unordered flexible pairs on the complete home-pose assembly."""
    bodies = flexible_placements(machine)
    script = machine.folder("scripts") / "flexible_pairs.json"
    script.write_text(json.dumps({"title": "Flexible pairs at home", "commands": [{
        "command": "inspect.clearance", "params": {"pairs": list(combinations(bodies, 2)), "nearest": len(bodies) - 1},
    }]}))
    result, = cad.run_script(script, label="flexible pairs", inp=design or machine.design(machine.id))["results"]
    return pair_clearance_result(bodies, result)


def homing_room(machine: Machine, budget_s: int = 300) -> dict:
    """Measure the rigid overtravel limits for the chain envelope check.

    The rigid sweep omits flexible parts. Chain clearance can shorten this
    interval when the combined room is reported by verify().
    """
    scripts = machine.folder("scripts")
    omitted = tuple(machine.assembly.flexible_routes())
    subdesigns = {group: f"sub_{group}_room" for group, *_ in SUBS
                  if group in ("gantry", "head") or any(o.name in omitted for o in machine.assembly.groups[group])}
    temporary = ("kw12_housing", "kw12_lever", *subdesigns.values(), "homing_room")
    design = machine.design("homing_room")

    def run(label, script, *, save=None, inp=None):
        path = scripts / f"{label}.json"
        path.write_text(json.dumps(script))
        return cad.run_script(path, label=label, save=save, inp=inp).get("results", [])

    try:
        for piece in ("housing", "lever"):
            part = kw12_switch(piece)
            run(part.name, part.script, save=machine.design(part.name))
        for group, label in subdesigns.items():
            script = machine.subassembly_script(group, omit=omitted)
            run(label, _room_assembly(script), save=machine.design(label))
        script = machine.assembly_script(omit=omitted, subdesigns=subdesigns, reports=False)
        run("homing_room", _room_assembly(script), save=design)

        static = [o.name for o in machine.assembly.frame if o.name not in omitted]
        static += [f"{name}_lever" for _, name in HOME_STRIKERS["Y"]]
        moving = {"X": ["head", "lens"], "Y": ["gantry", "head", "lens"], "Z": ["lens"]}
        report: dict = {"required_mm": HOME_ROOM_MM, "lever_travel_mm": LEVER_TRAVEL_MM, "search_mm": ROOM_SEARCH_MM}
        for axis, groups in moving.items():
            low, high = ranges(machine.layout)[axis]
            remaining = static + [group for group, *_ in SUBS if group not in groups]
            ends = {}
            for i, (start, direction) in enumerate(((low, -1), (high, 1))):
                home = i == int(axis == "Z")
                side = "home" if home else "far"
                limit = {"joint": axis, "min": low - ROOM_SEARCH_MM - 1, "max": high + ROOM_SEARCH_MM + 1}
                sweep = {"joint": axis, "from": start, "to": start + direction * ROOM_SEARCH_MM,
                         "step": 0.5, "refine": 0.02, "occurrences": groups, "against": remaining, "budget_s": budget_s}
                if home:
                    sweep["exclude_pairs"] = [[striker, f"{switch}_lever"] for striker, switch in HOME_STRIKERS[axis]]
                results = run(f"room_{axis}_{side}", {"commands": [
                    {"command": "joint.limits", "params": limit},
                    {"command": "joint.sweep", "params": sweep},
                ]}, inp=design)
                result = results[-1]
                contact = result["stopped_by"]
                complete = not result["budget_exceeded"] and (contact is None or isinstance(contact, dict))
                stopped = result["stopped_at"]
                room = abs(stopped - start) if stopped is not None else ROOM_SEARCH_MM
                pair = [contact[k]["path"][-1].rsplit(":", 1)[0] for k in ("a_part", "b_part")] if isinstance(contact, dict) else None
                ends[side] = {"room_mm": round(room, 3), "nearest_pair": pair, "at_least": complete and contact is None,
                              "complete": complete, "ok": complete and (not home or room >= HOME_ROOM_MM)}
            report[axis] = ends
        return report
    finally:
        for name in temporary:
            machine.design(name).unlink(missing_ok=True)


def verify(machine: Machine, budget_s: int = 300) -> dict:
    """Check rigid parts and chains through travel, and all flexible pairs at home."""
    omitted = tuple(machine.assembly.flexible_routes())
    subdesigns = {group: f"sub_{group}_checks" for group, occurrences in machine.assembly.groups.items()
                  if any(o.name in omitted for o in occurrences)}
    design = machine.design(f"{machine.id}_checks")
    scripts = machine.folder("scripts")
    try:
        for group, label in subdesigns.items():
            path = scripts / f"{label}.json"
            path.write_text(json.dumps(machine.subassembly_script(group, omit=omitted)))
            cad.run_script(path, label=label, save=machine.design(label))
        path = scripts / "assembly_checks.json"
        path.write_text(json.dumps(machine.assembly_script(omit=omitted, subdesigns=subdesigns, reports=False)))
        cad.run_script(path, label="assembly checks", save=design)
        room = homing_room(machine, budget_s)
        report = _verify(machine, design, budget_s)
        pairs = flexible_pairs(machine)
        travel, room = chain_travel(machine, obstacles(machine, design, placements(machine)), room, pairs,
                                   flexible_placements(machine))
        report["homing_room"] = room
        report["chain_travel"] = travel
        report["flexible_clearance"] = flexible_clearance(machine)
        report["flexible_pairs"] = pairs
        report["ok"] &= all(end["ok"] for axis in AXIS for end in room[axis].values())
        report["ok"] &= all(report[key]["ok"] for key in ("chain_travel", "flexible_clearance", "flexible_pairs"))
        return report
    finally:
        design.unlink(missing_ok=True)
        for label in subdesigns.values():
            machine.design(label).unlink(missing_ok=True)


def _verify(machine: Machine, design: Path, budget_s: int) -> dict:
    L = machine.layout
    scripts = machine.folder("scripts")
    report: dict = {"ok": True, "poses": {}, "sweeps": {}, "support": {},
                    "excluded_from_checks": machine.assembly.excluded_from_checks()}

    def run(script: dict, label: str) -> list:
        path = scripts / f"{label}.json"
        path.write_text(json.dumps(script))
        return cad.run_script(path, label=label, inp=design).get("results", [])

    home_boxes: dict[str, list] = {}
    for name, values in poses(L):
        reached: dict[str, float] = {}
        boxes: dict[str, list] = {}
        count = None
        drives = iter(values)  # the drive results come back in the order the joints were driven
        for r in run(_pose_script(name, values, budget_s), f"pose_{name}"):
            if "joint" in r and "values" in r:
                reached[next(drives)] = r["values"][0]["value"]
                if r.get("stopped_by_contact") or r.get("stopped_by_loop"):
                    report["ok"] = False
            elif "interferences" in r:
                count = r["count"]
                if r.get("budget_exceeded") or r.get("unchecked"):
                    report["ok"] = False
            elif "bodies" in r:
                boxes[r["name"].split(":")[0]] = _group_box(r)  # "gantry:1": the group's own name
        if count is None:
            raise RuntimeError(f"pose {name}: no interference result")
        if count:
            report["ok"] = False
        entry: dict = {"joints": values, "reached": reached, "interferences": count}
        if name == "home":
            home_boxes = boxes
        else:
            for joint, value in values.items():
                if joint in AXIS:
                    a = AXIS[joint]
                    group = GROUP[joint]
                    moved = ((boxes[group][a] + boxes[group][a + 3]) - (home_boxes[group][a] + home_boxes[group][a + 3])) / 2
                    entry.setdefault("travel_mm", {})[joint] = round(moved, 3)
                    if abs(moved - value) > 0.01:
                        report["ok"] = False
        report["poses"][name] = entry

    for joint, (start, end) in ranges(L).items():
        sweep = {"occurrence": GROUP[joint], "joint": joint, "from": start, "to": end, "step": STEP[joint]}
        results = [r for r in run({"title": f"sweep_{joint}", "commands": [{"command": "inspect.sweep_clearance", "params": sweep}]}, f"sweep_{joint}") if "pairs" in r]
        if not results:
            raise RuntimeError(f"sweep {joint}: no result")
        result = results[0]
        contacts = [p for p in result["pairs"] if p.get("first_contact") is not None]
        unchecked = sum(p.get("unchecked_steps", 0) for p in result["pairs"])
        if contacts or unchecked:
            report["ok"] = False
        report["sweeps"][joint] = {
            "from": start, "to": end, "step": STEP[joint], "positions": result.get("steps"), "pairs_measured": len(result["pairs"]),
            "unchecked_steps": unchecked,
            "contacts": [{"a": p["a"], "b": p["b"], "first_contact": p["first_contact"], "at": p["at"]} for p in contacts],
        }
    # Is anything hanging in the air?  The largest group of joined bodies is the machine; every other is loose.
    params = {"clearance": CONTACT_MM, "skip_within": "occurrence", "nearest": 1}
    results = [r for r in run({"title": "support", "commands": [{"command": "inspect.clearance", "params": params}]}, "support") if "near" in r]
    if not results:
        raise RuntimeError("support: no clearance result")
    result = results[0]
    names = placements(machine)
    groups = _components(result)
    floating = sorted(names.get(body, body) for group in groups[1:] for body in group)
    report["support"] = {
        "contact_within_mm": CONTACT_MM, "bodies": result["bodies"], "groups": len(groups),
        "floating": floating, "unchecked": result.get("unchecked_count", len(result.get("unchecked", []))),
    }
    if floating or report["support"]["unchecked"] or result.get("truncated") or result["bodies"] != len(names):
        report["ok"] = False
    return report
