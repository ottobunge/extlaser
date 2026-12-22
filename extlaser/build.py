"""Build one machine with solidcraft-cli: every part, the subassemblies, the assembly, and its files."""
from __future__ import annotations

import csv
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import cad
from .assembly import SUBS, Assembly, rotation
from .layout import Layout, Spec
from .parts import Part, all_parts

FOLDERS = ("scripts", "designs", "dxf", "step", "stl", "renders", "reports")
BBOX_TOLERANCE = 0.05  # mm: a modelled part must match its intended bounding box this closely
STL_CHORD = 0.05  # mm: chord tolerance of the STLs written for printing
GLB_CHORD = 0.5  # mm: chord tolerance of the GLB written for viewing


def machine_id(spec: Spec) -> str:
    """The machine's name from its travels and tube: lc400x300x50-50w."""
    return f"lc{spec.x_travel:g}x{spec.y_travel:g}x{spec.z_travel:g}-{spec.tube_power}w"


def _insert(part: str, name: str, translate, rot) -> dict:
    """component.insert_design for a part built in this machine's designs folder, at world coordinates.

    Each placement is its own component with its own name (not `reuse`, which
    leaves the placement unnamed and so impossible to ground or to refer to).
    Scripts live in `scripts/` and name files relative to their own folder.
    """
    params = {"path": f"../designs/{part}.design.json", "name": name, "translate": [round(v, 4) for v in translate]}
    axis, angle = rotation(rot)
    if angle:
        params.update(axis=[round(v, 6) for v in axis], angle=angle)
    return {"command": "component.insert_design", "params": params}


def _ground(name: str) -> dict:
    return {"command": "occurrence.ground", "params": {"occurrence": name}}


class Machine:
    """One machine: its layout, its parts, where everything goes, and the files built from them."""

    def __init__(self, spec: Spec, out: Path | str) -> None:
        self.spec = spec.resolved()
        self.id = machine_id(self.spec)
        self.layout: Layout = Layout(self.spec)
        self.assembly = Assembly(self.layout)
        self.parts: dict[str, Part] = all_parts(self.layout)
        placed = [*self.assembly.frame, *(occ for group in self.assembly.groups.values() for occ in group)]
        flexible = {occ.name for occ in placed if self.parts[occ.part].flexible}
        rigid = {occ.name for occ in placed} - flexible
        routes = self.assembly.flexible_routes()
        if routes.keys() != flexible or any(not route.attached <= rigid for route in routes.values()):
            raise ValueError("the flexible route registry must name all flexible occurrences and their rigid attachments")
        self.dir = Path(out).resolve() / self.id
        self.part_info: dict[str, dict] = {}
        self.bom: list[dict] = []
        self.mass: list[dict] = []
        self.group_mass: dict[str, float] = {}  # each moving group's mass in kg
        self.free: list = []

    # ------------------------------------------------------------------ paths
    def _prepare_output(self) -> None:
        """Start with an empty machine folder, without following a link in its place."""
        if self.dir.is_symlink():
            self.dir.unlink()
        elif self.dir.exists():
            shutil.rmtree(self.dir)
        self.dir.mkdir(parents=True)

    def folder(self, name: str) -> Path:
        path = self.dir / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def design(self, name: str) -> Path:
        return self.folder("designs") / f"{name}.design.json"

    def file(self, folder: str, name: str, ext: str) -> Path:
        return self.folder(folder) / f"{name}.{ext}"

    # ------------------------------------------------------------------ parts
    def _build_part(self, part: Part) -> None:
        script = self.folder("scripts") / f"{part.name}.json"
        commands = list(part.script["commands"])
        if part.stl:  # a 0.05 mm chord is finer than any printer: a tenth of the default file's size
            commands.append({"command": "file.export", "params": {"path": f"../stl/{part.name}.stl", "format": "stl", "chord": STL_CHORD}})
        script.write_text(json.dumps({**part.script, "commands": commands}))
        outs = [self.file("step", part.name, "step")]
        design = self.design(part.name)
        cad.run_script(script, label=part.name, outs=outs, save=design)
        bodies = cad.eval_design(design)["bodies"]
        if len(bodies) != 1:
            raise RuntimeError(f"{part.name}: modelled as {len(bodies)} bodies, expected one solid")
        body = bodies[0]
        lo, hi = body["bbox"]["min"], body["bbox"]["max"]
        size = [round(b - a, 3) for a, b in zip(lo, hi, strict=True)]
        if part.bbox:
            drift = max(abs(a - b) for a, b in zip(lo + hi, part.bbox[0] + part.bbox[1], strict=True))
            if drift > BBOX_TOLERANCE:
                raise RuntimeError(f"{part.name}: bounding box off by {drift:.3f} mm from {part.bbox}")
        if not body.get("closed", True) or body["volume_mm3"] <= 0:
            raise RuntimeError(f"{part.name}: expected a closed solid with positive volume")
        if part.dxf and not (self.dir / "dxf" / f"{part.name}.dxf").exists():
            raise RuntimeError(f"{part.name}: no DXF was written")
        self.part_info[part.name] = {
            "size_mm": size, "bodies": len(bodies),
            "volume_cm3": round(body["volume_mm3"] / 1000, 2),
            "mass_g": round(body.get("mass_g", 0.0), 1),
        }

    def build_parts(self, jobs: int = 4) -> None:
        for name in FOLDERS:
            self.folder(name)
        parts = list(self.parts.values())
        with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
            list(pool.map(self._build_part, parts))

    # ------------------------------------------------------------------ subassemblies and the assembly
    def subassembly_script(self, name: str, omit: tuple[str, ...] = ()) -> dict:
        commands = []
        for occ in self.assembly.groups[name]:
            if occ.name in omit:
                continue
            commands.append(_insert(occ.part, occ.name, occ.translate, occ.rot))
            commands.append(_ground(occ.name))
        return {"title": f"sub_{name}", "commands": commands}

    def assembly_script(self, omit: tuple[str, ...] = (), *, subdesigns: dict[str, str] | None = None, reports: bool = True) -> dict:
        """Assemble from saved parts and groups, optionally omitting frame occurrences."""
        cmds = []
        subdesigns = subdesigns or {}
        for occ in self.assembly.frame:
            if occ.name in omit:
                continue
            cmds.append(_insert(occ.part, occ.name, occ.translate, occ.rot))
            cmds.append(_ground(occ.name))
        for name, pn, desc in SUBS:
            source = subdesigns.get(name, f"sub_{name}")
            cmds.append({"command": "component.insert_design", "params": {"path": f"../designs/{source}.design.json", "name": name, "structure": True}})
            cmds.append({"command": "component.metadata.set", "params": {"component": name, "part_number": pn, "description": desc}})
        for j in self.assembly.joints():
            frame = {"point": list(j["point"]), "z": list(j["z"]), "x": list(j["x"])}
            cmds.append({"command": "joint.create", "params": {"type": j["type"], "name": j["name"], "flip": True, "a": {"occurrence": j["a"], **frame}, "b": {"occurrence": j["b"], **frame}, "limits": j["limits"]}})
        if not reports:
            return {"title": self.id, "commands": cmds}
        for pn, desc, qty, _note in self.assembly.virtuals():
            cmds.append({"command": "component.create", "params": {"name": pn, "virtual": True, "bom_quantity": qty, "activate": False}})
            cmds.append({"command": "component.metadata.set", "params": {"component": pn, "part_number": pn, "description": desc, "bom_type": "purchased"}})
        cmds.append({"command": "assembly.bom", "params": {"levels": "flat", "path": "../bom.csv", "format": "csv"}})
        cmds.append({"command": "assembly.mass_properties", "params": {}})
        for name, _pn, _desc in SUBS:  # what each moving group weighs
            cmds.append({"command": "occurrence.properties", "params": {"occurrence": name}})
        cmds.append({"command": "inspect.free_occurrences", "params": {}})
        return {"title": self.id, "commands": cmds}

    def build_assembly(self) -> None:
        for name, _pn, _desc in SUBS:
            script = self.folder("scripts") / f"sub_{name}.json"
            script.write_text(json.dumps(self.subassembly_script(name)))
            cad.run_script(script, label=f"sub_{name}", save=self.design(f"sub_{name}"), outs=[self.file("step", f"sub_{name}", "step")])
        script = self.folder("scripts") / f"{self.id}.json"
        script.write_text(json.dumps(self.assembly_script()))
        results = cad.run_script(
            script, label=self.id, save=self.design(self.id),
            outs=[self.file("step", self.id, "step")],
        )
        glb = self.folder("scripts") / f"{self.id}_glb.json"
        glb.write_text(json.dumps({"title": f"{self.id} glb", "commands": [{"command": "file.export", "params": {"path": f"../renders/{self.id}.glb", "format": "glb", "chord": GLB_CHORD}}]}))
        cad.run_script(glb, label=f"{self.id} glb", inp=self.design(self.id))
        self._read_results(results)
        self._read_bom()

    def _read_results(self, results: dict) -> None:
        for r in results.get("results", []):
            if not isinstance(r, dict):
                continue
            if "conflicts" in r and (r["conflicts"] or r.get("errors")):
                raise RuntimeError(f"joint {r.get('name')} conflicts: {r['conflicts']} {r.get('errors')}")
            if "groups" in r and "fixed" in r.get("groups", [{}])[0]:
                self.mass = r["groups"]
            if "total" in r and "name" in r:  # occurrence.properties: a moving group
                self.group_mass[r["name"].split(":")[0]] = round(r["total"]["mass_g"] / 1000, 3)
            if "free" in r or "unconstrained" in r:
                self.free = r.get("free", r.get("unconstrained"))
        if not any("joint" in r for r in results.get("results", []) if isinstance(r, dict)):
            raise RuntimeError("no joint was created")

    def _read_bom(self) -> None:
        """Read the bill of materials SolidCraft wrote, and check it against the generator's own counts."""
        with (self.dir / "bom.csv").open(newline="") as handle:
            self.bom = list(csv.DictReader(handle))
        counted: dict[str, float] = {}
        for row in self.bom:
            counted[row["part_number"]] = counted.get(row["part_number"], 0) + float(row["count"])
        for part, count in self.assembly.counts().items():
            pn = self.parts[part].part_number
            if counted.get(pn, 0) != count:
                raise RuntimeError(f"bill of materials lists {counted.get(pn, 0)} of {pn}, the assembly places {count}")
        # what is bought but not modelled: one placement, carrying its quantity in the last column
        quantity = {row["part_number"]: float(row["quantity"]) for row in self.bom if row["quantity"]}
        for pn, _desc, qty, _note in self.assembly.virtuals():
            if quantity.get(pn) != float(qty):
                raise RuntimeError(f"bill of materials lists {quantity.get(pn)} of {pn}, expected {qty}")

    # ------------------------------------------------------------------ the whole build
    def build(self, *, jobs: int = 4, verify: bool = True, renders: bool = True) -> dict:
        from .report import (
            write_reports,  # imported here: report imports build for machine_id
        )
        from .verify import failure_messages
        from .verify import verify as verify_machine

        self._prepare_output()
        self.build_parts(jobs)
        self.build_assembly()
        summary: dict = {"machine": self.id, "cad": cad.version()}
        verification = verify_machine(self) if verify else None
        shots = None
        if renders:
            from .renders import render
            shots = render(self)
        summary.update(write_reports(self, verification, shots))
        if verification is not None and not verification["ok"]:
            summary["verification_failures"] = failure_messages(verification)
        return summary
