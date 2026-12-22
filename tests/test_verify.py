import json
from collections import defaultdict

import pytest

from extlaser import cad
from extlaser.__main__ import main
from extlaser.build import Machine
from extlaser.layout import Spec
from extlaser.verify import failure_messages, flexible_clearance


@pytest.mark.parametrize("retry_works", [True, False])
def test_witness_retry_is_limited_to_unmeasured_pairs(tmp_path, monkeypatch, retry_works):
    machine = Machine(Spec(300, 1500, 80, 130), tmp_path)
    bad = ["witness_water_west_0", "laser_tube_130w"]
    queries = []

    def run_script(path, *, label, inp):
        radii = {}
        commands = json.loads(path.read_text())["commands"]
        results = []
        for command in commands:
            params = command["params"]
            if command["command"] == "solid.sphere":
                radii[params["body_name"]] = (params["center"], params["radius"])
            if command["command"] != "inspect.clearance":
                results.append({})
                continue
            nearest = defaultdict(list)
            unchecked = []
            if "pairs" in params:
                queries.append((params["pairs"], radii.copy()))
                for pair in params["pairs"]:
                    probe, target = pair
                    # A zero on an unchecked pair is not a measurement.
                    nearest[probe].append({"body": target, "distance_mm": 0.0})
                    if pair == bad and (radii[probe][1] == 0.02 or not retry_works):
                        unchecked.append({"a": target, "b": probe, "reason": f"{label} kernel error"})
            else:
                for body in params["bodies"]:
                    nearest[body].append({"body": params["against"][0], "distance_mm": 20.0})
            results.append({"nearest": nearest, "unchecked": unchecked, "unchecked_count": len(unchecked),
                            "truncated": False})
        return {"results": results}

    monkeypatch.setattr(cad, "run_script", run_script)
    report = flexible_clearance(machine)
    initial, retry = queries
    assert len(initial[0]) == 100
    assert retry == ([bad], {bad[0]: (initial[1][bad[0]][0], 0.05)})
    assert report["ok"] is retry_works
    entries = report["occurrences"]
    assert {name for name, row in entries.items() if not row["complete"]} == (set() if retry_works else {"water_west"})
    end = entries["water_west"]["ends"][0]
    assert end["witness_retries_mm"] == {"seat": 0.05}
    assert end["gap_mm"] == (0.05 if retry_works else None)
    if retry_works:
        assert "unmeasured_witness_pairs" not in report
    else:
        assert report["unmeasured_witness_pairs"] == [{
            "route": "water_west", "end": 0, "witness": bad[0], "against": "laser_tube",
            "initial_reason": "flexible clearance kernel error",
            "reason": "flexible clearance witness retry kernel error",
        }]


def test_build_status_names_all_failed_checks(tmp_path, monkeypatch, capsys):
    report = {
        "poses": {"y_rear": {"interferences": 0, "issues": ["Y drive stopped"]}},
        "sweeps": {"X": {"contacts": [], "unchecked_steps": 1}},
        "support": {"floating": ["base"], "unchecked": 0},
        "homing_room": {"X": {}, "Y": {"home": {"complete": False, "ok": False}}, "Z": {}},
        "chain_travel": {"chains": {"chain_x": {"ok": False, "flexible_complete": False}}},
        "flexible_clearance": {
            "required_mm": 3.0, "optical_required_mm": 10.0,
            "occurrences": {
                "wire_limit_yr": {"complete": True, "ends": [],
                                  "nearest": {"occurrence": "psu_laser", "distance_mm": 0.0}},
                "water_west": {"complete": False, "nearest": None, "ends": []},
            },
            "unmeasured_witness_pairs": [{"route": "water_west", "end": 0}],
        },
        "flexible_pairs": {"ok": False, "pairs": [{"ok": False}], "unchecked_count": 1, "truncated": False},
    }

    def build(self, **kwargs):
        return {"summary": {"verification": {"ok": False}, "mass_kg": {"modelled_total": 1}},
                "verification_failures": failure_messages(report)}

    monkeypatch.setattr(Machine, "build", build)
    assert main(["build", "--out", str(tmp_path)]) == 1
    line = next(line for line in capsys.readouterr().out.splitlines() if line.startswith("verification: FAILED:"))
    for message in (
        "pose y_rear", "sweep X", "support", "homing room Y home", "chain travel chain_x",
        "wire_limit_yr 0.0 mm from psu_laser (gate 3.0)", "incomplete for water_west (1 witness pair not measured)",
        "flexible pairs",
    ):
        assert message in line
