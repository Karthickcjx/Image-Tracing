"""Face selection and conservative grouping operate on ids only."""
from collections import Counter
from pathlib import Path
import json
from .local_ai import REGISTRY
from .face_data import digest
from tempfile import NamedTemporaryFile

import cv2
import numpy as np
from shapely import Polygon,STRtree
from .face_data import image_id
from .parts import TYPES


def priority(data):
    neighbors = Counter(i for pair in data.adjacency for i in pair)
    predictions = data.report.get("ai_preview",{})
    median = max(1e-9,float(np.median([p.area_mm2 for p in data.parts]))) if data.parts else 1.
    def score(p):
        margin = predictions.get(p.id,{}).get("margin",p.confidence)
        impact = 1+np.log1p(p.area_mm2/median)+.2*neighbors[p.id]
        reviewed = any(f.startswith("user:") for f in p.flags)
        return reviewed,-impact*(1-margin),p.id
    return sorted(data.parts,key=score)


def pairs(data):
    parts = data.parts
    polys = [Polygon(p.visible_outline["points"]) for p in parts]
    if not polys:
        return
    tree = STRtree(polys)
    axis = (min(p.bounds[0] for p in polys)+max(p.bounds[2] for p in polys))/2
    eps = 2*data.report["pitch"]
    for i,a in enumerate(polys):
        for j in sorted(tree.query(a,predicate="dwithin",distance=max(eps,.5*np.sqrt(a.area)))):
            if j<=i:
                continue
            b = polys[j]
            size = np.sqrt(min(a.area,b.area))
            dist = a.distance(b)
            ratio = min(a.area,b.area)/max(a.area,b.area)
            link = a.exterior.intersection(b.exterior).length/min(a.length,b.length)
            mirror = np.hypot(a.centroid.x+b.centroid.x-2*axis,a.centroid.y-b.centroid.y)<size*.3
            names = sorted([parts[i].type,parts[j].type])
            pattern = names[0]==names[1] and ratio>.65
            values = [float(dist<=eps),link,ratio,float(a.contains(b) or b.contains(a)),
                      float(mirror),float(pattern),dist/size,a.centroid.distance(b.centroid)/size]
            values.extend(names.count(name) for name in TYPES)
            yield (parts[i].id,parts[j].id),values


def clusters(data,weights,version,threshold=.93):
    scores = {}
    for ids,x in pairs(data):
        score = float(1/(1+np.exp(-np.clip(np.dot([1,*x],weights),-40,40))))
        if score>=threshold:
            scores[tuple(sorted(ids))] = score
    groups = {p.id:{p.id} for p in data.parts}
    for a,b in sorted(scores,key=lambda pair:(-scores[pair],pair)):
        joint = groups[a]|groups[b]
        if all((i,j) in scores for i in joint for j in joint if i<j):
            for key in joint:
                groups[key] = joint
    out = []
    for group in sorted({tuple(sorted(g)) for g in groups.values() if len(g)>1}):
        p = min(scores[i,j] for i in group for j in group if i<j)
        out.append(dict(ids=list(group),source="ai",model="pair logistic",version=version,
                        probability=p,top2=[["same",p],["separate",1-p]]))
    return out


def snap(mask,faces,threshold=.55):
    """Rank by intersection over face area, breaking ties by overlap pixels."""
    candidates = []
    for key,(x,y,roi) in faces.items():
        hit = np.count_nonzero(mask[y:y+roi.shape[0],x:x+roi.shape[1]] & roi)
        area = np.count_nonzero(roi)
        if area and hit/area>=threshold:
            candidates.append((-hit/area,-hit,key))
    return [k for _,_,k in sorted(candidates)]



def session(directory,side):
    import onnxruntime as ort
    ort.disable_telemetry_events()
    name = f"mobile-sam-{side}.onnx"
    spec = json.loads(REGISTRY.read_bytes())["models"][name]
    blob = (directory/name).read_bytes()
    if len(blob)!=spec["bytes"] or digest(blob)!=spec["sha256"]:
        raise ValueError("MobileSAM hash mismatch")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    return ort.InferenceSession(blob,options,providers=["CPUExecutionProvider"]),spec


class Prompts:
    def __init__(self,image,data,cache,directory):
        self.shape = image.shape[:2]
        h,w = self.shape
        self.scale = 1024/max(h,w)
        self.size = max(1,round(w*self.scale)),max(1,round(h*self.scale))
        self.points = []
        self.stack = []
        self.selected = set()
        self.decoder,self.spec = session(directory,"decoder")
        path = Path(cache)/(image_id(image)+"-"+self.spec["version"]+".npy")
        try:
            self.embedding = np.load(path,allow_pickle=False)
            if self.embedding.shape!=(1,256,64,64) or self.embedding.dtype!=np.float32:
                raise ValueError()
        except (OSError,ValueError,EOFError):
            encoder,_ = session(directory,"encoder")
            rgb = cv2.resize(image,self.size).astype(np.float32)
            if rgb.ndim==2:
                rgb = cv2.cvtColor(rgb,cv2.COLOR_GRAY2RGB)
            tensor = np.zeros((1024,1024,3),np.float32)
            tensor[:self.size[1],:self.size[0]] = (rgb-[123.675,116.28,103.53])/[58.395,57.12,57.375]
            self.embedding = encoder.run(None,{"image":tensor.transpose(2,0,1)[None]})[0]
            path.parent.mkdir(parents=True,exist_ok=True)
            with NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
                np.save(tmp,self.embedding,allow_pickle=False)
            Path(tmp.name).replace(path)
        self.faces = {}
        for p in data.parts:
            if not p.visible:
                continue
            q = np.floor(np.array(p.displayed["points"])/data.report["pitch"]).astype(np.int32)
            x,y = np.maximum(q.min(0),0)
            X,Y = np.minimum(q.max(0)+1,[w,h])
            if X>x and Y>y:
                roi = np.zeros((Y-y,X-x),np.uint8)
                cv2.fillPoly(roi,[q-[x,y]],1)
                self.faces[p.id] = (int(x),int(y),roi)

    def apply(self,start,end=None,negative=False,reset=False):
        x,y = map(int,start)
        h,w = self.shape
        self.stack.append((self.points.copy(),self.selected.copy()))
        if reset:
            self.points = []
        if end is not None:
            x1,y1 = np.minimum(start,end).astype(int)
            x2,y2 = np.maximum(start,end).astype(int)
            self.points = [((x1+x2)/2,(y1+y2)/2,1),(x1,y1,0),(x2,y2,0)]
        else:
            self.points.append((x,y,int(not negative)))
        prompt = np.array([self.points+[(0,0,-1)]],np.float32)
        prompt[:,:,:2] *= self.scale
        raw = self.decoder.run(None,dict(embedding=self.embedding,points=prompt))[0][0]
        scores = raw[-4:]
        idx = int(np.argmax(scores[1:]))+1 if len(self.points)==1 else 0
        logits = raw[:-4].reshape(4,256,256)[idx]
        small = cv2.resize(logits,(1024,1024))[:self.size[1],:self.size[0]]
        mask = cv2.resize(small,(w,h))>0
        if end is not None:
            box = np.zeros_like(mask)
            box[max(0,y1):y2+1,max(0,x1):x2+1] = True
            mask &= box
        ids = snap(mask,self.faces)
        if end is None:
            def inside(key,px,py):
                left,top,roi = self.faces[key]
                u,v = int(px)-left,int(py)-top
                return 0<=v<roi.shape[0] and 0<=u<roi.shape[1] and roi[v,u]
            ids = [k for k in ids if all(bool(inside(k,u,v))==bool(label) for u,v,label in self.points)][:1]
        self.selected = set(ids)
        self.evidence = dict(source="ai",model="MobileSAM",version=self.spec["version"],
            estimated_iou=float(scores[idx]),ids=ids,points=self.points.copy())
        return ids

    def undo(self):
        if self.stack:
            self.points,self.selected = self.stack.pop()
