"""Checks on the built assembly: does each axis travel its full range, and does anything hit anything on the way.

Three questions are put to the CAD kernel, each answered with the exact solids:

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
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from . import cad
from .assembly import HOME_BELTS, SUBS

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
BELT_EXCLUSION = "Flexible belt represented by rigid home-pose geometry"


def placements(machine: Machine) -> dict[str, str]:
    """The kernel's body name for each placement: a part's own name for its first placement, then "name (k)".

    Bodies are numbered in the order the assembly places them: the frame first, then each moving group.
    """
    asm = machine.assembly
    out: dict[str, str] = {}
    seen: dict[str, int] = {}
    for occ in [*asm.frame, *(o for name, *_ in SUBS for o in asm.groups[name])]:
        if occ.name in HOME_BELTS:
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


def verify(machine: Machine, budget_s: int = 300) -> dict:
    """Run the checks on the assembly's rigid parts and return what was found."""
    gantry = "sub_gantry_checks"
    design = machine.design(f"{machine.id}_checks")
    scripts = machine.folder("scripts")
    try:
        for label, script, output in (
            (gantry, machine.subassembly_script("gantry", omit=HOME_BELTS), machine.design(gantry)),
            ("assembly_checks", machine.assembly_script(omit=HOME_BELTS, gantry=gantry, reports=False), design),
        ):
            path = scripts / f"{label}.json"
            path.write_text(json.dumps(script))
            cad.run_script(path, label=label, save=output)
        return _verify(machine, design, budget_s)
    finally:
        design.unlink(missing_ok=True)
        machine.design(gantry).unlink(missing_ok=True)


def _verify(machine: Machine, design: Path, budget_s: int) -> dict:
    L = machine.layout
    scripts = machine.folder("scripts")
    report: dict = {"ok": True, "poses": {}, "sweeps": {}, "support": {},
                    "excluded_from_checks": dict.fromkeys(HOME_BELTS, BELT_EXCLUSION)}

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
