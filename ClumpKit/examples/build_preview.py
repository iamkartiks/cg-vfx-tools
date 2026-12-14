"""Rebuild the offline turntable and the small format fixture with plain Python."""
import sys
from pathlib import Path
import json
from math import sin, cos, pi

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from clumpkit import geometry as g, motion, demo


def write(path, obj):
    path.write_text(json.dumps(obj, indent=1)+"\n", encoding="utf-8")


def fixture(cards, chains):
    def source(p):
        return g.add(g.mul(p, g.FACE_WIDTH/16), g.FACE_TOP)
    locks = []
    for c in cards[-11:]:
        seq = [[*source(p), w*g.FACE_WIDTH/16, d*g.FACE_WIDTH/16, *c.direction]
               for p,w,d in zip(c.points, c.widths, c.depths)]
        locks.append(dict(shape=c.shape, seq=seq, colors=c.colors))
    paths = [dict(joints=list(map(source,c.joints)), n_joints=len(c.joints), stiffness=c.stiffness,
                  path=list(map(source,g.resample(c.joints, 8)))) for c in chains[-3:]]
    write(ROOT/"examples/cards_seed0.json", locks)
    write(ROOT/"examples/chains_seed0.json", paths)


def preview(cards, chains):
    pivot = (0., -10.4, -1.92)
    pts, faces, rgb, skin, poses, bones = [], [], [], [], [], []
    for c in cards:
        mesh = g.sweep(c)
        idx = g.assign(c, chains, 16)
        start = 1+sum(len(b.joints)-1 for b in chains[:idx])
        for row in g.weights(c, chains[idx], 16):
            skin.extend([[x for k,w in row.items() for x in (0 if k<0 else start+k,w)]] * 4)
        for f in mesh.faces:
            faces.append([j+len(pts) for j in f])
            rgb.append([sum(mesh.colors[j][i] for j in f)*255/4 for i in range(3)])
        pts.extend(mesh.vertices)
    count = len(faces)
    # Neutral head proxy in the same proportions as the Maya sample.
    base = len(pts)
    for j in range(33):
        a = pi*(j/32-.5)
        for i in range(48):
            t = 2*pi*i/48
            pts.append((16*.46*cos(a)*sin(t),16*(-.49+.596*sin(a)),16*(-.13+.49*cos(a)*cos(t))))
            skin.append([0,1])
            if j < 32:
                k, m = base+j*48+i, base+j*48+(i+1)%48
                faces.append([k,m,m+48,k+48])
                rgb.append([191,180,176])

    def matrix(q, origin, dest):
        offset = g.sub(dest,motion.rotate(q,origin))
        return [*motion.rotate(q,g.X),*motion.rotate(q,g.Y),*motion.rotate(q,g.Z),*offset]

    for step,(yaw, local, points) in enumerate(motion.turn(chains, pivot, 16)):
        if step%2:
            continue
        head = (0.,sin(yaw*pi/360),0.,cos(yaw*pi/360))
        transforms = [matrix(head, pivot, pivot)]
        for chain, qs, path in zip(chains,local,points):
            q = head
            for a,b,rotation in zip(chain.joints,path,qs):
                q = motion.compose(q,rotation)
                transforms.append(matrix(q,a,b))
        poses.append(transforms)
        bones.append(points)
    def clean(obj):
        if isinstance(obj,(list,tuple)):
            return [clean(v) for v in obj]
        return round(obj,5) if isinstance(obj,float) else obj
    payload = json.dumps(clean([pts, faces, rgb, skin, poses, bones, count]),separators=(",",":"))
    html = (ROOT/"examples/viewer.html.in").read_text(encoding="utf-8").replace("DATA_HERE",payload)
    (ROOT/"ClumpKit_Preview.html").write_text(html,encoding="utf-8")


if __name__ == "__main__":
    cards, chains = demo.sample()
    fixture(cards, chains)
    preview(cards, chains)

