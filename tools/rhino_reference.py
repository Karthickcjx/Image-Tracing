"""Read the origin-centred model only. Never write to the source document."""
import json
from collections import Counter
from pathlib import Path
import sys

import numpy as np
import rhino3dm as r
from shapely import Polygon, LineString, Point


def extract(path):
    model = r.File3dm.Read(str(path))
    if not model or model.Settings.ModelUnitSystem != r.UnitSystem.Millimeters:
        raise ValueError("Expected a Rhino document in millimetres.")
    rows, shapes = [], {}
    for i,obj in enumerate(model.Objects):
        curve = obj.Geometry
        if not isinstance(curve,r.Curve) or curve.GetBoundingBox(True).Min.X > 100:
            continue
        points = []
        for j in range(curve.SpanCount):
            span = curve.SpanDomain(j)
            for u in np.linspace(span.T0,span.T1,32,endpoint=False):
                p = curve.PointAt(u)
                points.append([p.X,p.Y])
        end = curve.PointAtEnd
        points.append([end.X,end.Y])
        line = LineString(points)
        row = dict(id=i,layer=model.Layers[obj.Attributes.LayerIndex].Name,
                   closed=curve.IsClosed,segments=getattr(curve,"SegmentCount",curve.SpanCount),
                   length_mm=line.length,bounds=line.bounds,points=points,parent_id=None)
        if curve.IsClosed:
            poly = Polygon(points)
            shapes[i] = poly.buffer(0)
            row.update(area_mm2=poly.area,centroid=list(poly.centroid.coords[0]),valid=poly.is_valid)
        rows.append(row)
    parents = {}
    for i,p in shapes.items():
        parents[i] = min((j for j,q in shapes.items() if q.area>p.area+1e-8 and q.covers(p)),
                         key=lambda j:shapes[j].area,default=None)
    depths = Counter()
    for row in rows:
        if row["closed"]:
            parent = row["parent_id"] = parents[row["id"]]
            depth = 0
            while parent is not None:
                depth += 1
                parent = parents[parent]
            row["depth"] = depth
            row["start_depth"] = sum(q.area>shapes[row["id"]].area+1e-8 and
                                     q.contains(Point(row["points"][0])) for q in shapes.values())
            depths[depth] += 1
    bounds = np.array([x["bounds"] for x in rows])
    return dict(units="mm",source=path.name,curves=rows,summary=dict(
        start_depths=dict(Counter(row["start_depth"] for row in rows if row["closed"])),
        closed=len(shapes),open=len(rows)-len(shapes),depths=dict(sorted(depths.items())),
        size_mm=(bounds[:,2:].max(0)-bounds[:,:2].min(0)).tolist(),
        median_area_mm2=float(np.median([x.area for x in shapes.values()])),
        layers=dict(Counter(x["layer"] for x in rows))))


if __name__=="__main__":
    path = Path(sys.argv[1]) if len(sys.argv)>1 else next((Path.home()/"Downloads").glob("*Trousseau*Tikka.3dm"))
    data = extract(path)
    print(data["summary"])
    Path("docs/reference_tikka_parts.json").write_text(json.dumps(data,allow_nan=False),encoding="utf8")
