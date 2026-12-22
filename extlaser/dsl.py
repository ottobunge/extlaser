"""SolidCraft command-script DSL.  Standard library only.

A `Script` is an ordered list of SolidCraft commands (`{"command", "params"}`)
that `solidcraft-cli run` replays.  Coordinates may mix numbers (mm) with
length expressions that name the design's parameters, so a part stays
re-dimensionable in the GUI.
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

Point = Sequence  # [x, y, z]: numbers (mm) or expression strings
Expr = float | int | str

# How a join treats pieces that only share an edge or a point: one solid part.
ONE_BODY = "one_body"


def _pt(*values: Expr) -> list:
    return [round(v, 4) if isinstance(v, float) else v for v in values]


def cross(a: Sequence[float], b: Sequence[float]) -> tuple[float, float, float]:
    """Cross product a x b."""
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def axis_angle(ex: Sequence[float], ey: Sequence[float], ez: Sequence[float]) -> tuple[list, float]:
    """Rotation (unit axis, angle in radians) that maps a part's local x, y, z axes onto ex, ey, ez.

    The three vectors must be orthonormal and right-handed (ex x ey = ez).
    The axis and angle come from the rotation's quaternion, read by Shepperd's
    method, which stays accurate for every angle including half turns.
    """
    r = [[ex[0], ey[0], ez[0]], [ex[1], ey[1], ez[1]], [ex[2], ey[2], ez[2]]]  # columns are the images
    i = max(range(3), key=lambda k: r[k][k])
    j, k = (i + 1) % 3, (i + 2) % 3
    qi = math.sqrt(max(1.0 + r[i][i] - r[j][j] - r[k][k], 0.0)) / 2
    if qi < 1e-9:
        return [0.0, 0.0, 1.0], 0.0
    q = [0.0, 0.0, 0.0]
    q[i] = qi
    q[j] = (r[i][j] + r[j][i]) / (4 * qi)
    q[k] = (r[i][k] + r[k][i]) / (4 * qi)
    w = (r[k][j] - r[j][k]) / (4 * qi)
    norm = math.sqrt(q[0] ** 2 + q[1] ** 2 + q[2] ** 2) or 1.0
    return [v / norm for v in q], 2 * math.atan2(norm, w)


# Images of a part's local axes for the placements the generator uses.
ROT = {
    "X": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),  # as modelled: length along +X
    "Y": ((0, 1, 0), (-1, 0, 0), (0, 0, 1)),  # length along +Y
    "Z": ((0, 0, 1), (0, 1, 0), (-1, 0, 0)),  # length along +Z
    "edgeX": ((1, 0, 0), (0, 0, 1), (0, -1, 0)),  # 2040 on edge, length along X (40 tall)
    "edgeY": ((0, 1, 0), (0, 0, 1), (1, 0, 0)),  # 2040 on edge, length along Y (40 tall)
    "flipZ": ((-1, 0, 0), (0, -1, 0), (0, 0, 1)),  # half turn about Z
    "flipX": ((1, 0, 0), (0, -1, 0), (0, 0, -1)),  # half turn about X: local +Z points down
    "flipY": ((-1, 0, 0), (0, 1, 0), (0, 0, -1)),  # half turn about Y: a clamp for the other side of the head
    "XZ": ((1, 0, 0), (0, 0, 1), (0, -1, 0)),  # a panel's width along +X, height along +Z, face normal -Y
    "XZm": ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),  # as XZ mirrored: width along -X, normal +Y
    "YZ": ((0, 1, 0), (0, 0, 1), (1, 0, 0)),  # width along +Y, height +Z, normal +X
    "YZm": ((0, -1, 0), (0, 0, 1), (-1, 0, 0)),  # width along -Y, height +Z, normal -X
}


def rot(name: str) -> tuple[list, float]:
    ex, ey, ez = ROT[name]
    return axis_angle(ex, ey, ez)


class Script:
    """An ordered list of SolidCraft commands for one design."""

    def __init__(self, title: str) -> None:
        self.title = title
        self.commands: list[dict] = []

    def add(self, command: str, **params) -> None:
        self.commands.append({"command": command, "params": {k: v for k, v in params.items() if v is not None}})

    def param(self, name: str, mm: float, comment: str = "") -> str:
        """Add a length parameter (mm) and return its name for use in expressions."""
        self.add("parameters.add", name=name, expression=f"{mm:g} mm", comment=comment or None)
        return name

    # --- primitives (each a new body) -------------------------------------
    def box(self, name: str, lo: Point, size: Point, centre: Point | None = None) -> None:
        p = {"body_name": name, "length": size[0], "width": size[1], "height": size[2]}
        p["center" if centre is not None else "corner"] = _pt(*(centre if centre is not None else lo))
        self.add("solid.box", **p)

    def cyl(self, name: str, base: Point, height: Expr, diameter: Expr, axis: str = "Z") -> None:
        self.add("solid.cylinder", body_name=name, base=_pt(*base), height=height, diameter=diameter, axis=axis)

    def path3d(self, name: str, segments) -> list[str]:
        """Draw ordered lines and exact circular arcs in a fresh 3D sketch."""
        self.add("sketch.create3d", name=name)
        for seg in segments:
            if seg.through is None:
                self.add("sketch.line3d", points=[seg.start, seg.end])
            else:
                self.add("sketch.arc3d", start=seg.start, through=seg.through, end=seg.end)
        self.add("sketch.finish")
        return [f"w{i}" for i in range(1, len(segments) + 1)]

    # --- booleans -----------------------------------------------------------
    def join(self, target: str, tools: Iterable[str], touching: str = ONE_BODY) -> None:
        tools = [t for t in tools if t != target]
        if tools:
            self.add("solid.combine", target=target, tools=tools, operation="join", touching=touching)

    def cut_box(self, target: str, lo: Point, size: Point) -> None:
        name = f"cut{len(self.commands)}"
        self.box(name, lo, size)
        self.add("solid.combine", target=target, tools=[name], operation="cut")

    def cut_cyl(self, target: str, base: Point, height: Expr, diameter: Expr, axis: str = "Z") -> None:
        name = f"cut{len(self.commands)}"
        self.cyl(name, base, height, diameter, axis)
        self.add("solid.combine", target=target, tools=[name], operation="cut")

    def move(self, body: str, axis: Point, angle_deg: float, origin: Point = (0, 0, 0), translate: Point = (0, 0, 0)) -> None:
        """Turn a body about `axis` through `origin` (its own frame), then translate it.  Angles are degrees."""
        self.add("solid.move", bodies=[body], axis=_pt(*axis), angle=angle_deg, origin=_pt(*origin), translate=_pt(*translate))

    # --- sketch helpers (2D panels that are cut, not printed) ---------------
    def sketch_rect(self, p0: Point, p1: Point) -> None:
        self.add("sketch.rectangle.two_point", p0=_pt(*p0), p1=_pt(*p1))

    def sketch_circle(self, centre: Sequence[float], diameter: Expr) -> None:
        self.add("sketch.circle.center", center=_pt(*centre), diameter=diameter)

    # --- finishing --------------------------------------------------------
    def colour(self, bodies: Iterable[str], hex_color: str) -> None:
        bodies = list(bodies)
        if bodies:
            self.add("appearance.assign", bodies=bodies, color=hex_color)

    def meta(self, part_number: str, description: str, **more: str) -> None:
        self.add("document.metadata.set", values={"part_number": part_number, "description": description, **more})

    def as_dict(self) -> dict:
        return {"title": self.title, "commands": self.commands}
