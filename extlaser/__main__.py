"""Command line: build a machine from its travels.

    python -m extlaser build --x 400 --y 300 --z 50 [--power 50] [--out DIR] [--jobs 4] [--no-verify] [--no-render]
    python -m extlaser build --spec machines/default.json
    python -m extlaser show --spec machines/default.json     # the numbers only: no CAD needed

X and Y are the cutting travels; Z is the focus travel, from the focal point on
the bed's surface upwards.  `build` needs solidcraft-cli (on PATH, or where the
Nix store keeps it, or at $SOLIDCRAFT_CLI).  It exits with status 1 when the
verification finds parts that interfere.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .layout import FLEXIBLE_CLEARANCE_MM, LIMITS, Spec, matrix_specs


def _spec(args: argparse.Namespace) -> Spec:
    if args.spec:
        return Spec.from_dict(json.loads(Path(args.spec).read_text()))
    return Spec(args.x, args.y, args.z, tube_power=args.power)


def show(args: argparse.Namespace) -> int:
    from .assembly import Assembly
    from .layout import Layout
    from .parts import all_parts

    spec = _spec(args)
    layout = Layout(spec)
    assembly = Assembly(layout)
    parts = all_parts(layout)
    counts = assembly.counts()
    print(f"{layout.X:g} x {layout.Y:g} x {layout.Z:g} mm work area, {spec.tube_power} W tube ({layout.T:g} x {layout.D:g} mm)")
    print(f"envelope {layout.Lx_o:g} x {layout.Ly_o:g} x {layout.standing_height:g} mm; clear inside {layout.Lx_in:g} x {layout.Ly_in:g} x {layout.H_in:g}")
    dx, dy = layout.electronics_growth
    if dx or dy:
        print(f"The frame adds {dx:g} mm in X and {dy:g} mm in Y to make room for the electronics.")
    print(f"bed surface {layout.z_bed:g} mm, beam {layout.z_beam:g} mm, belt lengths {layout.belt_length:g} / {layout.belt_length_y:g} mm")
    ex = layout.summary()["extrusion_metres"]
    print(f"{len(layout.members)} extrusion members ({ex['2020']:.2f} m of 2020, {ex['2040']:.2f} m of 2040), {len(layout.brackets)} corner brackets, {len(parts)} distinct parts, {sum(counts.values())} placements")
    win = layout.window()
    (wx0, _wy0, wx1, _wy1), (px0, py0, px1, py1) = win["opening"], win["pane"]
    print(f"door window: opening {wx1 - wx0:g} x {_wy1 - _wy0:g} mm, pane {px1 - px0:g} x {py1 - py0:g} x {win['pane_t']:g} mm, {len(win['screws'])} x M4 x {win['screw_length']:g}")
    for name, (x, y, turned) in layout.electronics().items():
        print(f"  {name}: centred at x = {x:g}, y = {y:g}{' turned 90 degrees' if turned else ''}")
    return 0


def matrix(_args: argparse.Namespace) -> int:
    """Construct the parts and assembly at the published grid points without CAD."""
    from .build import Machine

    grown = passed = failed = 0
    maxima: list[tuple[float, str]] = [(0., ""), (0., "")]
    for spec in matrix_specs():
        label = f"{spec.x_travel:g} x {spec.y_travel:g} x {spec.z_travel:g} mm, {spec.tube_power} W"
        try:
            machine = Machine(spec, "build")
            gap = machine.layout.exhaust_tube_gap()
            if gap < FLEXIBLE_CLEARANCE_MM:
                raise ValueError(f"exhaust duct clears the tube by {gap:.3f} mm (requires {FLEXIBLE_CLEARANCE_MM:g} mm)")
        except Exception as error:
            message, _, _ = str(error).partition("\n")
            print(f"FAIL {label}: {message}")
            failed += 1
            continue
        passed += 1
        growth = machine.layout.electronics_growth
        grown += any(growth)
        for i, delta in enumerate(growth):
            if delta > maxima[i][0]:
                maxima[i] = (delta, label)
    print(f"Constructed {passed} of {passed + failed} specs; {failed} failed; {grown} required frame growth.")
    for axis, (delta, label) in zip("XY", maxima, strict=True):
        print(f"Largest {axis} growth: {delta:g} mm" + (f" at {label}" if label else ""))
    return int(bool(failed))


def build(args: argparse.Namespace) -> int:
    from .build import Machine

    spec = _spec(args)
    try:
        spec.resolved()
    except ValueError as error:
        print(f"not building that: {error}", file=sys.stderr)
        return 2
    machine = Machine(spec, args.out)
    print(f"building {machine.id} in {machine.dir}")
    summary = machine.build(jobs=args.jobs, verify=not args.no_verify, renders=not args.no_render)
    data = summary["summary"]
    result = data["verification"]
    if result:
        if result["ok"]:
            print(f"verification: ok: {result['poses']} poses checked, {result['sweeps']} sweeps; "
                  f"interferencing poses {result['interferencing_poses']}, sweeps with contacts {result['sweeps_with_contacts']}")
        else:
            print("verification: FAILED: " + "; ".join(summary["verification_failures"]))
        print(f"modelled mass {data['mass_kg']['modelled_total']} kg")
    reports = machine.dir / "reports"
    print(f"wrote {machine.dir}: {reports / 'bom.md'}, {reports / 'cut-list.md'}, step/{machine.id}.step, dxf/, stl/, renders/")
    return 1 if result and not result["ok"] else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="extlaser", description="A parametric CO2 laser cutter as a SolidCraft assembly.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (("build", "build every part and the assembly with solidcraft-cli"), ("show", "print a machine's numbers without CAD")):
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("--spec", help="a JSON file with the inputs: x_travel, y_travel, z_travel, tube_power")
        sub.add_argument("--x", type=float, default=400.0, help=f"X travel in mm ({LIMITS['x_travel'][0]:g}..{LIMITS['x_travel'][1]:g})")
        sub.add_argument("--y", type=float, default=300.0, help=f"Y travel in mm ({LIMITS['y_travel'][0]:g}..{LIMITS['y_travel'][1]:g})")
        sub.add_argument("--z", type=float, default=50.0, help=f"Z (focus) travel in mm ({LIMITS['z_travel'][0]:g}..{LIMITS['z_travel'][1]:g})")
        sub.add_argument("--power", type=int, default=50, help="laser tube power in W: 40, 50, 60, 80, 100, 130 or 150")
        if name == "build":
            sub.add_argument("--out", default="build", help="folder to build in (the machine gets a folder of its own inside)")
            sub.add_argument("--jobs", type=int, default=4, help="parts modelled at once")
            sub.add_argument("--no-verify", action="store_true", help="skip the travel and interference checks")
            sub.add_argument("--no-render", action="store_true", help="skip the pictures")
    commands.add_parser("matrix", help="construct 4,620 machines and check exhaust clearance without CAD")
    args = parser.parse_args(argv)
    return {"build": build, "show": show, "matrix": matrix}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
