"""Local face observations. Only explicit supervision supplies a target."""
import base64
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from shapely import Polygon, STRtree, affinity
from .parts import TYPES, descriptors


def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def image_id(image):
    return digest(canonical(image.shape)+image.tobytes())


def features(result):
    polygons = {p.id:Polygon(p.visible_outline["points"]) for p in result.parts}
    if not polygons:
        return {}
    bounds = np.array([poly.bounds for poly in polygons.values()])
    left,top = bounds[:,:2].min(0)
    right,bottom = bounds[:,2:].max(0)
    width = right-left
    area = width*(bottom-top)
    parts = {p.id:p for p in result.parts}
    keys = list(polygons)
    tree = STRtree([p.exterior for p in polygons.values()])
    rows = {}
    for p in result.parts:
        poly = polygons[p.id]
        center = poly.centroid
        row = descriptors(poly)
        row["solidity"] = poly.area/poly.convex_hull.area
        row["convexity"] = poly.convex_hull.length/poly.length
        row["relative_area"] = poly.area/area
        row["axis_distance"] = abs(center.x-(left+right)/2)/width
        siblings = [polygons[k.id].area for k in result.parts if k.parent_id==p.parent_id]
        row["sibling_ratio"] = poly.area/np.median(siblings)
        ancestors = []
        parent = p.parent_id
        while parent in parts and parent not in ancestors:
            ancestors.append(parent)
            parent = parts[parent].parent_id
        row["depth"] = len(ancestors)
        row["in_seat"] = any(parts[k].type=="stone_seat" for k in ancestors)
        near = [keys[i] for i in tree.query(poly.exterior,predicate="dwithin",
                distance=2*result.report["pitch"]) if keys[i]!=p.id]
        for name in TYPES:
            row["near_"+name] = sum(parts[k].type==name for k in near)
        row["on_band"] = bool(row["near_band"] or any(parts[k].type=="band" for k in ancestors))
        row["rotation"] = poly.intersection(affinity.rotate(poly,180,origin="centroid")).area/poly.area
        q = np.array([poly.exterior.interpolate(t,normalized=True).coords[0]
                      for t in np.arange(64)/64],np.float32)
        (x,y),(a,b),angle = cv2.fitEllipse(q)
        c,s = np.cos(np.deg2rad(angle)),np.sin(np.deg2rad(angle))
        uv = (q-[x,y])@np.array([[c,-s],[s,c]])
        row["ellipse_residual"] = np.mean(abs(np.linalg.norm(uv*2/np.maximum([a,b],1e-8),axis=1)-1))
        v = np.roll(q,-3,axis=0)-q
        theta = np.arctan2(v[:,1],v[:,0])
        turn = np.angle(np.exp(1j*(theta-np.roll(theta,3))))
        if not poly.exterior.is_ccw:
            turn = -turn
        extreme = (abs(turn)>np.roll(abs(turn),1)) & (abs(turn)>=np.roll(abs(turn),-1))
        row["positive_extrema"] = sum(extreme & (turn>.15))
        row["negative_extrema"] = sum(extreme & (turn<-.15))
        row["tips"] = sum(extreme & (turn>1.25))
        row["tip_angle"] = np.pi-turn.max()
        rows[p.id] = {k:float(v) for k,v in row.items()}
    return rows


def observation(image,result,part,values,source,annotator,stamp,drawing=None,**labels):
    xy = np.array(part.visible_outline["points"])/result.report["pitch"]
    lo,hi = xy.min(0),xy.max(0)
    scale = 56/max(hi-lo)
    offset = 32-scale*(lo+hi)/2
    crop = cv2.warpAffine(image,np.array([[scale,0,offset[0]],[0,scale,offset[1]]]),(64,64),
                          borderValue=(255,255,255))
    if crop.ndim==3:
        crop = cv2.cvtColor(crop,cv2.COLOR_RGB2GRAY)
    mask = np.zeros((64,64),np.uint8)
    cv2.fillPoly(mask,[np.rint(xy*scale+offset).astype("int32")],255)
    def png(array):
        return base64.b64encode(cv2.imencode(".png",array)[1]).decode()
    key = image_id(image)
    target = dict(is_part=None,type=None,group_id=None,z_order=None)
    target.update(labels)
    return dict(face_id=part.id,drawing_id=drawing or key,image_sha256=key,
                geometry_sha256=digest(canonical(part.visible_outline["points"])),
                descriptors=values,gray=png(crop),mask=png(mask),rule=part.type,
                labels=target,label_source=source,annotator=annotator,timestamp=stamp)


class Corrections:
    def __init__(self,folder,image):
        self.image = image
        self.key = image_id(image)
        self.path = Path(folder)/".filigree"/self.key/"corrections.jsonl"
        self.session = datetime.now(timezone.utc).isoformat()

    def __call__(self,before,after,event):
        stamp = datetime.now(timezone.utc).isoformat()
        ids = set(event.get("ids",[]))
        action = event["action"]
        rows = []
        if ids:
            values = features(before)
            for part in before.parts:
                if part.id not in ids:
                    continue
                labels = {}
                if action=="relabel":
                    labels.update(is_part=True,type=event["value"])
                elif action=="group":
                    labels["group_id"] = event["value"]
                elif action=="space":
                    labels["is_part"] = False
                elif action in ("front","back"):
                    labels["z_order"] = next(p.z_order for p in after.parts if p.id==part.id)
                rows.append(observation(self.image,before,part,values[part.id],"editor_correction",
                                        "local-user",stamp,**labels))
        prior_ids = {p.id for p in before.parts}
        record = dict(schema=1,image_sha256=self.key,timestamp=stamp,session=self.session,event=event,rows=rows,
                      changed=[dict(id=p.id,type=p.type,z_order=p.z_order,
                                    geometry_sha256=digest(canonical(p.displayed["points"])))
                               for p in after.parts if p.id in ids or p.id not in prior_ids])
        if action in ("group","ungroup"):
            from .assistance import pairs
            record["pairs"] = [dict(ids=list(pair),x=x,same=int(action=="group"))
                               for pair,x in pairs(before) if set(pair)<=ids]
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.path.open("ab") as stream:
            stream.write(canonical(record)+b"\n")
