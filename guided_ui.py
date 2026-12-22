"""Presentation of the five-step desktop workflow."""
from pathlib import Path
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QPixmap, QIcon, QShortcut, QColor
from PySide6.QtWidgets import (QWidget,QLabel,QSizePolicy,QPushButton,QComboBox,QDoubleSpinBox,QLineEdit,
    QHBoxLayout,QVBoxLayout,QProgressBar,QFrame,QScrollArea,QListWidget,QStackedWidget,
    QApplication,QCheckBox,QGraphicsDropShadowEffect,QAbstractSpinBox)
from guided_canvas import Canvas,TOOLS

ASSETS = Path(__file__).parent/"ui"
STEPS = ["Open","Scale","Trace","Review","Export"]
PRESETS = {"Pendant":(.05,2), "Ring":(.05,1), "Earring":(.025,1.5),
           "Filigree":(.01,1), "Sketch":(.05,3), "Custom":(.05,2)}
THEMES = dict(paper=("#ffffff","#20292e"),canvas=("#e7efef","#121a1f"),
              line=("#cbd9db","#48575e"),ink=("#182e36","#eef7fa"),muted=("#506670","#bacdd3"),
              accent=("#006c65","#00746c"),hover=("#00544f","#00635a"),soft=("#daf3ed","#204843"),
              accentText=("#006c65","#80e4d2"),focus=("#4675db","#88baff"),
              warn=("#924500","#ffbf69"),error=("#ad2834","#ff9eaa"))
GAP = 10
INSET = 22


def label(text,role=""):
    l = QLabel(text)
    l.setTextFormat(Qt.PlainText)
    l.setObjectName(role)
    l.setWordWrap(True)
    return l


def button(name,fn,role="",tip=""):
    b = QPushButton(name)
    b.setObjectName(role)
    b.setAccessibleName(name)
    b.setToolTip(tip or name)
    b.clicked.connect(lambda checked=False:fn())
    return b


def combo(name,items):
    c = QComboBox()
    c.addItems(items)
    c.setAccessibleName(name)
    c.setToolTip(name)
    c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    return c


def number(name,value,maximum=10000):
    n = QDoubleSpinBox()
    n.setDecimals(3)
    n.setRange(0,maximum)
    n.setValue(value)
    n.setButtonSymbols(QAbstractSpinBox.NoButtons)
    n.setAccessibleName(name)
    n.setToolTip(name)
    return n


def row(*widgets):
    box = QHBoxLayout()
    box.setSpacing(6)
    for w in widgets:
        box.addWidget(w)
    return box


class Layout:
    def theme(self,*args):
        mode = self.settings.value("theme","System")
        dark = mode=="Dark" or (mode=="System" and QApplication.styleHints().colorScheme()==Qt.ColorScheme.Dark)
        colors = {k:v[int(dark)] for k,v in THEMES.items()}
        qss = (ASSETS/"theme.qss").read_text()
        for name in sorted(colors,key=len,reverse=True):
            qss = qss.replace("@"+name,colors[name])
        self.setStyleSheet(qss)
        for b,key in self.icons.items():
            svg = (ASSETS/"icons"/(key+".svg")).read_bytes().replace(b"#104e50",colors["accentText"].encode())
            p = QPixmap()
            p.loadFromData(svg,"SVG")
            if isinstance(b,QLabel):
                b.setPixmap(p)
                self.setWindowIcon(QIcon(p))
            else:
                b.setIcon(QIcon(p))
                b.setIconSize(QSize(22,22))

    def icon_button(self,key,fn,tip):
        b = button("",fn,tip=tip)
        b.setAccessibleName(tip)
        b.setFixedSize(46,46)
        self.icons[b] = key
        return b

    def build(self):
        self.setWindowTitle("Filigree")
        self.resize(1280,820)
        self.setMinimumSize(900,560)
        self.setAcceptDrops(True)
        base = QWidget()
        self.setCentralWidget(base)
        outer = QVBoxLayout(base)
        outer.setSpacing(0)
        outer.setContentsMargins(0,0,0,0)
        top = QFrame()
        top.setObjectName("header")
        bar = QHBoxLayout(top)
        bar.setContentsMargins(INSET,14,INSET,14)
        mark = QLabel()
        self.icons = {mark:"gem"}
        bar.addWidget(mark)
        bar.addWidget(label("Filigree","brand"))
        bar.addStretch()
        self.tabs = []
        for i,name in enumerate(STEPS):
            l = label(f" {i+1}   {name} ")
            l.setWordWrap(False)
            self.tabs.append(l)
            bar.addWidget(l)
        bar.addStretch()
        self.menu_button = self.icon_button("Menu",self.menu,"Projects, settings and help  ·  Alt+M")
        bar.addWidget(self.menu_button)
        outer.addWidget(top)
        body = QHBoxLayout()
        body.setSpacing(0)
        outer.addLayout(body,1)
        self.stage = QWidget()
        self.stage.setObjectName("stage")
        body.addWidget(self.stage,1)
        area = QVBoxLayout(self.stage)
        area.setContentsMargins(16,14,16,14)
        self.filename = label("","muted")
        self.filename.setWordWrap(False)
        self.filename.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.canvas = Canvas(self)
        self.zoom_out = button("−",lambda:self.canvas.zoom(.8),tip="Zoom out  ·  −")
        self.zoom_in = button("+",lambda:self.canvas.zoom(1.25),tip="Zoom in  ·  +")
        self.zoom_out.setAccessibleName("Zoom out")
        self.zoom_in.setAccessibleName("Zoom in")
        self.zoom_level = button("100%",self.canvas.actual_size,tip="Actual size  ·  1")
        self.zoom_level.setFixedWidth(82)
        self.zoom_level.setAccessibleName("Zoom percentage. Click for actual size")
        self.canvas.scaleChanged.connect(lambda s:self.zoom_level.setText(
            f"{s*100:.1f}%" if s<.1 else f"{s*100:.0f}%"))
        self.pan = button("Pan",lambda:self.canvas.set_pan(self.pan.isChecked()),
                          tip="Pan by dragging  ·  Space + drag or middle drag")
        self.pan.setCheckable(True)
        self.fit = button("Fit",self.canvas.fit,tip="Fit drawing  ·  0")
        self.zoom_part = button("Part",self.canvas.focus_parts,tip="Zoom to selected parts  ·  Z")
        self.layers = self.icon_button("Layers",self.show_layers,"Layers and legend  ·  L")
        for control in (self.zoom_out,self.zoom_level,self.zoom_in,self.pan,self.fit,self.zoom_part):
            control.setFocusPolicy(Qt.TabFocus)
        toolbar = row(self.filename,self.zoom_out,self.zoom_level,self.zoom_in,
                      self.fit,self.pan,self.zoom_part,self.layers)
        toolbar.setStretch(0,1)
        area.addLayout(toolbar)
        self.rail = QWidget()
        self.rail.setObjectName("stage")
        rail = QVBoxLayout(self.rail)
        rail.setContentsMargins(0,0,0,0)
        rail.addStretch()
        self.tools = {}
        for name,key in TOOLS.items():
            b = self.icon_button(name,lambda n=name:self.set_tool(n),
                                 ("Smart pick" if name=="Pick" else name)+"  ·  "+key)
            b.setCheckable(True)
            self.tools[name] = b
            rail.addWidget(b)
        rail.addStretch()
        middle = row(self.rail,self.canvas)
        middle.setStretch(1,1)
        area.addLayout(middle,1)
        self.toast = label("","muted")
        self.undo_toast = button("Undo",self.undo,tip="Undo  ·  Ctrl+Z")
        self.undo_toast.hide()
        area.addLayout(row(self.toast,self.undo_toast))
        panel = QWidget()
        panel.setFixedWidth(410)
        shadow = QGraphicsDropShadowEffect(panel)
        shadow.setBlurRadius(22)
        shadow.setOffset(-3,0)
        shadow.setColor(QColor(15,47,60,28))
        panel.setGraphicsEffect(shadow)
        body.addWidget(panel)
        stack = QVBoxLayout(panel)
        stack.setContentsMargins(INSET,INSET,INSET,INSET)
        stack.setSpacing(GAP)
        self.title = label("","title")
        self.description = label("","muted")
        stack.addWidget(self.title)
        stack.addWidget(self.description)
        self.pages = QStackedWidget()
        stack.addWidget(self.pages,1)
        for create in [self.open_page,self.scale_page,self.trace_page,self.review_page,self.export_page]:
            content = QWidget()
            layout = QVBoxLayout(content)
            layout.setContentsMargins(2,10,2,4)
            layout.setSpacing(GAP)
            create(layout)
            if create!=self.review_page:
                layout.addStretch()
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(content)
            self.pages.addWidget(scroll)
        self.progress = QProgressBar()
        self.progress.setRange(0,0)
        self.progress.hide()
        stack.addWidget(self.progress)
        self.cancel = button("Cancel",self.stop)
        self.cancel.hide()
        stack.addWidget(self.cancel)
        self.back = button("Back",lambda:self.go(self.step-1),tip="Previous step  ·  Alt+Left")
        self.next = button("Next",self.advance,"primary","Continue  ·  Alt+Right")
        nav = row(self.back,self.next)
        nav.setStretch(1,1)
        stack.addLayout(nav)
        for key,fn in {"Alt+M":self.menu,"Ctrl+O":self.choose,"Ctrl+S":self.save_project,
                       "Ctrl+Z":self.undo,"Ctrl+Y":lambda:self.undo(True),"?":self.help,
                       "Alt+Left":self.back.click,"Alt+Right":self.next.click}.items():
            QShortcut(key,self,activated=fn)
        self.theme()
        QApplication.styleHints().colorSchemeChanged.connect(self.theme)

    def open_page(self,l):
        self.open_btn = button("Open drawing…",self.choose,tip="Choose an image or project  ·  Ctrl+O")
        l.addWidget(self.open_btn)
        self.recent = combo("Recent drawings and projects",["Recent files"])
        self.recent.activated.connect(lambda i:self.load(Path(self.recent.itemData(i))) if i else None)
        l.addWidget(self.recent)
        self.sample_btn = button("Try the sample pendant",self.sample,"quiet")
        l.addWidget(self.sample_btn)
        self.quality = label("","good")
        l.addWidget(self.quality)
        self.tips = label("Getting started\n\n1   Use a clear, well-lit drawing.\n\n2   Have one length ready in mm.\n\n3   Check the parts before export.","muted")
        l.addWidget(self.tips)

    def scale_page(self,l):
        self.length = number("Known length in millimetres",0)
        self.length.setSpecialValueText("Enter length")
        self.length.setSuffix(" mm")
        self.length.valueChanged.connect(self.size_hint)
        self.dimensions = label("","good")
        self.skip = button("Skip  ·  Export will be UNSCALED",self.skip_scale)
        self.reset = button("Clear points",self.clear_points,"quiet")
        for w in (label("Known length"),self.length,self.dimensions,self.reset,self.skip):
            l.addWidget(w)

    def trace_page(self,l):
        self.preset = combo("Drawing preset",list(PRESETS))
        self.preset.setCurrentText(self.settings.value("preset","Pendant"))
        self.preset.currentTextChanged.connect(self.apply_preset)
        l.addWidget(label("Preset"))
        l.addWidget(self.preset)
        self.drawer = QWidget()
        form = QVBoxLayout(self.drawer)
        form.setContentsMargins(0,0,0,0)
        self.method = combo("Parts mode",["Designer graph","Inner border","Shared centreline","Components + overlaps"])
        self.smoothness = combo("Smoothness",["Balanced","Smooth","Exact"])
        self.smoothness.setEnabled(False)
        from PySide6.QtWidgets import QSlider
        self.adjust = QSlider(Qt.Horizontal)
        self.adjust.setRange(50,150)
        self.adjust.setValue(100)
        self.adjust.setAccessibleName("Centreline smoothing percent")
        self.adjust.setEnabled(False)
        self.method.currentIndexChanged.connect(lambda i: (
            self.smoothness.setEnabled(i!=0),self.adjust.setEnabled(i>=2),self.position.setEnabled(i<2)))
        self.position = combo("Outline position",["Centreline","Inner edge","Outer edge"])
        self.area = number("Minimum area",.05)
        self.gap = number("Gap in stroke widths",2,20)
        self.angle = number("Gap angle",30,90)
        for name,w in [("Parts mode",self.method),("Smoothness",self.smoothness),("Smoothing 50–150%",self.adjust),("Outline position",self.position),("Minimum area (mm²)",self.area),
                       ("Gap in stroke widths",self.gap),("Gap angle (°)",self.angle)]:
            form.addWidget(label(name))
            form.addWidget(w)
        self.snap = QCheckBox("Snap shared lines")
        self.snap.setToolTip("Average compatible nearby edges within the remaining fit tolerance.")
        def update_snap():
            self.snap.setEnabled(self.method.currentIndex()==1 and self.position.currentIndex()==0
                                 and self.smoothness.currentText()!="Exact")
        for field in (self.method,self.smoothness,self.position):
            field.currentIndexChanged.connect(update_snap)
        update_snap()
        form.addWidget(self.snap)
        from engine.deep import ready
        if ready():
            form.addWidget(button("Deep Vectorization · trial export",self.deep_trial))
        self.drawer.hide()
        self.advanced = button("Advanced",lambda:self.drawer.setVisible(self.advanced.isChecked()))
        self.advanced.setCheckable(True)
        l.addWidget(self.advanced)
        l.addWidget(self.drawer)
        self.apply_preset(self.preset.currentText())

    def review_page(self,l):
        self.status = label("","warning")
        self.count = label("","muted")
        self.queue = QListWidget()
        self.queue.setAccessibleName("Parts to review")
        self.queue.setIconSize(QSize(44,44))
        self.queue.setMinimumHeight(115)
        self.queue.currentItemChanged.connect(self.select_row)
        self.queue.installEventFilter(self)
        self.queue.setContextMenuPolicy(Qt.CustomContextMenu)
        self.queue.customContextMenuRequested.connect(lambda pos:self.context())
        for w in (self.status,self.count,self.queue):
            l.addWidget(w)
        self.accept = button("Accept",self.accept_item,tip="Accept  ·  Enter")
        self.fix = button("Fix",self.context,tip="Change a part  ·  F")
        self.skip_item = button("Skip",self.skip_review,tip="Next item  ·  S")
        l.addLayout(row(self.accept,self.fix,self.skip_item))
        self.bulk = button("",self.bulk_accept)
        l.addWidget(self.bulk)

    def export_page(self,l):
        self.badge = label("","warning")
        self.summary = label("")
        l.addWidget(self.badge)
        l.addWidget(self.summary)
        self.formats = {}
        for ext in ("DXF","SVG","3DM"):
            b = button(ext,lambda e=ext:self.format(e))
            b.setCheckable(True)
            b.setMinimumHeight(62)
            self.formats[ext] = b
        l.addLayout(row(*self.formats.values()))
        l.addWidget(label("File name and location"))
        self.path = QLineEdit()
        self.path.textChanged.connect(self.path.setToolTip)
        self.path.setAccessibleName("Export file name and location")
        self.browse = button("…",self.destination,tip="Choose a folder and file name")
        self.browse.setAccessibleName("Choose a destination")
        l.addLayout(row(self.path,self.browse))
        self.ext = "DXF"
        self.format("DXF")
