"""Maya adapter. The editable source is made of native, tagged degree-one curves."""
import json
from contextlib import contextmanager
from math import isfinite
from maya import cmds as mc
from maya.api import OpenMaya as om

from . import geometry as g

ROLE = "ckRole"
STYLE = "ClumpKitStyle1"
EDIT = {"ckWidth": 1., "ckThickness": 1., "ckRoll": 0., "ckTwist": 0., "ckTaper": 0.}


def _ui(cm):
    return om.MDistance(cm, om.MDistance.kCentimeters).asUnits(om.MDistance.uiUnit())


def _xyz(p):
    return tuple(_ui(v) for v in p)


def _dag(name):
    sel = om.MSelectionList()
    sel.add(name)
    return sel.getDagPath(0)


def _point(p, matrix):
    q = om.MPoint(*p) * matrix
    return (q.x, q.y, q.z)


def _text(obj, attr, val):
    mc.addAttr(obj, longName=attr, dataType="string")
    mc.setAttr(obj+"."+attr, val, type="string")


def _num(obj, attr, val, **flags):
    mc.addAttr(obj, longName=attr, attributeType="double", defaultValue=val, keyable=True, **flags)


def role(node):
    return mc.getAttr(node+"."+ROLE) if mc.objExists(node+"."+ROLE) else None


def _tag(obj, value):
    _text(obj, ROLE, value)
    return obj


def _long(node):
    paths = mc.ls(node, long=True) or []
    if len(paths) != 1:
        raise ValueError("Ambiguous object name. Select its full DAG path.")
    return paths[0]


def _under(parent, obj):
    return (parent or "") + "|" + obj.split("|")[-1]


def _group(name, tag, parent=None):
    kwargs = dict(parent=parent) if parent else {}
    return _tag(_under(parent, mc.createNode("transform", name="CK_"+name+"#", **kwargs)), tag)


def children(node, tag):
    return [obj for obj in mc.listRelatives(node, children=True, fullPath=True, type="transform") or []
            if role(obj) == tag]


def branch(root, tag):
    found = children(root, tag)
    if len(found) != 1:
        raise ValueError("Expected one %s group. Select an intact ClumpKit style." % tag)
    return found[0]


def _selection():
    return mc.ls(selection=True, long=True, objectsOnly=True) or []


def styles():
    return [obj for obj in mc.ls("CK_style*", type="transform", long=True) or [] if role(obj) == STYLE]


def active():
    found = set()
    for obj in _selection():
        while obj and "|" in obj:
            if role(obj) == STYLE:
                found.add(obj)
                break
            obj = obj.rpartition("|")[0]
    if not found:
        found = set(styles())
    if len(found) != 1:
        raise ValueError("Select one ClumpKit style group or a card in it.")
    return found.pop()


def back_to_guides():
    """Toggle only the selected output and the source it points to."""
    outputs = set()
    for selected in _selection():
        node = selected
        while "|" in node:
            if role(node) == "output":
                outputs.add(node)
                break
            node = node.rpartition("|")[0]
    if len(outputs) != 1:
        raise ValueError("Select a published group or an object in it.")
    output = outputs.pop()
    links = mc.listConnections(output+".ckWorkingStyle", source=True, destination=False) or []
    if len(links) != 1 or role(links[0]) != STYLE:
        raise ValueError("The working style is no longer in this scene.")
    mc.setAttr(output+".visibility", False)
    mc.setAttr(links[0]+".visibility", True)
    mc.select(links[0], replace=True)
    return "Working style restored. The published copy is hidden."


def guides(root, selected=False):
    all_guides = children(branch(root, "guides"), "guide")
    if not selected:
        if not all_guides:
            raise ValueError("This style has no lock guides left.")
        return all_guides
    pick = set()
    for obj in _selection():
        if "|" in obj and mc.nodeType(obj) in ("nurbsCurve", "mesh"):
            obj = obj.rpartition("|")[0]
        if role(obj) == "previewCard":
            links = mc.listConnections(obj+".ckSource", source=True, destination=False) or []
            if links:
                obj = _long(links[0])
        pick.add(obj)
    result = [crv for crv in all_guides if crv in pick]
    if not result:
        raise ValueError("Select one or more lock curves or preview cards for this edit.")
    return result


@contextmanager
def transaction(label):
    """Group changes for undo. Avoid undoing unrelated work on preflight errors."""
    if not mc.undoInfo(query=True, state=True):
        raise ValueError("Enable Maya Undo before using ClumpKit.")
    if mc.upAxis(query=True, axis=True) != "y":
        raise ValueError("Use a Y-up scene. ClumpKit leaves the scene axis unchanged.")
    import uuid
    token = "ClumpKit "+label+" "+uuid.uuid4().hex[:6]
    mc.undoInfo(openChunk=True, chunkName=token)
    try:
        yield
    except Exception:
        mc.undoInfo(closeChunk=True)
        if mc.undoInfo(query=True, undoName=True) == token:
            mc.undo()
        raise
    else:
        mc.undoInfo(closeChunk=True)


def _curve(parent, name, tag, points, color):
    curve = mc.curve(degree=1, point=[_xyz(p) for p in points], name="CK_"+name+"#")
    obj = _under(parent, mc.parent(curve, parent, relative=True)[0])
    mc.setAttr(obj+".overrideEnabled", 1)
    mc.setAttr(obj+".overrideColor", color)
    return _tag(obj, tag)


def _guide(parent, card):
    curve = _curve(parent, "lock", "guide", card.points, 18)
    _text(curve, "ckProfile", json.dumps([card.widths, card.depths, card.direction,
                                         card.shape, card.colors]))
    for name, default in EDIT.items():
        limits = {"minValue": .01} if name in ("ckWidth", "ckThickness") else {}
        _num(curve, name, default, **limits)
    mc.setAttr(curve+".ckRoll", card.roll)
    mc.setAttr(curve+".ckTwist", card.twist)
    return curve


def _chain(parent, chain):
    obj = _curve(parent, "chainPath", "chain", chain.joints, 21)
    _num(obj, "ckStiffness", chain.stiffness)
    return obj


def _shape(node, kind):
    if mc.nodeType(node) == kind:
        return node
    found = mc.listRelatives(node, shapes=True, noIntermediate=True, fullPath=True, type=kind) or []
    if len(found) != 1:
        raise ValueError("Select one %s shape per object. Check %s." % (kind, node.split("|")[-1]))
    return found[0]


def _points(curve, root):
    shape = _shape(curve, "nurbsCurve")
    fn = om.MFnNurbsCurve(_dag(shape))
    mat = _dag(root).inclusiveMatrixInverse()
    return [_point(p, mat) for p in fn.cvPositions(om.MSpace.kWorld)]


def read(curve, root):
    points = _points(curve, root)
    widths, depths, normal, shape, colors = json.loads(mc.getAttr(curve+".ckProfile"))
    if len(points) != len(widths):
        raise ValueError("CV count changed on %s. Undo the rebuild or copy it as a new guide." % curve)
    mat = _dag(curve).inclusiveMatrix() * _dag(root).inclusiveMatrixInverse()
    axis = tuple(om.MVector(*normal) * mat)
    w, d, roll, twist, taper = [mc.getAttr(curve+"."+attr) for attr in EDIT]
    shape_scale = [max(.01, 1-taper*t) for t in g.fractions(points)]
    return g.Card(points, [v*w*s for v, s in zip(widths, shape_scale)],
                  [v*d*s for v, s in zip(depths, shape_scale)], axis, shape, colors, roll, twist)


def paths(root):
    return [g.Chain(_points(obj, root), mc.getAttr(obj+".ckStiffness"))
            for obj in children(branch(root, "paths"), "chain")]


def _mesh(parent, mesh, name="lockMesh"):
    tr = _under(parent, mc.createNode("transform", name="CK_"+name+"#", parent=parent, skipSelect=True))
    fn = om.MFnMesh()
    counts = [len(f) for f in mesh.faces]
    ids = [i for f in mesh.faces for i in f]
    fn.create([om.MPoint(*p) for p in mesh.vertices], counts, ids, parent=_dag(tr).node())
    fn = om.MFnMesh(_dag(_shape(tr, "mesh")))
    fn.setUVs([a for a, b in mesh.uv], [b for a, b in mesh.uv])
    fn.assignUVs(counts, ids)
    if mesh.colors:
        def linear(c):
            return c / 12.92 if c <= .04045 else ((c+.055)/1.055)**2.4
        fn.setCurrentColorSetName(fn.createColorSet("clumpColor", True))
        fn.setVertexColors([om.MColor(tuple(linear(c) for c in rgb)+(1.,)) for rgb in mesh.colors],
                           list(range(len(mesh.vertices))))
        mc.setAttr(_shape(tr, "mesh")+".displayColors", True)
    mc.sets(tr, edit=True, forceElement="initialShadingGroup")
    return tr


def refresh(root):
    """Only outputs owned by this preview are disposable. Published copies never live here."""
    curves = guides(root)
    meshes = [g.sweep(read(c, root)) for c in curves]
    group = branch(root, "preview")
    old = children(group, "previewCard")
    if old:
        if any(mc.listRelatives(obj, children=True, type="transform") or
               len(mc.listRelatives(obj, shapes=True) or []) != 1 for obj in old):
            raise ValueError("Preview objects have extra children or history shapes. Move your edits out before refreshing.")
        mc.delete(old)
    for curve, mesh in zip(curves, meshes):
        obj = _tag(_mesh(group, mesh), "previewCard")
        mc.addAttr(obj, longName="ckSource", attributeType="message")
        mc.connectAttr(curve+".message", obj+".ckSource")
    mc.setAttr(group+".visibility", True)
    return len(meshes)


def create(cards, chains, width, source, anchor=g.ORIGIN, proxy=False):
    root = _group("style", STYLE)
    _text(root, "ckSourceFile", source)
    _num(root, "ckFaceWidthCm", width, minValue=.001)
    guide_parent = _group("guides", "guides", root)
    paths_parent = _group("paths", "paths", root)
    _group("preview", "preview", root)
    for card in cards:
        _guide(guide_parent, card)
    for chain in chains:
        _chain(paths_parent, chain)
    mc.setAttr(paths_parent+".visibility", False)
    mc.setAttr(guide_parent+".visibility", False)
    if proxy:
        head = mc.polySphere(name="CK_fitProxy#", radius=_ui(width), subdivisionsX=40,
                             subdivisionsY=32, constructionHistory=False)[0]
        head = _under(root, mc.parent(head, root, relative=True)[0])
        mc.setAttr(head+".scale", .46, .596, .49)
        mc.setAttr(head+".translate", *_xyz(g.mul((0., -.49, -.13), width)))
        _tag(head, "proxy")
    mc.xform(root, translation=_xyz(anchor), worldSpace=True)
    refresh(root)
    mc.select(root, replace=True)
    return root


def from_selection(count, width, thickness, shape, face_width):
    selection = _selection()
    if not selection:
        raise ValueError("Select one or more open Maya curves drawn from root to tip.")
    cards = []
    for obj in selection:
        crv = om.MFnNurbsCurve(_dag(_shape(obj, "nurbsCurve")))
        if crv.form != om.MFnNurbsCurve.kOpen or crv.length() < g.EPS:
            raise ValueError("Pick open curves with non-zero length.")
        pts = [tuple(crv.getPointAtParam(crv.findParamFromLength(crv.length()*i/(count-1)),
                                         om.MSpace.kWorld))[:3] for i in range(count)]
        cards.append(g.from_curve(pts, width, thickness, shape))
    return create(cards, [], face_width, "Maya curve copies")


def select_guides():
    root = active()
    try:
        objects = guides(root, True)
    except ValueError:
        objects = guides(root)
    mc.setAttr(branch(root, "guides")+".visibility", True)
    mc.select(objects, replace=True)
    return len(objects)


def toggle(tag):
    root = active()
    group = branch(root, tag)
    mc.setAttr(group+".visibility", not mc.getAttr(group+".visibility"))


def edit(values):
    root = active()
    curves = guides(root, True)
    for obj in curves:
        for attr, val in values.items():
            if attr not in EDIT or not isfinite(val):
                raise ValueError("Invalid profile parameter.")
            mc.setAttr(obj+"."+attr, val)
    refresh(root)
    mc.select(curves, replace=True)
    return len(curves)


def mirror():
    root = active()
    new = [_guide(branch(root, "guides"), read(crv, root).flipped()) for crv in guides(root, True)]
    refresh(root)
    mc.setAttr(branch(root, "guides")+".visibility", True)
    mc.select(new, replace=True)
    return len(new)



def scalp_selection():
    pick = _selection()
    if len(pick) != 1:
        raise ValueError("Select one polygon head or scalp.")
    return _shape(pick[0], "mesh")


def fit(root, scalp, reverse=False):
    """Initial placement using the selected face bounds. Keep artistic offsets editable."""
    bounds = mc.exactWorldBoundingBox(scalp)
    size = (bounds[3]-bounds[0]) / _ui(mc.getAttr(root+".ckFaceWidthCm"))
    if size <= 0. or scalp.startswith(root+"|"):
        raise ValueError("Pick an external face mesh with nonzero width.")
    mc.xform(root, worldSpace=True, translation=((bounds[0]+bounds[3])/2, bounds[4],
                                               (bounds[2]+bounds[5])/2))
    mc.setAttr(root+".rotate", 0, 180 if reverse else 0, 0)
    mc.setAttr(root+".scale", size, size, size)
    mc.select(root, replace=True)


def root_check(root, scalp, tolerance, fix=False):
    fn = om.MFnMesh(_dag(scalp))
    matrix = _dag(root).inclusiveMatrix()
    inv = matrix.inverse()
    affected, peak = [], 0.
    for obj in (guides(root, True) if fix else guides(root)):
        card = read(obj, root)
        p = _point(card.points[0], matrix)
        nearest, _ = fn.getClosestPoint(om.MPoint(*p), om.MSpace.kWorld)
        distance = g.length(g.sub(p, nearest))
        peak = max(peak, distance)
        if distance > tolerance:
            affected.append(obj)
            if fix:
                changed = g.snap(card, _point(nearest, inv))
                for i, point in enumerate(changed.points):
                    mc.xform("%s.cv[%d]" % (obj, i), worldSpace=True,
                             translation=_xyz(_point(point, matrix)))
    if affected:
        if fix:
            refresh(root)
        mc.setAttr(branch(root, "guides")+".visibility", True)
        mc.select(affected, replace=True)
    else:
        mc.select(root, replace=True)
    return len(affected), peak


def build_paths(root, count, radius):
    group = branch(root, "paths")
    if children(group, "chain"):
        raise ValueError("This style already has paths. Edit them or delete its orange chain curves first.")
    cards = [read(curve, root) for curve in guides(root)]
    chains = g.propose(cards, mc.getAttr(root+".ckFaceWidthCm"), count, radius)
    curves = [_chain(group, ch) for ch in chains]
    mc.setAttr(group+".visibility", True)
    mc.select(curves, replace=True)
    return len(curves)


def _joint(parent, name, position, width):
    node = _under(parent, mc.createNode("joint", name="CK_"+name+"#", parent=parent))
    mc.xform(node, worldSpace=True, translation=_xyz(position))
    mc.setAttr(node+".radius", _ui(width*.015))
    return node


def _skin(obj, card, chain, joints, head, width):
    sk = mc.skinCluster([head]+joints[:-1], obj, name="CK_skin#", toSelectedBones=True,
                        maximumInfluences=3, normalizeWeights=1)[0]
    for i, row in enumerate(g.weights(card, chain, width)):
        assignments = [(head if k == -1 else joints[k], v) for k, v in row.items()]
        mc.skinPercent(sk, "%s.vtx[%d:%d]" % (obj, 4*i, 4*i+3),
                       transformValue=assignments, zeroRemainingInfluences=True)


def _turn_test(head, bones, chains, pivot, width):
    from .motion import turn
    start = mc.currentTime(query=True)
    fps = om.MTime(1., om.MTime.kSeconds).asUnits(om.MTime.uiUnit())
    last = None
    for step, (yaw, rotations, _) in enumerate(turn(chains, pivot, width)):
        frame = round(step*fps/60.)
        if frame == last and step != 150:
            continue
        last = frame
        at = start + frame
        key = dict(time=at, inTangentType="linear", outTangentType="linear")
        value_y = om.MAngle(yaw, om.MAngle.kDegrees).asUnits(om.MAngle.uiUnit())
        mc.setKeyframe(head, attribute="rotateY", value=value_y, **key)
        for group, quats in zip(bones, rotations):
            for joint, q in zip(group, quats):
                rot = om.MQuaternion(*q).asEulerRotation()
                for axis, value in zip("XYZ", (rot.x, rot.y, rot.z)):
                    mc.setKeyframe(joint, attribute="rotate"+axis, minimizeRotation=True,
                                   value=om.MAngle(value).asUnits(om.MAngle.uiUnit()), **key)
    return start, start+last


def publish(root, rig=False, test=False):
    """Build an independent native snapshot. The source is hidden, never overwritten."""
    cards = [read(guide, root) for guide in guides(root)]
    width = mc.getAttr(root+".ckFaceWidthCm")
    chains = paths(root) if rig else []
    if rig and not chains:
        raise ValueError("Build chain paths first or import a seed that includes chains.")
    for chain in chains:
        if len(chain.joints) < 2 or any(g.length(g.sub(a,b)) < g.EPS
                                       for a,b in zip(chain.joints, chain.joints[1:])):
            raise ValueError("Fix zero-length segments in the orange chain paths.")
    ids = [g.assign(c, chains, width) for c in cards] if rig else []
    if rig and max(ids) == -1:
        raise ValueError("No paths near these cards. Adjust the orange curves before binding.")
    parent = _group("motion" if test else ("rig" if rig else "geometry"), "output")
    mc.addAttr(parent, longName="ckWorkingStyle", attributeType="message")
    mc.connectAttr(root+".message", parent+".ckWorkingStyle")
    group = _group("cards", "geometry", parent)
    pivot = (0., -.65*width, -.12*width)
    if rig:
        head = _joint(parent, "head", pivot, width)
        if test and children(root, "proxy"):
            proxy = mc.duplicate(children(root, "proxy")[0], returnRootsOnly=True, name="CK_testProxy#")[0]
            proxy = _under(head, mc.parent(proxy, head, relative=True)[0])
            mc.setAttr(proxy+".translate", *_xyz(g.sub(g.mul((0., -.49, -.13), width), pivot)))
        bones = []
        for i, chain in enumerate(chains):
            row = []
            for p in chain.joints:
                row.append(_joint(row[-1] if row else head, "strand%03d_" % (i+1), p, width))
            _num(row[0], "ckStiffness", chain.stiffness)
            bones.append(row)
    total = 0
    for i, card in enumerate(cards):
        mesh = g.sweep(card)
        total += len(mesh.faces)
        obj = _mesh(group, mesh)
        if rig:
            k = ids[i]
            _skin(obj, card, chains[k] if k >= 0 else None, bones[k] if k >= 0 else [], head, width)
    mc.xform(parent, worldSpace=True, matrix=mc.xform(root, query=True, worldSpace=True, matrix=True))
    frames = _turn_test(head, bones, chains, pivot, width) if test else None
    mc.setAttr(root+".visibility", False)
    mc.select(parent, replace=True)
    summary = "%d cards  ·  %d quads" % (len(cards), total)
    if rig:
        summary += "  ·  %d head-only" % ids.count(-1)
    if frames:
        summary += "  ·  play %g–%g" % frames
    return summary

