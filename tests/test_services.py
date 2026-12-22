"""Parametric service routing and the flexible-clearance decision without CAD."""
import math

import pytest

from extlaser.assembly import Assembly
from extlaser.layout import (
    BRACKET,
    BULKHEAD,
    CHAIN,
    CHAIN_HOME_ALLOWANCE,
    CRADLE_BASE_HALF,
    DECK_CABLE_HOLE,
    EXHAUST,
    FLEXIBLE_CLEARANCE_MM,
    GUARD_HOLDER_WIDTH,
    LASER_LEAD_OD,
    MOTOR_TOWER_HALF,
    PAIR_CLEARANCE_MM,
    WATER,
    Layout,
    Spec,
    matrix_specs,
)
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
    wide = Layout(Spec(150, spec.y_travel, 50, spec.tube_power))
    assert wide.exhaust_x == 0
    assert wide.exhaust_diameter == EXHAUST["od"]
    assert layout.exhaust_diameter == 75
    assert layout.exhaust_x - layout.exhaust_plenum_width / 2 - (layout.cradles[0] + 3) == 4
    assert layout.exhaust_path()[-1].end[2] == wide.exhaust_path()[-1].end[2] - 12.5
    left, _, right, _ = layout.exhaust_guard_opening()
    assert left < layout.exhaust_x - layout.exhaust_plenum_width / 2
    assert right > layout.exhaust_x + layout.exhaust_plenum_width / 2
    test_wiring_penetrations_and_exhaust_opening_follow_the_layout(layout)


def test_exhaust_and_tube_clearance_across_the_matrix():
    for spec in matrix_specs():
        layout = Layout(spec)
        assert layout.exhaust_tube_gap() >= FLEXIBLE_CLEARANCE_MM, spec


def test_exhaust_reduction_follows_the_actual_tube_diameter():
    wide = Layout(Spec(400, 300, 10, 50))
    tight = Layout(Spec(400, 300, 10, 50, tube_diameter=60))
    assert wide.exhaust_diameter == 100
    assert tight.exhaust_x == wide.exhaust_x == 0.
    assert tight.exhaust_diameter == 75
    assert tight.exhaust_tube_gap() == pytest.approx(24.832, abs=0.001)
    assert tight.exhaust_outlet() == pytest.approx((0., tight.rear_panel_y, tight.z_deck + EXHAUST["rear_height"]))
    test_wiring_penetrations_and_exhaust_opening_follow_the_layout(tight)


def test_rear_lid_braces_clear_the_water_hose_lanes():
    layout = Layout(Spec(400, 300, 30, 80))
    for x, _, _ in layout.water_ports():
        for brace_x in layout.top_y_x:
            gap = abs(x - brace_x) - (BRACKET["size"] + WATER["od"]) / 2
            assert gap >= FLEXIBLE_CLEARANCE_MM


def test_tube_supports_clear_each_other_on_the_short_east_guard():
    layout = Layout(Spec(1200, 100, 10, 130))
    gap = layout.cradles[1] - CRADLE_BASE_HALF - (layout.x_motor[1] + MOTOR_TOWER_HALF)
    assert gap >= FLEXIBLE_CLEARANCE_MM
    west, east = layout.guard_segments()[1]
    assert east - west < 2 * GUARD_HOLDER_WIDTH
    assert [x for segment, x in layout.guard_holders() if segment == 1] == [(west + east) / 2]


def test_grown_front_psu_and_anode_clear_the_cable_lanes_and_bed_frame():
    layout = Layout(Spec(1200, 200, 20, 130))
    x, y, turned = layout.electronics()["psu_laser"]
    length, width, _ = layout.psu_envelope()
    assert x == 0 and not turned
    motor_x = layout.deck_cable_crossings()["wire_motor_l"][0]
    assert abs(motor_x) - length / 2 >= FLEXIBLE_CLEARANCE_MM
    route = next(r for r in layout.wire_routes() if r.name == "wire_laser_anode")
    along_bed = max((s for s in route.path if s.through is None), key=lambda s: abs(s.start[1] - s.end[1]))
    assert along_bed.start[0] == along_bed.end[0]
    assert along_bed.start[0] - route.diameter / 2 >= layout.X / 2 + 17. + 28. + FLEXIBLE_CLEARANCE_MM
    across_front, = (s for s in route.path if s.through is None and s.start[1] == s.end[1] == y and s.start[0] != s.end[0])
    assert across_front.start[1] + route.diameter / 2 < -layout.Y / 2 - 37.
    assert y + width / 2 <= -layout.Y / 2 - 40.


def test_right_limit_drop_clears_the_side_psu():
    for spec in (Spec(1000, 100, 50, 130), Spec(600, 100, 10, 150)):
        layout = Layout(spec)
        x, _, turned = layout.electronics()["psu_laser"]
        length, width, _ = layout.psu_envelope()
        psu_left_x = x - (width if turned else length) / 2
        crossing, y = layout.deck_cable_crossings()["wire_limit_yr"]
        route = next(r for r in layout.wire_routes() if r.name == "wire_limit_yr")
        assert psu_left_x - crossing - route.diameter / 2 >= FLEXIBLE_CLEARANCE_MM
        drop, = (s for s in route.path if s.start[:2] == s.end[:2] == (crossing, y))
        assert drop.start[2] > layout.z_deck > drop.end[2]


def test_feed_turn_clears_both_motor_port_lanes():
    layout = Layout(Spec(1200, 100, 10, 130))
    routes = {route.name: route for route in layout.wire_routes()}
    feed = routes["wire_chain_feed"]
    turn, = (s for s in feed.path if s.start[:2] == s.end[:2] and s.start[1] == layout.y_front + 51.)
    for name in ("wire_motor_l", "wire_motor_r"):
        motor = routes[name]
        gap = abs(turn.start[0] - motor.path[-1].end[0]) - (feed.diameter + motor.diameter) / 2
        assert gap >= PAIR_CLEARANCE_MM


def test_feed_enters_the_rotated_controller_from_the_rear():
    layout = Layout(Spec(400, 200, 20, 40))
    assert layout.electronics()["controller_octopus"][2]
    routes = {route.name: route for route in layout.wire_routes()}
    feed = routes["wire_chain_feed"]
    terminal = feed.path[-1].end
    turn, = (s for s in feed.path if s.start[:2] == s.end[:2] and s.start[2] - s.end[2] >= 20
             and s.start[1] == terminal[1] + 11.)
    assert turn.start[1] > routes["wire_interlock"].path[-1].end[1] + feed.diameter


def test_under_bed_anode_clears_the_hanging_bed_frame():
    for spec in (Spec(1000, 200, 10, 100), Spec(1200, 300, 10, 130)):
        layout = Layout(spec)
        route = next(r for r in layout.wire_routes() if r.name == "wire_laser_anode")
        _, psu_y, _ = layout.electronics()["psu_laser"]
        psu_depth = layout.psu_envelope()[1]
        rear_rail_y = layout.Y / 2 + 27.
        rear_crossing, = (s for s in route.path if s.start[1] > rear_rail_y > s.end[1])
        assert rear_crossing.start[2] == rear_crossing.end[2]
        bed_rail_bottom = next(m.centre[2] - 10. for m in layout.members if m.name == "bed_x_rear")
        assert bed_rail_bottom - rear_crossing.start[2] - route.diameter / 2 >= FLEXIBLE_CLEARANCE_MM
        psu_edge, = (s for s in route.path if s.start[1] > psu_y + psu_depth / 2 > s.end[1])
        assert min(psu_edge.start[2], psu_edge.end[2]) - route.diameter / 2 >= route.path[-1].end[2]


def test_side_psu_anode_clears_the_rear_mid_rail_bracket():
    layout = Layout(Spec(600, 100, 10, 100))
    route = next(r for r in layout.wire_routes() if r.name == "wire_laser_anode")
    _, psu_y, _ = layout.electronics()["psu_laser"]
    _, min_y, max_x, max_y = next(b.footprint() for b in layout.brackets if b.name == "bracket_22")
    lane, = (s for s in route.path if s.start[1] > max_y and min_y > s.end[1] > psu_y)
    assert lane.start[0] == lane.end[0]
    assert lane.start[0] - max_x - route.diameter / 2 >= FLEXIBLE_CLEARANCE_MM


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
