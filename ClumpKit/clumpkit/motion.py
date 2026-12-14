"""Fixed-step secondary motion test for a fresh copy of the rig. No collisions."""
from math import sin, cos, radians, sqrt
from .geometry import add, sub, mul, cross, dot, length, unit, Y


def rotate(q, v):
    t = mul(cross(q[:3], v), 2.)
    return add(v, add(mul(t, q[3]), cross(q[:3], t)))


def compose(a, b):
    xyz = add(add(mul(b[:3], a[3]), mul(a[:3], b[3])), cross(a[:3], b[:3]))
    return (*xyz, a[3]*b[3]-dot(a[:3], b[:3]))


def aim(a, b):
    v = cross(a, b)
    w = 1. + min(1., max(-1., dot(a, b)))
    if w < 1.e-7:
        return (*unit(cross(a, Y if abs(a[1]) < .8 else (1., 0., 0.))), 0.)
    k = 1/sqrt(dot(v, v)+w*w)
    return (*mul(v, k), w*k)


def turn(chains, pivot, width, degrees=50., drag=.4):
    """Yield head yaw, local XYZW quaternions and joint positions at 60 Hz for 2.5 s."""
    now = [c.joints[:] for c in chains]
    prev = [c.joints[:] for c in chains]
    for step in range(151):
        time = step/60.
        yaw = degrees * min(1., time/.35, max(0., (1.55-time)/.45))
        angle = radians(yaw)/2
        head = (0., sin(angle), 0., cos(angle))
        rotations, positions = [], []
        for i, chain in enumerate(chains):
            p = add(pivot, rotate(head, sub(chain.joints[0], pivot)))
            path, local, parent = [p], [], head
            for k in range(1, len(chain.joints)):
                rest = sub(chain.joints[k], chain.joints[k-1])
                inertia = mul(sub(now[i][k], prev[i][k]), 1.-drag)
                force = mul(rotate(parent, unit(rest)), chain.stiffness*width/(.1276*60))
                target = add(now[i][k], add(inertia, force))
                delta = sub(target, p)
                direction = unit(delta) if length(delta) > 1.e-8 else rotate(parent, unit(rest))
                inv = (-parent[0], -parent[1], -parent[2], parent[3])
                q = aim(unit(rest), rotate(inv, direction))
                local.append(q)
                parent = compose(parent, q)
                p = add(p, mul(direction, length(rest)))
                path.append(p)
            rotations.append(local)
            positions.append(path)
        prev, now = now, positions
        yield yaw, rotations, positions

