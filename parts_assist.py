"""Editor controls for local inference, training and model versions."""
from pathlib import Path
import json
import sys

from PySide6.QtCore import QProcess,QTimer,Qt
from PySide6.QtWidgets import (QProgressBar,QComboBox,QDoubleSpinBox,QGridLayout,QPushButton,
                               QLabel,QInputDialog,QMessageBox,QWidget)
from engine.face_data import canonical,digest
from engine.local_ai import REGISTRY,load_preview


class Assist(QWidget):
    def __init__(self,editor,folder):
        super().__init__(editor)
        self.editor = editor
        self.folder = Path(folder) if folder else None
        self.root = Path.home()/".filigree"/"models"
        self.prompt = None
        self.weights = None
        self.job = QProcess(self)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.progress)
        self.job.finished.connect(self.finished)
        self.job.errorOccurred.connect(self.failed)
        layout = QGridLayout(self)
        layout.setContentsMargins(0,0,0,0)
        self.filter = QComboBox()
        self.filter.addItems(["Review queue","AI-labelled","Low margin","User-corrected"])
        self.filter.currentIndexChanged.connect(lambda:editor.refresh())
        layout.addWidget(self.filter,0,0)
        self.threshold = QDoubleSpinBox()
        self.threshold.setRange(0,1)
        self.threshold.setSingleStep(.05)
        self.threshold.setValue(.8)
        self.threshold.setPrefix("Layer min ")
        self.threshold.valueChanged.connect(lambda:editor.refresh())
        layout.addWidget(self.threshold,0,1)
        self.sam = QPushButton("Smart pick")
        self.sam.setCheckable(True)
        self.sam.toggled.connect(self.switch_sam)
        layout.addWidget(self.sam,1,0)
        self.train = QPushButton("Learn from my corrections")
        self.train.clicked.connect(self.training)
        layout.addWidget(self.train,2,0,1,2)
        self.bar = QProgressBar()
        self.bar.setRange(0,0)
        self.bar.hide()
        layout.addWidget(self.bar,6,0,1,2)
        self.train.setToolTip("Train locally using corrections saved beside this drawing. The current model is kept unless results improve.")
        for i,(name,method) in enumerate([("Undo prompt",self.undo),("Model versions",self.versions),
                ("Suggestions",self.groups),("Accept group",lambda:self.group("group")),
                ("Reject group",lambda:self.group("ungroup")),("Accept AI type",self.accept_type)]):
            b = QPushButton(name)
            b.clicked.connect(lambda checked=False,fn=method:fn())
            layout.addWidget(b,*[(1,1),(7,0),(3,0),(3,1),(4,0),(4,1)][i])
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message,5,0,1,2)

    def switch_sam(self,enabled):
        self.prompt = None
        self.message.setText("Click inside. Right-click excludes. Drag for a box. Shift adds a point." if enabled else "")

    def click(self,start,end,negative,add):
        from engine.assistance import Prompts
        e = self.editor
        try:
            if self.prompt is None:
                directory = REGISTRY.parent/"sam"
                if not getattr(sys,"frozen",False):
                    directory = REGISTRY.parent.parent/"build/ai/sam"
                self.prompt = Prompts(e.image,e.history.result,self.root.parent/"cache",directory)
            ids = self.prompt.apply(start,end,negative,reset=not add and not negative)
            e.history.result.report.setdefault("selection_events",[]).append(self.prompt.evidence)
            self.select(ids)
            self.message.setText("Smart pickion / "+str(ids) if ids else "No matching face. Select a boundary and use Split or Redraw.")
        except (ImportError,OSError,ValueError,RuntimeError,KeyError) as exc:
            self.sam.setChecked(False)
            self.message.setText(f"SAM unavailable. {exc}")

    def select(self,ids):
        e = self.editor
        e.list.blockSignals(True)
        for i in range(e.list.count()):
            item = e.list.item(i)
            item.setSelected(item.data(Qt.UserRole) in ids)
        e.list.blockSignals(False)
        e.paint()

    def undo(self):
        if self.prompt:
            self.prompt.undo()
            self.select(self.prompt.selected)

    def groups(self):
        from engine.assistance import clusters
        data = self.editor.history.result
        if self.weights is None:
            from engine.retrain import pair_fit
            weights = pair_fit([])[0]
            spec = json.loads(REGISTRY.read_bytes())["models"]["group-preview"]
            if digest(canonical(weights))!=spec["sha256"]:
                return self.message.setText("Group model verification failed.")
            self.weights = weights,spec["version"]
        proposals = clusters(data,*self.weights)
        data.report["group_suggestions"] = [g for g in proposals if
            g["ids"] not in data.report.get("rejected_groups",[]) and
            not any(i in data.report.get("groups",{}) for i in g["ids"])]
        options = data.report["group_suggestions"]
        if not options:
            self.editor.paint()
            self.message.setText("No pair exceeded the grouping threshold.")
            return
        labels = [f"AI {g['probability']:.0%} / {g['ids']}" for g in options]
        self.editor.paint()
        choice,ok = QInputDialog.getItem(self,"Group suggestions","Review a group",labels,0,False)
        if ok:
            self.select(options[labels.index(choice)]["ids"])
            self.message.setText(choice+" / accept or reject")

    def group(self,action):
        ids = sorted(self.editor.ids())
        if len(ids)<2:
            return self.message.setText("Select at least two parts.")
        self.editor.apply(action,ids,"group_"+"_".join(map(str,ids)))

    def accept_type(self):
        ids = self.editor.ids()
        data = self.editor.history.result
        prediction = data.report.get("ai_preview",{}).get(ids[0]) if len(ids)==1 else None
        if not prediction:
            return self.message.setText("Select a face with an AI suggestion.")
        name = prediction["top2"][0]["label"]
        self.editor.apply("space" if name=="space" else "relabel",ids,name)

    def training(self):
        if self.job.state()!=QProcess.NotRunning:
            self.job.kill()
            return
        if not self.folder:
            return self.message.setText("Open an image or project to use local corrections.")
        self.root.mkdir(parents=True,exist_ok=True)
        args = [] if getattr(sys,"frozen",False) else [str(Path(__file__).with_name("app.py"))]
        self.job.start(sys.executable,args+["--train-parts",str(self.folder),str(self.root)])
        self.train.setText("Cancel training")
        self.bar.show()
        self.timer.start(250)

    def progress(self):
        path = self.root/"progress.txt"
        if path.exists():
            self.message.setText(path.read_text(encoding="utf8"))

    def failed(self,error):
        self.timer.stop()
        self.bar.hide()
        self.train.setText("Learn from my corrections")
        self.message.setText("Training interrupted")

    def finished(self,code,status):
        self.timer.stop()
        self.bar.hide()
        self.train.setText("Learn from my corrections")
        if status==QProcess.CrashExit:
            return self.message.setText("Training cancelled")
        self.progress()
        if not code and " Version " in self.message.text():
            path = self.root/self.message.text().split(" Version ")[-1]/"metrics.json"
            if path.exists():
                stats = json.loads(path.read_bytes())
                before,after = [stats["synthetic_"+k]["forest"]["top1"] for k in ("before","after")]
                self.message.setText(self.message.text()+f"\nSample accuracy {before:.1%} to {after:.1%}")
        if not code and (self.root/"active.txt").exists():
            summary = self.message.text()
            if summary.startswith("Improved"):
                self.activate((self.root/"active.txt").read_text().strip())
                self.message.setText(summary)

    def versions(self):
        options = ["Base rules","Base synthetic forest"]+[p.parent.name for p in sorted(self.root.glob("*/metrics.json"))]
        name,ok = QInputDialog.getItem(self,"Model versions","Select version or roll back",options,0,False)
        if ok:
            self.activate({"Base rules":"base","Base synthetic forest":"forest"}.get(name,name))

    def activate(self,name):
        e = self.editor
        try:
            self.root.mkdir(parents=True,exist_ok=True)
            if name=="base":
                e.preview_model = None
                self.weights = None
            elif name=="forest":
                from engine.retrain import base_rows,fit,split
                from tempfile import TemporaryDirectory
                training,validation,_ = split(base_rows())
                model,_,_,_ = fit(training,validation)
                with TemporaryDirectory() as tmp:
                    file = Path(tmp)/"face.xml"
                    model.save(str(file))
                    e.preview_model = load_preview(file)
                self.weights = None
            else:
                path = self.root/name
                model = load_preview(path/"face.xml",path/"registry.yaml")
                spec = json.loads((path/"registry.yaml").read_bytes())["models"]["pairs"]
                blob = (path/"pairs.json").read_bytes()
                if digest(blob)!=spec["sha256"]:
                    raise ValueError("Pair model verification failed")
                self.weights = json.loads(blob),name
                e.preview_model = model
            tmp = self.root/"active.tmp"
            tmp.write_text(name)
            tmp.replace(self.root/"active.txt")
            e.refresh()
            self.message.setText("Selected "+name)
        except (OSError,ValueError,KeyError) as exc:
            self.message.setText(str(exc))
