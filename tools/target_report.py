"""Combine paired target runs, keeping every rejection and every regression visible."""
import json
from pathlib import Path

import numpy as np

from tools.synth import save
from tools.target_study import OUT


def summarize(path: Path) -> dict:
    """Report independent length, central pitch and paired end-to-end errors."""
    data = json.loads(path.read_text())
    checks = data["checks"]
    rows = data["rows"]
    assert len(rows)==40 and len(checks)==9
    comparisons = []
    for r in rows:
        a,b = r["uncorrected"],r["corrected"]
        worse = [k for k in ("max_mm","p95_mm","mean_mm") if b.get(k,np.inf)>a.get(k,np.inf)]
        item = dict(name=r["name"],step=r["step"],before=a,after=b,worse=worse)
        if "mapping" in r:
            m = r["mapping"]
            true = r["pitch"]/np.sqrt(np.cos(np.deg2rad(r["tilt"])))
            e = np.array(m["signed_errors_mm"])/m["lengths_mm"]
            item.update(heldout_bias_pct=float(100*e.mean()),heldout_max_pct=float(100*abs(e).max()),
                        input_pitch=m["input_pitch"],true_input_pitch=true,
                        pitch_error_pct=100*(m["input_pitch"]/true-1),rms_mm=m["check_rms_mm"])
        comparisons.append(item)
    return dict(pitch=rows[0]["pitch"],passes=data["passes"],profile=data["profile"],
                max_pitch_error_pct=max(abs(c["error_pct"]) for c in checks),
                max_length_error_pct=max(c["heldout_max_pct"] for c in checks),
                tilts=[{k:v for k,v in c.items() if k!="check"} for c in checks],
                rows=comparisons)


def run() -> None:
    """Generate a self-contained table linking original measurements and both grids."""
    coarse = summarize(OUT/"results.json")
    fine = summarize(OUT.parent/"fine/targets/results.json")
    data = dict(reference="End-to-end D versus unwarped synthetic CAD (mm)",
                calibration="Recovered central input pitch versus camera truth",
                physical=None,original_no_target=11,no_warp_oracle=24,grids=[coarse,fine])
    save(Path("docs/calibration.json"),data)
    parts = ["""<!doctype html><meta charset="utf-8"><title>Camera checks · Filigree</title>
<style>body{font:16px/1.5 Segoe UI,sans-serif;color:#133c40;margin:4% auto;max-width:960px}
table{width:100%;border-collapse:collapse;text-align:right;font-variant-numeric:tabular-nums}
th,td{padding:6px;border-bottom:1px solid #ddd}td:first-child,th:first-child{text-align:left}
.bad{color:#a02c14;background:#fff3ec}h2{margin-top:3rem}a{color:#126457}</style>
<h1>Planar camera verification</h1><p>Each comparison uses the same observed pixels with and
without production correction. The historical 11/40 without a target and 24/40 without simulated
warps use a different camera model. Physical error is unknown. The CAD limit is 0.035 mm
maximum end-to-end error. Highlighted rows have increased errors.</p>
<a href="../../docs/calibration.json">Measurements</a> ·
<a href="../attribution/report.html">Stage and fit errors</a>"""]
    for grid in (coarse,fine):
        p = grid["passes"]
        parts.append(f'<h2>{grid["pitch"]} mm/px · {p["uncorrected"]}/40 → {p["corrected"]}/40</h2>'
                     f'<p>Worst independent length error at 0–8° tilt {grid["max_length_error_pct"]:.5f}%. '
                     f'Largest recovered input pitch error {grid["max_pitch_error_pct"]:.5f}%.</p>'
                     '<table><tr><th>Design / level</th><th>Raw max mm</th><th>Corrected max mm</th>'
                     '<th>Pitch error %</th><th>Increases</th></tr>')
        for r in grid["rows"]:
            tag = ' class="bad"' if r["worse"] else ''
            parts.append(f'<tr{tag}><td>{r["name"]} / {r["step"]}</td>')
            for key in ("before","after"):
                value = r[key].get("max_mm")
                parts.append(f'<td>{value:.6f}</td>' if value is not None else '<td>Rejected</td>')
            pitch = f'{r["pitch_error_pct"]:+.5f}' if "pitch_error_pct" in r else "Unavailable"
            parts.append(f'<td>{pitch}</td><td>{", ".join(r["worse"])}</td></tr>')
        parts.append('</table>')
        print(grid["pitch"],p,grid["max_length_error_pct"],grid["max_pitch_error_pct"])
    (OUT.parent/"calibration.html").write_text("".join(parts),encoding="utf8")


if __name__=="__main__":
    run()
