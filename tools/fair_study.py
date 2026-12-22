"""Run after preserving the e1fb584 graph and centre exports in build/fair."""
import json
from copy import deepcopy
import numpy as np
from engine.smooth import trace_border,trace_parts
from engine.part_export import export_parts
from tools.designer_review import source,PITCH
from tools.rhino_style import OUT,compare
from tools.smooth_report import duplicate,corners
from tools.smooth import synthetic


def save(result,name,image,real=True):
    r = deepcopy(result)
    if real:
        keep = {p.id for p in r.parts if np.max(np.array(p.displayed["points"])[:,1])>=len(image)*PITCH/2}
        for p in r.parts:
            if p.id in keep:
                while p.parent_id and p.parent_id not in keep:
                    keep.add(p.parent_id)
                    p = next(a for a in r.parts if a.id==p.parent_id)
        r.parts = [p for p in r.parts if p.id in keep]
        r.open_curves = [e for e in r.open_curves if e["part_id"] in keep or
                         (e["part_id"] is None and np.max(np.array(e["points"])[:,1])>=len(image)*PITCH/2)]
    auth = dict(method="Unscaled",acknowledged=True) if real else dict(method="Synthetic",mm_per_px=PITCH)
    file = export_parts(OUT/(name+".3dm"),r,len(image)*PITCH,source=auth)
    report,_ = compare(file)
    paths = {p.id:np.array(p.displayed["points"])/PITCH for p in r.parts}
    report["duplicates"] = duplicate(paths,image<160,8 if real else r.report["stroke_px"])
    if not real:
        report["corners"] = corners(paths.values())
    (OUT/(name+".json")).write_text(json.dumps(report,indent=2))
    print(name,report["inflections"],report["cp10"],report["duplicates"],report.get("corners"),flush=True)


if __name__=="__main__":
    OUT.mkdir(exist_ok=True,parents=True)
    s = synthetic()
    save(trace_border(s,PITCH),"synthetic",s,False)
    image = source()
    baseline = trace_parts(image,PITCH)
    for mode in ("Balanced","Smooth"):
        result = trace_border(image,PITCH,baseline=baseline,smoothness=mode)
        save(result,mode,image)
        if mode=="Balanced":
            from engine.shared_border import constrain
            from engine.parts import hierarchy
            from engine.smooth import shared
            clone = deepcopy(result)
            paths = {p.id:np.asarray(p.displayed["points"])/PITCH for p in baseline.parts}
            report = clone.report
            report["snap_requested"] = True
            constrain(clone.parts,paths,PITCH,report["tolerances"]["smoothing_px"],.045,report)
            hierarchy(clone.parts)
            report["neighbours"] = shared({p.id:np.array(p.displayed["points"])/PITCH for p in clone.parts},
                                           report["stroke_px"],PITCH,.045)
            save(clone,"Snapped",image)
