"""Paired-edge controls and comparison of Advanced geometry with review off and on."""
import json
from pathlib import Path

import numpy as np
from scipy.special import ndtr

from engine.profiles import review
from engine.trace import trace
from tools.attribution import metrics
from tools.heldout import LIMIT, MIN_AREA, cases, stress_cases
from tools.jewellery import outline
from tools.metrology_holdout import probes


def bar(sigma,phase,reference=True):
    """Three-pixel stripe with optional separate full-contrast ink patch."""
    x = np.arange(128)-64-phase
    depth = ndtr((x+1.5)/sigma)-ndtr((x-1.5)/sigma)
    image = np.full((96,128),230,np.uint8)
    image[8:-8] = np.rint(230-195*depth)
    if reference:
        image[20:76,8:30] = 35
    return image


def control(sigma,phase):
    image = bar(sigma,phase)
    result = trace(image,1,LIMIT,mode="advanced")
    review(result,image,1,{})
    rows = result["profiles"]["thin"]
    good = [r for r in rows if not r["low_confidence"]]
    return dict(sigma_px=sigma,phase=phase,half_crossing=bool(image[:,50:80].min()<=132.5),
                measured=len(good),rejected=len(rows)-len(good),
                centre_max_px=max(abs(r["centre_mm"][0]-64.5-phase) for r in good),
                width_max_px=max(abs(r["width_mm"]-3) for r in good))


def compare(name,image,pitch,truth,expected=None):
    opts = dict(mode="advanced",corners=True)
    if expected:
        opts.update(preprocess=True,min_area=MIN_AREA)
    result = trace(image,pitch,LIMIT if expected else .035,**opts)
    before = [outline(l) for l in result["loops"]]
    review(result,image,pitch,opts)
    loops = result["loops"]
    after = [outline(l) for l in loops]
    same = all(np.array_equal(a,b) for a,b in zip(before,after,strict=True))
    if "glare" not in name:
        assert same,name
    holes = sum(int(l["hole"]) for l in loops)
    count = (len(loops)-holes,holes)
    row = dict(geometry_unchanged=same,observed=count,**result["profiles"])
    fits = all(s["metrics"]["passed"] for l in loops for s in l["segments"])
    if expected:
        row.update(expected=expected,passed=count==expected and fits)
    else:
        row.update(before=metrics(before,truth),after=metrics(after,truth))
        row["passed"] = bool(fits and len(after)==len(truth) and row["after"]["max_mm"]<=.035)
    return row


def run():
    data = dict(reference="Original and stress topology, extra D vs synthetic CAD, stripe vs exact pixels",
                physical_error_mm=None,heldout={},controls=[])
    for name,image,truth,outer,holes in [*cases(),*stress_cases()]:
        data["heldout"][name] = compare(name,image,1.,truth,(outer,holes))
    for name,image,truth,pitch,_ in probes():
        data["heldout"][name] = compare(name,image,pitch,truth)
    for s in (2.4,3.,3.5):
        for phase in (-.4,0.,.35):
            data["controls"].append(control(s,phase))
    Path("docs/profiles.json").write_text(json.dumps(data,allow_nan=False,indent=2),encoding="utf8")


if __name__=="__main__":
    run()
