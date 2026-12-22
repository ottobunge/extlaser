"""Driving solidcraft-cli headlessly.  Standard library only.

The command line contract used here (solidcraft-cli 0.58.0):

  run <script.json> --script-relative --quiet --results --json-out R.json
      [--in D.design.json] [--save D.design.json] [--out X.step] [--out X.stl]...
      replays a command script.  Paths a script names (a DXF it writes, a part it
      links) are read relative to the script's own folder.  On a failed step the
      results document is {results: [...], error: {step, command, error}}.
  eval D.design.json --quiet --json-out E.json
      measures every body: bounding box, volume, mass.
  snapshot D.design.json --out P.png --width W --height H [--view NAME | --camera JSON]
      [--section AX=N[,flip]] [--body NAME:opacity=0.3,color=#rrggbb] [--no-grid] [--no-axes]
      renders one picture.  Its camera is an orbit camera, {target, yaw, pitch, distance, fov},
      in millimetres and radians: the eye sits at
          target + distance * (-sin(yaw) cos(pitch), -cos(yaw) cos(pitch), sin(pitch))
      and looks at the target with Z up on the screen.  fov is the vertical field of view; 0 is
      an orthographic picture 0.8 * distance tall.  A section `x=N` keeps x < N; with ,flip it
      keeps x > N.
"""
from __future__ import annotations

import contextlib
import glob
import itertools
import json
import math
import os
import shutil
import struct
import subprocess
import tempfile
import zlib
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

_CANDIDATES = (
    "/nix/store/*-solidcraft-*/bin/solidcraft-cli",
    "/nix/store/*-solidcraft-*/usr/bin/solidcraft-cli",
)


class CadError(RuntimeError):
    """A SolidCraft run that failed.  `results` is the document `--results` wrote."""

    def __init__(self, label: str, results: Any, stderr: str) -> None:
        self.label = label
        self.results = results
        self.stderr = stderr
        error = results.get("error") if isinstance(results, dict) else None
        if error:
            where = f"step {error.get('step')} ({error.get('command')})"
            detail = error.get("error")
            if not isinstance(detail, str):
                detail = json.dumps(detail, ensure_ascii=False)
            message = f"{label}: {where} failed: {detail}"
        elif results is not None:
            message = f"{label}: solidcraft-cli exited with an error: {stderr.strip()[-800:]}"
        else:  # the kernel did not report a step failure: the message is the tool's own
            message = f"{label}: {stderr.strip()[-800:]}"
        super().__init__(message)


def find_cli() -> str:
    """Locate solidcraft-cli: $SOLIDCRAFT_CLI, then PATH, then the Nix store."""
    env = os.environ.get("SOLIDCRAFT_CLI")
    if env:
        return env
    found = shutil.which("solidcraft-cli")
    if found:
        return found
    hits: list[str] = []
    for pattern in _CANDIDATES:
        hits += glob.glob(pattern)
    if not hits:
        raise RuntimeError("solidcraft-cli not found: run inside `nix develop`, put it on PATH, or set SOLIDCRAFT_CLI to its path")
    return max(hits, key=os.path.getmtime)


def version() -> str:
    proc = subprocess.run([find_cli(), "--version"], capture_output=True, text=True)
    return proc.stdout.strip()


def _invoke(args: Sequence[str]) -> subprocess.CompletedProcess:
    env = {**os.environ, "SOLIDCRAFT_NO_DESKTOP_INTEGRATION": "1"}
    return subprocess.run([find_cli(), *args], capture_output=True, env=env)


def _json_out(args: list[str]) -> tuple[subprocess.CompletedProcess, Any]:
    """Run with --json-out through a temporary file and return (process, parsed document)."""
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as handle:
        name = handle.name
    try:
        proc = _invoke([*args, "--json-out", name])
        doc: Any = None
        try:
            doc = json.loads(Path(name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = None
        return proc, doc
    finally:
        with contextlib.suppress(OSError):
            os.unlink(name)


def run_script(script: Path | str, *, label: str, outs: Iterable[Path | str] = (), save: Path | str | None = None, inp: Path | str | None = None) -> dict:
    """Run a command script file; return the `--results` document, or raise CadError.

    Every path is made absolute except the ones the script itself names.
    """
    script = Path(script).resolve()
    args = ["run", str(script), "--script-relative", "--quiet", "--results"]
    if inp is not None:
        args += ["--in", str(Path(inp).resolve())]
    for out in outs:
        args += ["--out", str(Path(out).resolve())]
    if save is not None:
        args += ["--save", str(Path(save).resolve())]
    proc, results = _json_out(args)
    failed = proc.returncode != 0 or (isinstance(results, dict) and results.get("error"))
    if failed:
        raise CadError(label, results, proc.stderr.decode("utf-8", "replace"))
    if isinstance(results, list):  # a script that produced no --results document
        results = {"results": results}
    return results or {}


def eval_design(design: Path | str) -> dict:
    """Measure a design: {bodies: [{name, bbox: {min, max}, volume_mm3, mass_g, closed, ...}], total: {...}}."""
    proc, doc = _json_out(["eval", str(Path(design).resolve()), "--quiet"])
    if proc.returncode != 0 or not isinstance(doc, dict):
        raise CadError(f"eval {design}", doc, proc.stderr.decode("utf-8", "replace"))
    return doc


# --------------------------------------------------------------------------- reading what was drawn


def _png(path: Path | str) -> tuple[int, int, int, bytes]:
    """The pixels of an 8-bit PNG with at least three channels: (width, height, channels, pixels), rows top to bottom."""
    data = Path(path).read_bytes()
    width = height = channels = 0
    stream = bytearray()
    pos = 8
    while pos + 12 <= len(data):
        size, kind = struct.unpack(">I4s", data[pos : pos + 8])
        body = data[pos + 8 : pos + 8 + size]
        if kind == b"IHDR":
            width, height, depth, colour, _compress, _filter, interlace = struct.unpack(">IIBBBBB", body[:13])
            if depth != 8 or interlace != 0:
                raise ValueError(f"not an 8-bit non-interlaced PNG: depth {depth}, interlace {interlace}")
            channels = {2: 3, 6: 4}.get(colour, 0)
        elif kind == b"IDAT":
            stream += body
        pos += 12 + size
    stride = width * channels
    if not channels or width <= 0 or height <= 0:
        raise ValueError("not a PNG the generator can read")
    raw = zlib.decompress(bytes(stream))
    if len(raw) != (1 + stride) * height:
        raise ValueError("the PNG's pixel data has the wrong length")
    pixels = bytearray(height * stride)
    previous = bytes(stride)
    for y in range(height):
        start = y * (1 + stride)
        line = bytearray(raw[start + 1 : start + 1 + stride])
        bpp = channels
        if (kind := raw[start]) == 1:  # Sub
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif kind == 2:  # Up
            for i, above in enumerate(previous):
                line[i] = (line[i] + above) & 255
        elif kind == 3:  # Average
            for i in range(bpp):
                line[i] = (line[i] + previous[i] // 2) & 255
            for i in range(bpp, stride):
                line[i] = (line[i] + (line[i - bpp] + previous[i]) // 2) & 255
        elif kind == 4:  # Paeth
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = previous[i]
                c = previous[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        elif kind:
            raise ValueError(f"PNG row filter {kind} is not one of the five the format defines")
        pixels[y * stride : (y + 1) * stride] = line
        previous = line
    return width, height, channels, bytes(pixels)


def picture_extent(path: Path | str) -> dict:
    """Where what was drawn sits in a picture, read from its pixels: how much of the picture's width and
    height it spans, what share of the pixels differ from the background, and which edges it runs to.

    The kernel paints the background of every picture as one even gradient from its top row to its
    bottom row; the left end of the first row and of the last row give it.  A pixel that differs
    from that gradient by more than a rounding error was drawn.
    """
    width, height, channels, px = _png(path)
    stride = width * channels
    top = [sum(px[channels * x + i] for x in range(min(4, width))) / min(4, width) for i in range(3)]
    bottom = [sum(px[(height - 1) * stride + channels * x + i] for x in range(min(4, width))) / min(4, width) for i in range(3)]
    xs0, xs1, ys0, ys1, ink = width, -1, height, -1, 0
    for y in range(height):
        r, g, b = (top[i] + (bottom[i] - top[i]) * y / max(height - 1, 1) for i in range(3))
        row = y * stride
        drawn = [x for x in range(width) if abs(px[row + channels * x] - r) + abs(px[row + channels * x + 1] - g) + abs(px[row + channels * x + 2] - b) > 12]
        if drawn:
            ink += len(drawn)
            xs0, xs1, ys0, ys1 = min(xs0, drawn[0]), max(xs1, drawn[-1]), min(ys0, y), max(ys1, y)
    extent = {"width": 0.0, "height": 0.0, "ink": round(ink / (width * height), 4), "touching": []}
    if ink:
        extent |= {
            "width": round((xs1 - xs0 + 1) / width, 4),
            "height": round((ys1 - ys0 + 1) / height, 4),
            "touching": [edge for edge, reached in (("left", xs0 <= 2), ("right", xs1 >= width - 3), ("top", ys0 <= 2), ("bottom", ys1 >= height - 3)) if reached],
        }
    return extent


# --------------------------------------------------------------------------- cameras


Box = tuple[tuple[float, float, float], tuple[float, float, float]]


def design_boxes(design: Path | str) -> list[Box]:
    """One box round every body of a design, as the kernel measures each: ((x0, y0, z0), (x1, y1, z1))."""
    boxes = [(tuple(body["bbox"]["min"]), tuple(body["bbox"]["max"])) for body in eval_design(design)["bodies"] if body.get("bbox")]
    if not boxes:
        raise CadError(f"eval {design}", None, "the design has no body to measure")
    return boxes


def kept(boxes: list[Box], section: str) -> list[Box]:
    """The part of each box a section keeps: `x=N` keeps x < N, `y=N,flip` keeps y > N.  A box it takes
    all of is dropped."""
    axis, _, rest = section.partition("=")
    value, _, modifier = rest.partition(",")
    try:
        at = "xyz".index(axis)
        value = float(value)
    except ValueError:
        modifier = "not a section"
    if modifier not in ("", "flip"):
        raise ValueError(f"not a section of the form x=N or x=N,flip: {section!r}")
    flip = modifier == "flip"
    remainder = []
    for box in boxes:
        lo, hi = list(box[0]), list(box[1])
        if flip:
            if hi[at] <= value:
                continue
            lo[at] = max(lo[at], value)
        else:
            if lo[at] >= value:
                continue
            hi[at] = min(hi[at], value)
        remainder.append(((lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2])))
    return remainder


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def camera(boxes: list[Box], *, yaw: float, pitch: float, width: int, height: int, fill: float = 0.9, fov: float = 0.0) -> dict:
    """An orbit camera, for a picture `width` by `height`, that shows all of `boxes`: the nearest eye, at
    this yaw and pitch, from which every corner of every box lies inside `fill` of the picture's
    half-width and half-height, and the target that makes what is seen sit round the middle.

    yaw and pitch are radians, as the kernel takes them; fov is the vertical field of view in
    radians, 0 for an orthographic picture.  The pitch must be short of straight up or down.
    """
    if not boxes:
        raise ValueError("nothing is left to frame: no box to show")
    target = [(min(box[0][i] for box in boxes) + max(box[1][i] for box in boxes)) / 2 for i in range(3)]
    cy, sy, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
    to_eye = (-sy * cp, -cy * cp, sp)  # unit vector from the target to the eye
    forward = (-to_eye[0], -to_eye[1], -to_eye[2])
    tilt = forward[2]  # Z . forward: the screen's up is Z made square to the line of sight
    up = (-tilt * forward[0], -tilt * forward[1], 1.0 - tilt * forward[2])
    n = math.sqrt(_dot(up, up))
    if n < 1e-09:
        raise ValueError("a camera looking straight up or down has no screen: use a pitch short of 90 degrees")
    up = (up[0] / n, up[1] / n, up[2] / n)
    right = (forward[1] * up[2] - forward[2] * up[1], forward[2] * up[0] - forward[0] * up[2], forward[0] * up[1] - forward[1] * up[0])
    # How far from the picture's centre a corner may lie, across and up, for each unit of its distance from the eye.
    along = fill * math.tan(fov / 2) if fov else 0.4 * fill
    across = along * width / height
    corners = []  # every corner of every box as (across, up, toward the eye) from the target
    for ends in itertools.product((0, 1), repeat=3):
        for box in boxes:
            p = tuple(box[ends[i]][i] - target[i] for i in range(3))
            corners.append((_dot(p, right), _dot(p, up), _dot(p, to_eye) if fov else 0.0))

    def tightest(axis: int, reach: float) -> tuple[float, float]:
        """(offset, distance) for one axis of the picture: the nearest eye, and where along that axis its
        target then lies, for every corner to come within `reach` of the picture's centre."""
        past = max(c[axis] + reach * c[2] for c in corners)
        before = min(c[axis] - reach * c[2] for c in corners)
        return (past + before) / 2, (past - before) / (2 * reach)

    across_offset, across_distance = tightest(0, across)
    up_offset, up_distance = tightest(1, along)
    distance = max(across_distance, up_distance)

    def centred(axis: int, offset: float) -> float:
        """The offset that puts what is seen along this axis round the middle of a picture taken from this far.
        From the nearest eye it already does; from further (the other axis of the picture set the distance)
        the two ends of a subject lie at different depths, and in perspective would sit unevenly."""
        def uneven(at: float) -> float:  # positive while more of the subject lies on the axis's positive side than on its negative
            seen = [(c[axis] - at) / (distance - c[2]) for c in corners]
            return max(seen) + min(seen)

        if not fov or abs(uneven(offset)) < 1e-12:
            return offset
        step = (max(c[axis] for c in corners) - min(c[axis] for c in corners)) * 0.05 + 1e-06
        low = high = offset
        while uneven(low) < 0 or uneven(high) > 0:  # bracket the middle
            step *= 2
            low, high = offset - step, offset + step
        for _ in range(200):
            middle = (low + high) / 2
            if uneven(middle) > 0:
                low = middle
            else:
                high = middle
            if high - low < 1e-09 * distance:
                break
        return (low + high) / 2

    across_offset, up_offset = centred(0, across_offset), centred(1, up_offset)
    at = [target[i] + across_offset * right[i] + up_offset * up[i] for i in range(3)]
    return {"target": [round(c, 3) for c in at], "yaw": yaw, "pitch": pitch, "distance": round(distance, 3), "fov": fov}


def snapshot(design: Path | str, out: Path | str, *, width: int = 1600, height: int = 1100, view: str | None = "iso", camera: dict | None = None, section: str | None = None, body_appearances: Sequence[str] = ()) -> dict:
    """Render one picture of a design and measure what it shows; a picture with nothing in it, or with its
    subject running off an edge, is an error, not a picture."""
    out = Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    args = ["snapshot", str(Path(design).resolve()), "--out", str(out), "--width", str(width), "--height", str(height)]
    if camera is not None:
        args += ["--camera", json.dumps(camera)]
    elif view:
        args += ["--view", view]
    for appearance in body_appearances:
        args += ["--body", appearance]
    proc = _invoke(args + ["--no-grid", "--no-axes"] + (["--section", section] if section else []))
    try:
        extent = picture_extent(out) if proc.returncode == 0 else None
    except (OSError, ValueError, zlib.error) as error:
        extent = None
        reason = getattr(error, "strerror", None) or str(error)
        proc.stderr += f" {out.name}: {reason}".encode()
    if extent is None:
        raise CadError(f"snapshot {design} -> {out.name}", None, proc.stderr.decode("utf-8", "replace"))
    if not extent["ink"]:
        raise CadError(f"snapshot {design} -> {out.name}", None, "the picture is one flat colour: nothing was drawn")
    if extent["touching"]:
        raise CadError(f"snapshot {design} -> {out.name}", None, f"the subject runs off the picture at its {', '.join(extent['touching'])} edge")
    return {"path": str(out), "width": width, "height": height, "bytes": out.stat().st_size, "frame": extent}
