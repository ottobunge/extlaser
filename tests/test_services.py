"""Parametric service routing and the flexible-clearance decision without CAD."""
import math

import pytest

from extlaser.assembly import Assembly
from extlaser.layout import BULKHEAD, CHAIN, CHAIN_HOME_ALLOWANCE, DECK_CABLE_HOLE, EXHAUST, LASER_LEAD_OD, Layout, Spec
from extlaser.parts import all_parts
from extlaser.verify import _flexible_result

FLEXIBLE_OCCURRENCES = {
    "belt_x", "belt_yl", "belt_yr", "chain_x", "chain_y",
    "water_west", "water_east", "air_rear", "air_bridge", "air_head", "exhaust_duct",
    "wire_motor_l", "wire_motor_r", "wire_motor_z", "wire_motor_x",
    "wire_limit_y", "wire_limit_yr", "wire_limit_x", "wire_limit_z", "wire_interlock",
    "wire_chain_bridge", "wire_chain_feed", "wire_laser_anode", "wire_laser_return", "wire_meter_return",
}


def test_only_the_flexible_occurrences_are_excluded(layout):
    assembly = Assembly(layout)
    parts = all_parts(layout)
    all_occurrences = assembly.frame + [o for group in assembly.groups.values() for o in group]
    flexible = {o.name for o in all_occurrences if parts[o.part].flexible}
    exclusions = assembly.excluded_from_checks()
    assert flexible == FLEXIBLE_OCCURRENCES == exclusions.keys()
    for name in flexible:
        expected = ("drag chain: covered by chain_travel" if name in {"chain_x", "chain_y"}
                    else "flexible or compliant part: representative home-pose route")
        assert exclusions[name] == expected
    for route in assembly.flexible_routes().values():
        assert route.attached <= {o.name for o in all_occurrences} - flexible


def test_bulkheads_use_the_rear_panel_seats_and_drillings(layout):
    assembly = Assembly(layout)
    parts = all_parts(layout)
    frame = {o.name: o for o in assembly.frame}
    wall = parts["rear_panel"]
    holes = [command["params"]["center"] for command in wall.script["commands"]
             if command["command"] == "sketch.circle.center" and command["params"]["diameter"] == BULKHEAD["hole"]]
    for name, ((x, y, z), service) in layout.bulkheads().items():
        assert frame[name].translate == pytest.approx((x, layout.rear_panel_y, z))
        assert y == layout.rear_panel_y
        assert frame[name].part == f"{service}_bulkhead"
        assert any(hole == pytest.approx((layout.Lx_o / 2 - x, z)) for hole in holes)


def test_drag_chain_length_reaches_both_limits(layout):
    for chain in layout.chains().values():
        low, bend, high = chain.path
        r = CHAIN["radius"]
        assert bend.length == pytest.approx(math.pi * r)
        assert low.start == chain.fixed and high.end == chain.moving
        assert chain.length % CHAIN["pitch"] == 0
        assert bend.end[2] - bend.start[2] == 2 * r
        minimum = -chain.travel / 2 - CHAIN_HOME_ALLOWANCE[chain.axis]
        for position in (minimum, 0., chain.travel / 2 + CHAIN_HOME_ALLOWANCE[chain.axis]):
            path = chain.path_at(position, other=10)
            assert sum(segment.length for segment in path) == pytest.approx(chain.length)
            assert path[-1].length >= CHAIN["end_run"]
            assert path[-1].end[chain.axis] == pytest.approx(chain.moving[chain.axis] + position)


def test_wiring_penetrations_and_exhaust_opening_follow_the_layout(layout):
    machine = Assembly(layout)
    parts = all_parts(layout)
    deck = next(o for o in machine.frame if o.name == "deck")
    circles = [command["params"]["center"] for command in parts[deck.part].script["commands"]
               if command["command"] == "sketch.circle.center" and command["params"]["diameter"] == DECK_CABLE_HOLE]
    for x, y in layout.deck_cable_crossings().values():
        assert any(p == pytest.approx((x - deck.translate[0], y - deck.translate[1])) for p in circles)
    outlet = [command["params"]["center"] for command in parts["rear_panel"].script["commands"]
              if command["command"] == "sketch.circle.center" and command["params"]["diameter"] == EXHAUST["opening"]]
    x, _, z = layout.exhaust_outlet()
    assert outlet == [[layout.Lx_o / 2 - x, z]]
    duct = next(route for route in layout.service_routes() if route.name == "exhaust_duct")
    assert len(duct.path) == 3 and duct.path[1].through is not None
    assert duct.path[0].start == layout.exhaust_plenum()[-1][0]


@pytest.mark.parametrize("spec", [Spec(100, 100, 10, 40), Spec(100, 1500, 20, 130)])
def test_narrow_exhaust_clears_the_west_cradle(spec):
    layout = Layout(spec)
    wide = Layout(Spec(150, spec.y_travel, spec.z_travel, spec.tube_power))
    assert wide.exhaust_x == 0
    assert wide.exhaust_diameter == EXHAUST["od"]
    assert layout.exhaust_diameter == 75
    assert layout.exhaust_x - layout.exhaust_plenum_width / 2 - (layout.cradles[0] + 3) == 4
    assert layout.exhaust_path()[-1].end[2] == wide.exhaust_path()[-1].end[2] - 12.5
    left, _, right, _ = layout.exhaust_guard_opening()
    assert left < layout.exhaust_x - layout.exhaust_plenum_width / 2
    assert right > layout.exhaust_x + layout.exhaust_plenum_width / 2
    test_wiring_penetrations_and_exhaust_opening_follow_the_layout(layout)


@pytest.mark.parametrize("x", [400., 550., 571., 571.6, 590., 1478.01, 1500.])
def test_meter_riser_clears_the_y_chain_as_the_fascia_moves(x):
    layout = Layout(Spec(x, 1500, 80, 50))
    chain_x, _, low_z = layout.chains()["y"].fixed
    _, _, high_z = layout.chains()["y"].moving
    riser_x, riser_y = layout.deck_cable_crossings()["wire_laser_return"]
    lead = next(route for route in layout.wire_routes() if route.name == "wire_laser_return")
    riser, = [segment for segment in lead.path if segment.start[2] <= low_z and segment.end[2] >= high_z]
    assert riser.start[:2] == riser.end[:2] == (riser_x, riser_y)
    assert abs(riser_x - chain_x) - (CHAIN["width"] + LASER_LEAD_OD) / 2 >= 4. - 1e-9


@pytest.mark.parametrize("spec", [(600, 400, 80, 80), (100, 1500, 20, 130)])
def test_meter_leads_keep_their_height_separation_above_tall_power_supplies(spec):
    layout = Layout(Spec(*spec))
    routes = {route.name: route for route in layout.wire_routes()}
    incoming, outgoing = routes["wire_laser_return"], routes["wire_meter_return"]
    across = max(incoming.path, key=lambda leg: abs(leg.end[0] - leg.start[0]))
    y = across.start[1]
    below, = (leg for leg in outgoing.path if leg.end[1] < y < leg.start[1] and leg.start[0] == leg.end[0])
    assert across.start[2] == across.end[2] and below.start[2] == below.end[2]
    assert across.start[2] - below.start[2] >= (incoming.diameter + outgoing.diameter) / 2 + 1.


@pytest.mark.parametrize(("clearance", "gap", "probe", "complete", "ok"), [
    (3., 0.6, True, True, True),
    (2.99, 0., True, True, False),
    (3., 0.61, True, True, False),
    (3., None, True, True, False),
    (3., 0., False, True, False),
    (3., 0., True, False, False),
    (None, 0., True, True, False),
])
def test_flexible_clearance_decision(clearance, gap, probe, complete, ok):
    nearest = None if clearance is None else {"occurrence": "deck", "distance_mm": clearance}
    ends = [{"occurrence": "bulkhead", "gap_mm": gap, "probe_on_end": probe}]
    result = _flexible_result(nearest, ends, complete)
    assert result["ok"] is ok


@pytest.mark.parametrize(("x", "y", "z", "power"), [
    (400, 300, 60, 50),
    (100, 100, 60, 40),
    (1500, 1500, 60, 150),
    (300, 100, 50, 40),
])
def test_machine_constructs_service_routes_with_short_offsets(x, y, z, power, tmp_path):
    from extlaser.build import Machine

    machine = Machine(Spec(x, y, z, power), tmp_path)
    for name in ("wire_motor_z", "wire_meter_return"):
        assert machine.parts[name].flexible
        assert machine.assembly.flexible_routes()[name].ends
