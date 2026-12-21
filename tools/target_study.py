"""Synthetic camera bench with an independently calibrated coplanar target."""
import json
from pathlib import Path

import cv2
import numpy as np

from engine import fiducial as fid
from tools.degrade import degrade
from tools.render_cad import cases
from tools.synth import save, score

OUT = Path("build/synthetic/targets")


def rig(size: int = 1024, radial: float = -.32) -> dict:
    """Synthetic pinhole truth used exclusively to form the sensor raster."""
    c = (size-1)/2
    return dict(size=[size,size],matrix=[[2*size,0,c],[0,2*size,c],[0,0,1]],
                distortion=[radial,.1 if radial else 0,0,0,0])


def photograph(sheet: np.ndarray, camera: dict, tilt: float = 0., roll: float = 0.,
               x_angle: float = 0., z: float = 1., shift: tuple = (0.,0.)) -> np.ndarray:
    """Project an entire flat scene, including all markers and the measurement piece."""
    n = len(sheet)
    k = np.array(camera["matrix"])
    rot = cv2.Rodrigues(np.deg2rad([x_angle,tilt,roll]))[0]
    plane = k @ np.column_stack((rot[:,:2],[*shift,2*n*z]))
    inv = np.linalg.inv(plane)
    result = np.empty_like(sheet)
    for start in range(0,n,256):
        y,x = np.mgrid[start:min(start+256,n),:n]
        pts = np.column_stack((x.ravel(),y.ravel())).astype(float)
        src = fid.project(fid.undistort(pts,camera),inv)+(n-1)/2
        result[start:start+256] = cv2.remap(sheet,src.reshape(*x.shape,2).astype("f"),None,
                                            cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
    return result


def views(camera: dict):
    """Full-board views with independently varying poses, no test images."""
    rng = np.random.default_rng(185)
    n = camera["size"][0]
    sheet = fid.target(n//16,False)
    for _ in range(16):
        yield photograph(sheet,camera,*rng.uniform([-25,-12,-25],[25,12,25]),
                         z=rng.uniform(1.,1.24),shift=tuple(rng.uniform(-.04,.04,2)*n))


def scene(image: np.ndarray) -> np.ndarray:
    """Surround an existing exact-pitch image with the printed board."""
    n = len(image)
    sheet = fid.target(n//8)
    sheet[n//2:3*n//2,n//2:3*n//2] = image
    return sheet


def verify(camera: dict, profile: dict) -> list[dict]:
    """Evaluate length recovery and centre-pitch estimate under known tilts."""
    checks = []
    n = camera["size"][0]
    for tilt in range(9):
        frame = photograph(fid.target(n//16),camera,tilt)
        _,transform = fid.rectify(frame,profile)
        m = transform.plane
        ratio = np.array(m["signed_errors_mm"])/m["lengths_mm"]
        true_pitch = 16*fid.SQUARE/n/np.sqrt(np.cos(np.deg2rad(tilt)))
        checks.append(dict(tilt=tilt,truth=true_pitch,pitch=m["input_pitch"],
                           error_pct=100*(m["input_pitch"]/true_pitch-1),
                           heldout_bias_pct=100*ratio.mean(),heldout_max_pct=100*abs(ratio).max(),
                           rms_mm=m["check_rms_mm"],check=m))
    return checks


def run(out: Path = OUT, pitch: float = .04) -> None:
    """Run paired centre crops and production rectification on the same observations."""
    cv2.setNumThreads(1)
    out.mkdir(parents=True,exist_ok=True)
    n = round(fid.WINDOW/pitch)
    if n%8 or abs(n*pitch-fid.WINDOW)>1e-8:
        raise ValueError("Choose an integral cell size for the target.")
    camera = rig(2*n)
    profile = fid.calibrate(views(camera))
    save(out/"profile.json",profile)
    checks = verify(camera,profile)
    rows = []
    for i,(name,clean,truth) in enumerate(cases(pitch)):
        guard = round(fid.GUARD/pitch)
        truth = [p-guard*pitch for p in truth]
        save(out/f"{name}.cad.json",dict(outer=truth[0].tolist(),holes=[p.tolist() for p in truth[1:]]))
        for step in range(1,6):
            level = step/5
            photo = photograph(scene(clean),camera,8*level)
            frame,params = degrade(photo,level,137+i,radial=0,perspective=0)
            stem = f"{name}-{step}"
            if not cv2.imwrite(str(out/(stem+".png")),frame):
                raise OSError(stem)
            row = dict(name=name,step=step,pitch=pitch,tilt=8*level,params=params)
            for key in ("uncorrected","corrected"):
                try:
                    if key=="corrected":
                        im,transform = fid.rectify(frame,profile,pitch)
                        row["mapping"] = transform.plane
                    else:
                        im = frame[n//2+guard:3*n//2-guard,n//2+guard:3*n//2-guard]
                    # Standard keeps valid native geometry. On fine images defer
                    # the expensive thinning of the unused recovery mask.
                    try:
                        row[key] = score(im,pitch,truth,preprocess=False)
                    except ValueError:
                        row[key] = score(im,pitch,truth)
                except ValueError as exc:
                    row[key] = dict(failure=str(exc))
            rows.append(row)
        print(name,flush=True)
    totals = {key:sum(bool(r[key].get("max_mm",np.inf)<=.035) for r in rows)
              for key in ("uncorrected","corrected")}
    data = dict(reference="D versus synthetic CAD in mm",physical=None,camera_truth=camera,
                profile=profile,checks=checks,rows=rows,passes=totals)
    save(out/"results.json",data)
    print(totals)


if __name__=="__main__":
    run()
