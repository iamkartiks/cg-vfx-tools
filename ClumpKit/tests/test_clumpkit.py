"""Tests that do not need Maya, a GPU, or the upstream repository."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
import unittest

from clumpkit import demo, geometry as g, motion, worker

ROOT = Path(__file__).resolve().parents[1]


class GeometryTests(unittest.TestCase):
    def test_fixture_maps_face_frame_and_chains(self):
        cards, chains, issues = g.load_hairdeck(ROOT/"examples/cards_seed0.json", 24.)
        self.assertFalse(issues)
        self.assertEqual((len(cards), len(chains)), (11, 3))
        original = demo.sample(24.)[0][-11:]
        for card, expected in zip(cards, original):
            self.assertLess(max(g.length(g.sub(p,q)) for p,q in zip(card.points,expected.points)), 1e-6)
            self.assertAlmostEqual(card.widths[4], expected.widths[4])
        self.assertEqual({g.assign(c, chains, 24.) for c in cards}, {0,1,2})

    def test_bad_rows_and_missing_chains(self):
        with TemporaryDirectory() as td:
            path = Path(td)/"cards_seed22.json"
            good = json.loads((ROOT/"examples/cards_seed0.json").read_text())[0]
            path.write_text(json.dumps([{}, good, dict(good, seq=[[1,2,3]]*3)]))
            cards, chains, issues = g.load_hairdeck(path, 16)
            self.assertEqual((len(cards), len(chains), len(issues)), (1,0,2))
            path.write_text('[{"shape":"triangle","seq":[[0,0,0,1,1,0,0,NaN]]}]')
            with self.assertRaises(ValueError):
                g.load_hairdeck(path, 16)

    def test_closed_outward_geometry_and_uvs(self):
        for card in demo.sample()[0]:
            mesh = g.sweep(card)
            self.assertEqual(len(mesh.vertices), len(mesh.uv))
            self.assertEqual(len(mesh.vertices), len(mesh.colors))
            self.assertEqual(mesh.uv[0], (0.,0.))
            self.assertEqual(mesh.uv[-2], (1.,1.))
            edges = Counter()
            volume = 0.
            for face in mesh.faces:
                for a,b in zip(face,face[1:]+face[:1]):
                    edges[a,b] += 1
                a,b,c,d = [mesh.vertices[i] for i in face]
                for q,r in ((b,c),(c,d)):
                    self.assertGreater(g.length(g.cross(g.sub(q,a),g.sub(r,a))), 1.e-9)
                    volume += g.dot(a,g.cross(q,r))/6.
            self.assertGreater(volume, 0.)
            self.assertTrue(all(count == 1 and edges[b,a]==1 for (a,b),count in edges.items()))

    def test_mirror_preserves_twisted_triangular_profile(self):
        c = demo.sample()[0][-2]
        c.roll, c.twist = 28., 81.
        orig, mirror = g.sweep(c).vertices, g.sweep(c.flipped()).vertices
        for i,(x,y,z) in enumerate(orig):
            j = i-i%4 + (2,1,0,3)[i%4]
            self.assertLess(g.length(g.sub((-x,y,z),mirror[j])), 1.e-6)

    def test_snap_moves_root_only_across_falloff(self):
        c = g.from_curve([(0.,float(i),0.) for i in range(10)], 1., .4)
        out = g.snap(c, (1.,0.,0.))
        self.assertEqual(out.points[0], (1.,0.,0.))
        self.assertEqual(out.points[4:],c.points[4:])
        self.assertTrue(0 < out.points[1][0] < 1.)
        self.assertEqual(c.points[0], (0.,0.,0.))

    def test_bezier_like_curves_and_head_only_fallback(self):
        c = g.from_curve([(0.,0.,0.),(2.,0.,0.),(3.,1.,0.),(4.,2.,0.)],1.,.2)
        self.assertTrue(g.sweep(c).vertices)
        chain = g.Chain([(100.,0.,0.), (100.,5.,0.)])
        self.assertEqual(g.assign(c,[chain],16.),-1)
        self.assertEqual(g.weights(c,None,16.)[-1],{-1:1.})
        self.assertEqual(len(g.propose([c,c],16)),1)

    def test_motion_preserves_length_and_forward_kinematics(self):
        cards, chains = demo.sample()
        for c in cards:
            index = g.assign(c,chains,16.)
            self.assertGreaterEqual(index,0)
            rows = g.weights(c,chains[index],16.)
            self.assertEqual(rows[0], {-1:1.})
            for row in rows:
                self.assertAlmostEqual(sum(row.values()),1.)
                self.assertTrue(len(row)<=3 and min(row.values())>0)
        from math import sin, cos, radians
        max_lag = 0.
        for yaw, rotations, positions in motion.turn(chains,(0., -10.,0.),16.):
            for chain,qs,path in zip(chains,rotations,positions):
                rot = (0.,sin(radians(yaw/2)),0.,cos(radians(yaw/2)))
                for i,q in enumerate(qs):
                    rot = motion.compose(rot,q)
                    delta = g.sub(chain.joints[i+1],chain.joints[i])
                    expected = g.add(path[i], motion.rotate(rot,delta))
                    self.assertLess(g.length(g.sub(path[i+1],expected)),1.e-6)
                    max_lag = max(max_lag, abs(q[1]))
        self.assertGreater(max_lag,.005)


class WorkerTests(unittest.TestCase):
    def test_isolated_job_with_spaces(self):
        with TemporaryDirectory(prefix="job with spaces ") as temp:
            root = Path(temp)
            (root/"scripts").mkdir()
            (root/"ckpt").mkdir()
            image = root/"O'Brien concept.png"
            image.touch()
            (root/"scripts/image_to_hair.py").write_text(
                "import sys,os,json\nprint(json.dumps([sys.argv[1:],os.environ['HAIRDECK_ROOT']]))\n")
            p,job,folder = worker.start(sys.executable,root,root,image,root/"output",2,6)
            self.assertEqual(p.wait(timeout=10),0)
            args,data = json.loads((job/"generation.log").read_text())
            self.assertEqual(args,[str(image),"--out",str(job),"--n","2","--seed","6"])
            self.assertEqual(Path(data),root)
            self.assertEqual(folder,job/image.stem)


if __name__ == "__main__":
    unittest.main()

