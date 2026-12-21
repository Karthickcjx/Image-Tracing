"""Review specular edge damage and unresolved ridges on the source pixel grid."""
import cv2
import numpy as np
from scipy.ndimage import map_coordinates
from scipy.optimize import least_squares
from scipy.special import ndtr

from .geometry import fit_contour
from .topology import rebuild
from .trace import validate


def paired(signal, contrast):
    """Fit positive ink depth at unit intervals about a candidate ridge."""
    z = np.asarray(signal, float)
    x = np.arange(len(z))-(len(z)-1)/2
    if contrast is None or contrast < 12:
        return dict(low_confidence=True, reason="No independent ink contrast")
    if z.max()<6 or abs(z[[0,-1]]).max()>.05*contrast:
        return dict(low_confidence=True, reason="Inadequate signal or background support")

    def residual(params):
        c,w,s = params
        return contrast*(ndtr((x-c+w/2)/s)-ndtr((x-c-w/2)/s))-z

    fit = least_squares(residual,[0,np.clip(z.sum()/contrast,.2,7),2.5],
                        bounds=([-1.5,.1,.6],[1.5,8,4]),loss="soft_l1",max_nfev=60)
    c,w,s = fit.x
    rms = float(np.mean(fit.fun**2)**.5)
    info = fit.jac.T@fit.jac
    if (not fit.success or fit.active_mask.any() or rms>max(1.,.02*z.max())
            or np.linalg.cond(info)>1e5):
        return dict(low_confidence=True,reason="Ambiguous paired profile",rms=rms)
    uncertainty = np.sqrt(np.diag(np.linalg.inv(info)))*max(.5,rms)
    if uncertainty[0]>.2 or uncertainty[1]>.1*w:
        return dict(low_confidence=True,reason="Uncertain centre or width",rms=rms)
    return dict(low_confidence=False,offset_px=float(c),width_px=float(w),sigma_px=float(s),rms=rms)


def samples(image,p,n,x):
    q = p[:,None,:]+n[:,None,:]*np.asarray(x)[None,:,None]
    return map_coordinates(image,[q[...,1],q[...,0]],order=1,mode="nearest")


def ridges(ink,contrast,noise,pitch):
    """Find transverse maxima even when the binary contour is absent."""
    if min(ink.shape)<29:
        return []
    scale = contrast or 255.
    smooth = cv2.GaussianBlur(ink,(0,0),1.)
    # Sample in tiles, using the stronger transverse second difference.
    yy,xx = np.nonzero((smooth>max(6,6*noise)) & (smooth<.56*scale))
    inside = (yy>=13)&(yy<len(ink)-13)&(xx>=13)&(xx<ink.shape[1]-13)
    y,x = yy[inside],xx[inside]
    v = smooth[y,x]
    a,b = smooth[y,x-1],smooth[y,x+1]
    d,e = smooth[y-1,x],smooth[y+1,x]
    h,k = 2*v-a-b,2*v-d-e
    keep = np.where(h>=k,(v>a)&(v>=b),(v>d)&(v>=e)) & (np.maximum(h,k)>1)
    y,x,h,k = y[keep],x[keep],h[keep],k[keep]
    cross = (smooth[y+1,x-1]+smooth[y-1,x+1]-smooth[y+1,x+1]-smooth[y-1,x-1])/4
    theta = .5*np.arctan2(2*cross,h-k)
    p = np.column_stack([x,y])
    n = np.column_stack([np.cos(theta),np.sin(theta)])
    seen,rows = set(),[]
    for i in np.argsort(-np.maximum(h,k),kind="stable"):
        tile = tuple(p[i]//12)
        if tile in seen:
            continue
        z = samples(ink,p[i:i+1],n[i:i+1],np.arange(-12,13))[0]
        if (z.max()>.56*scale or abs(z[[0,-1]]).max()>.05*scale
                or z[12]<.9*z.max() or np.min(z[10:15])<.3*z.max()):
            continue
        # A stroke persists tangentially. Reject isolated extrema at corners.
        tangent = n[i,::-1]*[-1,1]
        along = samples(ink,p[i:i+1],tangent[None,:],[-3,3])[0]
        if np.max(abs(along-z[12]))>max(3*noise,.25*z[12]):
            continue
        seen.add(tile)
        row = paired(z,contrast)
        row["probe_px"] = p[i].tolist()
        if not row["low_confidence"]:
            row["centre_mm"] = ((p[i]+.5+row["offset_px"]*n[i])*pitch).tolist()
            row["width_mm"] = row["width_px"]*pitch
        rows.append(row)
    return rows


def bridge(p,bad,normal,protected,limit,image,contrast):
    """Restrict interpolation to short, supported runs on a smooth contour."""
    work = p.copy()
    if len(p)<12:
        return work
    for start in np.flatnonzero(bad & ~np.roll(bad,1)):
        run = (start+np.arange(4))%len(p)
        if bad[run].all():
            continue
        count = int(np.argmin(bad[run]))
        ids = run[:count]
        window = (start+np.arange(-2,count+2))%len(p)
        if (bad[window[[0,-1]]].any() or protected.intersection(window)
                or np.min(normal[window]@normal[start-1])<np.cos(np.deg2rad(15))):
            continue
        line = np.linspace(p[start-1],p[run[count]],count+2)[1:-1]
        if np.linalg.norm(line-p[ids],axis=1).max()>min(.5,limit):
            continue
        z = samples(image,line,normal[ids],[-1,1])
        if np.all(abs(z[:,1]-z[:,0])>=.15*contrast):
            work[ids] = line
    return work


def review(result,rgb,pitch,options):
    """Review an accepted Advanced Standard trace, preserving C and loop nesting."""
    image = cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY) if rgb.ndim==3 else rgb
    image = image.astype("f")
    border = np.r_[image[[0,-1]].ravel(),image[:,[0,-1]].ravel()]
    bg = float(np.median(border))
    noise = float(1.4826*np.median(abs(border-bg)))
    sign = 1 if bg>=127 else -1
    if options.get("polarity") in ("dark","light"):
        sign = 1 if options["polarity"]=="dark" else -1
    ink = sign*(bg-image)
    # Require an independent flat interior at least 7 px wide.
    peak = float(np.percentile(ink,99.9))
    flat = cv2.erode(ink,np.ones((7,7),np.uint8))
    contrast = peak if np.count_nonzero(flat>=.95*peak)>=9 else None
    thin = ridges(ink,contrast,noise,pitch) if peak>=12 else []
    bright = (image>bg+max(5*noise,6)).astype("uint8") if sign>0 else np.zeros_like(image,"uint8")
    bright = cv2.morphologyEx(bright,cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
    near = cv2.dilate(bright,np.ones((9,9),np.uint8))
    loops = result["loops"]
    damaged = []
    for i,loop in enumerate(loops if near.any() else []):
        p = np.array(loop["original"])/pitch-.5
        x,y = np.rint(p).astype(int).T
        hit = near[y.clip(0,len(image)-1),x.clip(0,image.shape[1]-1)]>0
        if not hit.any():
            continue
        d = np.roll(p,-2,0)-np.roll(p,2,0)
        n = d[:,::-1]*[-1,1]/np.maximum(1e-9,np.linalg.norm(d,axis=1)[:,None])
        z = samples(image,p,n,np.arange(-3,4))
        step = abs(z[:,-1]-z[:,0])
        weight = step/np.maximum(max(peak,1),abs(np.diff(z)).sum(1))
        bad = hit & (weight<.85)
        if not bad.any():
            continue
        strength = np.array(loop["strength"])
        strength[bad] *= .5*weight[bad]
        loop["strength"] = strength.tolist()
        rebuild(loop)
        record = dict(loop=i,indices=np.flatnonzero(bad).tolist(),interpolated=0,
                      samples_mm=np.array(loop["original"])[bad].tolist())
        damaged.append(record)
        if "symmetry" in loop:
            continue
        anchors = loop.get("corners",[])
        protected = {(a["index"]+j)%len(p) for a in anchors
                     for j in range(-a["radius"],a["radius"]+1)}
        work = bridge(p,bad,n,protected,loop["tolerance"]/pitch,image,peak)
        count = int(np.count_nonzero(np.any(work!=p,axis=1)))
        if not count:
            continue
        try:
            segments = fit_contour((work+.5)*pitch,loop["tolerance"],options.get("smoothing",.5),
                options.get("sensitivity",.5),options.get("g2",False),
                reference=np.array(loop["original"]),protected=anchors)
            if not all(s["metrics"]["passed"] for s in segments):
                continue
            candidate = dict(loop,segments=segments)
            rebuild(candidate)
            validate(loops[:i]+[candidate]+loops[i+1:])
        except ValueError:
            continue
        loops[i] = candidate
        record["interpolated"] = count
    if damaged:
        result["max_error"] = max(s["metrics"]["hausdorff"] for l in loops for s in l["segments"])
        result["warnings"].append("Possible glare. Check weak edges and missing openings.")
    uncertain = sum(r["low_confidence"] for r in thin)
    if thin:
        result["warnings"].append(f"Thin profiles measured {len(thin)-uncertain}, uncertain {uncertain}.")
    result["profiles"] = dict(glare=damaged,thin=thin,unresolved=len(damaged)+uncertain,
                              coordinates="Source grid mm from top left, y down. Probe pixels zero based.")

