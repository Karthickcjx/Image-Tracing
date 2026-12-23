"""Review actions use the existing part editor's history and local models."""
from pathlib import Path
import math
import sys

from PySide6.QtCore import Qt,QEvent
from PySide6.QtGui import QIcon,QCursor
from PySide6.QtWidgets import QMenu,QInputDialog,QMessageBox,QListWidgetItem,QFileDialog

from engine.assistance import priority,Prompts
from engine.local_ai import REGISTRY
from engine.parts import TYPES
from engine.ink import pending
from guided_canvas import TOOLS,DEEPSKETCH_LAYER

WEIGHTS = REGISTRY.parent/"sam" if getattr(sys,"frozen",False) else Path(__file__).parent/"build/ai/sam"


def reason(p,ai):
    if "Merged ink" in p.flags:
        return "Merged ink · Fix to review"
    if p.completed and "accepted" not in p.flags:
        fronts = p.outline.get("front_ids",[])
        if fronts:
            status = "Preview" if p.suggestion else "Included"
            return status+" · behind "+", ".join(map(str,fronts))
        return "Check the hidden edge"
    if "Possible tip contact" in p.flags:
        return "Check tip clearance"
    if ai:
        return "AI · "+("Check type" if ai["needs_type"] else "Suggested")+" · "+ai["top2"][0]["label"]
    if p.review or p.risks and any(p.risks.values()):
        return "Check the outline"
    if p.type=="other" or p.confidence<.8:
        return "Check the part type"
    return "Check the shape"


class Review:
    @property
    def predictions(self):
        return self.history.result.report.get("ai_preview",{}) if self.ai and self.history else {}

    def pending(self):
        return [p for p in self.history.result.parts if p.id not in self.done]

    def badge_text(self):
        if not self.history.result.parts:
            return "Blocked · No closed parts"
        n = len(self.pending())
        return f"Needs review ({n})" if n else "Verified · All parts reviewed"

    def refresh(self,key=None):
        self.prompt = None
        data = self.history.result
        self.lookup = {p.id:p for p in data.parts}
        self.done.intersection_update(self.lookup)
        from engine.join_review import summary
        self.status.setText(self.badge_text()+summary(data))
        self.count.setText(f"{len(self.done)} of {len(data.parts)} reviewed")
        self.high = {p.id for p in self.pending() if p.confidence>=.9 and not (
            any(p.risks.values()) or p.suggestion or p.review or p.flags or p.type=="other" or p.id in self.predictions)}
        self.bulk.setText(f"Accept all high-confidence ({len(self.high)})")
        self.bulk.setEnabled(bool(self.high))
        self.bulk.setAccessibleName(self.bulk.text())
        self.bulk.setToolTip("Mark clear parts as reviewed without changing their shapes")
        self.queue.blockSignals(True)
        self.queue.clear()
        order = sorted(priority(data),key=lambda p:(p.id in self.done,"Merged ink" not in p.flags))
        selected = 0
        for p in order:
            ai = self.predictions.get(p.id)
            if self.ai_only and not ai and "accepted AI type" not in p.flags:
                continue
            pts = p.displayed["points"]
            xs,ys = zip(*pts)
            x,y = max(0,int(min(xs)/self.pitch)-3),max(0,int(min(ys)/self.pitch)-3)
            w,h = int(max(xs)/self.pitch)-x+6,int(max(ys)/self.pitch)-y+6
            thumb = self.canvas.sheet.copy(x,y,w,h).scaled(48,48,Qt.KeepAspectRatio,Qt.SmoothTransformation)
            note = "Reviewed" if p.id in self.done else reason(p,ai)
            title = (p.name or f"Part {p.id}").replace("_"," ").capitalize()
            item = QListWidgetItem(QIcon(thumb),title+"\n"+note,self.queue)
            item.setData(Qt.UserRole,p.id)
            item.setToolTip(f"{title} · {p.type} · {p.confidence:.0%}\n{note}")
            if key==p.id:
                selected = self.queue.count()-1
        self.queue.blockSignals(False)
        self.queue.setCurrentRow(selected)
        if not self.queue.count():
            self.select_row(None)
        self.next.setEnabled(bool(data.parts))

    def select_row(self,item,*args):
        self.ids = [item.data(Qt.UserRole)] if item else []
        for b in (self.accept,self.fix,self.skip_item):
            b.setEnabled(bool(item))
        self.canvas.draw()
        self.zoom_part.setEnabled(any(key in self.canvas.paths for key in self.ids))
        if self.ids and self.ids[0] in self.canvas.paths and self.queue.hasFocus() and not self.canvas.fitting:
            item = self.canvas.paths[self.ids[0]]
            visible = self.canvas.mapToScene(self.canvas.viewport().rect()).boundingRect()
            if not visible.intersects(item.sceneBoundingRect()):
                self.canvas.centerOn(item)

    def select_ids(self,ids):
        if not ids:
            return self.notify("No matching part. Try another point.")
        for i in range(self.queue.count()):
            if self.queue.item(i).data(Qt.UserRole)==ids[0]:
                self.queue.setCurrentRow(i)
                break
        self.ids = ids
        self.canvas.draw()
        self.zoom_part.setEnabled(any(k in self.canvas.paths for k in self.ids))

    def set_tool(self,name):
        self.pan.setChecked(False)
        self.canvas.set_pan(False)
        self.canvas.tool = name
        self.canvas.marks = []
        for tool,b in self.tools.items():
            b.setChecked(tool==name)
        if self.step==3:
            self.notify(dict(Select="Ctrl-click two parts to select both. Right-click to edit.",
                Merge="Click another touching part to join it to the selection.",
                Split="Pick two points across the selected part.",
                Redraw="Mark the start, a new point and the end. Press Enter to finish.",
                Measure="Pick two points to measure.",Pick="Smart pick · Click inside a part.")[name])
            self.canvas.draw()

    def pick(self,point,key,add,right):
        if self.busy:
            return
        if self.step==1:
            self.checkpoint("Scale point")
            self.points = [] if len(self.points)==2 else self.points
            self.points.append(point)
            self.canvas.draw()
            self.size_hint()
            if len(self.points)==2:
                self.length.setFocus()
                self.length.selectAll()
            return
        if self.step!=3:
            return
        tool = self.canvas.tool
        if right:
            if key and key not in self.ids:
                self.select_ids([key])
            return self.context()
        if tool=="Pick":
            def smart():
                prompt = self.prompt or Prompts(self.rgb,self.history.result,Path.home()/".filigree/cache",WEIGHTS)
                return prompt,prompt.apply(point,reset=True)
            def picked(value):
                self.prompt,ids = value
                self.select_ids(ids)
            return self.run("Selecting a part",smart,picked)
        if tool in ("Measure","Redraw","Split"):
            pts = self.canvas.marks
            pts.append(point)
            self.canvas.draw()
            if len(pts)==2 and tool=="Measure":
                n = math.dist(*pts)
                self.notify(f"{n:.1f} pixels" if self.unscaled else f"{n*self.pitch:.3f} mm")
                self.canvas.marks = []
            if len(pts)==2 and tool=="Split":
                self.finish_line()
        elif key:
            if tool=="Merge" and self.ids and key!=self.ids[0]:
                self.edit("merge",ids=[self.ids[0],key])
            else:
                self.select_ids(list(dict.fromkeys(self.ids+[key])) if add else [key])

    def finish_line(self):
        if len(self.canvas.marks)>=2:
            self.edit(self.canvas.tool.lower(),[[x*self.pitch,y*self.pitch] for x,y in self.canvas.marks])

    def context(self):
        if not self.ids:
            return
        menu = QMenu(self)
        for name,fn in [("Rename",self.rename),("Change type",self.relabel),
                        ("Merge",lambda:self.edit("merge") if len(self.ids)==2 else self.set_tool("Merge")),
                        ("Split",lambda:self.set_tool("Split")),("Redraw",lambda:self.set_tool("Redraw")),
                        ("Delete",lambda:self.edit("delete")),("Accept suggestion",self.accept_item)]:
            menu.addAction(name,fn)
        repair = pending(self.history.result,self.ids[0])
        if repair:
            menu.addAction("Review · "+repair["kind"],self.accept_item)
            menu.addAction("Keep original ink",lambda:self.edit("keep ink"))
        if self.lookup[self.ids[0]].completed:
            menu.addAction("Reject suggestion",lambda:self.edit("reject"))
        if self.ids[0] in self.predictions:
            menu.addAction("Reject AI type",lambda:self.relabel(self.lookup[self.ids[0]].type))
        menu.exec(self.fix.mapToGlobal(self.fix.rect().topLeft()) if self.queue.hasFocus() else QCursor.pos())

    def rename(self):
        name,ok = QInputDialog.getText(self,"Rename","Part name")
        if ok and name.strip():
            self.edit("rename",name)

    def relabel(self,value=None):
        if not value:
            value,ok = QInputDialog.getItem(self,"Change type","Part type",[*TYPES,"space"],0,False)
            if not ok:
                return
        self.edit("space" if value=="space" else "relabel",value,review=True)

    def edit(self,action,value=None,ids=None,review=False):
        ids = ids or (self.ids if action in ("delete","merge") else self.ids[:1])
        if not ids:
            return self.notify("Select a part first.")
        old = self.snapshot(action.title())
        def apply():
            self.history.edit(action,ids,value)
        def updated(_):
            self.push(old)
            self.set_tool("Select")
            self.done.difference_update(ids)
            if review:
                self.done.update(ids)
            self.refresh(None if review else ids[0])
            self.notify("Change saved in history.",True)
        self.run("Updating parts",apply,updated,cancellable=False)

    def accept_item(self):
        if not self.ids:
            return
        key = self.ids[0]
        repair = pending(self.history.result,key)
        if repair:
            owners = ", ".join(map(str,repair["owners"]))
            warning = ("This opens a gap. Choose No if the parts should touch.\n"
                       if repair.get("separated") else "")
            answer = QMessageBox.question(self,"Merged ink",
                f"{repair['kind']}? This changes parts {owners}.\n{warning}"
                "Yes applies the proposed repair. No keeps the original curves.",
                QMessageBox.Yes|QMessageBox.No|QMessageBox.Cancel,QMessageBox.Cancel)
            if answer!=QMessageBox.Cancel:
                self.edit("repair ink" if answer==QMessageBox.Yes else "keep ink",review=key not in self.predictions)
            return
        if self.lookup[key].completed and "accepted" not in self.lookup[key].flags:
            proposal = self.history.result.report.get("completions",{}).get(key)
            if isinstance(proposal,dict) and (proposal.get("crossings") or proposal.get("review_reasons")):
                fronts = ", ".join(str(i) for i in proposal.get("front_ids",[]))
                why = ", ".join(proposal.get("review_reasons",[]))
                message = f"Proposed behind parts {fronts}." if fronts else "Foreground uncertain."
                if why:
                    message += "\nReview required for "+why+"."
                message += f"\nCrossed outlines: {proposal.get('crossings',0)}. Include this hidden edge?"
                if QMessageBox.question(self,"Hidden edge",message,
                        QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
                    return
            return self.edit("accept",review=key not in self.predictions)
        if key in self.predictions:
            return self.relabel(self.predictions[key]["top2"][0]["label"])
        self.checkpoint("Accept part")
        self.done.add(key)
        self.refresh()

    def bulk_accept(self):
        self.checkpoint("Accept clear parts")
        n = len(self.high)
        self.done.update(self.high)
        self.refresh()
        self.notify(f"{n} parts marked as reviewed.",True)

    def skip_review(self):
        if self.queue.count():
            self.queue.setCurrentRow((self.queue.currentRow()+1)%self.queue.count())

    def show_layers(self):
        menu = QMenu(self)
        for key,val in self.canvas.layers.items():
            action = menu.addAction(key)
            action.setCheckable(True)
            action.setChecked(val)
            action.toggled.connect(lambda checked,k=key:self.toggle_layer(k,checked))
        menu.addAction("Load DeepSketch SVG (experimental)…",self.load_deepsketch)
        menu.addSeparator()
        for text in ["Blue · stones and beads","Purple · petals and scrolls","Teal · other shapes",
                     "Orange · selection","Dashes · suggested edge or AI type"]:
            menu.addAction(text).setEnabled(False)
        menu.exec(self.layers.mapToGlobal(self.layers.rect().bottomLeft()))

    def load_deepsketch(self):
        from engine.deepsketch import read_strokes
        filename,_ = QFileDialog.getOpenFileName(self,"Preview DeepSketch strokes","","SVG (*_final.svg)")
        if not filename:
            return
        sheet = self.canvas.sheet
        try:
            strokes = read_strokes(Path(filename),sheet.width(),sheet.height())
        except (OSError,ValueError) as exc:
            QMessageBox.warning(self,"DeepSketch preview unchanged",str(exc))
            return
        self.canvas.deepsketch = strokes
        self.toggle_layer(DEEPSKETCH_LAYER,True)
        self.notify("Check pink stroke alignment. Preview only, excluded from saves and exports.")

    def toggle_layer(self,key,on):
        self.canvas.layers[key] = on
        self.canvas.draw()
        self.zoom_part.setEnabled(any(k in self.canvas.paths for k in self.ids))

    def eventFilter(self,obj,event):
        if event.type()==QEvent.KeyPress and obj is self.queue:
            if event.key() in (Qt.Key_Plus,Qt.Key_Equal,Qt.Key_Minus,Qt.Key_1,Qt.Key_0) or (
                    event.key()==Qt.Key_Z and not event.modifiers()):
                self.canvas.keyPressEvent(event)
                return True
        if event.type()==QEvent.KeyPress and obj is self.queue and not event.modifiers():
            if event.key() in (Qt.Key_F,Qt.Key_S,Qt.Key_Return,Qt.Key_Enter,Qt.Key_L,Qt.Key_0,
                                 *(ord(k) for k in TOOLS.values())):
                self.keyPressEvent(event)
                return True
        return super().eventFilter(obj,event)

    def keyPressEvent(self,event):
        key = event.key()
        if not event.modifiers() and self.step==3 and not self.busy:
            if key in (Qt.Key_Return,Qt.Key_Enter):
                return self.finish_line() if self.canvas.tool=="Redraw" else self.accept_item()
            if key==Qt.Key_F:
                return self.context()
            if key==Qt.Key_S:
                return self.skip_review()
            if key==Qt.Key_L:
                return self.show_layers()
            for tool,k in TOOLS.items():
                if key==ord(k) and self.tools[tool].isEnabled():
                    return self.set_tool(tool)
        if key==Qt.Key_0:
            return self.canvas.fit()
        super().keyPressEvent(event)
