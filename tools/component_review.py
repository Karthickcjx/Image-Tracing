"""Offline same-image coverage, small detail and smoothness checks."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
import shapely as sh
from scipy.ndimage import gaussian_filter1d

from engine.components import trace_components
from engine.designer import trace_parts
from engine.part_export import export_parts
from tools.dxf_quality import analyse,load,resample

OUT = Path("build/components")


def generate(image,source):
    r = source["report"]
    settings = dict(factor=r["gap_factor"],angle=r["angle_limit"],polarity=r["polarity"],threshold=r["threshold"])
    new = trace_components(image,r["pitch"],r["smoothness"],r["slider"],min_area=r["min_area"],**settings)
    graph = trace_parts(image,r["pitch"],min_area=new.report["min_area"],**settings)
    for name,data in (("detail_graph.3dm",graph),("components.3dm",new),("components.dxf",new),("components.svg",new)):
        export_parts(OUT/name,data,source["height_mm"],source=source["scale_source"])


def assess(path,image,source,holes,skeleton):
    pitch = source["report"]["pitch"]
    _,curves = load(path)
    canvas = np.zeros_like(image)
    inferred = np.zeros_like(image)
    sidecar = json.loads(path.with_suffix(".3dm.report.json").read_bytes())
    for part in sidecar["parts"]:
        if part["outline"].get("component_fit"):
            p = np.asarray(part["inferred"])/pitch
            cv2.polylines(inferred,[np.rint((p-.5)*256).astype("int32")],False,255,3,shift=8)
    loops = []
    rough = []
    for q,_ in curves:
        p = q/pitch*[1,-1]+[0,len(image)]
        closed = np.linalg.norm(p[0]-p[-1])<1e-5
        cv2.polylines(canvas,[np.rint((p-.5)*256).astype("int32")],closed,255,1,shift=8)
        if closed:
            loops.append(sh.Polygon(p))
            n = max(8,round(sh.LineString(p).length))
            t = resample(p,n,True)
            rough.extend(pitch*np.linalg.norm(t-gaussian_filter1d(t,.1/pitch,mode="wrap",axis=0),axis=1))
    # Symmetric ink evidence. Exclude off-ink predictions from the coverage mask.
    mask = image<128
    on_ink = (canvas>0)&mask
    dist = cv2.distanceTransform((~on_ink).astype("uint8"),cv2.DIST_L2,cv2.DIST_MASK_PRECISE)
    radius = source["report"]["stroke_px"]/2
    covered = dist<=radius
    # Each small white island needs its own comparable-size enclosing CAD loop.
    # A single large surrounding frame cannot satisfy several holes.
    matches = set()
    tree = sh.STRtree(loops)
    for pt,area in holes:
        choices = [i for i in tree.query(pt,predicate="within") if i not in matches and
                   .8*area<=loops[i].area<=4*area]
        if choices:
            matches.add(min(choices,key=lambda i:loops[i].area))
    metrics,_ = analyse(path)
    measured = (canvas>0)&(inferred==0)
    observed_dist = cv2.distanceTransform((~(measured&mask)).astype("uint8"),cv2.DIST_L2,cv2.DIST_MASK_PRECISE)
    return dict(loops=len(loops),open=len(curves)-len(loops),controls=metrics["vertices"],
                small_loops=len(matches),small_candidates=len(holes),
                ink_recall_pct=float(100*covered[skeleton].mean()),
                observed_recall_pct=float(100*(observed_dist[skeleton]<=radius).mean()),
                observed_off_ink_pct=float(100*(~mask)[measured].mean()),
                off_ink_pct=float(100*(~mask)[canvas>0].mean()),
                flips=metrics["means"][1],wiggle_mean_mm=float(np.mean(rough)),
                wiggle_p95_mm=float(np.percentile(rough,95)))


def visual(sample,designer,source,width):
    """Draw the central designer drawing and the two outputs for local inspection."""
    display = np.full((1260,1380,3),255,np.uint8)
    data = json.loads((OUT/"components.3dm.report.json").read_bytes())
    for i,(path,title) in enumerate(((designer,"Designer - different version"),
                                     (sample,"Saved sample"),(OUT/"components.3dm","Components + overlaps"))):
        _,curves = load(path)
        if i==0:
            # The earlier designer document has unrelated studies to the right.
            curves = [(q,n) for q,n in curves if abs(q[:,0].mean())<20]
            points = np.vstack([q for q,n in curves])
            center = (points.min(0)+points.max(0))/2
            scale = min(430/np.ptp(points[:,0]),1160/np.ptp(points[:,1]))
        else:
            center = np.array([width/2*source["report"]["pitch"],
                               source["height_mm"]/2])
            scale = 1160/source["height_mm"]
        cv2.putText(display,title,(24+460*i,40),cv2.FONT_HERSHEY_SIMPLEX,.76,(40,40,40),1,cv2.LINE_AA)
        for j,(p,n) in enumerate(curves):
            q = (p-center)*[scale,-scale]+[230+i*460,640]
            inferred = i==2 and data["exported_objects"][j].get("inference")
            cv2.polylines(display,[np.rint(q*256).astype("int32")],False,
                          (0,80,230) if inferred else (35,35,35),1,cv2.LINE_AA,8)
    cv2.putText(display,"Orange = components with inferred geometry",(870,1240),
                cv2.FONT_HERSHEY_SIMPLEX,.6,(0,80,180),1,cv2.LINE_AA)
    cv2.imwrite(str(OUT/"comparison.png"),display)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image",type=Path)
    parser.add_argument("sample",type=Path)
    parser.add_argument("designer",type=Path)
    parser.add_argument("--reuse",action="store_true")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True,parents=True)
    image = cv2.imread(str(args.image),0)
    source = json.loads(args.sample.with_suffix(".3dm.report.json").read_bytes())
    r = source["report"]
    if image is None or not np.isclose(len(image)*r["pitch"],source["height_mm"]):
        raise ValueError("Image height does not match the sample calibration")
    if not args.reuse:
        generate(image,source)
    mask = np.uint8(image<128)*255
    skeleton = cv2.ximgproc.thinning(mask)>0
    _,labels,stats,_ = cv2.connectedComponentsWithStats(255-mask)
    holes = []
    for idx,(x,y,w,h,area) in enumerate(stats[1:],1):
        if x*y==0 or x+w==image.shape[1] or y+h==len(image) or not 3*r["stroke_px"]**2<area<1/r["pitch"]**2:
            continue
        local = np.pad(np.uint8(labels[y:y+h,x:x+w]==idx),1)
        _,_,_,(u,v) = cv2.minMaxLoc(cv2.distanceTransform(local,cv2.DIST_L2,5))
        holes.append((sh.Point(x+u-.5,y+v-.5),int(area)))
    results = {p.name:assess(p,image,source,holes,skeleton) for p in
               (args.sample,OUT/"detail_graph.3dm",OUT/"components.3dm")}
    designer,_ = analyse(args.designer)
    results["designer_style_only"] = dict(closed=designer["closed"],flips=designer["means"][1])
    (OUT/"checks.json").write_text(json.dumps(results,indent=2))
    visual(args.sample,args.designer,source,image.shape[1])
    print(results)


if __name__=="__main__":
    main()
