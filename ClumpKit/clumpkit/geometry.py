"""ClumpKit's Maya-independent geometry. Distances use centimetres in local space."""
from dataclasses import dataclass, replace
from math import cos, sin, sqrt, radians, isfinite
from bisect import bisect_right
import json
from pathlib import Path

EPS = 1e-8
X, Y, Z = (1., 0., 0.), (0., 1., 0.), (0., 0., 1.)
ORIGIN = (0., 0., 0.)
# HairDeck paper, Appendix A, head frame (rounded training medians).
FACE_WIDTH = .1276
FACE_TOP = (0., .4791, .0258)


def add(a, b):
    return (a[0]+b[0], a[1]+b[1], a[2]+b[2])


def sub(a, b):
    return (a[0]-b[0], a[1]-b[1], a[2]-b[2])


def mul(a, s):
    return (a[0]*s, a[1]*s, a[2]*s)


def dot(a, b):
    return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]


def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def length(a):
    return sqrt(dot(a, a))


def unit(a):
    n = length(a)
    if n < EPS:
        raise ValueError("A direction has zero length. Check the guide for overlapping points.")
    return mul(a, 1/n)


def mix(a, b, t):
    return add(mul(a, 1-t), mul(b, t))


def perp(v, tangent):
    n = sub(v, mul(tangent, dot(tangent, v)))
    if length(n) < EPS:
        return perp(min((X, Y, Z), key=lambda axis: abs(dot(axis, tangent))), tangent)
    return unit(n)


def distances(points):
    d = [0.]
    for a, b in zip(points, points[1:]):
        d.append(d[-1] + length(sub(b, a)))
    if d[-1] < EPS:
        raise ValueError("Guide has no length.")
    return d


def fractions(points):
    d = distances(points)
    return [s / d[-1] for s in d]


def interpolate(points, params, u):
    i = max(0, min(len(points)-2, bisect_right(params, u)-1))
    return mix(points[i], points[i+1], (u-params[i]) / max(EPS, params[i+1]-params[i]))


def resample(points, n):
    u = fractions(points)
    return [interpolate(points, u, i/(n-1)) for i in range(n)]


@dataclass
class Card:
    points: list
    widths: list
    depths: list
    direction: tuple
    shape: str = "square"
    colors: tuple = ()
    roll: float = 0.
    twist: float = 0.

    def flipped(self):
        def reflect(p):
            return (-p[0], p[1], p[2])
        # Reversing the width axis as well preserves the thicker side of a triangle.
        return replace(self, points=[reflect(p) for p in self.points],
                       direction=mul(reflect(self.direction), -1), roll=-self.roll, twist=-self.twist)


@dataclass
class Chain:
    joints: list
    stiffness: float = .45


@dataclass
class Mesh:
    vertices: list
    faces: list
    uv: list
    colors: list


def frames(points, root):
    """Rotation-minimising frame, transporting the width axis between tangents."""
    seg = [unit(sub(b, a)) for a, b in zip(points, points[1:])]
    tangents = [seg[0]]
    for a, b in zip(seg, seg[1:]):
        if dot(a, b) < -.9999:
            raise ValueError("A guide doubles back on itself. Smooth the fold first.")
        tangents.append(unit(add(a, b)))
    tangents.append(seg[-1])
    normal = perp(root, tangents[0])
    prev = tangents[0]
    for t in tangents:
        axis = cross(prev, t)
        # Shortest-arc rotation in vector form, followed by reprojection.
        if 1 + dot(prev, t) > EPS:
            q = cross(axis, normal)
            normal = add(add(normal, q), mul(cross(axis, q), 1/(1+dot(prev, t))))
        normal = perp(normal, t)
        yield normal, cross(normal, t)
        prev = t


def color_at(colors, v):
    x = max(0., min(len(colors)-1., v*len(colors)-.5))
    i = int(x)
    return mix(colors[i], colors[min(i+1, len(colors)-1)], x-i)


def sweep(card):
    """Quad sides and end caps. A narrow terminal ring avoids collapsed tip faces."""
    pts = card.points
    u = fractions(pts)
    verts, faces, uv, colors = [], [(0, 1, 2, 3)], [], []
    floor = max(max(card.widths) * .001, .0001)
    for i, (n, b) in enumerate(frames(pts, card.direction)):
        angle = radians(card.roll + u[i]*card.twist)
        w = add(mul(n, cos(angle)), mul(b, sin(angle)))
        h = sub(mul(b, cos(angle)), mul(n, sin(angle)))
        half = max(floor, card.widths[i]) * .5
        thick = max(floor, card.depths[i])
        # HairDeck's tangent stencil points back along longer cards.
        a, d = (.5, .5) if card.shape == "square" else (
            (1/6, 1/3) if len(pts) >= 5 else (1/3, 1/6))
        for axis, offset, s in ((w, half, 0.), (h, thick*a, .5),
                                (w, -half, 1.), (h, -thick*d, .5)):
            verts.append(add(pts[i], mul(axis, offset)))
            uv.append((s, u[i]))
            if card.colors:
                colors.append(color_at(card.colors, u[i]))
        if i:
            for j in range(4):
                k, m = 4*(i-1)+j, 4*(i-1)+(j+1)%4
                faces.append((k, k+4, m+4, m))
    k = len(verts)-4
    faces.append((k+3, k+2, k+1, k))
    return Mesh(verts, faces, uv, colors)


def from_curve(points, width, depth, shape="square", direction=X):
    u = fractions(points)
    # A full shoulder near the root, then a controlled falloff to the tip.
    profile = [(.68+.32*min(v/.24, 1)) * (1-.995*v**2.4) for v in u]
    return Card(points, [width*f for f in profile], [depth*f for f in profile],
                direction, shape)


def snap(card, target, reach=.35):
    """Move the root to target. Smoothly taper the correction over 'reach' of the arc."""
    delta = sub(target, card.points[0])
    def weight(u):
        t = min(1., u/reach)
        return 1 - t*t*(3-2*t)
    return replace(card, points=[add(p, mul(delta, weight(u)))
                                 for p, u in zip(card.points, fractions(card.points))])


def _number(value):
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError("Expected a finite number.")
    return float(value)


def _row(row, size):
    if not isinstance(row, list) or len(row) != size:
        raise ValueError("Expected a row of %d numbers." % size)
    return tuple(_number(v) for v in row)


def _read(path):
    if path.stat().st_size > 32*1024*1024:
        raise ValueError("Expected a HairDeck JSON file under 32 MiB.")
    with path.open(encoding="utf-8-sig") as stream:
        data = json.load(stream)
    if not isinstance(data, list):
        raise ValueError("%s should contain a list." % path.name)
    return data


def load_hairdeck(path, face_width):
    """Read the public image_to_hair.py seed files, not training/point-cloud data."""
    path = Path(path)
    if face_width <= 0 or not isfinite(face_width):
        raise ValueError("Face width must be positive.")
    scale = face_width/FACE_WIDTH

    def position(p):
        return mul(sub(p, FACE_TOP), scale)

    warnings, cards, chains = [], [], []
    data = _read(path)
    if not 1 <= len(data) <= 192:
        raise ValueError("Expected 1–192 cards in the image model output.")
    for i, item in enumerate(data):
        try:
            shape = item["shape"]
            if shape not in ("square", "triangle"):
                raise ValueError("Unknown cross-section.")
            if not 3 <= len(item["seq"]) <= 1024:
                raise ValueError("Invalid point count.")
            rows = [_row(row, 8) for row in item["seq"]]
            cols = [tuple(min(1., max(0., c)) for c in _row(row, 3))
                    for row in item.get("colors", [])]
            if len(cols) > 1024:
                raise ValueError("Too many colour samples.")
            keep = []
            for row in rows:
                if not keep or length(sub(row, keep[-1])) * scale > 1e-5:
                    keep.append(row)
            if len(keep) < 3 or max(p[3] for p in keep) <= 0:
                raise ValueError("Collapsed card.")
            c = Card([position(p) for p in keep], [max(0., p[3])*scale for p in keep],
                     [max(0., p[4])*scale for p in keep], rows[0][5:8], shape, cols)
            sweep(c)
            cards.append(c)
        except (KeyError, TypeError, ValueError) as e:
            warnings.append("Skipped card %d (%s)" % (i+1, e))
    if not cards:
        raise ValueError("No valid HairDeck image cards. " + warnings[0])
    if path.name.startswith("cards_seed"):
        buddy = path.with_name("chains_" + path.name[6:])
        if buddy.is_file():
            data = _read(buddy)
            if len(data) > 48:
                raise ValueError("Expected up to 48 HairDeck chains.")
            for i, item in enumerate(data):
                try:
                    if not 2 <= len(item["joints"]) <= 128:
                        raise ValueError("Invalid joint count.")
                    joints = [position(_row(j, 3)) for j in item["joints"]]
                    if min(length(sub(a, b)) for a, b in zip(joints, joints[1:])) < EPS:
                        raise ValueError("Duplicate joints.")
                    chains.append(Chain(joints, _number(item["stiffness"])))
                except (KeyError, TypeError, ValueError) as e:
                    warnings.append("Skipped chain %d (%s)" % (i+1, e))
    return cards, chains, warnings


def project(p, joints, d):
    """Closest distance and projected arc coordinate of p on a chain."""
    best = (float("inf"), 0.)
    for i, (a, b) in enumerate(zip(joints, joints[1:])):
        delta = sub(b, a)
        t = min(1., max(0., dot(sub(p, a), delta)/max(EPS**2, dot(delta, delta))))
        best = min(best, (length(sub(p, mix(a, b, t))), d[i]+t*(d[i+1]-d[i])))
    return best


def assign(card, chains, face_width, limit=.4):
    """Match along the last 60 percent of the lock, measured by arc length."""
    samples = resample(card.points, 16)[6:]
    best = (limit * face_width, -1)
    for idx, chain in enumerate(chains):
        d = distances(chain.joints)
        mean = sum(project(p, chain.joints, d)[0] for p in samples)/len(samples)
        best = min(best, (mean, idx))
    return best[1]


def weights(card, chain, face_width):
    """One weight map per cross-section. -1 = head, i = start joint of segment i."""
    if chain is None:
        return [{-1: 1.} for _ in card.points]
    d = distances(chain.joints)
    mid = [(a+b)*.5 for a, b in zip(d, d[1:])]
    rows = []
    for p, arc in zip(card.points, distances(card.points)):
        s = project(p, chain.joints, d)[1]
        dynamic = min(1., s/(face_width*.05), arc/(face_width*.05))
        i = bisect_right(mid, s)
        row = {-1: 1.-dynamic}
        if i == 0 or i == len(mid):
            row[max(0, i-1)] = dynamic
        else:
            t = (s-mid[i-1]) / (mid[i]-mid[i-1])
            row[i-1], row[i] = dynamic*(1-t), dynamic*t
        rows.append({k:v for k, v in row.items() if v > 0})
    return rows


def propose(cards, face_width, count=5, radius=.13):
    """Local fallback for hand-drawn guides. Longest locks seed shared chains."""
    chains = []
    for c in sorted(cards, key=lambda c: -distances(c.points)[-1]):
        if assign(c, chains, face_width, radius) < 0:
            chains.append(Chain(resample(c.points, count)))
    return chains

