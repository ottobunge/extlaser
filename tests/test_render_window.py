"""Check the published front picture without running the CAD kernel."""
from pathlib import Path

from extlaser import cad

FRONT = Path(__file__).resolve().parents[1] / "docs" / "renders" / "front.png"


def test_front_window_shows_interior_detail():
    width, height, channels, pixels = cad._png(FRONT)
    # This crop assumes the current 1600 x 1100 framing. The window opening
    # spans x=256..1457 and y=355..590. Keep clear of the frame and fasteners.
    assert (width, height) == (1600, 1100)
    colours = set()
    for y in range(375, 570):
        start = (y * width + 280) * channels
        stop = (y * width + 1430) * channels
        colours.update(pixels[i : i + 3] for i in range(start, stop, channels))
    assert len(colours) >= 32, f"Expected interior detail through the window, found {len(colours)} RGB colours"
