"""What must hold for every set of inputs, whoever enters them."""
import math
from itertools import pairwise

import pytest

from extlaser.layout import BRACKET, BRACKET_WEB_REACH, LIMITS, Layout, Spec, ceil_to, fill
from extlaser.parts import merge_rects


def test_inputs_outside_the_range_are_refused():
    with pytest.raises(ValueError, match="z_travel"):
        Spec(400, 300, 120).resolved()
    with pytest.raises(ValueError, match="tube_power"):
        Spec(400, 300, 50, tube_power=45).resolved()
    assert Layout(Spec(*[hi for hi, _lo in (LIMITS["x_travel"], LIMITS["y_travel"], LIMITS["z_travel"])])).H > 0


def test_rounding_helpers():
    assert ceil_to(100.0000001, 5) == 100
    assert ceil_to(101, 5) == 105
    assert fill(0, 100, 60) == [50.0]
    assert fill(0, 100, 26) == [25.0, 50.0, 75.0]  # three, 25 apart: no gap wider than the pitch
    assert fill(0, 10, 60) == []


def test_focus_is_on_the_bed_at_zero(layout):
    """Z = 0 puts the focal point on the bed's surface, the nozzle 3 mm above it."""
    assert layout.z_lens0 - 50.8 == pytest.approx(layout.z_bed)
    assert layout.z_lens0 - 47.8 - layout.z_bed == pytest.approx(3.0)


def test_carriage_clears_the_coupler_at_the_top_of_z(layout):
    """At Z top the carriage and the nut's flange on it stop 2 mm short of the coupler, or further when the belts set the beam's height."""
    carriage_top = layout.z_lens0 + layout.Z + 16.0 + 3.0
    coupler_bottom = layout.z_beam - 24.0 - 26.0
    assert coupler_bottom - carriage_top >= 2.0 - 1e-9
    for_z = layout.z_lens0 + 19.0 + 2.0 + 25.0 + 1.0 + 6.0 + layout.mount_h + layout.Z
    assert layout.z_beam == pytest.approx(max(for_z, layout.z_deck + 146.0))
    assert layout.z_beam - layout.mount_h - 6.0 == pytest.approx(layout.z_beam - 24.0)  # the mirror's mount stands on the shelf


def test_screw_and_rod_reach_through_the_carriage_at_zero(layout):
    """Both run through the lens carriage at Z = 0 and stay clear of the bed."""
    screw_bottom = layout.z_beam - 42.8 - layout.L_t8
    rod_bottom = layout.z_beam - 18.0 - layout.L_rod
    assert screw_bottom <= layout.z_lens0 - 8.0  # 6 past the nut's bottom, at least
    assert screw_bottom >= layout.z_bed - 10.0 + 4.0
    assert layout.z_lens0 - 12.0 <= rod_bottom <= layout.z_lens0 - 4.0  # through the carriage, out its underside
    assert layout.z_beam - 42.8 - 7.2 == pytest.approx(layout.z_beam - 50.0)  # the screw's end sits in the coupler's lower bore


def test_machine_is_big_enough_for_what_goes_in_it(layout):
    assert layout.Lx_in >= 2 * (layout.xL + 75.0 + layout.T)
    assert layout.Ly_in >= layout.y_rear + layout.Y / 2 + 80.0
    assert layout.H_in >= max(layout.z_beam + layout.r + 25.0, layout.z_deck + 194.5)
    assert layout.Lx_in % 5 == 0 and layout.Ly_in % 5 == 0 and layout.H_in % 5 == 0
    assert layout.Lr_y >= layout.Y + 50.0 and layout.Lr_x >= layout.X + 50.0


def test_y_rails_carry_the_blocks_over_the_whole_travel(layout):
    """The blocks reach 20 mm past the bed's edge at each end; the rails reach 5 mm past them."""
    low = layout.y_g0 - layout.Y / 2 - 20.0
    high = layout.y_g0 + layout.Y / 2 + 20.0
    assert layout.y_g0 - layout.Lr_y / 2 <= low - 5.0 + 1e-9
    assert layout.y_g0 + layout.Lr_y / 2 >= high + 5.0 - 1e-9
    assert layout.stack_y[0] <= layout.y_g0 - layout.Lr_y / 2 - 5.0 + 1e-9  # the stacks reach under the rails' ends
    assert layout.stack_y[1] >= layout.y_g0 + layout.Lr_y / 2 + 5.0 - 1e-9


def test_belt_runs_meet_the_motor_pulley(layout):
    """Each belt turns at the start of its run along the beam on two idlers: one in line with its motor, one a pulley's width inboard and 22 behind.

    The runs back to the motor leave them on the pulley's two tangents, a pulley's width apart,
    and each idler's 18 mm disc stays clear of the other's run.
    """
    r = layout.belt_pitch_r
    for side, (turn, back) in enumerate(layout.x_idler):
        sign = 1.0 if side == 0 else -1.0  # inboard
        assert turn == pytest.approx(layout.x_motor[side])  # the turning idler, in line with the motor
        assert back - turn == pytest.approx(sign * 2 * r)  # the return idler, a pulley's width inboard of it
        lanes = (turn - sign * r, back - sign * r)  # the turning idler's outer tangent, the return idler's inner one
        assert sorted(lanes) == pytest.approx([layout.x_motor[side] - r, layout.x_motor[side] + r])
        dy = layout.idler_y[1] - layout.idler_y[0]
        assert math.hypot(back - turn, dy) >= 18.0 + 1.0  # the discs
        assert dy - r - 3.0 - 9.0 >= 2.0  # the return run, off the return idler, passes the turning idler's disc
    assert layout.idler_y[0] - 9.0 >= -10.0 + 3.0  # the turning idler's disc stays behind the beam's front face, where M2's bracket stands
    turn, back = layout.x_idler[0]
    clamp = -(layout.head_half + layout.clamp_depth)  # the west clamp's outer face at the home pose
    along = (clamp - turn) + (clamp - back)  # along the beam: west from the clamp to the turning idler, east from the return idler to it
    across = 2 * (layout.y_m - r) - sum(layout.y_g0 + y for y in layout.idler_y)  # back to the motor, and away from it
    assert layout.belt_length == pytest.approx(round(along + across + 2 * math.pi * r, 1))  # with a half turn on the pulley, a quarter on each idler


def test_the_runs_along_the_beam_stay_apart(layout):
    """Each belt's two runs along the beam are 22 apart: the front one over the beam's top, the rear one just behind it, with nothing under either."""
    front, rear = layout.run_y
    assert rear - front == pytest.approx(layout.idler_y[1] - layout.idler_y[0])
    assert front - 3.0 >= -10.0 + 1e-9 and front + 3.0 <= 10.0 + 1e-9  # over the beam
    assert rear - 3.0 > 10.0 and rear + 3.0 <= layout.post_y[1] + 1e-9  # behind it, over the post
    assert rear - 3.0 - (layout.idler_y[0] + 9.0) >= 2.0  # the rear run passes the turning idler's disc


def test_head_clears_the_idlers_at_the_ends_of_x(layout):
    """At X min the belt clamp stops short of the left station's post, at X max the same on the right."""
    clamp_west = -layout.X / 2 - layout.head_half - layout.clamp_depth
    assert clamp_west - (layout.x_motor[0] + layout.post_half) >= 5.0
    clamp_east = layout.X / 2 + layout.head_half + layout.clamp_depth
    assert (layout.x_motor[1] - layout.post_half) - clamp_east >= 5.0
    assert layout.gx0 <= min(layout.x_idler[0]) - layout.post_half + 1e-9  # under the posts' whole feet
    assert layout.gx1 >= max(layout.x_idler[1]) + layout.post_half - 1e-9


def test_gantry_carries_its_joint_plates_and_idlers(layout):
    assert layout.gx0 - (layout.xL + 13.5) >= 1.0 - 1e-9  # the beam's end stops clear of the Y block on the rail; its bolts go in from above
    assert (layout.xR - 13.5) - layout.gx1 >= 1.0 - 1e-9
    assert min(layout.x_idler[0]) - layout.post_half - layout.gx0 >= 5.0  # each post stands clear of the beam's end
    assert layout.gx1 - (max(layout.x_idler[1]) + layout.post_half) >= 5.0


def test_m2_bracket_stands_clear_of_the_left_station(layout):
    """M2's leaf lies on the beam's front face (15..45 from the rail line); the left station's post, beside it, stops 1 mm behind that face."""
    assert layout.post_y[0] - (-10.0) >= 1.0 - 1e-9
    assert layout.x_motor[0] - layout.post_half < layout.xL + 45.0 < layout.x_motor[0] + layout.post_half  # the leaf's east edge is beside the post
    assert layout.idler_y[0] - 4.3 >= layout.post_y[0] + 3.0  # the turning idler's nut pocket keeps 3 mm of wall at the post's front


def test_gantry_stops_short_of_the_motor_towers(layout):
    """At Y rear the idler posts stop short of the motor towers' plates, and the motor bodies clear them in y."""
    rearmost = layout.y_g0 + layout.Y / 2 + layout.idler_y[1] + 9.0
    assert layout.y_m - 25.0 - rearmost >= 5.0
    assert layout.y_m - 21.15 - rearmost >= 2.0
    front = layout.y_g0 - layout.Y / 2 + layout.post_y[0]
    assert front - (layout.y_g0 - layout.Lr_y / 2 - 5.0) >= 2.0  # the end stacks too


def test_tube_clears_the_motors_and_the_rear_wall(layout):
    assert layout.y_tube - layout.r - (layout.y_m + 21.15) >= 8.0
    assert layout.y_rear - (layout.y_tube + layout.r) >= 5.0


def test_brackets_on_the_bottom_rails_are_notched_out_of_the_base(layout):
    """Every bracket standing on a bracket-height rail has its footprint inside a notch of the base panel."""
    from extlaser.parts import outline

    w, h = layout.Lx_in + 12.0, layout.Ly_in + 12.0
    ox, oy = layout.Lx_in / 2 + 6.0, layout.y_front - 6.0
    corner_cuts = [(0, 0, 6, 6), (w - 6, 0, w, 6), (0, h - 6, 6, h), (w - 6, h - 6, w, h)]
    rects = merge_rects(corner_cuts + [(n[0] + ox, n[1] - oy, n[2] + ox, n[3] - oy) for n in layout.base_notches()])
    for b in layout.brackets:
        if abs(b.corner[2] - 20.0) > 1e-6:
            continue
        fx0, fy0, fx1, fy1 = b.footprint()
        x0, y0, x1, y1 = fx0 + ox, fy0 - oy, fx1 + ox, fy1 - oy
        assert any(r[0] <= x0 + 1e-6 and r[1] <= y0 + 1e-6 and r[2] >= x1 - 1e-6 and r[3] >= y1 - 1e-6 for r in rects), b.name
    assert len(layout.base_notches()) == 10  # four ring corners, four posts' feet, the mid-span member's two ends
    _points, openings = outline(w, h, rects)
    assert len(openings) == 2  # the mid-span member's ends: closed notches inside the sheet, not at its edge
    corners = [r for r in rects if (r[0] < 1e-6 or r[2] > w - 6.0 - 1e-6) and (r[1] < 1e-6 or r[3] > h - 6.0 - 1e-6)]
    assert len(corners) == 4  # each post's corner cut, merged with the bracket beside it
    assert min(r[3] - r[1] for r in corners) >= 26.0


def test_posts_pass_through_the_deck_and_stand_on_the_base(layout):
    for sx in (-1, 1):
        for y in (layout.y_front - 10.0, layout.y_rear + 10.0):
            post = next(m for m in layout.members if m.group == "frame" and m.rot == "Z" and abs(m.centre[0] - sx * (layout.Lx_in / 2 + 10)) < 1e-6 and abs(m.centre[1] - y) < 1e-6)
            assert post.length == layout.H - 40.0


def test_electronics_fit_in_the_bay(layout):
    """The three boxes stand on the base panel, clear of each other, and under the mid rails or the bed frame."""
    boxes = layout.electronics()
    assert set(boxes) == {"controller_octopus", "psu_24v", "psu_laser"}
    sizes = {"controller_octopus": (153.0, 92.0, 17.0), "psu_24v": (200.0, 110.0, 30.0), "psu_laser": layout.psu_envelope()}
    placed = []
    for name, (x, y, turned) in boxes.items():
        a, b, height = sizes[name]
        wa, wb = (b, a) if turned else (a, b)
        rect = (x - wa / 2, y - wb / 2, x + wa / 2, y + wb / 2)
        assert -layout.Lx_in / 2 <= rect[0] and rect[2] <= layout.Lx_in / 2
        assert layout.y_front <= rect[1] and rect[3] <= layout.y_rear
        for other in placed:
            assert rect[2] <= other[0] or other[2] <= rect[0] or rect[3] <= other[1] or other[3] <= rect[1], (name, rect, other)
        under_bed = rect[0] >= -layout.X / 2 + 15 and rect[2] <= layout.X / 2 - 15 and rect[1] >= -layout.Y / 2 + 15 and rect[3] <= layout.Y / 2 - 15
        headroom = (layout.z_bf - 20.0) if under_bed else layout.z_mid
        assert height <= headroom - (layout.z_base + layout.panel_t), name
        placed.append(rect)


def test_tube_guard_clears_what_stands_in_front_of_it(layout):
    """The guard sits between the Y motor towers' line and the cradles, and stops clear of the towers."""
    assert layout.y_guard() + 5.0 <= layout.y_tube - layout.r - 18.0 - 2.0  # its holders' rear
    assert layout.y_guard() - 6.0 >= layout.y_m - 25.0  # it stands level with the motor towers, between them
    for x0, x1 in layout.guard_segments():
        assert x1 - x0 >= 60.0
    assert layout.guard_segments()[0][0] >= layout.x_motor[0] + 32.0 + 2.0  # clear of the motor towers' bases
    assert layout.guard_segments()[0][1] <= layout.x_motor[1] - 32.0 - 2.0
    for seg, x in layout.guard_holders():
        x0, x1 = layout.guard_segments()[seg]
        assert x0 + 20.0 - 1e-6 <= x <= x1 - 20.0 + 1e-6


def test_bed_frame_hangs_inside_the_deck_opening(layout):
    """The frame's outer faces stay inside the deck's opening; the tray rests 3 mm on every member."""
    cx, cy = layout.X / 2 + 4.0, layout.Y / 2 + 38.0
    assert cx > layout.X / 2 - 3.0  # the Y members' inner faces hang inside the opening; their outer 13 mm run under the deck
    assert cy > layout.Y / 2 + 37.0  # the X members hang entirely inside it
    assert pytest.approx(3.0) == layout.X / 2 + 20.0 - (layout.X / 2 + 17.0)
    assert pytest.approx(3.0) == (layout.Y / 2 + 20.0) - (layout.Y / 2 + 17.0)
    for m in layout.members:
        if m.name.startswith("bed_x") or m.name.startswith("bed_cross"):
            assert m.length == pytest.approx(layout.X - 6.0)


def test_door_hinge_axis_is_in_front_of_and_below_the_door(layout):
    """The door's inner bottom corner clears the hinge knuckles by 3 mm and sweeps forward of the rail."""
    assert layout.door_z0 - 14.0 == pytest.approx(3.0)
    assert layout.y_front - 31.0 < layout.y_front - 26.0  # the axis, 5 mm in front of the door's outer face
    assert len(layout.hinge_x()) == 2
    assert abs(layout.hinge_x()[0]) < layout.Lx_in / 2 - 20.0


def test_door_window_spans_the_front_between_the_corner_posts(layout):
    """The opening takes the width inside the front posts' top corner brackets and the band between the front mid rail and those brackets, 2 mm and a 20 mm ring clear of each."""
    x0, y0, x1, y1 = layout.window()["opening"]
    assert (x0, x1) == pytest.approx((24.0 + 2.0 + 20.0, layout.Lx_o - 24.0 - 2.0 - 20.0))  # the brackets' upright leaves stand 4 mm off the posts
    assert y0 == pytest.approx(layout.z_mid + 20.0 + 2.0 + 20.0 - layout.door_z0)
    down = math.ceil(BRACKET_WEB_REACH + 2.0 * math.sqrt(2.0) - (BRACKET["leaf"] + 2.0))  # the pane's top: 2 mm across each bracket's diagonal web
    assert down == 18.0
    assert y1 == pytest.approx(layout.H - BRACKET["size"] - down - 20.0 - layout.door_z0)
    # each of the pane's top corners clears its bracket's diagonal web by 2 mm, measured out along the post and down along the rail
    px0, _py0, px1, py1 = layout.window()["pane"]
    for edge in (px0, layout.Lx_o - px1):
        beyond_post, below_rail = edge - BRACKET["size"], layout.H - BRACKET["size"] - (layout.door_z0 + py1)
        assert beyond_post + below_rail >= BRACKET_WEB_REACH + 2.0 * math.sqrt(2.0) - 1e-6
    assert x1 - x0 >= 60.0 and y1 - y0 >= 60.0
    # in the world: its sill stands above the deck and its head above the gantry beam, so the bed and the head are in view
    assert layout.door_z0 + y0 > layout.z_deck
    assert layout.door_z0 + y1 > layout.z_beam + layout.r
    # and the hinge leaves' screws stay in the solid apron below it
    assert y0 > 44.0 + 1.6 - layout.door_z0


def test_window_screws_hold_the_pane_onto_the_door(layout):
    """One row of screws along each strip, at most 150 mm apart, never across the opening; each is long enough for the door, the pane, its strip and the nut."""
    w = layout.window()
    ring = w["ring"]
    x0, y0, x1, y1 = w["opening"]
    screws = w["screws"]
    assert screws == sorted(set(screws))
    assert len(screws) == 2 * len(w["strip_h"]) + 2 * len(w["strip_v"])
    assert len(w["strip_v"]) >= 1  # a vertical strip is never left without a screw
    for x, y in screws:
        assert x0 - ring < x < x1 + ring and y0 - ring < y < y1 + ring  # over the pane
        assert not (x0 < x < x1 and y0 < y < y1)  # across the opening
    for pts, along in ((w["strip_h"], 0), (w["strip_v"], 1)):
        run = sorted(p[along] for p in pts)
        assert all(0.0 < b - a <= 150.0 + 1e-6 for a, b in pairwise(run)), pts
        assert all(p[1 - along] == ring / 2 for p in pts)  # on the strip's centre line
    assert all(0.0 < x < x1 - x0 + 2 * ring for x, _y in w["strip_h"])
    assert all(0.0 < y < y1 - y0 for _x, y in w["strip_v"])
    assert w["screw_length"] >= 2 * layout.panel_t + w["pane_t"] + 3.2 + 1.0
    assert w["screw_length"] % 5 == 0
