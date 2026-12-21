"""Every placement's rotation, read back as what it does to a part's axes."""
import math
import random

from extlaser.assembly import MIRROR_M3, _mirror_v, rotation
from extlaser.dsl import ROT, axis_angle


def turned(axis, angle, v):
    """Where a rotation about `axis` by `angle` (radians) carries the vector v."""
    c, s = math.cos(angle), math.sin(angle)
    dot = sum(n * x for n, x in zip(axis, v, strict=True))
    return tuple(v[i] * c + (axis[(i + 1) % 3] * v[(i + 2) % 3] - axis[(i + 2) % 3] * v[(i + 1) % 3]) * s + axis[i] * dot * (1 - c) for i in range(3))


def close(a, b):
    return all(abs(x - y) < 1e-9 for x, y in zip(a, b, strict=True))


LOCAL_AXES = ((1, 0, 0), (0, 1, 0), (0, 0, 1))


def test_named_placements_carry_each_local_axis_to_its_place():
    for axes in ROT.values():
        axis, angle = axis_angle(*axes)
        assert close(axis, axis) and abs(sum(a * a for a in axis) - 1.0) < 1e-9  # a unit axis
        for local, image in zip(LOCAL_AXES, axes, strict=True):
            assert close(turned(axis, angle, local), image), axes


def test_mirrors_face_the_way_the_beam_goes():
    """A mirror's reflecting face (its local +Z) is the normal given for it, to four decimals."""
    for axes, normal in ((_mirror_v(1, -1), (1, -1, 0)), (_mirror_v(1, 1), (1, 1, 0)), (MIRROR_M3, (-1, 0, -1))):
        axis, angle = rotation(axes)
        n = math.sqrt(sum(c * c for c in normal))
        assert close(turned(axis, angle, (0, 0, 1)), tuple(c / n for c in normal))


def test_half_turns():
    for k in range(3):  # a half turn about each axis in turn
        images = [tuple(1.0 if i == j else 0.0 for i in range(3)) for j in range(3)]
        for j in range(3):
            if j != k:
                images[j] = tuple(-x for x in images[j])
        axis, angle = axis_angle(*images)
        assert abs(angle - math.pi) < 1e-9
        for local, image in zip(LOCAL_AXES, images, strict=True):
            assert close(turned(axis, angle, local), image)


def test_random_rotations():
    rng = random.Random(7)
    for _ in range(500):
        a, b, c = (rng.uniform(0, 2 * math.pi) for _ in range(3))
        ca, sa, cb, sb, cc, sc = math.cos(a), math.sin(a), math.cos(b), math.sin(b), math.cos(c), math.sin(c)
        m = [[cb * cc, -cb * sc, sb], [sa * sb * cc + ca * sc, -sa * sb * sc + ca * cc, -sa * cb], [-ca * sb * cc + sa * sc, ca * sb * sc + sa * cc, ca * cb]]
        images = tuple(tuple(m[i][j] for i in range(3)) for j in range(3))
        axis, angle = axis_angle(*images)
        for local, image in zip(LOCAL_AXES, images, strict=True):
            assert close(turned(axis, angle, local), image)
