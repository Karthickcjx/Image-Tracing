"""Optional external worker. PyTorch stays out of the desktop process."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import cv2
import numpy as np

from . import scale
from .export import _rhino,_svg
from .geometry import sample_segment


ROOT = (Path(sys.executable).parent/"../../..").resolve() if getattr(sys,"frozen",False) else Path(__file__).resolve().parents[1]
MODELS = ROOT/"build/deep-vectorization"
PYTHON = MODELS/"cpu/Scripts/python.exe"
WORKER = ROOT/"tools/deep_predict.py"


def ready():
    return all(p.is_file() for p in (PYTHON,WORKER,MODELS/"upstream/vectorization/__init__.py",
                                      MODELS/"line.weights",MODELS/"curve.weights"))


def primitives(archive,kind,shape):
    with np.load(archive,allow_pickle=False) as data:
        origins,vectors = data["origins"],data["vectors"]
        if (kind not in ("curve","line") or tuple(data["shape"])!=shape or
                origins.shape!=(len(vectors),2) or vectors.shape!=(len(origins),10,8 if kind=="curve" else 6)
                or not np.isfinite(vectors).all() or not np.isfinite(origins).all()):
            raise ValueError("Unexpected Deep Vectorization output")
    for origin,patch in zip(origins,vectors):
        for row in patch:
            width,prob = map(float,row[-2:])
            if prob<.5 or width<=0:
                continue
            xy = row[:-2].reshape(-1,2)+origin
            if np.linalg.norm(xy[-1]-xy[0])<.5:
                continue
            if kind=="curve":
                # Exact degree elevation of a quadratic Bezier.
                a,b,c = xy
                xy = np.array([a,(a+2*b)/3,(c+2*b)/3,c])
            yield dict(type="spline" if kind=="curve" else "line",points=xy,
                       score=prob,width_px=width,closed=False)


def measure(strokes,image):
    canvas = np.zeros(image.shape,np.uint8)
    for seg in strokes:
        p = sample_segment(seg,.05)
        cv2.polylines(canvas,[np.rint((p-.5)*256).astype("int32")],False,255,1,shift=8)
    mask = image<128
    skeleton = cv2.ximgproc.thinning(mask.astype("uint8")*255)>0
    dist = cv2.distanceTransform(np.uint8(~(mask&(canvas>0))),cv2.DIST_L2,cv2.DIST_MASK_PRECISE)
    return dist[skeleton],float(100*(~mask)[canvas>0].mean()) if canvas.any() else None


def write_predictions(path,archive,kind,image,pitch,source,*,masked=False):
    path,authorization = scale.authorize(path,source,pitch)
    sidecar = path.with_suffix(path.suffix+".report.json")
    if path.exists() or sidecar.exists():
        raise ValueError("Choose a new filename for the experimental export.")
    strokes = list(primitives(archive,kind,image.shape))
    if not strokes:
        raise ValueError("No usable predictions")
    writer = {".3dm":_rhino,".svg":_svg}[path.suffix.lower()]
    shapes = []
    for stroke in strokes:
        p = stroke["points"]*pitch
        if writer is _rhino:
            p[:,1] = len(image)*pitch-p[:,1]
        shapes.append(("CENTRELINE",[dict(stroke,points=p)]))
    info = dict(masked=masked,model="Deep Vectorization of Technical Drawings",primitive=kind,scale_source=authorization,
                stage="Raw patch predictions without refinement, merging or part segmentation",
                threshold=.5,open=len(strokes),closed=0,
                predictions=[dict(score=s["score"],width_px=s["width_px"]) for s in strokes])
    with TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp)/path.name
        writer(staged,shapes,len(image)*pitch,authorization["units"]=="unitless")
        report = Path(tmp)/sidecar.name
        report.write_text(json.dumps(info,allow_nan=False),encoding="utf8")
        staged.rename(path)
        report.rename(sidecar)
    return path


def trial(path,kind,rgb,pitch,source):
    if not ready() or kind not in ("curve","line"):
        raise ValueError("Optional CPU worker, repository or weights unavailable.")
    from .preprocess import preprocess
    gray = cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    prep = preprocess(gray,pitch,min_area_mm2=0,max_upscale=1)
    pad = prep.transform.pad
    mask = 255-prep.base_mask[pad:-pad,pad:-pad]
    with TemporaryDirectory() as folder:
        png = Path(folder)/"input.png"
        png.write_bytes(cv2.imencode(".png",mask)[1].tobytes())
        archive = png.with_suffix(".npz")
        proc = subprocess.run([PYTHON,"-I",WORKER,MODELS,kind,png,archive],capture_output=True,
                              creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),timeout=900)
        if proc.returncode:
            raise ValueError("Deep Vectorization failed. "+proc.stderr.decode(errors="replace")[-180:])
        return write_predictions(path,archive,kind,gray,pitch,source,masked=True)
