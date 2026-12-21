"""Recover only sharp, resolved turns. Coordinates are native pixel centres."""
import numpy as np
from scipy.ndimage import maximum_filter1d


def candidates(raw: np.ndarray, image: np.ndarray, min_turn: float = 22.,
               noise_multiple: float = 3., support: int = 6) -> list[dict]:
    """Require persistent, concentrated turning above local two-arm TLS noise."""
    n = len(raw)
    if n < 8*support:
        return []
    angles = []
    for k in (support, support*2, support*4):
        v = raw-np.roll(raw,k,axis=0)
        v /= np.maximum(np.linalg.norm(v,axis=1,keepdims=True),1e-9)
        angles.append(np.degrees(np.arccos(np.clip((v*np.roll(v,-k,axis=0)).sum(1),-1,1))))
    a,b,c = angles
    score = np.minimum.reduce(angles)
    maxima = maximum_filter1d(score,2*support+1,mode="wrap")
    indices = np.flatnonzero((score == maxima) & (score > min_turn) &
                             (a > .7*b) & (b > .7*c))
    records = []
    for i in indices:
        if any(min(abs(r["index"]-i),n-abs(r["index"]-i)) < support for r in records):
            continue
        residual = []
        for sign in (-1,1):
            points = raw[(i+sign*np.arange(1,2*support+1))%n]
            d = points-points.mean(0)
            residual.append(np.linalg.svd(d,compute_uv=False)[1]/np.sqrt(len(d)))
        noise = float(np.degrees(np.arctan(max(residual)/support)))
        if score[i] <= noise_multiple*noise:
            continue
        # At a cusp, opposing arms bound the local feature width.
        chord = np.linalg.norm(raw[(i+support)%n]-raw[i-support])
        step = np.linalg.norm(raw[(i+np.arange(-support+1,support+1))%n]
                              -raw[(i+np.arange(-support,support))%n],axis=1).mean()
        radius = max(1,min(support//2,round(chord/(2*step))))
        x,y = raw[i].astype(int)
        patch = image[max(0,y-support):y+support+1,max(0,x-support):x+support+1].astype(float)
        # Intensity variation within the two local plateaus penalises noisy evidence.
        low,high = np.percentile(patch,[10,90])
        contrast = max(high-low,1.)
        variation = np.median(np.minimum(abs(patch-low),abs(patch-high)))/contrast
        records.append(dict(index=int(i), turn_deg=float(score[i]), noise_deg=noise,
                            confidence=float((1-noise_multiple*noise/score[i])/(1+variation)),
                            radius=radius, local_width=float(chord)))
    return records


def recover(raw: np.ndarray, refined: np.ndarray, records: list[dict],
            max_shift_px: float = 8., span: int = 16, arm_rms_px: float = .2) -> np.ndarray:
    """Intersect adjacent fitted arms. Keep an explicit record of all extrapolation."""
    out = refined.copy()
    accepted = []
    for r in records:
        i, radius = r["index"], r["radius"]
        offsets = np.arange(radius+1, radius+span+1)
        left,right = [refined[(i+sign*offsets)%len(raw)] for sign in (-1,1)]
        normals = np.array([np.linalg.svd(side-side.mean(0),full_matrices=False)[2][-1]
                            for side in (left,right)])
        rhs = (normals*np.array([left.mean(0),right.mean(0)])).sum(1)
        tip = np.linalg.lstsq(normals,rhs,rcond=None)[0]
        r["model"] = "TLS"
        # At a semicubical cusp, the arm separation grows as depth^1.5.
        # The two arms share a tangent; use the common intercept at zero width.
        if r["turn_deg"] > 110:
            centers = (left+right)/2
            axis = centers[-1]-centers[0]
            normal = axis[::-1]*[-1,1]/max(np.linalg.norm(axis),1e-9)
            widths = abs((right-left)@normal)
            def model(power: float) -> tuple[np.ndarray,float]:
                design = np.column_stack([widths**power,np.ones(len(widths))])
                coefficients = np.linalg.lstsq(design,centers,rcond=None)[0]
                return coefficients[-1],float(np.linalg.norm(design@coefficients-centers))
            cusp, error = model(2/3)
            if np.all(np.diff(widths)>0) and error < model(1)[1]:
                tip = cusp
                r["model"] = "semicubical"
        # A continuously curving arm is not evidence for a polygonal vertex.
        residual = max(np.std(side@v) for side,v in zip((left,right),normals))
        if r["model"] == "TLS" and residual > arm_rms_px:
            continue
        if r["model"] == "TLS" and r["turn_deg"] < 60:
            # Shallow bends need straight support beyond the near field.
            far = np.arange(span+radius+1,2*span+radius+1)
            if any(np.std(refined[(i+s*far)%len(raw)]@v)>arm_rms_px
                   for s,v in zip((-1,1),normals)):
                continue
        accepted.append(r)
        shift = float(np.linalg.norm(tip-raw[i]))
        r.update(raw_px=(raw[i]+.5).tolist(), attempted_shift_px=shift, fallback=shift>max_shift_px)
        if r["fallback"]:
            tip = raw[i]
        r["tip_px"] = (tip+.5).tolist()
        out[i] = tip
        for sign in (-1,1):
            anchor = refined[(i+sign*(radius+1))%len(raw)]
            for k in range(1,radius+1):
                out[(i+sign*k)%len(raw)] = tip+(anchor-tip)*k/(radius+1)
    records[:] = accepted
    return out if accepted else refined

def prefer(gray: np.ndarray, pitch: float, standard: dict, candidate: dict,
           polarity: str, threshold: int | None, node_budget: float = .02) -> dict:
    """Require independently supported reconstruction with a bounded complexity cost."""
    import cv2
    from .raster import rasterize
    if not any(l.get("corners") for l in candidate["loops"]):
        return standard
    if any(not s["metrics"]["passed"] for l in candidate["loops"] for s in l["segments"]):
        standard["corner_review"] = "Candidate failed the fit bound."
        return standard
    _, ink = cv2.threshold(gray, threshold or 0, 255, cv2.THRESH_BINARY |
                           (cv2.THRESH_OTSU if threshold is None else 0))
    border = np.r_[ink[0],ink[-1],ink[:,0],ink[:,-1]]
    dark = polarity == "dark" or (polarity == "auto" and np.median(border)>127)
    ref = ink == (0 if dark else 255)

    def evidence(result: dict) -> tuple[int,int,int,int]:
        loops = result["loops"]
        shapes = [dict(points=np.array(l["points"])/pitch,
                       circle=(np.array(l["circle"])/pitch).tolist() if l["circle"] else None)
                  for l in loops]
        mask = rasterize(shapes, gray.shape)
        nodes = sum(1 if l["circle"] else len(l["handles"]) for l in loops)
        return nodes, int((ref^mask).sum()), int((ref & ~mask).sum()), int((~ref & mask).sum())
    before, after = evidence(standard), evidence(candidate)
    # Below the half-pixel diagonal, a raw anchor alone cannot resolve
    # the requested limit. Forbid trading missed ink for extra ink here.
    subpixel = candidate["loops"][0]["tolerance"] < pitch*np.sqrt(.5)
    unsupported = subpixel and (after[2]>before[2] or after[3]>before[3] or
                                candidate["max_error"]>standard["max_error"])
    if after[0] > before[0]*(1+node_budget) or after[1] >= before[1] or unsupported:
        standard["corner_review"] = "Retained original fit: added controls or unsupported ink changes."
        return standard
    candidate["corner_review"] = "Reconstructed vertices: check extrapolation against the source."
    return candidate
