"""Derive an empirical resolution factor and summarize synthetic pitch groups."""
import json
from pathlib import Path

import numpy as np

from tools.synth import save


def derive() -> dict:
    """Compute an equal-study weighted empirical quantile with no curve exclusions."""
    def read(name: str) -> dict:
        return json.loads(Path(f"docs/{name}.json").read_text())
    groups = dict(
        measurement=[r["C"]["max_mm"]/r["level"] for r in read("attribution")["rows"]
                     if r["factor"]=="resolution"],
        calibration=[r["rms_mm"]/g["pitch"] for g in read("calibration")["grids"] for r in g["rows"]],
        fitting=[r["max_mm"]/r["pitch"] for r in read("budgets")["rows"] if r["fit_mm"]==.01],
        resolved_tips=[r["after"]/r["pitch"] for r in read("phase")["rows"] if not r["flag"]])
    x = np.concatenate(list(groups.values()))
    w = np.concatenate([np.full(len(g),1/len(g)) for g in groups.values()])
    idx = x.argsort()
    k = x[idx][np.searchsorted(w[idx].cumsum(),.95*len(groups))]
    return dict(k=float(k),quantile=.95,groups={key:dict(count=len(g),p95_px=np.percentile(g,95))
                                               for key,g in groups.items()})


def run() -> None:
    """Show observed counts separately from the screening estimate."""
    d = derive()
    d["physical_error_mm"] = None
    d["end_to_end_reference"] = "Fitted D versus unwarped synthetic CAD"
    d["target_mm"] = .035
    d["pitch_groups"] = []
    for g in json.loads(Path("docs/calibration.json").read_text())["grids"]:
        pitch = g["pitch"]
        source = Path("docs/synthetic.json" if pitch>.01 else "build/synthetic/fine/results.json")
        rows = json.loads(source.read_text())["rows"]
        from tools.envelope import plot
        out = Path("build/synthetic" if pitch>.01 else "build/synthetic/fine")
        (out/"envelope.svg").write_text(plot(rows,d["target_mm"]),encoding="utf8")
        scored = [r for r in rows if r["severity"]]
        assert len(scored)==40 and all(r["mm_per_px"]==pitch for r in scored)
        d["pitch_groups"].append(dict(pitch=pitch,floor_mm=pitch*d["k"],
              no_target=sum(r.get("max_mm",1)<=.035 for r in scored),**g["passes"]))
    originals = json.loads(Path("docs/synthetic.json").read_text())["rows"]
    fine = json.loads(Path("build/synthetic/fine/results.json").read_text())["rows"]
    d["worse_at_fine_pitch"] = []
    for a,b in zip(originals,fine,strict=True):
        assert a["image"]==b["image"]
        worse = [k for k in ("max_mm","mean_mm","p95_mm") if a.get(k,np.inf)<b.get(k,np.inf)]
        if worse:
            d["worse_at_fine_pitch"].append(dict(image=a["image"],metrics=worse))
    save(Path("docs/resolution.json"),d)


if __name__=="__main__":
    run()
