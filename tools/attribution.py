"""Offline single-factor metrology study. Run python -m tools.attribution."""
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import shapely as sh

from engine.trace import trace
from engine.preprocess import preprocess, resize_mask
from tools import jewellery as cad
from tools.degrade import EFFECTS, degrade

PITCH = .04
SEEDS = (137, 211, 307)
GRID = {
    "resolution": [.005, .01, .02, .03, .04, .05],
    "blur": [0, .6, 1.2, 1.8, 2.4, 3],
    "tilt": [0, 1.6, 3.2, 4.8, 6.4, 8],
    "radial": [0, .0018, .0036, .0054, .0072, .009],
    "gradient": [0, .016, .032, .048, .064, .08],
    "shadow": [0, .042, .084, .126, .168, .21],
    "glare": [0, 16, 32, 48, 64, 80],
    "noise": [0, .2, .4, .6, .8, 1],
    "jpeg": [None, 95, 80, 65, 45, 25],
    "srgb": [0, .2, .4, .6, .8, 1],
}


def shapes() -> dict:
    """Centred CAD outlines. The prongs project from an annular seat."""
    result = {"disk": [cad.UNIT*6], "band": [cad.UNIT*7, cad.UNIT*5]}
    result.update({n: p for n, p, _ in cad.designs() if n in ("heart", "floral", "filigree")})
    # Rectangular radial tabs intersect the seat away from the bore.
    seat = sh.Polygon(cad.UNIT*5)
    for angle in np.arange(6)*np.pi/3:
        c, s = np.cos(angle), np.sin(angle)
        tab = np.array([[4,-.18],[7,-.18],[7,.18],[4,.18]]) @ [[c,s],[-s,c]]
        seat = seat.union(sh.Polygon(tab))
    result["prongs"] = [np.asarray(seat.exterior.coords)[:-1], cad.UNIT*4.1]
    return result


def render(name: str, seed: int, pitch: float) -> tuple[np.ndarray, list[np.ndarray]]:
    """Render linear coverage at a seeded subpixel phase and retain its exact CAD."""
    size = round(20.48/pitch)
    center = (size/2 + np.random.default_rng(seed).uniform(-.5,.5,2))*pitch
    truth = [p+center for p in shapes()[name]]
    high = np.full((8*size, 8*size), 230, np.uint8)
    for i, p in enumerate(truth):
        cv2.fillPoly(high, [np.rint(p*8/pitch-.5).astype(np.int32)], 230 if i else 35)
    return cv2.resize(high, (size,size), interpolation=cv2.INTER_AREA), truth


def encode(values: np.ndarray) -> np.ndarray:
    """Apply the sRGB transfer function to linear intensities from zero to one."""
    return np.where(values <= .0031308, 12.92*values, 1.055*values**(1/2.4)-.055)


def expose(image: np.ndarray, factor: str, level: float | None, seed: int,
           pitch: float) -> np.ndarray:
    """Apply exactly one effect, expressed in the units of GRID."""
    if factor == "resolution" or not level:
        return image
    if factor == "blur":
        return cv2.GaussianBlur(image, (0,0), level)
    if factor == "srgb":
        return np.rint((1-level)*image+level*255*encode(image/255)).astype(np.uint8)
    if factor == "tilt":
        y, x = np.indices(image.shape, dtype=np.float32)
        mid = (len(image)-1)/2
        theta = np.deg2rad(level)
        denom = 1-(x-mid)*pitch*np.tan(theta)/100
        return cv2.remap(image, (mid+(x-mid)/(np.cos(theta)*denom)).astype("f"),
                         (mid+(y-mid)/denom).astype("f"), cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_REPLICATE)
    if factor == "jpeg":
        data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, int(level)])[1]
        return cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
    active = ("shot","gaussian") if factor == "noise" else (factor,)
    controls = {k: float(k in active) for k in EFFECTS}
    return degrade(image, level/GRID[factor][-1], seed, **controls)[0]


def calibrate(factor: str, level: float | None, seed: int, pitch: float) -> dict:
    """Recover a global pitch from mid-contrast crossings of an off-axis 10 mm bar."""
    size = round(20.48/pitch)
    center = size/2+np.random.default_rng(seed).uniform(-.5,.5,2)
    x = (np.arange(size)+.5-center[0])*pitch
    coverage = np.clip((5-abs(x-2))/pitch+.5, 0, 1)
    bar = np.full((size,size),230,np.uint8)
    mid = round(center[1])
    bar[mid-round(1/pitch):mid+round(1/pitch)] = np.rint(230-195*coverage)
    line = expose(bar, factor, level, seed, pitch)[mid-2:mid+3].mean(axis=0)
    inside = np.flatnonzero(line < (35+230)/2)
    edges = []
    for i,j in ((inside[0],-1),(inside[-1],1)):
        edges.append(i+j*(132.5-line[i])/(line[i+j]-line[i]))
    recovered = 10/(edges[1]-edges[0])
    return dict(true_mm_per_px=pitch, recovered_mm_per_px=recovered, error_mm_per_px=recovered-pitch)


def directed(source: list[np.ndarray], target: list[np.ndarray]) -> np.ndarray:
    """Signed sample-to-segment distances with even-odd material membership."""
    samples, weights, edges = [], [], []
    for p in source:
        q = sh.get_coordinates(sh.segmentize(sh.LinearRing(p), .005))
        length = np.linalg.norm(np.diff(q, axis=0), axis=1)
        weights.append((length+np.roll(length,1))/2)
        samples.append(q[:-1])
    xy = np.vstack(samples)
    inside = np.zeros(len(xy), bool)
    for p in target:
        edges.append(sh.linestrings(np.stack([p, np.roll(p,1,axis=0)],axis=1)))
        inside ^= sh.contains_xy(sh.Polygon(p), xy)
    _, d = sh.STRtree(np.concatenate(edges)).query_nearest(
        sh.points(xy), return_distance=True, all_matches=False)
    return np.column_stack((np.where(inside,-d,d), np.concatenate(weights)))


def metrics(paths: list[np.ndarray], reference: list[np.ndarray]) -> dict:
    """Bidirectional errors. Positive bias indicates excess material including filled holes."""
    forward, reverse = directed(paths,reference), directed(reference,paths)
    reverse[:,0] *= -1
    samples = np.vstack((forward, reverse))
    return dict(**cad.statistics(abs(samples)), signed_mm=np.average(samples[:,0], weights=samples[:,1]),
                loops=len(paths))


def raw(gray: np.ndarray, pitch: float, blur: bool, pad: int = 0,
        scale: int = 1) -> list[np.ndarray]:
    """Mirror the native foreground-centre convention and minimum-area filter."""
    image = cv2.GaussianBlur(gray,(5,5),.8) if blur else gray
    method = cv2.THRESH_BINARY if pad else cv2.THRESH_BINARY_INV
    mask = cv2.threshold(image,0,255,method | cv2.THRESH_OTSU)[1]
    contours = cv2.findContours(mask,cv2.RETR_LIST,cv2.CHAIN_APPROX_NONE)[0]
    return [((c[:,0]+.5)/scale-pad)*pitch for c in contours
            if len(c)>=5 and cv2.contourArea(c)*(pitch/scale)**2>=.05]


def evaluate(gray: np.ndarray, truth: list[np.ndarray], pitch: float) -> dict:
    """Record accepted native stages or the production recovery path if needed."""
    a, b = raw(gray,pitch,False), raw(gray,pitch,True)
    row = dict(expected=len(truth))
    paths = {"A":a, "B":b}
    try:
        # Standard keeps a valid native result. Defer the expensive recovery
        # mask (particularly thinning a filled disk) until it is needed.
        try:
            result = trace(gray,pitch,.035,mode="advanced",corners=True)
            if any(not s["metrics"]["passed"] for l in result["loops"] for s in l["segments"]):
                raise ValueError("Native fit failed")
        except ValueError:
            result = trace(gray,pitch,.035,mode="advanced",corners=True,preprocess=True)
        info = result.get("preprocess", {})
        row["path"] = info.get("selected","native")
        if row["path"] == "mask":
            scale = info["applied_scale"]
            prepared = preprocess(gray,pitch,min_area_mm2=.05)
            paths["B"] = raw(resize_mask(prepared.base_mask,scale),pitch,True,
                             info["applied_pad"],scale)
        loops = result["loops"]
        paths["C"] = [np.asarray(loop["original"]) for loop in loops]
        paths["D"] = [cad.outline(loop) for loop in loops]
        row["fit"] = metrics(paths["D"],paths["C"])
        row["segment_max_mm"] = result["max_error"]
        if len(loops)!=len(truth) or sum(l["hole"] for l in loops)!=len(truth)-1:
            row["failure"] = "Opening count mismatch"
        if any(not s["metrics"]["passed"] for l in loops for s in l["segments"]):
            row["failure"] = "Segment failed"
    except ValueError as exc:
        row["failure"] = str(exc)
    for stage, points in paths.items():
        if points:
            row[stage] = metrics(points,truth)
    return row


def sweep(pair: tuple[str,int]) -> list[dict]:
    """Pair identical seed phases across factors, caching identical frames."""
    cv2.setNumThreads(1)
    name, seed = pair
    clean, truth = render(name,seed,PITCH)
    rows, cache = [], {}
    for factor, levels in GRID.items():
        for level in levels:
            pitch = level if factor=="resolution" else PITCH
            if pitch != PITCH:
                frame, ref = render(name,seed,pitch)
            else:
                frame, ref = expose(clean,factor,level,seed,pitch), truth
            key = (pitch, hashlib.sha256(frame).hexdigest())
            if key not in cache:
                cache[key] = evaluate(frame,ref,pitch)
            rows.append(dict(name=name,seed=seed,factor=factor,level=level,
                             calibration=calibrate(factor,level,seed,pitch), **cache[key]))
    return rows


def combined(path: Path) -> dict:
    """Replay original synthetic PNG against its own saved CAD."""
    cv2.setNumThreads(1)
    info = json.loads(path.with_suffix(".json").read_text())
    source = json.loads((path.parent/info["cad"]).read_text())
    truth = [np.array(p) for p in [source["outer"], *source["holes"]]]
    image = cv2.imread(str(path),0)
    return dict(name=info["name"],level=info["severity"],seed=info["seed"],
                **evaluate(image,truth,info["mm_per_px"]))


def run() -> None:
    """Compute the full grid in fixed order using local numerical workers."""
    out = Path("build/attribution")
    out.mkdir(parents=True,exist_ok=True)
    pairs = [(name,seed) for seed in SEEDS for name in shapes()]
    # Start the high-vertex cases first to avoid a long tail on multicore CPUs.
    pairs.sort(key=lambda pair: -sum(map(len, shapes()[pair[0]])))
    with ProcessPoolExecutor(max_workers=8) as pool:
        for pair, rows in zip(pairs,pool.map(sweep,pairs)):
            print(pair,len(rows),flush=True)
            (out/f"{pair[0]}-{pair[1]}.json").write_text(json.dumps(rows,allow_nan=False))
        paths = sorted(Path("build/synthetic").glob("*.png"))
        assert len(paths)==48
        captures = list(pool.map(combined,paths))
        (out/"combined.json").write_text(json.dumps(captures,allow_nan=False))
    cases = [dict(name=n,**evaluate(img,truth,cad.SCALE)) for n,img,truth,_ in cad.cases()]
    (out/"original.json").write_text(json.dumps(cases,allow_nan=False))


if __name__ == "__main__":
    run()
