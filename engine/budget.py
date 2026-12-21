"""Optional conservative tolerance allocation for closed Advanced outlines."""
import math

import cv2
import numpy as np
from scipy.ndimage import map_coordinates

from .topology import advanced_loop
from .trace import validate

# Worst fine disk/band C maximum over the three attribution phases, rounded up.
SMOOTH_FLOOR = .32


def profile_scatter(gray: np.ndarray, loops: list[dict], pitch: float) -> float:
    """P95 normal distance from C to a quadratic peak fitted to native gradients."""
    source = gray.astype(np.float32)
    residuals = []
    for loop in loops:
        p = np.array(loop["original"])/pitch-.5
        d = np.roll(p,-2,axis=0)-np.roll(p,2,axis=0)
        normal = d[:,::-1]*[-1,1]/np.maximum(np.linalg.norm(d,axis=1)[:,None],1e-9)
        xy = p[:,None,:]+np.arange(-2,3)[None,:,None]*normal[:,None,:]
        z = map_coordinates(source,[xy[...,1],xy[...,0]],order=1,mode="nearest")
        a,b,c = np.abs(z[:,2:]-z[:,:-2]).T
        peak = (c-a)/np.maximum(2*(2*b-a-c),1e-9)
        residuals.append(np.where((b>a)&(b>c),np.abs(peak),1.))
    return float(np.percentile(np.concatenate(residuals),95)*pitch)


def allocate(request: float, pitch: float, residual: float, calibration: float | None,
             floor: float = .005, cap: float | None = None, k: float = SMOOTH_FLOOR) -> dict:
    """Allocate against a worst-case linear sum. RSS is descriptive only."""
    values = [request,pitch,floor,k,request if cap is None else cap]
    if not all(math.isfinite(x) and x>0 for x in values) or not 0<=residual<math.inf:
        raise ValueError("Invalid budget inputs.")
    if calibration is not None and not 0<=calibration<math.inf:
        raise ValueError("Invalid calibration allowance.")
    if cap is not None and cap<floor:
        raise ValueError("Fit cap is below the fit floor.")
    measurement = max(pitch*k,residual)
    reserve = calibration or 0.
    fit = max(floor,min(cap or request,request-reserve-measurement))
    total = reserve+measurement+fit
    return dict(request_mm=request,calibration_mm=calibration,measurement_estimate_mm=measurement,
                profile_p95_mm=residual,fit_mm=fit,fit_floor_mm=floor,cap_mm=cap,
                linear_mm=total,rss_mm=math.hypot(reserve,measurement,fit),
                allocated=bool(calibration is not None and total<=request+1e-12))


def refit(loops: list[dict], tolerance: float, options: dict) -> list[dict]:
    """Hold the measured C samples fixed and validate the new D geometry."""
    result = [advanced_loop(np.asarray(l["original"]),np.asarray(l["strength"]),l["hole"],
                            tolerance,options.get("smoothing",.5),options.get("sensitivity",.5),
                            options.get("g2",False),options.get("symmetry","off"),l.get("corners"))
              for l in loops]
    for old,new in zip(loops,result):
        if "tips" in old:
            new["tips"] = old["tips"]
    validate(result)
    if any(not s["metrics"]["passed"] for l in result for s in l["segments"]):
        raise ValueError("Refit exceeded its measured-contour budget.")
    return result


def apply(result: dict, rgb: np.ndarray, pitch: float, options: dict, config: dict) -> None:
    """Update the accepted trace and effective tolerance for projects and exports."""
    gray = cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY) if rgb.ndim==3 else rgb
    scatter = profile_scatter(gray,result["loops"],pitch)
    budget = allocate(config["request_mm"],max(pitch,config["sensor_pitch"]),scatter,
                      config["calibration_mm"],cap=config["cap_mm"])
    loops = refit(result["loops"],budget["fit_mm"],options)
    options["tolerance"] = budget["fit_mm"]
    result.update(budget=budget,loops=loops,
                  max_error=max(s["metrics"]["hausdorff"] for l in loops for s in l["segments"]))


def describe(b: dict) -> str:
    """Display missing calibration explicitly and keep reference labels visible."""
    c = b["calibration_mm"]
    status = "Allowance fits" if b["allocated"] else "Budget exceeded or incomplete"
    cal = "unknown" if c is None else f"{c:.4f}"
    return (f"{status} | End-to-end request {b['request_mm']:.4f} mm\n"
            f"Calibration {cal}, measurement estimate {b['measurement_estimate_mm']:.4f}, "
            f"fit vs contour {b['fit_mm']:.4f} mm\n"
            f"Linear {b['linear_mm']:.4f}, RSS {b['rss_mm']:.4f} mm"
            + (" (excluding unknown calibration)" if c is None else ""))
