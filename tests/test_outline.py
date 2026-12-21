"""The sheet outline: notches at edges, corners cut, openings inside."""
import pytest

from extlaser.parts import _number, merge_rects, outline


def area(pts, w, h):
    """The shoelace area of an outline, reading its W and H expressions as w and h."""
    v = [(_number(a, w, h), _number(b, w, h)) for a, b in pts]
    return sum(v[i][0] * v[(i + 1) % len(v)][1] - v[(i + 1) % len(v)][0] * v[i][1] for i in range(len(v))) / 2


@pytest.mark.parametrize(
    "notches,expected_area,openings",
    [
        ([], 8000, []),
        ([(0, 0, 6, 6), (94, 0, 100, 6), (0, 74, 6, 80), (94, 74, 100, 80)], 7856, []),  # the four corners cut 6 x 6
        ([(0, 0, 6, 6), (6, 0, 26, 6), (6, 6, 26, 26), (30, 0, 50, 20), (90, 30, 100, 50), (60, 50, 80, 70)], 6724, [(60, 50, 80, 70)]),
        ([(0, 74, 6, 80), (0, 50, 6, 74), (0, 0, 6, 6)], 7784, []),
        ([(10, 0, 20, 5), (60, 0, 70, 8), (40, 70, 60, 80), (30, 30, 45, 45)], 7670, [(30, 30, 45, 45)]),
        ([(40, 0, 60, 3)], 7940, []),
    ],
)
def test_area_taken_by_notches(notches, expected_area, openings):
    pts, opened = outline(100, 80, notches)
    assert area(pts, 100, 80) == pytest.approx(expected_area)  # positive: counter-clockwise
    assert opened == openings


def test_notch_that_splits_the_sheet_is_refused():
    with pytest.raises(ValueError, match="in two"):
        outline(100, 80, [(40, 0, 60, 80)])


def test_touching_rectangles_merge():
    """A bracket beside a corner cut is one notch, not two that share an edge."""
    assert merge_rects([(0, 0, 6, 6), (6, 0, 26, 6), (6, 6, 26, 26), (50, 50, 60, 60)]) == [(0.0, 0.0, 26.0, 26.0), (50.0, 50.0, 60.0, 60.0)]


def test_outline_follows_the_parameters():
    pts, _ = outline(100, 80, [])
    assert pts == [(0.0, 0.0), ("W", 0.0), ("W", "H"), (0.0, "H")]
    pts, _ = outline(100, 80, [(94, 74, 100, 80)])  # the far corner cut: its point is gone, the rest stay
    assert ("W", "H") not in pts
    assert ("W", 0.0) in pts and (0.0, "H") in pts
