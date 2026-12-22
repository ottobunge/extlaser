"""Build and verify the reference machines and boundary cases with the CAD kernel."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from time import time_ns

from .build import machine_id
from .layout import Spec

PRESETS = ("default", "k40-size-40w", "bed-600x400-80w")
BOUNDARIES = (
    Spec(150, 150, 20, 40), Spec(1500, 1500, 80, 50), Spec(100, 100, 10, 40),
    Spec(1500, 100, 80, 150), Spec(100, 1500, 20, 130),
    Spec(400, 300, 10, 130), Spec(400, 300, 30, 80), Spec(1200, 100, 10, 130),
)
OUT = Path("build/sweep")


def _every_check_passed(node: object) -> bool:
    if isinstance(node, dict):
        return node.get("ok", True) is True and all(_every_check_passed(value) for value in node.values())
    if isinstance(node, list):
        return all(_every_check_passed(value) for value in node)
    return True


def _checked_row(reports: Path, started: int) -> tuple[list[str], bool]:
    path = reports / "verification.json"
    if path.stat().st_mtime_ns < started:
        raise ValueError("the verification report is from an earlier build")
    report = json.loads(path.read_text())
    summary = json.loads((reports / "summary.json").read_text())
    chains = [report["chain_travel"]["chains"][f"chain_{axis}"] for axis in "xy"]
    flexible = report["flexible_clearance"]
    ends = [end for route in flexible["occurrences"].values() for end in route["ends"]]
    seated = sum(end["seated"] for end in ends)
    clearances = [chain[minimum]["distance_mm"] for chain in chains
                  for minimum in ("minimum_flexible", "minimum_flexible_over_travel")]
    row = [
        str(sum(pose["interferences"] for pose in report["poses"].values())),
        str(sum(len(sweep["contacts"]) for sweep in report["sweeps"].values())),
        str(len(report["support"]["floating"])),
        f"{seated}/{len(ends)}",
        f"{min(chain['continuous_lower_bound_mm'] for chain in chains):.3f}",
        *(f"{value:.3f}" for value in clearances),
        " x ".join(f"{size:g}" for size in summary["envelope_mm"]),
    ]
    passed = (report["ok"] is True and _every_check_passed(report) and all(value >= 3.0 for value in clearances))
    return row, passed


def main(argv: list[str] | None = None) -> int:
    machines = {}
    for preset in PRESETS:
        path = Path("machines") / f"{preset}.json"
        spec = Spec.from_dict(json.loads(path.read_text()))
        machines[machine_id(spec)] = ["--spec", str(path)]
    for spec in BOUNDARIES:
        machines[machine_id(spec)] = ["--x", str(spec.x_travel), "--y", str(spec.y_travel),
                                      "--z", str(spec.z_travel), "--power", str(spec.tube_power)]
    parser = argparse.ArgumentParser(
        prog="bash sweep.sh", description=f"Build {len(machines)} reference and boundary machines with full verification.",
        epilog="Machines:\n" + "\n".join(f"  {name}" for name in machines),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--only", metavar="ID", choices=machines, help="build just one machine from the list")
    selection.add_argument("--list", action="store_true", help="print the machine IDs as JSON for CI")
    parser.add_argument("--render", action="store_true", help="also render the pictures")
    args = parser.parse_args(argv)
    if args.list:
        print(json.dumps(list(machines)))
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    print("| Machine | Interferences | Sweep contacts | Floating | Ends seated | Chain bound (mm) | X pose (mm) | X travel (mm) | "
          "Y pose (mm) | Y travel (mm) | Envelope (mm) | Build exit | Result |", flush=True)
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---|", flush=True)
    passed = True
    for name in (args.only,) if args.only else machines:
        log_path = OUT / f"{name}.log"
        command = [sys.executable, "-m", "extlaser", "build", "--out", str(OUT), *machines[name]]
        if not args.render:
            command.append("--no-render")
        started = time_ns()
        with log_path.open("w") as log:
            status = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False).returncode
        try:
            row, verified = _checked_row(OUT / name / "reports", started)
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"{name}: {error}. See {log_path}", file=sys.stderr)
            row, verified = ["—"] * 10, False
        ok = status == 0 and verified
        print("| " + " | ".join([name, *row, str(status), "PASS" if ok else "FAIL"]) + " |", flush=True)
        passed &= ok
    return int(not passed)


if __name__ == "__main__":
    sys.exit(main())
