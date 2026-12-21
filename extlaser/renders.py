"""Pictures of a built machine: closed, open, and cut open where the inside matters."""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

from . import cad
from .assembly import SUBS

if TYPE_CHECKING:
    from .build import Machine


def render(m: Machine, width: int = 1600, height: int = 1100) -> list[dict]:
    """Render the standard views into the machine's renders folder; returns one entry per picture."""
    L, out = m.layout, m.folder("renders")
    design = m.design(m.id)
    shots: list[dict] = []

    def shot(name: str, source, note: str, **kwargs) -> None:
        cad.snapshot(source, out / f"{name}.png", width=width, height=height, **kwargs)
        shots.append({"name": name, "file": f"renders/{name}.png", "note": note, **{k: v for k, v in kwargs.items() if k in ("view", "section")}})

    shot("iso", design, "shut", view="iso")
    shot("front", design, "shut, front", view="front")
    # A display model for looking inside: the same assembly without its lid.
    script = m.folder("scripts") / "display.json"
    shown = m.assembly_script(omit=("lid",))  # a picture only: it writes no bill of materials
    shown["commands"] = [c for c in shown["commands"] if c["command"] not in ("assembly.bom", "assembly.mass_properties", "inspect.free_occurrences")]
    script.write_text(json.dumps(shown))
    display = m.folder("designs") / "display.design.json"
    cad.run_script(script, label="display", save=display, inp=None)
    try:
        shot("top_open", display, "lid off, from above: the chamber", view="top")
        opened = m.folder("designs") / "display_open.design.json"
        drive = m.folder("scripts") / "display_open.json"
        drive.write_text(json.dumps({"title": "display_open", "commands": [{"command": "joint.drive", "params": {"joint": "door", "value": 90.0}}]}))
        cad.run_script(drive, label="display_open", inp=display, save=opened)
        try:
            shot("open", opened, "lid off, door down", view="iso")
        finally:
            opened.unlink()
    finally:
        display.unlink()
    shot("cutaway_front", design, "cut just behind the front wall: the electronics bay under the deck", view="iso", section=f"y={L.y_front + 60.0:.1f},flip")
    shot("cutaway_side", design, "cut through the head at rest, seen from the right", view="right", section=f"x={20.0:.1f}")
    shot("beam_path", design, "cut at beam height, from above: tube, mirrors and lens", view="top", section=f"z={L.z_beam - 6.0:.1f}")
    for name, pn, _desc in SUBS[:2]:
        shot(f"sub_{name}", m.design(f"sub_{name}"), f"{pn}: as it travels", view="iso")
    return shots
