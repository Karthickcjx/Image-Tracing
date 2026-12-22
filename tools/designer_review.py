"""Compare native-pixel drawing evidence for both Parts engines."""
import json
from collections import Counter
from pathlib import Path
import cv2
import numpy as np
from shapely import Polygon, LineString
from scipy.spatial import cKDTree
from engine.parts import segment

OUT = Path("build/parts")
PITCH = .03


def audit(image,result,name):
    h,w = image.shape
    ink = image < 160
    width = 8.0  # Fixed baseline pen estimate for both versions of this drawing.
    rows, samples = [], []
    def add(points,kind,owner,closed=False):
        q = np.array(points)/PITCH
        if q[:,1].max()<h/2:
            return
        path = np.vstack((q,q[0])) if closed else q
        line = LineString(path)
        xy = np.array(line.segmentize(1).coords)
        samples.append(xy)
        gaps,short = [],[]
        for a,b in zip(path,path[1:]):
            length = np.linalg.norm(a-b)
            if length<width*.5 or not closed:
                continue
            test = np.linspace(a,b,int(length)+1).astype(int)
            blank = ~ink[test[:,1].clip(0,h-1),test[:,0].clip(0,w-1)]
            run = max(np.diff(np.r_[-1,np.where(~blank)[0],len(blank)]))-1
            if run>=width*.5:
                (gaps if run>=width else short).append([a.tolist(),b.tolist()])
        rows.append(dict(id=len(rows)+1,owner=owner,kind=kind,closed=closed,points_px=q.tolist(),
                         bridges=gaps,short_blank_runs=short,partners=[]))
    for p in result.parts:
        observed = p.visible_outline.get("observed_run")
        add(observed or p.displayed["points"],"negative-space candidate" if p.type=="other" else "part candidate",p.id,not observed)
        if p.inferred:
            add(p.inferred,"inferred completion",p.id)
    for e in result.open_curves:
        add(e["points"],"facet line" if e["part_id"] else "open stroke",e["part_id"])
    trees = [cKDTree(q) for q in samples]
    for i,a in enumerate(samples):
        if not rows[i]["closed"]:
            continue
        for j,b in enumerate(samples[:i]):
            if not rows[j]["closed"] or np.any(a.min(0)>b.max(0)+1.5*width) or np.any(b.min(0)>a.max(0)+1.5*width):
                continue
            u,v,tree = (a,b,trees[j]) if len(a)<len(b) else (b,a,trees[i])
            d,k = tree.query(u)
            mid = ((u+v[k])/2).astype(int)
            mask = (d>=.5*width)&(d<=1.5*width)&ink[mid[:,1].clip(0,h-1),mid[:,0].clip(0,w-1)]
            if mask.mean()>=.65:
                rows[i]["partners"].append(j+1)
                rows[j]["partners"].append(i+1)
    canvas = cv2.cvtColor(image,cv2.COLOR_GRAY2BGR)
    used = []
    for row,xy in zip(rows,samples):
        if row["partners"]:
            row["kind"]="duplicate edge candidate"
        if row["bridges"]:
            row["kind"]="gap-bridge candidate"
        color = (35,40,205) if row["bridges"] or row["partners"] else (140,105,0)
        if row["kind"]=="inferred completion":
            color=(0,140,250)
        cv2.polylines(canvas,[xy.astype("int32")],False,color,2)
        pos = xy[xy[:,1]>=h/2][0].astype(int)
        center = pos.copy()
        while any(np.linalg.norm(center-old)<31 for old in used):
            center[1]+=32
            if center[1]>=h-15:
                center[0]+=34
                center[1]=int(h/2)+17
        used.append(center)
        cv2.line(canvas,pos,center,color,1)
        cv2.circle(canvas,center,15,color,-1)
        cv2.putText(canvas,str(row["id"]),center-[12,-4],0,.42,(255,255,255),1,cv2.LINE_AA)
    cv2.imwrite(str(OUT/f"{name}_numbered.png"),canvas[h//2:])
    data=dict(reference="Tikka raster, native px. Hypotheses only.",stroke_px=width,
              counts=Counter(r["kind"] for r in rows),curves=len(rows),
              paired=sum(bool(r["partners"]) for r in rows),bridges=sum(len(r["bridges"]) for r in rows),
              completions=sum(r["kind"]=="inferred completion" for r in rows),rows=rows)
    data["paired_rate"] = data["paired"]/max(1,len(rows))
    data["short_runs"] = sum(len(r["short_blank_runs"]) for r in rows)
    print(name,{k:v for k,v in data.items() if k!="rows"})
    return data


def source():
    OUT.mkdir(exist_ok=True,parents=True)
    return cv2.imread(str(next((Path.home()/"Downloads").glob("*66f0c33319cfb4b8.png"))),0)


def baseline():
    image = source()
    old = segment(image,PITCH)
    data = audit(image,old,"region")
    Path("docs/double_contour_audit.json").write_text(json.dumps(data,indent=2))
    return image,data


def render(image,data):
    canvas = cv2.cvtColor(image,cv2.COLOR_GRAY2BGR)
    canvas = cv2.addWeighted(canvas,.48,np.full_like(canvas,255),.52,0)
    for row in data["rows"]:
        q = np.array(row["points_px"])
        if row["kind"]=="inferred completion":
            line = LineString(q)
            for d in np.arange(0,line.length,10):
                pts = [line.interpolate(t).coords[0] for t in np.arange(d,d+6)]
                cv2.polylines(canvas,[np.int32(pts)],False,(0,113,245),2,cv2.LINE_AA)
        else:
            color = (166,58,105) if row["kind"]=="facet line" else (106,111,0)
            cv2.polylines(canvas,[np.int32(q)],row["closed"],color,2,cv2.LINE_AA)
    return canvas


def review():
    from engine.designer import trace_parts
    image,old = baseline()
    result = trace_parts(image,PITCH)
    new = audit(image,result,"designer")
    print("Unmatched legacy IDs",result.report["unmatched_region_ids"])
    (OUT/"designer.json").write_text(json.dumps(result.data(),allow_nan=False))
    (OUT/"designer_audit.json").write_text(json.dumps(new))
    before,after = render(image,old),render(image,new)
    for blob in result.report["blobs"]:
        x,y,w,h = blob["bounds_px"]
        if blob["kind"]!="noise":
            cv2.rectangle(after,(x,y),(x+w,y+h),(210,111,0),1)
    cv2.imwrite(str(OUT/"designer_overlay.png"),after[len(image)//2:])
    cards = []
    priority = [r for r in old["rows"] if r["kind"]=="inferred completion" or r["bridges"] or r["partners"]]
    priority.sort(key=lambda r:(-len(r["bridges"]),-LineString(r["points_px"]).length,r["id"]))
    for n,row in enumerate(priority[:20],1):
        q = np.array(row["points_px"])
        x,y = np.mean([q.min(0),q.max(0)],axis=0).astype(int)
        radius = int(max(95,np.ptp(q,axis=0).max()*.85))
        crop = np.s_[max(y-radius,0):y+radius,max(x-radius,0):x+radius]
        imgs = []
        for version,canvas in (("Source",image),("Regions",before),("Designer",after)):
            file = f"compare_{n}_{version}.png"
            cv2.imwrite(str(OUT/file),canvas[crop])
            imgs.append(f'<figure><img src="{file}"><figcaption>{version}</figcaption></figure>')
        cards.append(f'<section><h2>{n:02} &nbsp; Region curve {row["id"]} / part {row["owner"]}</h2><div>{"".join(imgs)}</div></section>')
    for row in new["rows"]:
        if row["partners"]:
            print("Inspect candidate",row["id"],row["partners"])
    stats = "".join(f'<tr><td>{label}</td><td>{d["curves"]}</td><td>{d["paired_rate"]:.2%}</td><td>{d["bridges"]}</td><td>{d["completions"]}</td></tr>'
                    for label,d in (("Regions",old),("Designer",new)))
    html = f"""<!doctype html><meta charset="utf-8"><title>Filigree | Tikka comparison</title>
<style>body{{font:16px/1.5 Segoe UI,sans-serif;background:#edf2f1;color:#163637;margin:4% auto;max-width:1160px;padding:12px}}
section,header{{background:white;padding:2%;margin-bottom:20px;border-radius:12px}}div{{display:flex;gap:12px}}figure{{flex:1;margin:0}}
img{{width:100%;display:block}}figcaption{{font-weight:600;margin-top:6px}}h1,h2{{margin:0 0 12px}}h2{{font-size:18px}}
table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;border-bottom:1px solid #cdd;padding:8px}}a{{color:#006967}}</style>
<header><h1>Tikka / Lower half</h1><table><tr><th>Mode</th><th>Curves</th><th>Paired</th><th>Blank spans ≥8 px</th><th>Suggestions</th></tr>{stats}</table>
<p>Source-image checks only. Curves crossing the midpoint count once. Amber dashes show proposed geometry, violet lines show facets and blue boxes mark wide ink for inspection.</p>
<p><a href="region_numbered.png">Original IDs</a> · <a href="designer_numbered.png">Designer IDs</a> · <a href="designer_overlay.png">Full overlay</a> · <a href="designer.json">Graph and audit log</a></p>
<p>A pair requires 65% support on the shorter curve, at 4 to 12 px separation with ink between samples. Check the numbered images for local contacts.</p>
<p>Review the stone base against the rose, ambiguous scroll interiors, small junctions and possible duplicate rim facets. The proposed stone base crosses foreground ink and requires manual review.</p>
<h2>Stone and rose</h2><div>"""
    stone = next((p for p in result.parts if p.inferred),None)
    if stone:
        x,y,X,Y = np.int32(np.array(Polygon(stone.visible_outline["points"]).bounds)/PITCH)
        for label,canvas in (("Source",image),("Regions",before),("Designer",after)):
            cv2.imwrite(str(OUT/f"stone_{label}.png"),canvas[max(0,y-30):Y+75,max(0,x-30):X+30])
            html += f'<figure><img src="stone_{label}.png"><figcaption>{label}</figcaption></figure>'
    html += "</div>"
    for row in new["rows"]:
        for partner in row["partners"]:
            if partner<=row["id"]:
                continue
            pair = [row,new["rows"][partner-1]]
            small = min(pair,key=lambda r:LineString(r["points_px"]).length)
            x,y = np.mean(small["points_px"],axis=0).astype(int)
            html += f'<h2>Possible duplicate / curves {row["id"]} and {partner}</h2><div>'
            for label,canvas in (("Source",image),("Regions",before),("Designer",after)):
                file = f'pair_{row["id"]}_{partner}_{label}.png'
                cv2.imwrite(str(OUT/file),canvas[max(0,y-80):y+80,max(0,x-80):x+80])
                html += f'<figure><img src="{file}"><figcaption>{label}</figcaption></figure>'
            html += "</div>"
    html += "<p>Twenty inspection sites ranked by unsupported spans then length of the original inferred run.</p></header>"
    (OUT/"review_v2.html").write_text(html+"".join(cards),encoding="utf8")
    print(len(result.parts),result.report["completions"],Counter(b["kind"] for b in result.report["blobs"]))


if __name__=="__main__":
    review()
