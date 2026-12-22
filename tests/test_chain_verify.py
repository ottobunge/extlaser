"""Chain-travel and flexible-pair decisions without a CAD kernel."""

from itertools import pairwise

import pytest

from extlaser.chain_verify import Obstacle, _chain_flexible_clearance, _scan_chain, sample_positions
from extlaser.verify import pair_clearance_result


@pytest.mark.parametrize(("low", "high", "anchors"), [
    (-10.9, 20.1, (-5., 0., 5., 15.)),
    (-750.5, 751.5, (-750., 0., 750.)),
    (5., 5., (0.,)),
])
def test_chain_pose_samples_include_limits_and_requested_stations(low, high, anchors):
    stations = sample_positions(low, high, anchors=anchors)
    assert stations[0] == low and stations[-1] == high
    assert {anchor for anchor in anchors if low <= anchor <= high} <= set(stations)
    assert all(0. < b - a <= 2. + 1e-9 for a, b in pairwise(stations))


def test_chain_scan_failure_when_upper_run_is_too_short(layout):
    chain = layout.chains()["y"]
    # Put the end exactly where the upper run reaches 19 mm, then
    # continue to a position where the return cannot be drawn.
    just_short = 2 * (19. - chain.runs(0.)[1])
    invalid = just_short - 40.
    bounds = [Obstacle("floor", "frame", ((-2000., -2000., -10.), (2000., 2000., 0.)))]
    nominal = ((-layout.X / 2, layout.X / 2), (-layout.Y / 2, layout.Y / 2), (0., layout.Z))
    for value, fully_extended in ((just_short, False), (invalid, True)):
        limits = (nominal[0], (value, 0.), nominal[2])
        result = _scan_chain(chain, bounds, limits, nominal)
        assert not result["ok"]
        assert bool(result["invalid_positions_mm"]) == fully_extended
        assert result["minimum_upper_run_mm"] < 20.


@pytest.mark.parametrize(("distance", "overlap", "unchecked", "truncated", "ok"), [
    (0.5, False, False, False, True),
    (0.49, False, False, False, False),
    (0., True, False, False, False),
    (1., False, True, False, False),
    (1., False, False, True, False),
    (None, False, False, False, False),
])
def test_flexible_pair_clearance_fails_when_measurement_is_short_or_incomplete(distance, overlap, unchecked, truncated, ok):
    result = pair_clearance_result({"a": "route_a", "b": "route_b"}, {
        "nearest": {"a": [{"body": "b", "distance_mm": distance}]} if distance is not None else {},
        "overlaps": [{"a": "a", "b": "b", "volume_mm3": 3.}] if overlap else [],
        "unchecked": [{"a": "a", "b": "b", "reason": "boolean failed"}] if unchecked else [],
        "unchecked_count": int(unchecked),
        "truncated": truncated,
    })
    assert result["ok"] is ok
    assert result["pair_count"] == 1


@pytest.mark.parametrize(("unchecked", "truncated", "ok"), [
    (False, False, True),
    (True, False, False),
    (False, True, False),
])
def test_chain_flexible_clearance_requires_complete_pair_measurements(unchecked, truncated, ok):
    pair = {"occurrences": ["chain_y", "wire_limit_y"], "distance_mm": 4.}
    if unchecked:
        pair["reason"] = "boolean failed"
    pairs = {"truncated": truncated, "pairs": [
        pair, {"occurrences": ["chain_y", "air_bridge"], "distance_mm": 5.},
    ]}
    report = _chain_flexible_clearance("chain_y", pairs)
    assert report["flexible_complete"] is ok
    assert report["ok"] is ok
