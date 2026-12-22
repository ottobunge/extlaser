"""Pictures of a built machine: shut, open, and cut open where the inside matters.

Every camera is worked out from what the kernel measures of the design it shows, so each picture
holds the whole of its subject, round the middle of the frame, and little else.
"""
from __future__ import annotations

import json
import math
from typing import TYPE_CHECKING

from . import cad
from .assembly import SUBS

if TYPE_CHECKING:
    from .build import Machine

FRONT = (0.0, 0.0)  # yaw, pitch, in radians: from the door side
ABOVE = (0.0, math.radians(80.0))  # from high over the front: the rear wall is at the top of the picture
RIGHT = (-math.pi / 2, 0.0)  # from the right of the machine: the door is at the left of the picture
NEAR_CORNER = (-math.pi / 4, math.radians(30.0))  # from the front right, a little over the lid
LOW_CORNER = (-math.pi / 4, math.radians(18.0))  # from the front right, near level: what stands under the deck shows
FOV = math.radians(24.0)  # of the corner pictures, which are drawn in perspective; the flat ones are measured from
WINDOW_APPEARANCE = "door_window:opacity=0.3,color=#c4c7ca"


def render(m: Machine, width: int = 1600, height: int = 1100) -> list[dict]:
    """Render the standard pictures into the machine's renders folder.

    Returns one entry per picture: its file, what it shows, the camera it was taken from, and how
    much of the frame it fills.
    """
    L, out = m.layout, m.folder("renders")
    design = m.design(m.id)
    shots: list[dict] = []

    def shot(name: str, source, note: str, boxes: list[cad.Box], angle: tuple[float, float], *, section: str | None = None, perspective: bool = False, window: bool = True) -> None:
        cam = cad.camera(cad.kept(boxes, section) if section else boxes, yaw=angle[0], pitch=angle[1], width=width, height=height, fov=FOV if perspective else 0.0)
        # Snapshot's body override uses appearance.assign's colour and opacity for this image only.
        appearances = (WINDOW_APPEARANCE,) if window else ()
        info = cad.snapshot(source, out / f"{name}.png", width=width, height=height, camera=cam, section=section, body_appearances=appearances)
        rounded = {k: (round(v, 6) if isinstance(v, float) else v) for k, v in cam.items()}
        shots.append({"name": name, "file": f"renders/{name}.png", "note": note, **({"section": section} if section else {}), "camera": rounded, "frame": info["frame"]})

    whole = cad.design_boxes(design)
    shot("iso", design, "shut", whole, NEAR_CORNER, perspective=True)
    shot("front", design, "shut, from the front", whole, FRONT)
    # A display model for looking inside: the same assembly without its lid.
    script = m.folder("scripts") / "display.json"
    shown = m.assembly_script(omit=("lid",), reports=False)
    script.write_text(json.dumps(shown))
    display = m.folder("designs") / "display.design.json"
    cad.run_script(script, label="display", save=display, inp=None)
    try:
        shot("top_open", display, "lid off, from above: the chamber", cad.design_boxes(display), ABOVE)
        opened = m.folder("designs") / "display_open.design.json"
        drive = m.folder("scripts") / "display_open.json"
        drive.write_text(json.dumps({"title": "display_open", "commands": [{"command": "joint.drive", "params": {"joint": "door", "value": 90.0}}]}))
        cad.run_script(drive, label="display_open", inp=display, save=opened)
        try:
            shot("open", opened, "lid off, door down", cad.design_boxes(opened), NEAR_CORNER, perspective=True)
        finally:
            opened.unlink()
    finally:
        display.unlink()
    shot("cutaway_front", design, "front wall and door cut away: the chamber, and the bay under the deck", whole, LOW_CORNER, section=f"y={L.y_front + 60.0:.1f},flip", perspective=True)
    shot("cutaway_side", design, "cut through the head at rest, seen from the right", whole, RIGHT, section="x=20.0")
    shot("beam_path", design, "cut at beam height, from above: tube, mirrors, gantry and head", whole, ABOVE, section=f"z={L.z_beam - 6.0:.1f}")
    shot("bay", design, "cut across the top of the bay, from above: the electronics under the deck", whole, ABOVE, section=f"z={L.z_mid:.1f}")
    for name, pn, _desc in SUBS[:2]:
        source = m.design(f"sub_{name}")
        shot(f"sub_{name}", source, f"{pn}: as it travels", cad.design_boxes(source), NEAR_CORNER, perspective=True, window=False)
    return shots
