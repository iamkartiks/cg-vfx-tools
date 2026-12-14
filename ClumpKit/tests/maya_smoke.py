"""Run in a fresh mayapy process only. No file is opened, saved or overwritten."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def check():
    from maya import cmds as mc
    from maya.api import OpenMaya as om
    from clumpkit import scene as s, geometry as g
    mc.undoInfo(state=True)
    mc.currentUnit(linear="cm", angle="deg", time="film")
    mc.upAxis(axis="y")
    cards, chains, issues = g.load_hairdeck(ROOT/"examples/cards_seed0.json", 16.)
    assert not issues
    with s.transaction("test import"):
        style = s.create(cards, chains, 16., "format fixture")
    assert s.active() == style
    objs = s.children(s.branch(style, "preview"), "previewCard")
    assert len(objs) == 11
    mesh = om.MFnMesh(s._dag(s._shape(objs[0], "mesh")))
    assert mesh.numVertices == 60 and mesh.numPolygons == 58
    assert mesh.numUVs() == 60
    assert "clumpColor" in mesh.getColorSetNames()
    mc.select(objs[1])
    with s.transaction("test edit"):
        assert s.select_guides() == 1
        assert s.edit({"ckWidth":1.4, "ckTwist":8.}) == 1
    with s.transaction("test mirror"):
        assert s.mirror() == 1
    assert len(s.guides(style)) == 12
    with s.transaction("test publish"):
        s.publish(style, True, True)
    assert len(mc.ls(type="skinCluster")) == 12
    output = mc.ls(selection=True, long=True)[0]
    head = mc.listRelatives(output, children=True, fullPath=True, type="joint")[0]
    assert mc.keyframe(head+".rotateY", query=True, keyframeCount=True) > 30
    mc.currentTime(14)
    assert abs(mc.getAttr(head+".rotateY") - 50.) < .001
    assert not mc.getAttr(style+".visibility")
    with s.transaction("test return"):
        s.back_to_guides()
    assert s.active() == style and mc.getAttr(style+".visibility")
    mc.currentUnit(linear="m")
    original = mc.curve(degree=2, point=[(0.,0.,0.),(.1,.1,0.),(.2,0.,0.)])
    mc.select(original)
    with s.transaction("test artist curve"):
        hand = s.from_selection(10, 2., .5, "triangle", 16.)
        assert s.build_paths(hand, 5, .13) == 1
    assert abs(s.read(s.guides(hand)[0],hand).points[-1][0]-20.) < 1e-4
    assert mc.objExists(original)
    print("ClumpKit Maya scene test passed.")


if __name__ == "__main__":
    import maya.standalone
    maya.standalone.initialize(name="python")
    try:
        check()
    finally:
        maya.standalone.uninitialize()

