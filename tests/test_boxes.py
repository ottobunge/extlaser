"""The static frame's fit, from its boxes alone (no CAD kernel needed)."""
from extlaser.boxes import frame_boxes, overlaps

# Pairs that touch by design and are seen to elsewhere: the base and deck are
# notched around the posts and the brackets standing on the bottom rails.
COVERED = (("post_", ("base", "deck_")), ("bracket_", ("base",)))


def permitted(a: str, b: str) -> bool:
    return any((a.startswith(x) and b.startswith(y)) or (b.startswith(x) and a.startswith(y)) for x, y in COVERED)


def test_nothing_in_the_frame_runs_into_anything_else(layout):
    bad = [(a, b, v) for a, b, v in overlaps(frame_boxes(layout)) if not permitted(a, b)]
    assert bad == []


def test_moving_gantry_is_clear_of_the_frame_at_rest(layout):
    bad = [(a, b, v) for a, b, v in overlaps(frame_boxes(layout, with_moving=True)) if not permitted(a, b) and "gantry" in (a, b)]
    assert bad == []


def test_frame_boxes_cover_every_member_and_bracket(layout):
    boxes = frame_boxes(layout)
    names = [b[0] for b in boxes]
    assert sum(1 for m in layout.members if m.group == "frame" and m.name in names) == sum(1 for m in layout.members if m.group == "frame")
    assert names.count(layout.brackets[0].name) == 2  # a bracket is its two leaves
