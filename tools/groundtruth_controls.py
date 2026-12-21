"""Four independent synthetic region controls with analytic, registered Rhino curves."""
from pathlib import Path
import json

import cv2
import numpy as np
import rhino3dm as rh

from tools.groundtruth import run


def fixture(folder,index):
    folder.mkdir(parents=True,exist_ok=True)
    image = np.full((400,600),255,np.uint8)
    path = folder/f"control_{index}.3dm"
    png = folder/f"control_{index}.png"
    model = rh.File3dm()
    model.Settings.ModelUnitSystem = rh.UnitSystem.Millimeters
    layer = model.Layers.AddLayer("bead",(0,0,0,255))
    aux = model.Layers.AddLayer("construction",(80,80,80,255))
    attrs = rh.ObjectAttributes()
    attrs.LayerIndex = layer
    # Different counts, pen widths and nestings. No parameters estimated from these images.
    configs = [
        [(100,100,52),(250,255,64),(445,165,78)],
        [(150,200,115),(150,200,42),(420,200,84)],
        [(130,125,74),(130,295,46),(305,220,71),(484,115,50),(484,295,66)],
        [(300,200,164),(300,200,118),(300,200,53),(73,200,40),(527,200,40)]]
    for x,y,r in configs[index]:
        cv2.circle(image,(x,y),r,0,2+index,cv2.LINE_AA)
        center = rh.Point3d((x+.5)/20,(400-y-.5)/20,0)
        model.Objects.AddCircle(rh.Circle(center,r/20),attrs)
    attrs.LayerIndex = aux
    model.Objects.AddLine(rh.Point3d(0,0,0),rh.Point3d(1,1,0),attrs)
    attrs.Name = png.name
    plane = rh.PlaneSurface(rh.Plane.WorldXY,rh.Interval(0,30),rh.Interval(0,20))
    model.Objects.AddSurface(plane,attrs)
    if not model.Write(str(path),7) or not cv2.imwrite(str(png),image):
        raise OSError(path)
    return path,png


def controls():
    rows = []
    for index in range(4):
        path,png = fixture(Path("build/groundtruth/controls"),index)
        data = run(path,png,layers=["bead"],synthetic=True)
        rows.append(dict(index=index,reference=data["reference"],status=data["registration"]["status"],
            residual_px=data["registration"]["check_max_px"],count=data["reference_count"],
            found=data["part_count"],matched=len(data["matches"]),recall=data["recall"],
            precision=data["precision"],classification=data["classification"],
            visible_max_mm=max((m["visible"]["pooled"]["mm"]["maximum"] for m in data["matches"]),default=None)))
    return rows


if __name__=="__main__":
    rows = controls()
    print(rows)
    Path("docs/groundtruth_controls.json").write_text(json.dumps(rows,indent=2,allow_nan=False),encoding="utf8")
