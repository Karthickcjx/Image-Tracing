"""Multiscale corner evidence and a Gaussian wedge review estimate."""
from functools import lru_cache

import numpy as np
from scipy.ndimage import map_coordinates, maximum_filter1d
from scipy.special import ndtr


@lru_cache(maxsize=180)
def depth(angle: int) -> float:
    """Half-contrast depth of a wedge in sigma units by half-normal quadrature."""
    y = (np.arange(2048)+.5)*7/2048
    weights = np.exp(-y*y/2)
    offset = y/np.tan(np.deg2rad(max(1,angle)/2))
    lo,hi = 0.,float(offset[-1]+1)
    for _ in range(30):
        z = (lo+hi)/2
        if np.average(ndtr(z-offset),weights=weights)<.5:
            lo = z
        else:
            hi = z
    return (lo+hi)/2


def blur(image: np.ndarray, contour: np.ndarray) -> float:
    """Robust second moment of gradient mass across monotone native profiles."""
    p = contour[::max(1,len(contour)//256)]
    v = np.roll(p,-1,0)-np.roll(p,1,0)
    normals = v[:,::-1]*[-1,1]/np.maximum(np.linalg.norm(v,axis=1)[:,None],1e-9)
    x = np.arange(-5.,6.)
    q = p[:,None,:]+normals[:,None,:]*x[None,:,None]
    z = map_coordinates(image.astype("f"),[q[...,1],q[...,0]],order=1,mode="nearest")
    g = abs(np.diff(z,axis=1))
    total = g.sum(1)
    good = (abs(z[:,-1]-z[:,0])>=.9*total)&(total>=np.median(total))&(total>0)
    if not good.any():
        return 0.
    mass = g[good]/total[good,None]
    centre = mass@(x[:-1]+.5)
    variance = (mass*(x[:-1]+.5-centre[:,None])**2).sum(1)
    return float(np.sqrt(max(0.,np.median(variance)-1/6)))


def arms(p: np.ndarray, i: int, span: int) -> dict:
    """Return independent TLS residuals and an intersection, without changing inputs."""
    sides = [p[(i+sign*np.arange(4,span+4))%len(p)] for sign in (-1,1)]
    normals,dirs,residuals = [],[],[]
    for pts in sides:
        _,s,u = np.linalg.svd(pts-pts.mean(0),full_matrices=False)
        normals.append(u[1])
        dirs.append(u[0]*np.sign((pts[-1]-pts[0])@u[0]))
        residuals.append(float(s[-1]/np.sqrt(len(pts))))
    centre = np.array([q.mean(0) for q in sides])
    tip = np.linalg.lstsq(normals,(centre*normals).sum(1),rcond=None)[0]
    angle = np.degrees(np.arccos(np.clip(dirs[0]@dirs[1],-1,1)))
    return dict(span=span,angle=float(angle),residuals=residuals,tip=tip.tolist(),
                score=max(residuals),axis=(dirs[0]+dirs[1]).tolist())


def stabilize(gray: np.ndarray, image: np.ndarray, raw: np.ndarray, p: np.ndarray,
              pitch: float, tolerance: float, spans: tuple = (10,16,22),
              min_turn: float = 21., rms_limit: float = .20, agreement: float = .6,
              shift_limit: float = 4.) -> tuple[np.ndarray,list[dict],list[dict]]:
    """Keep supported intersections and mark unresolved turns for operator review."""
    if len(raw)<2*max(spans)+8:
        return p,[],[]
    turns = []
    for w in (5,9,14):
        arm = p-np.roll(p,w,axis=0)
        arm /= np.maximum(np.linalg.norm(arm,axis=1)[:,None],1e-9)
        turns.append(np.degrees(np.arccos(np.clip((arm*np.roll(arm,-w,axis=0)).sum(1),-1,1))))
    score = np.median(turns,axis=0)
    peaks = np.flatnonzero((score==maximum_filter1d(score,13,mode="wrap"))&(score>=min_turn))
    if not len(peaks):
        return p,[],[]
    sigma = blur(gray,raw)
    effective = np.hypot(sigma,.8)
    out,protected,records = p.copy(),[],[]
    for i in sorted(map(int,peaks),key=lambda j:(-score[j],j)):
        if any(min(abs(i-a["index"]),len(p)-abs(i-a["index"]))<12 for a in records):
            continue
        choices = [arms(p,i,s) for s in spans]
        ranked = sorted(choices,key=lambda a:a["score"])
        consistent = [a for a in ranked if a["score"]<=rms_limit and any(
            c is not a and c["score"]<=rms_limit and abs(c["angle"]-a["angle"])<5 and
            np.linalg.norm(np.subtract(a["tip"],c["tip"]))<=agreement for c in ranked)]
        stable = bool(consistent)
        best = (consistent or ranked)[0]
        tip = np.array(best["tip"])
        angle = best["angle"]
        predicted = float(depth(round(angle))*effective)
        shift = float(np.linalg.norm(tip-p[i]))
        resolved = stable and shift<=shift_limit and predicted<=shift_limit
        point = tip if resolved else p[i]
        method = "intersection" if resolved else "measured"
        # When a tip is optically unresolved, retain a measured half-height
        # crossing on its axis. Never substitute the extrapolated arm apex.
        sections = []
        if angle<60:
            sections = section_models(gray,p[i],np.array(choices[-1]["axis"]))
            cusp = sorted([c for c in sections if c["power"]<1],key=lambda c:c["residual"])
            linear = [c for c in sections if c["power"]==1]
            if (len(cusp)>=2 and linear and cusp[0]["residual"]<min(t["residual"] for t in linear)
                    and cusp[1]["residual"]<=rms_limit and
                    np.linalg.norm(np.subtract(cusp[0]["tip"],cusp[1]["tip"]))<=agreement):
                point = np.asarray(cusp[0]["tip"])
                method = "semicubical"
                predicted = float(np.linalg.norm(point-p[i]))
            elif not resolved and len(linear)>=2:
                # Use the supported width trend to position the native
                # half-height crossing, never the occulted wedge apex.
                first,second = sorted(linear,key=lambda c:c["residual"])[:2]
                if second["residual"]<rms_limit and np.linalg.norm(
                        np.subtract(first["tip"],second["tip"]))<agreement:
                    axis = np.array(choices[-1]["axis"])
                    axis /= np.linalg.norm(axis)
                    angle = float(np.degrees(2*np.arctan(.5/first["slope"])))
                    predicted = depth(round(angle))*sigma
                    point = np.asarray(first["tip"])+axis*predicted
                    method = "width crossing"
        if not resolved and angle<60 and method=="measured":
            axis = np.array(best["axis"])
            axis /= max(np.linalg.norm(axis),1e-9)
            base = tip+axis*((p[i]-tip)@axis)
            if np.linalg.norm(base-p[i])<=shift_limit:
                x = np.linspace(-3,3,61)
                xy = base+axis*x[:,None]
                z = map_coordinates(gray,[xy[:,1],xy[:,0]],order=1,mode="nearest",output=float)
                x0,y0 = np.rint(raw[i]).astype(int)
                patch = gray[max(0,y0-22):y0+23,max(0,x0-22):x0+23]
                mid = np.percentile(patch,[1,99]).mean()
                ids = np.flatnonzero((z[:-1]-mid)*(z[1:]-mid)<=0)
                if len(ids)==1:
                    j = ids[0]
                    value = x[j]+.1*(mid-z[j])/(z[j+1]-z[j])
                    if abs(value)<=shift_limit:
                        point = base+axis*value
                        method = "measured crossing"
        radius = 3
        if method!="measured":
            out[i] = point
            for sign in (-1,1):
                anchor = p[(i+sign*(radius+1))%len(p)]
                for k in range(1,radius+1):
                    out[(i+sign*k)%len(p)] = point+(anchor-point)*k/(radius+1)
        warning = (predicted+np.sqrt(.5))*pitch
        low = bool(not resolved or (warning>tolerance and shift>shift_limit/2))
        records.append(dict(index=i,position_mm=((point+.5)*pitch).tolist(),method=method,
                            angle_deg=angle,sigma_px=sigma,prediction_mm=predicted*pitch,
                            review_mm=float(warning),low_confidence=low,alternatives=choices,sections=sections))
        protected.append(dict(index=i,radius=radius,model=method,fallback=not resolved))
    return out,protected,records

def section_models(gray: np.ndarray, start: np.ndarray, direction: np.ndarray,
                   spans: tuple = (16,24,32)) -> list[dict]:
    """Integrate contrast across the two arms and test linear and cusp width laws."""
    axis = direction/np.linalg.norm(direction)
    normal = axis[::-1]*[-1,1]
    d = np.arange(2.,max(spans)+1)
    x = np.arange(-24.,24.01,.25)
    xy = start+d[:,None,None]*axis+x[None,:,None]*normal
    signal = map_coordinates(gray,[xy[...,1],xy[...,0]],order=1,mode="nearest",output=float)
    edges = np.median(signal[:,np.abs(x)>21],axis=1)
    contrast = np.median(signal[:,len(x)//2]-edges)
    if abs(contrast)<1:
        return []
    # Subtract each side's own background to suppress illumination slope.
    left = np.median(signal[:,x<-21],axis=1)
    right = np.median(signal[:,x>21],axis=1)
    values = (signal-(left[:,None]+right[:,None])/2)/contrast
    active = abs(x)[None,:] <= (np.maximum(2.,(values>.5).sum(axis=1)/8)+3)[:,None]
    values = np.where(active,values,0.)
    w = values.sum(axis=1)*.25
    middle = values@x/np.maximum(w*4,1e-6)
    trials = []
    for span in spans:
        use = (d<=span)&(w>=1.)
        if np.count_nonzero(use)<span//2 or np.ptp(w[use])<.25:
            continue
        y = d[use]
        for exponent in (1.,2/3):
            a,b = np.polyfit(w[use]**exponent,y,1)
            if a<=0 or not -span<b<3:
                continue
            fitted = np.maximum(0,(y-b)/a)**(1/exponent)
            centre = np.polyval(np.polyfit(y,middle[use],1),b)
            residual = np.sqrt(np.mean((w[use]-fitted)**2))
            trials.append(dict(power=exponent,span=span,slope=float(a),residual=float(residual),
                               tip=(start+b*axis+centre*normal).tolist()))
    return trials
