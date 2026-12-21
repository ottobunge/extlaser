"""Axis-aligned boxes for the static frame, so its fit can be checked without a CAD kernel.

Every box is (name, min corner, max corner) in world coordinates.  The boxes
approximate each part by what it certainly occupies: an extrusion by its
square, a corner bracket by its two leaves, the deck by the stock around its
bed opening.  Two boxes that overlap by more than a sliver are a design fault
the CAD kernel's exact check would also report, only minutes later.
"""
from __future__ import annotations

from .layout import Layout

SLIVER = 0.01  # mm3: less overlap than this is two faces meant to touch


def _box(name: str, corners) -> tuple[str, tuple, tuple]:
    return (name, tuple(round(min(p[i] for p in corners), 4) for i in range(3)), tuple(round(max(p[i] for p in corners), 4) for i in range(3)))


def _offset(centre, half, rot: str) -> tuple[tuple, tuple]:
    """The corners of a bar of given half-length and half-section, placed as the assembly places it."""
    hl, hs, hh = half
    size = {"X": (hl, hs, hh), "Y": (hs, hl, hh), "Z": (hs, hh, hl), "edgeX": (hl, hs, 2 * hh), "edgeY": (hs, hl, 2 * hh)}[rot]
    return tuple(c - s for c, s in zip(centre, size, strict=True)), tuple(c + s for c, s in zip(centre, size, strict=True))


def _leaf(name: str, corner, u, v, w, along_u: float, along_v: float) -> tuple[str, tuple, tuple]:
    """A corner bracket's leaf: `along_u` by `along_v` on the ground, 20 tall along w."""
    return _box(name, [tuple(corner[i] + a * u[i] + b * v[i] + c * w[i] for i in range(3)) for a in (0.0, along_u) for b in (0.0, along_v) for c in (0.0, 20.0)])


def frame_boxes(L: Layout, with_moving: bool = False) -> list[tuple[str, tuple, tuple]]:
    boxes: list[tuple[str, tuple, tuple]] = []
    for m in L.members:
        if m.group != "frame" and not with_moving:
            continue
        lo, hi = _offset(m.centre, (m.length / 2, 10.0, 10.0), m.rot)
        boxes.append(_box(m.name, (lo, hi)))
    for b in L.brackets:  # the leaves: 20 x 4 x 20 each, lying on the two faces of the corner
        boxes += [_leaf(b.name, b.corner, b.u, b.v, b.w, 20.0, 4.0), _leaf(b.name, b.corner, b.u, b.v, b.w, 4.0, 20.0)]
    Li, Lo, H, t = L.Lx_in, L.Lx_o, L.H, L.panel_t
    yf, yr = L.y_front, L.y_rear
    boxes.append(_box("base", ((-(Li / 2 + 6), yf - 6, L.z_base), (Li / 2 + 6, yr + 6, L.z_base + t))))
    cx, cy = L.X / 2 + 4.0, L.Y / 2 + 38.0  # the deck: four strips around the bed opening
    z0, z1 = L.z_deck - t, L.z_deck
    for name, lo, hi in (
        ("deck_w", (-(Li / 2 + 6), yf - 6, z0), (-cx, yr + 6, z1)),
        ("deck_e", (cx, yf - 6, z0), (Li / 2 + 6, yr + 6, z1)),
        ("deck_s", (-cx, yf - 6, z0), (cx, -cy, z1)),
        ("deck_n", (-cx, cy, z0), (cx, yr + 6, z1)),
        ("wall_left", (-Lo / 2 - t, yf - 18, 0), (-Lo / 2, yr + 18, H)),
        ("wall_right", (Lo / 2, yf - 18, 0), (Lo / 2 + t, yr + 18, H)),
        ("wall_rear", (-Lo / 2, yr + 20, 0), (Lo / 2, yr + 20 + t, H)),
        ("lid", (-Lo / 2, yf - 20, H), (Lo / 2, yr + 20, H + 3.0)),
    ):
        boxes.append(_box(name, (lo, hi)))
    return boxes


def overlaps(boxes: list[tuple[str, tuple, tuple]], sliver: float = SLIVER) -> list[tuple[str, str, float]]:
    """Every pair of boxes that shares more than `sliver` mm3, as (a, b, volume)."""
    out = []
    for i, (na, alo, ahi) in enumerate(boxes):
        for nb, blo, bhi in boxes[i + 1 :]:
            if na == nb:
                continue
            vol = 1.0
            for k in range(3):
                vol *= min(ahi[k], bhi[k]) - max(alo[k], blo[k])
                if vol <= sliver:
                    break
            if vol > sliver:
                out.append((na, nb, round(vol, 3)))
    return out
