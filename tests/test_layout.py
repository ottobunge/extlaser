"""What must hold for every set of inputs, whoever enters them."""
import json
import math
from itertools import pairwise
from pathlib import Path

import pytest

from extlaser.layout import BRACKET, BRACKET_WEB_REACH, FRAME_STEP_MM, HINGE_END_INSET_MM, HOME_ROOM_MM, LIMITS, RAIL_BLOCK_LENGTH, Layout, Spec, ceil_to, fill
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
    """The coupler leaves the nut its full Z homing allowance."""
    carriage_top = layout.z_lens0 + layout.Z + 16.0 + 3.0
    coupler_bottom = layout.z_beam - 24.0 - 26.0
    assert coupler_bottom - carriage_top >= HOME_ROOM_MM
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
    assert layout.H_in >= max(layout.z_beam + layout.r + 25.0, layout.z_xface + 40.0 + 25.0)
    assert layout.Lx_in % 5 == 0 and layout.Ly_in % 5 == 0 and layout.H_in % 5 == 0
    assert layout.Lr_y >= layout.Y + RAIL_BLOCK_LENGTH + 2 * HOME_ROOM_MM
    assert layout.Lr_x >= layout.X + RAIL_BLOCK_LENGTH + 2 * HOME_ROOM_MM


def test_y_rails_carry_the_blocks_over_the_whole_travel(layout):
    """The blocks reach 20 mm past the bed's edge at each end; the rails reach 5 mm past them."""
    low = layout.y_g0 - layout.Y / 2 - 20.0
    high = layout.y_g0 + layout.Y / 2 + 20.0
    assert layout.y_g0 - layout.Lr_y / 2 <= low - 5.0 + 1e-9
    assert layout.y_g0 + layout.Lr_y / 2 >= high + 5.0 - 1e-9
    assert layout.stack_y[0] <= layout.y_g0 - layout.Lr_y / 2 - 5.0 + 1e-9  # the stacks reach under the rails' ends
    assert layout.stack_y[1] >= layout.y_g0 + layout.Lr_y / 2 + 5.0 - 1e-9


def test_x_belt_and_stations_fit_on_the_beam(layout):
    west, east = layout.x_motor
    assert (west - layout.gx0, layout.gx1 - east) == pytest.approx((30.0, 30.0))
    assert west - layout.x_idler_mount_half - layout.idler_travel / 2 > layout.gx0
    assert east + layout.mount_half < layout.gx1
    assert layout.z_belt_x - layout.z_deck == pytest.approx(114.0)
    assert layout.z_belt_x - layout.belt_width / 2 > layout.z_gt
    front, rear = layout.run_y
    assert (front, rear) == pytest.approx((-3.1, 9.1))
    assert rear - front == pytest.approx(2 * layout.belt_pitch_r)
    assert front - layout.belt_t / 2 > -10.0
    assert rear + layout.belt_t / 2 < 10.0
    assert front + layout.belt_t / 2 < layout.x_clamp_back < rear - layout.belt_t / 2


def test_head_clears_the_stations_at_the_ends_of_x(layout):
    west, east = layout.x_motor
    clamp_west = -layout.X / 2 - layout.head_half - layout.clamp_depth
    clamp_east = layout.X / 2 + layout.head_half + layout.clamp_depth
    assert clamp_west - (west + layout.x_idler_mount_half + layout.idler_travel / 2) >= 9.0 - 1e-9
    assert (east - layout.mount_half) - clamp_east >= 10.0 - 1e-9
    assert layout.gx0 - (layout.xL + 13.5) >= 1.0  # the Y block's bolts go in from above
    assert (layout.xR - 13.5) - layout.gx1 >= 1.0


def test_y_belts_run_beside_the_end_stacks(layout):
    assert layout.z_belt_y - layout.z_deck == pytest.approx(47.0)
    assert layout.z_yblock - (layout.z_belt_y + layout.belt_width / 2) == pytest.approx(3.0)
    assert layout.y_m == pytest.approx(layout.Y / 2 + 115.0)
    assert layout.y_fid == pytest.approx(layout.y_g0 - layout.Y / 2 - 60.0)
    assert (layout.x_motor[0] - layout.xL, layout.xR - layout.x_motor[1]) == pytest.approx((45.0, 45.0))
    assert layout.y_drive_offset - 32.0 - 10.0 == pytest.approx(3.0)  # tower base to stack
    plate_under = layout.z_belt_y + layout.motor_lift - layout.motor_plate_t
    assert plate_under - (layout.z_belt_y + layout.pulley_half_height) == pytest.approx(2.0)
    assert layout.y_m - 25.0 - (layout.y_g0 + layout.Y / 2 + 25.0) == pytest.approx(15.0)
    assert layout.y_g0 - layout.Y / 2 - 25.0 - (layout.y_fid + 15.0) == pytest.approx(20.0)
    assert layout.y_g0 - layout.Y / 2 - 25.0 - (layout.y_fid + 15.0 + layout.idler_travel / 2) >= 17.0 - 1e-9


def test_belt_cut_lengths_follow_the_pitch_path_at_every_pose(layout):
    west, east = layout.x_motor
    idler, motor = layout.y_fid, layout.y_m
    half_wrap = math.pi * layout.belt_pitch_r
    depth = layout.clamp_depth
    seated_y = depth - layout.y_clamp_web / 2
    for fraction in (-0.5, -0.25, 0.0, 0.25, 0.5):
        cx = fraction * layout.X
        left_exit = cx - layout.head_half - depth
        right_exit = cx + layout.head_half + depth
        x_path = math.fsum((left_exit - west, east - right_exit, depth, depth, east - west, half_wrap, half_wrap))
        assert layout.belt_length == round(x_path, 1)
        cy = layout.y_g0 + fraction * layout.Y + layout.clamp_y
        front_leg = cy - depth - idler
        rear_leg = motor - (cy + depth)
        y_path = math.fsum((front_leg, rear_leg, seated_y, seated_y, motor - idler, half_wrap, half_wrap))
        assert layout.belt_length_y == round(y_path, 1)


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


@pytest.mark.parametrize(("spec_or_file", "size", "envelope", "electronics"), [
    (Spec(400, 300, 50, 50), (1120, 585), [1160, 625, 435], [(-463.5, -164, False), (-485, 145, True), (413.5, 142, True)]),
    (Spec(150, 150, 20, 40), (1170, 435), [1210, 475, 410], [(-488.5, -89, False), (-465, 115, False), (316, 105, False)]),
    (Spec(1500, 1500, 80, 50), (1835, 1785), [1875, 1825, 465], [(-658.5, -689, False), (-635, 680, False), (632, 667.5, False)]),
    ("default.json", (1120, 585), [1160, 625, 435], [(-463.5, -164, False), (-485, 145, True), (413.5, 142, True)]),
    ("k40-size-40w.json", (1020, 485), [1060, 525, 415], [(-413.5, -114, False), (-435, 95, True), (391, 130, False)]),
    ("bed-600x400-80w.json", (1520, 695), [1560, 735, 470], [(-663.5, -214, False), (-640, 240, False), (573.5, 212.5, False)]),
])
def test_electronics_that_fit_keep_the_original_layout(spec_or_file, size, envelope, electronics):
    spec = spec_or_file
    if isinstance(spec, str):
        spec = Spec.from_dict(json.loads((Path(__file__).resolve().parents[1] / "machines" / spec).read_text()))
    layout = Layout(spec)
    assert layout.electronics_growth == (0, 0)
    assert (layout.Lx_in, layout.Ly_in) == size
    assert layout.summary()["envelope_mm"] == envelope
    assert layout.electronics() == dict(zip(("controller_octopus", "psu_24v", "psu_laser"), electronics, strict=True))


@pytest.mark.parametrize(("spec", "growth"), [
    (Spec(400, 100, 50, 50), (15, 0)),
    (Spec(1500, 100, 80, 150), (0, 215)),
])
def test_electronics_choose_the_first_feasible_growth(spec, growth):
    layout = Layout(spec)
    assert (spec.x_travel, spec.y_travel, spec.z_travel) == (layout.X, layout.Y, layout.Z)
    assert layout.electronics_growth == growth
    assert all(delta >= 0 and delta % FRAME_STEP_MM == 0 for delta in growth)
    assert Layout(spec).electronics() == layout.electronics()
    start_width, start_depth = layout.Lx_in - growth[0], layout.Ly_in - growth[1]
    steps = int(sum(growth) / FRAME_STEP_MM)
    for total in range(steps + 1):
        earlier = total + 1 if total < steps else int(growth[0] / FRAME_STEP_MM)
        for x_steps in range(earlier):
            assert layout._place_electronics(start_width + x_steps * FRAME_STEP_MM,
                                             start_depth + (total - x_steps) * FRAME_STEP_MM, grown=total > 0) is None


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
    cx, cy = layout.deck_open_half
    assert layout.X / 2 + HOME_ROOM_MM < cx < layout.X / 2 + 20.0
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
    left, right = layout.hinge_x()
    assert left - layout.door_x0 == pytest.approx(HINGE_END_INSET_MM)
    assert layout.Lx_o / 2 - right == pytest.approx(HINGE_END_INSET_MM)
    assert max(abs(left), abs(right)) + 32.5 < layout.Lx_in / 2


def test_door_window_spans_between_the_fascia_and_the_right_post(layout):
    """The opening lies above the front mid rail, inside the right post and the door's seam strips."""
    x0, y0, x1, y1 = layout.window()["opening"]
    assert (x0, x1) == pytest.approx((6.0 + 20.0, layout.door_w - 24.0 - 2.0 - 20.0))
    assert y0 == pytest.approx(layout.z_mid + 20.0 + 2.0 + 20.0 - layout.door_z0)
    down = math.ceil(BRACKET_WEB_REACH + 2.0 * math.sqrt(2.0) - (BRACKET["leaf"] + 2.0))  # the pane's top: 2 mm across each bracket's diagonal web
    assert down == 18.0
    assert y1 == pytest.approx(layout.H - BRACKET["size"] - down - 20.0 - layout.door_z0)
    # each of the pane's top corners clears its bracket's diagonal web by 2 mm, measured out along the post and down along the rail
    px0, _py0, px1, py1 = layout.window()["pane"]
    assert px0 == 6.0
    for edge in (px0 + layout.fascia_w + layout.door_gap, layout.door_w - px1):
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
