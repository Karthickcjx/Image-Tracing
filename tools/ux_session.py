"""Prepare the offline participant drawing and check the two correction targets."""
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
from shapely import Point, Polygon

from engine.capture import load_image
from engine.designer import trace_parts
from engine.part_edit import History
from engine.part_export import export_parts
from engine.sample import pendant
from engine.scale import reference


def prepare():
    folder = Path("build/ux/session")
    folder.mkdir(parents=True,exist_ok=True)
    source = folder/"Rosette.png"
    rgb,_ = pendant()
    assert cv2.imwrite(str(source),cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR))
    rgb,_ = load_image(source)
    scale = reference([(700,85),(700,1081)],86)
    pitch = scale["mm_per_px"]
    history = History(trace_parts(rgb,pitch,min_area=.05))
    for y,action,value in [(179,"rename","Bail"),(656,"relabel","pearl")]:
        target = Point(700*pitch,y*pitch)
        part, = [p for p in history.result.parts if Polygon(p.displayed["points"]).contains(target)]
        field = "name" if action=="rename" else "type"
        assert getattr(part,field)!=value
        history.edit(action,[part.id],value)
        updated = next(p for p in history.result.parts if p.id==part.id)
        assert getattr(updated,field)==value
    with TemporaryDirectory() as tmp:
        path = export_parts(Path(tmp)/"exercise.dxf",history.result,len(rgb)*pitch,source=scale)
        assert path.is_file()
    print("Both targets edited and DXF checked.",source)


if __name__=="__main__":
    prepare()
