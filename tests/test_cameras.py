"""The cameras, and the reading of what was drawn: from arithmetic and made-up pixels alone (no CAD kernel needed)."""
import itertools
import math
import random
import struct
import zlib

import pytest

from extlaser import cad

FILL = 0.9
ANGLES = {
    "front": (0.0, 0.0),
    "right": (-math.pi / 2, 0.0),
    "above": (0.0, math.radians(80.0)),
    "near corner": (-math.pi / 4, math.radians(30.0)),
    "yawed up": (2.3, -0.4),
    "yawed down": (-2.9, 1.2),
}
BOXES = [((0.0, 0.0, 0.0), (1200.0, 650.0, 400.0)), ((-40.0, 300.0, 100.0), (80.0, 700.0, 260.0)), ((300.0, -900.0, 420.0), (700.0, -600.0, 900.0))]


def to_eye(angle: tuple[float, float]) -> tuple[float, float, float]:
    """From the target towards the eye, the way the kernel places it."""
    return (-math.sin(angle[0]) * math.cos(angle[1]), -math.cos(angle[0]) * math.cos(angle[1]), math.sin(angle[1]))


def corners(boxes: list[cad.Box]) -> list[tuple[float, float, float]]:
    return [(box[i][0], box[j][1], box[k][2]) for box in boxes for i, j, k in itertools.product((0, 1), repeat=3)]


def depth(cam: dict, point: tuple[float, float, float], angle: tuple[float, float]) -> float:
    """How far in front of the eye a point lies."""
    return cam["distance"] - sum((point[i] - cam["target"][i]) * e for i, e in enumerate(to_eye(angle)))


def dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def project(cam: dict, point: tuple[float, float, float], width: int, height: int) -> tuple[float, float]:
    """Where the kernel puts a point on the picture: across and up, each from -1 at one edge to 1 at the other."""
    yaw, pitch, distance = cam["yaw"], cam["pitch"], cam["distance"]
    forward = tuple(-v for v in to_eye((yaw, pitch)))
    up = tuple(z - forward[2] * f for z, f in zip((0.0, 0.0, 1.0), forward, strict=True))
    size = math.sqrt(dot(up, up))
    up = tuple(v / size for v in up)
    right = (forward[1] * up[2] - forward[2] * up[1], forward[2] * up[0] - forward[0] * up[2], forward[0] * up[1] - forward[1] * up[0])
    p = tuple(point[i] - cam["target"][i] for i in range(3))
    reach = math.tan(cam["fov"] / 2) * (distance - dot(p, to_eye((yaw, pitch)))) if cam["fov"] else 0.4 * distance
    return dot(p, right) / (reach * width / height), dot(p, up) / reach


def extents(cam: dict, boxes: list[cad.Box], width: int, height: int) -> tuple[float, float, float, float]:
    """How far the corners of the boxes reach over the picture: left, right, bottom, top."""
    xs, ys = zip(*(project(cam, c, width, height) for c in corners(boxes)), strict=True)
    return min(xs), max(xs), min(ys), max(ys)


@pytest.mark.parametrize("width,height", [(1600, 1100), (800, 800), (640, 960)])
@pytest.mark.parametrize("fov", [0.0, math.radians(24.0), math.radians(50.0)], ids=["flat", "narrow", "wide"])
@pytest.mark.parametrize("angle", list(ANGLES.values()), ids=list(ANGLES))
def test_every_picture_holds_every_corner_as_full_as_asked_and_round_the_middle(width, height, fov, angle):
    cam = cad.camera(BOXES, yaw=angle[0], pitch=angle[1], width=width, height=height, fill=FILL, fov=fov)
    left, right, bottom, top = extents(cam, BOXES, width, height)
    assert max(abs(v) for v in (left, right, bottom, top)) <= FILL + 1e-5  # nothing runs off
    assert max(abs(v) for v in (left, right, bottom, top)) == pytest.approx(FILL, abs=1e-5)  # as full as asked: no nearer eye would do
    assert left == pytest.approx(-right, abs=1e-5) and bottom == pytest.approx(-top, abs=1e-5)  # centred both ways
    assert all(depth(cam, c, angle) > 0 for c in corners(BOXES))  # the eye is outside the boxes, looking at them


def test_a_flat_picture_of_a_single_box_is_centred_on_it_and_no_further_away_than_it_needs_to_be():
    box = [((0.0, 0.0, 0.0), (1200.0, 650.0, 400.0))]
    wide = cad.camera(box, yaw=0.0, pitch=0.0, width=1600, height=1100, fill=FILL)
    assert wide["target"] == [600.0, 325.0, 200.0]
    assert (wide["yaw"], wide["pitch"], wide["fov"]) == (0.0, 0.0, 0.0)
    assert wide["distance"] == pytest.approx(600.0 * 1100 / 1600 / (0.4 * FILL), abs=0.001)  # the box is the full width of the picture
    assert extents(wide, box, 1600, 1100) == pytest.approx((-FILL, FILL, -FILL * 200.0 * 1600 / 1100 / 600.0, FILL * 200.0 * 1600 / 1100 / 600.0), abs=1e-5)
    tall = cad.camera(box, yaw=0.0, pitch=0.0, width=400, height=1100, fill=FILL)
    assert tall["distance"] == pytest.approx(600.0 / (0.4 * FILL * 400 / 1100), abs=0.001)  # a tall picture: its width still has to hold the box
    letterbox = cad.camera(box, yaw=0.0, pitch=0.0, width=4000, height=1100, fill=FILL)
    assert letterbox["distance"] == pytest.approx(200.0 / (0.4 * FILL), abs=0.001)  # a very wide one: its height is what limits
    assert extents(letterbox, box, 4000, 1100) == pytest.approx((-3.0 * FILL * 1100 / 4000, 3.0 * FILL * 1100 / 4000, -FILL, FILL), abs=1e-5)


def test_a_corner_picture_is_drawn_in_perspective_from_over_the_front_right():
    box = [((0.0, 0.0, 0.0), (1200.0, 650.0, 400.0))]
    angle = (-math.pi / 4, math.radians(30.0))
    cam = cad.camera(box, yaw=angle[0], pitch=angle[1], width=1600, height=1100, fill=FILL, fov=math.radians(24.0))
    assert cam["fov"] == pytest.approx(math.radians(24.0))
    eye = [cam["target"][i] + cam["distance"] * e for i, e in enumerate(to_eye(angle))]
    assert eye[0] > 1200.0 and eye[1] < 0.0 and eye[2] > 400.0  # beyond the right wall, in front of the door side, over the lid

    def drawn(cam: dict, foot: tuple[float, float, float]) -> float:  # how tall the box's vertical edge above a foot is drawn
        return project(cam, (foot[0], foot[1], 400.0), 1600, 1100)[1] - project(cam, foot, 1600, 1100)[1]

    near, far = (1200.0, 0.0, 0.0), (0.0, 650.0, 0.0)  # the corner nearest the eye, and the one farthest from it
    assert drawn(cam, near) > drawn(cam, far)  # in perspective the nearer is drawn the larger
    flat = cad.camera(box, yaw=angle[0], pitch=angle[1], width=1600, height=1100, fill=FILL)
    assert drawn(flat, near) == pytest.approx(drawn(flat, far), abs=1e-9)  # in a flat picture both are the same


@pytest.mark.parametrize("pitch", [math.pi / 2, -math.pi / 2])
def test_a_camera_straight_overhead_has_no_up_to_hold_level_and_is_refused(pitch):
    with pytest.raises(ValueError, match="pitch"):
        cad.camera([((0.0, 0.0, 0.0), (1.0, 1.0, 1.0))], yaw=0.0, pitch=pitch, width=800, height=600)


def test_nothing_left_to_frame_is_refused():
    with pytest.raises(ValueError, match="nothing"):
        cad.camera([], yaw=0.0, pitch=0.0, width=800, height=600)


def test_a_section_keeps_what_lies_on_its_kept_side_and_drops_what_is_cut_away_wholly():
    boxes = [((0.0, 0.0, 0.0), (100.0, 50.0, 20.0)), ((120.0, 0.0, 0.0), (200.0, 50.0, 20.0)), ((60.0, 0.0, 0.0), (90.0, 50.0, 20.0))]
    assert cad.kept(boxes, "x=110.0") == [((0.0, 0.0, 0.0), (100.0, 50.0, 20.0)), ((60.0, 0.0, 0.0), (90.0, 50.0, 20.0))]
    assert cad.kept(boxes, "x=80.0") == [((0.0, 0.0, 0.0), (80.0, 50.0, 20.0)), ((60.0, 0.0, 0.0), (80.0, 50.0, 20.0))]  # a box it straddles is cut to the plane
    assert cad.kept(boxes, "x=80.0,flip") == [((80.0, 0.0, 0.0), (100.0, 50.0, 20.0)), ((120.0, 0.0, 0.0), (200.0, 50.0, 20.0)), ((80.0, 0.0, 0.0), (90.0, 50.0, 20.0))]
    assert cad.kept(boxes, "z=10.0") == [((0.0, 0.0, 0.0), (100.0, 50.0, 10.0)), ((120.0, 0.0, 0.0), (200.0, 50.0, 10.0)), ((60.0, 0.0, 0.0), (90.0, 50.0, 10.0))]
    assert cad.kept(boxes, "y=70.0,flip") == []  # nothing on the kept side
    for nonsense in ("x=80.0,sideways", "w=80.0", "x", "x=wide"):
        with pytest.raises(ValueError, match="section"):
            cad.kept(boxes, nonsense)


def png(width: int, height: int, pixels: list[list[tuple[int, ...]]], filters: list[int], channels: int = 3) -> bytes:
    """An 8-bit PNG (truecolour, or truecolour with alpha) around given pixels, each row stored with the filter named for it."""
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    rows = [b"".join(bytes(p) for p in row) for row in pixels]
    data = bytearray()
    for y, (row, kind) in enumerate(zip(rows, filters, strict=True)):
        above = rows[y - 1] if y else bytes(width * channels)
        data.append(kind)
        for i in range(len(row)):
            a, b, c = (row[i - channels], above[i], above[i - channels]) if i >= channels else (0, above[i], 0)
            if kind == 1:
                guess = a
            elif kind == 2:
                guess = b
            elif kind == 3:
                guess = (a + b) // 2
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                guess = a if pa <= pb and pa <= pc else b if pb <= pc else c
            else:
                guess = 0
            data.append((row[i] - guess) & 255)
    header = struct.pack(">IIBBBBB", width, height, 8, 6 if channels == 4 else 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(data))) + chunk(b"IEND", b"")


def background(y: int, height: int, channels: int) -> tuple[int, ...]:
    """The kernel's background gradient on one row of a picture."""
    base = 240 - 37 * y / (height - 1)
    return (round(base), round(base + 3), round(base + 7), 255)[:channels]


def picture(width: int, height: int, rectangle: tuple[int, int, int, int] | None, filters: list[int], channels: int = 3, seed: int = 7) -> tuple[list[list[tuple[int, ...]]], bytes]:
    """Pixels on the kernel's background gradient with a dark noisy subject inside the rectangle (left, top, right, bottom)."""
    rng = random.Random(seed)
    pixels = [[background(y, height, channels) for _ in range(width)] for y in range(height)]
    if rectangle:
        left, top, right, bottom = rectangle
        for y in range(top, bottom):
            for x in range(left, right):
                pixels[y][x] = tuple(rng.randrange(150) for _ in range(channels))
    return pixels, png(width, height, pixels, filters, channels)


@pytest.mark.parametrize("channels", [3, 4], ids=["truecolour", "with alpha"])
@pytest.mark.parametrize("kind", [0, 1, 2, 3, 4], ids=["none", "left", "above", "average", "Paeth"])
def test_a_picture_is_read_back_to_its_exact_pixels_whichever_way_its_rows_were_stored(tmp_path, kind, channels):
    pixels, packed = picture(24, 18, (5, 4, 15, 13), [kind] * 18, channels)
    path = tmp_path / "p.png"
    path.write_bytes(packed)
    width, height, read, flat = cad._png(path)
    assert (width, height, read) == (24, 18, channels)
    assert [tuple(flat[i:i + channels]) for i in range(0, len(flat), channels)] == [p for row in pixels for p in row]


def test_mixed_filters_across_the_rows_of_one_picture(tmp_path):
    pixels, packed = picture(30, 20, (8, 6, 22, 15), [y % 5 for y in range(20)])
    path = tmp_path / "p.png"
    path.write_bytes(packed)
    _w, _h, _c, flat = cad._png(path)
    assert [tuple(flat[i:i + 3]) for i in range(0, len(flat), 3)] == [p for row in pixels for p in row]


def test_a_picture_that_is_not_an_8_bit_uninterlaced_png_is_refused(tmp_path):
    path = tmp_path / "p.png"
    header = struct.pack(">IIBBBBB", 4, 4, 16, 2, 0, 0, 0)  # sixteen bits a channel
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + header + struct.pack(">I", zlib.crc32(b"IHDR" + header)))
    with pytest.raises(ValueError, match="8-bit"):
        cad._png(path)
    path.write_bytes(b"not a png at all")
    with pytest.raises(ValueError, match="PNG"):
        cad._png(path)


def test_what_was_drawn_is_measured_against_the_background_gradient(tmp_path):
    path = tmp_path / "p.png"
    path.write_bytes(picture(200, 120, (40, 30, 120, 80), [4] * 120)[1])
    assert cad.picture_extent(path) == {"width": 0.4, "height": round(50 / 120, 4), "ink": round(80 * 50 / (200 * 120), 4), "touching": []}
    path.write_bytes(picture(200, 120, (3, 3, 100, 50), [4] * 120)[1])  # close to the top left, but not at it
    assert cad.picture_extent(path)["touching"] == []
    path.write_bytes(picture(200, 120, (1, 1, 60, 20), [0] * 120)[1])  # run into the top left corner
    assert cad.picture_extent(path)["touching"] == ["left", "top"]
    path.write_bytes(picture(200, 120, (140, 100, 199, 119), [2] * 120)[1])  # and into the bottom right one
    assert cad.picture_extent(path)["touching"] == ["right", "bottom"]
    path.write_bytes(picture(200, 120, (0, 50, 200, 70), [3] * 120)[1])  # a band across the whole width of the picture
    assert cad.picture_extent(path) == {"width": 1.0, "height": round(20 / 120, 4), "ink": round(200 * 20 / (200 * 120), 4), "touching": ["left", "right"]}
    path.write_bytes(picture(200, 120, None, [1] * 120)[1])  # a picture of nothing but background
    assert cad.picture_extent(path) == {"width": 0.0, "height": 0.0, "ink": 0.0, "touching": []}


def test_a_background_the_renderer_rounded_off_its_line_is_not_mistaken_for_a_subject(tmp_path):
    """The kernel's gradient comes out of its renderer a level off the line here and there."""
    width, height = 160, 90
    pixels = []
    for y in range(height):
        base = 240 - 37 * y / (height - 1)
        pixels.append([tuple(round(base + (x * 7 + y * 3) % 3 - 1 + k) for k in (0, 3, 7)) for x in range(width)])
    path = tmp_path / "dither.png"
    path.write_bytes(png(width, height, pixels, [0] * height))
    assert cad.picture_extent(path) == {"width": 0.0, "height": 0.0, "ink": 0.0, "touching": []}
