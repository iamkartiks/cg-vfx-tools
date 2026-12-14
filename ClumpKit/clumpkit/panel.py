"""Maya modeless artist panel. Supports Maya's PySide2 and PySide6 hosts."""
import traceback
from maya import cmds as mc, OpenMayaUI
try:
    from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
    from shiboken6 import wrapInstance
except ImportError:
    from PySide2 import QtCore as C, QtGui as G, QtWidgets as W
    from shiboken2 import wrapInstance
from . import scene as s, geometry as geo, demo, worker

PANEL = None
QSS = """
QDialog#clumpKit { background: #20232b; }
QWidget { color: #e5e7ef; font-size: 13px; }
QLabel#brand { font-size:23px; font-weight:700; color:#fbfbff; }
QLabel#section { color:#a7e6d9; font-weight:600; margin-top:8px; }
QLabel#note { color:#b6bbcd; font-size:12px; }
QLabel#status { background:#171a21; border-radius:6px; padding:10px; color:#b5e8d6; }
QPushButton { background:#393e4d; border:1px solid #4a5061; border-radius:5px; padding:7px 10px; }
QPushButton:hover { background:#484e61; border-color:#9196aa; }
QPushButton:pressed { background:#20232b; }
QPushButton#main { background:#a9e7da; border:none; color:#192e2e; font-weight:bold; padding:9px; }
QPushButton#main:hover { background:#c5fff1; }
QPushButton:disabled { color:#797f92; background:#303341; }
QLineEdit,QSpinBox,QDoubleSpinBox,QComboBox { border:1px solid #464c5c; padding:5px; background:#181b23; border-radius:4px; }
QTabWidget::pane, QScrollArea { border:none; background:#20232b; }
QTabBar::tab { padding:9px 13px; background:#232630; color:#b7bbc9; border-bottom:2px solid #414655; }
QTabBar::tab:selected { color:#fcfcfc; border-bottom:2px solid #ad99ff; }
QWidget#page { background:#20232b; }
"""


def label(text, name="note"):
    item = W.QLabel(text)
    item.setObjectName(name)
    item.setWordWrap(True)
    item.setTextFormat(C.Qt.PlainText)
    return item


def button(title, callback, primary=False, tip=""):
    obj = W.QPushButton(title)
    obj.setAutoDefault(False)
    obj.setDefault(False)
    obj.clicked.connect(lambda checked=False: callback())
    if primary:
        obj.setObjectName("main")
    if tip:
        obj.setToolTip(tip)
    return obj


def number(default, low, high, step=1, digits=0):
    spin = W.QDoubleSpinBox() if digits else W.QSpinBox()
    if digits:
        spin.setDecimals(digits)
    spin.setRange(low, high)
    spin.setSingleStep(step)
    spin.setValue(default)
    spin.setKeyboardTracking(False)
    return spin


def row(layout, *items):
    line = W.QHBoxLayout()
    for item in items:
        if isinstance(item, str):
            item = W.QLabel(item)
        line.addWidget(item)
    layout.addLayout(line)


class Panel(W.QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("clumpKit")
        self.setWindowTitle("ClumpKit  |  Stylized hair")
        self.setStyleSheet(QSS)
        self.setMinimumSize(420, 480)
        self.resize(468, 720)
        self.job = self.proc = self.target = None
        self.settings = C.QSettings("ClumpKit", "Maya")
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(16, 13, 16, 14)
        layout.setSpacing(10)
        row(layout, label("ClumpKit", "brand"), label("STYLIZED HAIR    /    01"))
        self.tabs = W.QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.status = label("Start with the sample or select your own Maya curves.", "status")
        self.status.setTextInteractionFlags(C.Qt.TextSelectableByMouse)
        layout.addWidget(self.status)
        self.build_source()
        self.build_edit()
        self.build_rig()
        self.build_worker()
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.poll)

    def page(self, title):
        area = W.QScrollArea()
        area.setWidgetResizable(True)
        inner = W.QWidget()
        inner.setObjectName("page")
        area.setWidget(inner)
        self.tabs.addTab(area, title)
        layout = W.QVBoxLayout(inner)
        layout.setContentsMargins(3, 8, 7, 6)
        layout.setSpacing(9)
        return layout

    def action(self, title, callback, primary=False, tip=""):
        return button(title, lambda: self.run(title, callback), primary, tip)

    def run(self, title, callback):
        try:
            with s.transaction(title):
                result = callback()
            self.report(result or title+" complete")
        except Exception as error:
            traceback.print_exc()
            self.report(str(error), True)

    def report(self, message, error=False):
        self.status.setText(str(message))
        self.status.setStyleSheet("color:#ffb5a7" if error else "color:#b5e8d6")

    def build_source(self):
        page = self.page("Start")
        page.addWidget(label("Create an editable style", "section"))
        page.addWidget(label("Each style keeps its own guides, optional joint paths and replaceable preview. Select the style group to move or rotate it."))
        self.face = number(16., .01, 9999., .5, 2)
        row(page, "Face width (cm)", self.face)
        page.addWidget(self.action("Build sample bob", self.sample, True))
        page.addWidget(label("This original 50-lock sample works offline. Frame the selected group with F in the viewport."))
        page.addWidget(label("Use your own curves", "section"))
        page.addWidget(label("Select open NURBS curves drawn from root to tip. ClumpKit makes editable copies at their current positions."))
        self.w = number(2.4, .001, 9999., .1, 3)
        self.d = number(.7, .001, 9999., .1, 3)
        self.count = number(16, 3, 128)
        self.shape = W.QComboBox()
        self.shape.addItems(["Diamond", "Triangle"])
        row(page, "Width (cm)", self.w, "Depth (cm)", self.d)
        row(page, "Samples", self.count, self.shape)
        page.addWidget(self.action("Build from selected curves", self.curves))
        page.addWidget(label("Use existing HairDeck output", "section"))
        page.addWidget(self.action("Open cards_seed….json", self.import_file))
        page.addWidget(label("Matching chains load automatically. For image generation, configure the local model in Image."))
        page.addStretch()

    def sample(self):
        width = self.face.value()
        cards, chains = demo.sample(width)
        root = s.create(cards, chains, width, "Procedural bob", proxy=True)
        return root+"   ·   50 cards / 11 paths. Select a lock, then open Shape."

    def curves(self):
        root = s.from_selection(self.count.value(), self.w.value(), self.d.value(),
                                ("square", "triangle")[self.shape.currentIndex()], self.face.value())
        return root+"   ·   Source curves preserved. Edit on Shape."

    def import_file(self, path=None):
        if not path:
            path = W.QFileDialog.getOpenFileName(self, "Open HairDeck cards", "", "Card JSON (*.json)")[0]
        if not path:
            return "Import cancelled."
        cards, chains, warnings = geo.load_hairdeck(path, self.face.value())
        s.create(cards, chains, self.face.value(), path)
        for warning in warnings:
            mc.warning(warning)
        return "%d cards / %d paths  ·  %d skipped. Fit to your head on Shape." % (
            len(cards), len(chains), len(warnings))

    def build_edit(self):
        page = self.page("Shape")
        page.addWidget(label("Select preview cards or teal guides", "section"))
        row(page, self.action("Select guides", lambda: "%d guides selected" % s.select_guides()),
            self.action("Toggle guides", lambda: s.toggle("guides")),
            self.action("Toggle mesh", lambda: s.toggle("preview")))
        page.addWidget(label("Move guide CVs in Maya, then refresh. The preview is disposable. Publish a copy before editing mesh vertices."))
        page.addWidget(self.action("Refresh preview", lambda: "Rebuilt %d cards" % s.refresh(s.active()), True))
        page.addWidget(label("Lock profile", "section"))
        self.profile = {}
        grid = W.QGridLayout()
        page.addLayout(grid)
        for i, (attr, title, lo, hi, step) in enumerate([
                ("ckWidth", "Width ×", .01, 100, .1), ("ckThickness", "Depth ×", .01, 100, .1),
                ("ckRoll", "Roll °", -720, 720, 5), ("ckTwist", "Twist °", -720, 720, 5),
                ("ckTaper", "Tip taper", -3, .99, .05)]):
            box = number(s.EDIT[attr], lo, hi, step, 2)
            self.profile[attr] = box
            grid.addWidget(W.QLabel(title), i//2, i%2*2)
            grid.addWidget(box, i//2, i%2*2+1)
        row(page, self.action("Read first", self.read_first),
            self.action("Apply profile", self.apply),
            self.action("Mirror copy", lambda: "Mirrored %d locks across style X" % s.mirror()))
        page.addWidget(label("Apply sets all five values on the selection. Mirror uses the style’s local X = 0 plane."))
        page.addWidget(label("Fit and check roots", "section"))
        self.face_target = label("No surface selected")
        self.flip = W.QCheckBox("Faces −Z")
        row(page, self.action("Pick selected mesh", self.pick_surface), self.flip)
        page.addWidget(self.face_target)
        page.addWidget(self.action("Fit style to face bounds", self.fit))
        self.tol = number(.2, 0., 1000., .05, 3)
        row(page, "Gap (cm)", self.tol, self.action("Find gaps", lambda: self.audit(False)),
            self.action("Snap selected", lambda: self.audit(True)))
        page.addWidget(label("Use an isolated face for fitting, then pick the scalp for root checks. Snap only moves selected roots over the gap threshold."))
        page.addStretch()

    def read_first(self):
        obj = s.guides(s.active(), True)[0]
        for attr, box in self.profile.items():
            box.setValue(mc.getAttr(obj+"."+attr))
        return "Loaded profile from "+obj.split("|")[-1]

    def apply(self):
        n = s.edit({attr:box.value() for attr, box in self.profile.items()})
        return "Updated %d locks" % n

    def pick_surface(self):
        self.target = s.scalp_selection()
        self.face_target.setText(self.target)
        return "Now select your style, then fit or check roots."

    def surface(self):
        if not self.target or not mc.objExists(self.target):
            raise ValueError("Pick a polygon surface first.")
        return self.target

    def fit(self):
        s.fit(s.active(), self.surface(), self.flip.isChecked())
        return "Initial alignment applied. Adjust the selected style transform as needed."

    def audit(self, fix):
        n, peak = s.root_check(s.active(), self.surface(), self.tol.value(), fix)
        return "%d roots %s  ·  largest initial gap %.3f cm" % (n, "snapped" if fix else "over threshold", peak)


    def build_rig(self):
        page = self.page("Rig")
        page.addWidget(label("Joint paths", "section"))
        page.addWidget(label("Use imported HairDeck paths when available. For hand-drawn locks, group nearby guides into joint chains. Lower spacing makes more chains."))
        self.joints = number(5, 2, 16)
        self.spacing = number(.13, .01, .39, .01, 2)
        row(page, "Joints", self.joints, "Spacing × face width", self.spacing)
        row(page, self.action("Create missing rig", self.make_paths),
            self.action("Toggle paths", lambda: s.toggle("paths")))
        page.addWidget(label("Edit the orange path CVs and ckStiffness before publishing. Changes appear in the next copy."))
        page.addWidget(label("Publish a separate copy", "section"))
        page.addWidget(label("Publishing hides the working style. Select a published copy and return to its guides to make a revision."))
        page.addWidget(self.action("Publish geometry only", lambda: s.publish(s.active())))
        page.addWidget(self.action("Publish skinned rig", lambda: s.publish(s.active(), True), True))
        page.addWidget(label("Check secondary motion", "section"))
        page.addWidget(label("Builds a fresh rig with a 50° head turn, return and settle. Keys begin at the current frame. Play the range shown below. No colliders or live solver."))
        page.addWidget(self.action("Bake a 2.5 s turn test", lambda: s.publish(s.active(), True, True)))
        page.addWidget(self.action("Return to working style", s.back_to_guides))
        page.addStretch()

    def make_paths(self):
        count = s.build_paths(s.active(), self.joints.value(), self.spacing.value())
        return "%d geometric paths created. Adjust the orange curves if needed." % count

    def build_worker(self):
        page = self.page("Image")
        page.addWidget(label("Local HairDeck generation", "section"))
        page.addWidget(label("Requires a configured checkout and downloaded models. Your selected Python runs scripts/image_to_hair.py outside Maya."))
        self.locations = {}
        for key, name, folder in [("python", "HairDeck Python executable", False), ("repo", "HairDeck repository", True),
                                  ("data", "HAIRDECK_ROOT workspace", True), ("out", "Results folder", True),
                                  ("image", "Character reference", False)]:
            box = W.QLineEdit(str(self.settings.value(key, "")))
            box.setPlaceholderText(name)
            box.setToolTip(name)
            self.locations[key] = box
            row(page, box, button("Browse", lambda k=key, t=name, d=folder: self.browse(k,t,d)))
        self.seed, self.n = number(0, 0, 999999), number(2, 1, 4)
        row(page, "First seed", self.seed, "Variations", self.n)
        self.launch = button("Generate locally", self.generate, True)
        self.cancel = button("Cancel", self.stop)
        self.cancel.setEnabled(False)
        row(page, self.launch, self.cancel)
        self.results = W.QComboBox()
        page.addWidget(self.results)
        row(page, self.action("Import variation", self.import_result), button("Open job folder", self.open_folder))
        page.addWidget(label("Each generation gets its own folder with generation.log. Every import creates a separate style. Use Start to reopen previous results."))
        page.addStretch()

    def browse(self, key, name, folder):
        box = self.locations[key]
        if folder:
            value = W.QFileDialog.getExistingDirectory(self, name, box.text())
        else:
            value = W.QFileDialog.getOpenFileName(self, name, box.text())[0]
        if value:
            box.setText(value)

    def generate(self):
        try:
            values = {k:v.text().strip() for k,v in self.locations.items()}
            if not all(values.values()):
                raise ValueError("Choose all five paths first.")
            self.proc, self.job, self.results_dir = worker.start(values["python"], values["repo"],
                values["data"], values["image"], values["out"], self.n.value(), self.seed.value())
            for key, val in values.items():
                self.settings.setValue(key, val)
            self.launch.setEnabled(False)
            self.cancel.setEnabled(True)
            self.results.clear()
            self.timer.start(900)
            self.report("Running locally…  "+self.job.name)
        except Exception as error:
            self.report(error, True)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.report("Stopping generation…")

    def poll(self):
        rc = self.proc.poll()
        if rc is None:
            return
        self.timer.stop()
        self.cancel.setEnabled(False)
        self.launch.setEnabled(True)
        self.proc = None
        if rc == 0:
            for p in sorted(self.results_dir.glob("cards_seed*.json")):
                self.results.addItem(p.stem, str(p))
        if not self.results.count():
            self.report("No results. Check generation.log in the job folder.", True)
        else:
            self.report("Select a variation to import.")

    def import_result(self):
        if not self.results.currentData():
            raise ValueError("Generate an image result first or open a JSON file on Start.")
        return self.import_file(self.results.currentData())

    def open_folder(self):
        if self.job:
            G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(str(self.job)))
        else:
            self.report("No job yet.")


def show():
    global PANEL
    if PANEL is None:
        parent = wrapInstance(int(OpenMayaUI.MQtUtil.mainWindow()), W.QWidget)
        PANEL = Panel(parent)
    PANEL.show()
    PANEL.raise_()
    PANEL.activateWindow()
    return PANEL

