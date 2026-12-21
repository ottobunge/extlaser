"""Slice an STL with a plane and print the section as ASCII: see a printed part's true shape without a CAD program.

    python tools/stlslice.py path/to/part.stl z 10 0.4        # the plane z = 10 mm, 0.4 mm per character
    python tools/stlslice.py path/to/part.stl x 0 1

Each '#' is a point the mesh encloses (a ray cast from it along +Z crosses an
odd number of triangles).  The second coordinate is the slice position; the
third the character size in mm.
"""
import re
import struct
import sys


def load(path):
    """The triangles of an STL, binary or ASCII: a list of three (x, y, z) tuples each."""
    with open(path, "rb") as handle:
        data = handle.read()
    if data[:5] == b"solid" and b"facet" in data[:400]:
        vertex = re.compile(rb"vertex\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)")
        points = [tuple(float(x) for x in match) for match in vertex.findall(data)]
        return [points[i : i + 3] for i in range(0, len(points) - len(points) % 3, 3)]
    count = struct.unpack("<I", data[80:84])[0]
    triangles = []
    for i in range(count):
        flat = struct.unpack_from("<9f", data, 84 + 50 * i + 12)  # after the normal: three vertices
        triangles.append([flat[0:3], flat[3:6], flat[6:9]])
    return triangles


def inside(tris, p):
    # parity along +Z
    x, y, z = p
    c = 0
    for a, b, d in tris:
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = a, b, d
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(den) < 1e-12:
            continue
        l0 = ((y1 - y2) * (x - x2) + (x2 - x1) * (y - y2)) / den
        l1 = ((y2 - y0) * (x - x2) + (x0 - x2) * (y - y2)) / den
        l2 = 1 - l0 - l1
        if l0 > 1e-9 and l1 > 1e-9 and l2 > 1e-9:
            zz = l0 * z0 + l1 * z1 + l2 * z2
            if zz > z:
                c += 1
    return c % 2 == 1

def main():
    path, axis, position = sys.argv[1], sys.argv[2], float(sys.argv[3])
    step = float(sys.argv[4]) if len(sys.argv) > 4 else 0.5
    tris = load(path)
    points = [p for triangle in tris for p in triangle]
    lo = [min(p[i] for p in points) for i in range(3)]
    hi = [max(p[i] for p in points) for i in range(3)]
    ai = "xyz".index(axis)
    u, v = [i for i in range(3) if i != ai]
    print(f"{path}: bbox {[f'{x:.2f}' for x in lo]} .. {[f'{x:.2f}' for x in hi]}; slice {axis}={position}; rows = axis {'xyz'[v]} descending, cols = axis {'xyz'[u]}")
    rows_count = int((hi[v] - lo[v]) / step) + 1
    columns = int((hi[u] - lo[u]) / step) + 1
    for j in range(rows_count, -1, -1):
        second = lo[v] + j * step
        row = "".join("#" if inside(tris, [position if k == ai else (lo[u] + i * step if k == u else second) for k in range(3)]) else "." for i in range(columns))
        print(row)


if __name__ == "__main__":
    main()
