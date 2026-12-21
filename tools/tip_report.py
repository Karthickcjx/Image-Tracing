"""Validate the wedge estimate directly on held-out raster intensities."""
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import map_coordinates

from tools.phase_study import fixture, LIMIT
from tools.synth import save


def observed(row: dict) -> float:
    """Find the native half-height crossing on the CAD axis, before contour extraction."""
    pitch = row["pitch"]
    frame,truth,axis = fixture(row["shape"],row["rotation"],row["phase"],pitch)
    x = np.linspace(-2,32,1701)
    xy = truth[0]/pitch-.5+x[:,None]*axis
    z = map_coordinates(frame,[xy[:,1],xy[:,0]],order=1,output=float)
    j = np.flatnonzero(z<=132.5)[0]
    return float(pitch*np.interp(132.5,z[j-1:j+1][::-1],x[j-1:j+1][::-1]))


def run() -> None:
    """Keep the independent optical and fitted boundary comparisons separate."""
    data = json.loads(Path("docs/phase.json").read_text())
    groups = []
    for shape in ("12","30","60","90","120","150","cusp"):
        for pitch in (.01,.04):
            rows = [r for r in data["rows"] if r["shape"]==shape and r["pitch"]==pitch]
            for row in rows:
                row["native_half_height_mm"] = observed(row)
            valid = [r for r in rows if r.get("detected")]
            stats = dict(shape=shape,pitch=pitch,count=len(rows),detected=len(valid))
            for key in ("prediction_mm","native_half_height_mm","shortening_mm"):
                stats[key] = float(np.mean([r[key] for r in valid]))
            stats["prediction_mae_mm"] = float(np.mean([abs(r["prediction_mm"]-r["native_half_height_mm"])
                                                         for r in valid]))
            stats["over_limit"] = sum(r.get("after",np.inf)>LIMIT for r in rows)
            groups.append(stats)
    data["optical_controls"] = groups
    save(Path("docs/phase.json"),data)


if __name__=="__main__":
    run()
