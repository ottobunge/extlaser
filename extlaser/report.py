"""What a build leaves besides the CAD files: the bill of materials, the cut list and the summary."""
from __future__ import annotations

import json
from collections import OrderedDict
from typing import TYPE_CHECKING

from .assembly import SUBS

if TYPE_CHECKING:
    from .build import Machine

DENSITY = {"PLA/PETG": 1.24, "plywood": 0.65, "aluminium": 2.70, "steel": 7.85}  # g/cm3, for the print and cut estimates


def _grams(m: Machine, part: str) -> float:
    return round(m.part_info[part]["volume_cm3"] * 1.24, 1)  # PLA


def _table(header: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(out)


def bom_markdown(m: Machine) -> str:
    """The bill of materials as Markdown: what to cut, print and buy, then the four subassemblies."""
    L = m.layout
    counts = m.assembly.counts()
    by_kind: dict[str, list] = {"extrusion": [], "panel": [], "printed": [], "purchased": []}
    for name, part in m.parts.items():
        n = counts.get(name, 0)
        if n:
            by_kind[part.kind].append((part.part_number, part, n))
    for rows in by_kind.values():
        rows.sort(key=lambda r: r[0])
    out = [f"# Bill of materials: {m.id}", "", f"Work area {L.X:g} x {L.Y:g} x {L.Z:g} mm, {L.spec.tube_power} W tube.  Envelope {L.Lx_o:g} x {L.Ly_o:g} x {L.standing_height:g} mm.", ""]
    out += ["## Extrusion to cut", ""]
    out.append(_table(["Part number", "Profile", "Length", "Qty", "Total"], [[pn, p.title.split(" x ")[0], f"{float(p.name.split('_')[-1]):g} mm", n, f"{float(p.name.split('_')[-1]) * n / 1000:.2f} m"] for pn, p, n in by_kind["extrusion"]]))
    out += ["", "Which members take which length:", ""]
    out.append(_table(["Member", "Profile", "Length", "In"], [[mem.name, mem.profile, f"{mem.length:g} mm", "gantry" if mem.group == "gantry" else "frame"] for mem in L.members]))
    out += ["", "## Sheet to cut (DXF in `dxf/`)", ""]
    rows = []
    for pn, part, n in by_kind["panel"]:
        info = m.part_info[part.name]
        mass = info["volume_cm3"] * DENSITY["plywood"] if "plywood" in part.material else info["mass_g"]
        rows.append([pn, part.name, " x ".join(f"{v:g}" for v in info["size_mm"][:2]), n, part.material, f"{mass:.0f} g"])
    out.append(_table(["Part number", "Part", "Size", "Qty", "Material", "Mass each"], rows))
    out += ["", "## Parts to print (STL in `stl/`)", ""]
    total = 0.0
    rows = []
    for pn, p, n in by_kind["printed"]:
        g = _grams(m, p.name)
        total += g * n
        rows.append([pn, p.name, p.description, n, f"{g:g} g", f"{g * n:g} g"])
    out.append(_table(["Part number", "Part", "Description", "Qty", "PLA each", "PLA total"], rows))
    out += ["", f"About {total / 1000:.1f} kg of plastic in all.", "", "## Bought in, modelled", ""]
    out.append(_table(["Part number", "Description", "Qty"], [[pn, p.description, n] for pn, p, n in by_kind["purchased"]]))
    out += ["", "## Bought in, not modelled", ""]
    out.append(_table(["Part number", "Description", "Qty", "Note"], [[pn, desc, qty, note] for pn, desc, qty, note in m.assembly.virtuals()]))
    out += ["", "## Subassemblies", ""]
    for name, pn, desc in SUBS:
        out += [f"### {pn}: {desc}", ""]
        out.append(_table(["Placement", "Part", "Part number"], [[o.name, o.part, m.parts[o.part].part_number] for o in m.assembly.groups[name]]))
        out.append("")
    return "\n".join(out) + "\n"


def cut_list_markdown(m: Machine) -> str:
    """The cut list: every bar and sheet with its finished size, and the stock they suggest."""
    L = m.layout
    bars: OrderedDict[tuple[str, float], list[str]] = OrderedDict()
    for mem in L.members:
        bars.setdefault((mem.profile, mem.length), []).append(mem.name)
    out = [f"# Cut list: {m.id}", "", "## Bars", "", _table(["Profile", "Length", "Qty", "Members"], [[profile, f"{length:g} mm", len(names), ", ".join(sorted(names))] for (profile, length), names in sorted(bars.items())])]
    totals = {profile: sum(length * len(names) for (p, length), names in bars.items() if p == profile) / 1000 for profile in ("2020", "2040")}
    out += ["", f"In all {totals['2020']:.2f} m of 2020 and {totals['2040']:.2f} m of 2040 before saw kerf; add about 5 % and buy stock in 1000 mm lengths or one length per bar for the long ones.", ""]
    out += ["## Sheets", ""]
    area = 0.0
    rows = []
    counts = m.assembly.counts()
    for name, part in m.parts.items():
        if part.kind == "panel" and (n := counts.get(name)):
            w, d = m.part_info[name]["size_mm"][:2]
            if "plywood" in part.material:
                area += n * w * d
            rows.append([part.part_number, name, f"{w:g} x {d:g} mm", f"{m.part_info[name]['size_mm'][2]:g} mm", part.material])
    out.append(_table(["Part number", "Part", "Size", "Thickness", "Material"], rows))
    sheets = area / (1220 * 610) * 1.35  # a third lost to kerf and margins
    out += ["", f"The plywood parts come to {area / 1e6:.2f} m2 before nesting: about {sheets:.1f} sheets of 1220 x 610 mm allowing a third for margins and kerf (each DXF carries its own holes and notches).", ""]
    return "\n".join(out) + "\n"


def summary(m: Machine, verification: dict | None, renders: list | None) -> dict:
    """One JSON document describing the machine, its files and how its checks went."""
    L = m.layout
    mass = sum((g.get("mass") or {}).get("mass_kg") or 0.0 for g in m.mass)
    moving = m.group_mass
    return {
        "machine": m.id,
        "spec": m.spec.to_dict(),
        "envelope_mm": [L.Lx_o, L.Ly_o, L.standing_height],
        "clear_inside_mm": [L.Lx_in, L.Ly_in, L.H_in],
        "work_area_mm": [L.X, L.Y, L.Z],
        "bed_height_mm": L.z_bed,
        "beam_height_mm": L.z_beam,
        "belt_length_mm": {"X": L.belt_length, "Y": L.belt_length_y},
        "extrusion_m": {"2020": round(sum(mem.length for mem in L.members if mem.profile == "2020") / 1000, 2), "2040": round(sum(mem.length for mem in L.members if mem.profile == "2040") / 1000, 2)},
        "corner_brackets": L.n_brackets,
        "parts": {name: {"kind": part.kind, "part_number": part.part_number, "description": part.description, "placed": n, "size_mm": m.part_info.get(name, {}).get("size_mm"), "mass_g": m.part_info.get(name, {}).get("mass_g")} for name, part in m.parts.items() for n in [m.assembly.counts().get(name, 0)] if n},
        "not_modelled": [{"part_number": pn, "description": desc, "qty": qty} for pn, desc, qty, _note in m.assembly.virtuals()],
        "mass_kg": {"modelled_total": round(mass, 2), "moving_groups": moving},
        "verification": None if verification is None else {"ok": verification["ok"], "poses": len(verification["poses"]), "sweeps": len(verification["sweeps"]), "bodies": verification["support"]["bodies"], "interferencing_poses": [n for n, e in verification["poses"].items() if e["interferences"]], "sweeps_with_contacts": [j for j, e in verification["sweeps"].items() if e["contacts"]]},
        "excluded_from_checks": {} if verification is None else verification["excluded_from_checks"],
        "renders": renders or [],
        "files": sorted(str(p.relative_to(m.dir)) for p in m.dir.rglob("*") if p.is_file() and p.suffix in (".step", ".stl", ".dxf", ".glb", ".csv", ".design.json") and "pose_" not in p.name),
    }


def write_reports(m: Machine, verification: dict | None = None, renders: list | None = None) -> dict:
    """Write bom.md, cut-list.md, verification.json and summary.json into the machine's reports folder."""
    reports = m.folder("reports")
    (reports / "bom.md").write_text(bom_markdown(m))
    (reports / "cut-list.md").write_text(cut_list_markdown(m))
    data = summary(m, verification, renders)
    (reports / "summary.json").write_text(json.dumps(data, indent=1))
    if verification is not None:
        (reports / "verification.json").write_text(json.dumps(verification, indent=1))
    return {"summary": data}
