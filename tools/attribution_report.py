"""Compile the offline Task 1 evidence and self-contained SVG charts."""
import json
from pathlib import Path
from statistics import mean

from tools.attribution import GRID, SEEDS, shapes
from tools.edge_controls import controls
from tools.attribution_tables import ablations, evidence

OUT = Path("build/attribution")
STAGES = "ABCD"
METRICS = ["signed_mm","mean_mm","p95_mm","max_mm"]
UNITS = dict(resolution="mm/px",blur="Ïƒ px",tilt="degrees",radial="k",gradient="gain",
             shadow="depth",glare="grey levels",noise="strength",jpeg="quality",srgb="blend")
LIMIT = .035


def passed(row: dict) -> bool:
    """Require the correct topology as well as a CAD-referenced maximum within limit."""
    return "failure" not in row and row["D"]["max_mm"]<=LIMIT


def summary(rows: list[dict], factor: str) -> dict:
    """Pair by design and seed. Expose clean failures separately from new crossings."""
    levels = GRID[factor]
    groups = [[r for r in rows if r["factor"]==factor and r["level"]==v] for v in levels]
    base = groups[0]
    results = []
    for level,group in zip(levels,groups):
        assert len(group)==len(shapes())*len(SEEDS)
        assert [(r["name"],r["seed"]) for r in group]==[(r["name"],r["seed"]) for r in base]
        entry = dict(level=level,valid=sum("failure" not in r for r in group),
                     passes=sum(map(passed,group)),
                     new_failures=[f"{a['name']}/{a['seed']}" for a,b in zip(base,group)
                                   if passed(a) and not passed(b)],
                     calibration_max_abs=max(abs(r["calibration"]["error_mm_per_px"]) for r in group))
        for key in (*STAGES,"fit"):
            valid = [r[key] for r in group if key in r]
            entry[key] = {k:mean(r[k] for r in valid) for k in METRICS}
            entry[key]["worst_mm"] = max(r["max_mm"] for r in valid)
            entry[key]["count"] = len(valid)
        results.append(entry)
    worst = max(results,key=lambda x:x["D"]["max_mm"])
    changes = {s:worst[s]["max_mm"]-results[0][s]["max_mm"] for s in STAGES}
    increments = {s:changes[s]-(changes[STAGES[i-1]] if i else 0) for i,s in enumerate(STAGES)}
    return dict(factor=factor,levels=results,peak_level=worst["level"],increase_mm=changes["D"],
                increments_mm=increments,stage=max(increments,key=increments.get) if worst is not results[0] else "—",
                first_failure=[dict(name=r["name"],seed=r["seed"],
                                    level=next(("off" if levels[j] is None else levels[j]
                                                for j,g in enumerate(groups) if not passed(g[i])),"none"))
                               for i,r in enumerate(base)],
                crossing=next((r["level"] for r in results if r["new_failures"]),"none"),
                mean_crossing=next(("off" if r["level"] is None else r["level"]
                                    for r in results if r["D"]["max_mm"]>LIMIT),"none"))


def chart(record: dict) -> str:
    """Display paired means of maxima and signed offsets on separate labelled axes."""
    factor = record["factor"]
    rows = record["levels"]
    svg = ['<svg viewBox="0 0 960 300" role="img"><title>'+factor+' versus CAD in mm</title>']
    for panel, metric in enumerate(("max_mm","signed_mm")):
        left = 76+480*panel
        values = [r[s][metric] for r in rows for s in STAGES]
        lo,hi = min(0,min(values)),max(0,max(values))
        def y(v: float) -> float:
            return 230-168*(v-lo)/(hi-lo)
        svg.append(f'<text x="{left}" y="28" font-weight="bold">Mean of '
                   f'{"maxima" if not panel else "signed biases"} Â· mm</text>')
        for i in range(5):
            v = lo+(hi-lo)*i/4
            svg.append(f'<path d="M{left} {y(v)}h365" stroke="#d2dcd9"/>'
                       f'<text x="{left-9}" y="{y(v)+4}" text-anchor="end">{v:.4f}</text>')
        guide = 0 if panel else LIMIT
        if lo<=guide<=hi:
            svg.append(f'<path d="M{left} {y(guide)}h365" stroke="#555" stroke-dasharray="4 4"/>')
        for i,r in enumerate(rows):
            label = "off" if r["level"] is None else r["level"]
            svg.append(f'<text x="{left+73*i}" y="255" text-anchor="middle">{label}</text>')
        svg.append(f'<text x="{left+180}" y="282" text-anchor="middle">{UNITS[factor]}</text>')
        for stage,color in zip(STAGES,("#85530d","#bf3462","#3161b5","#007963")):
            points = " ".join(f"{left+73*i},{y(r[stage][metric])}" for i,r in enumerate(rows))
            svg.append(f'<polyline points="{points}" stroke="{color}" stroke-width="2" fill="none"/>')
            for i,r in enumerate(rows):
                v = r[stage][metric]
                svg.append(f'<circle cx="{left+73*i}" cy="{y(v)}" r="3.5" fill="{color}">'
                           f'<title>{stage} Â· {v:.6f} mm</title></circle>')
    return "".join(svg)+"</svg>"


def html(data: dict) -> str:
    """Write a network-free, readable report with full per-level summaries."""
    parts = ["""<!doctype html><html lang="en"><meta charset="utf-8">
<title>Filigree Â· Capture attribution</title><style>
body{max-width:1060px;margin:3% auto;padding:0 3%;font:16px/1.5 Segoe UI,sans-serif;
color:#163637;background:#f3f7f5}h1{font-size:36px;letter-spacing:-1px}
section{background:white;border:1px solid #d3dfdc;padding:20px;margin:22px 0;border-radius:12px;overflow:auto}
svg{width:100%;font-size:13px;fill:#163637;min-width:710px}a{color:#007363}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
td,th{text-align:right;padding:6px;border-bottom:1px solid #dee6e2}
td:first-child,th:first-child{text-align:left}summary{cursor:pointer;font-weight:bold}
</style><h1>Where does the error enter?</h1>
<p>Six CAD designs Ã— three paired pixel phases Ã— six levels. Each factor varies alone.
Aâ€“D use unwarped synthetic CAD in mm. Fit compares D with C. Calibration uses a separate 10 mm bar.
No physical measurements. <a href="../../docs/attribution.json">Raw data</a> Â·
<a href="../../docs/attribution_findings.md">Findings</a></p>
<section><h2>Largest increase in average maximum error</h2>
<p>Relative to each sweep's first level. First loss counts only initially passing cases
that subsequently fail the 0.035 mm CAD maximum or topology check. Stage identifies the
largest incremental increase at peak error. A dash indicates no net increase at any level. The design and pixel phase can change which factor dominates.</p>
<table><tr><th>Factor</th><th>Peak level</th><th>Increase mm</th><th>First loss</th><th>Stage</th><th>Clean pass</th></tr>"""]
    for r in data["ranking"]:
        k = r["factor"]
        parts.append(f'<tr><td><a href="#{k}">{k}</a></td><td>{r["peak_level"]}</td>'
                     f'<td>{r["increase_mm"]:.6f}</td><td>{r["crossing"]}</td><td>{r["stage"]}</td>'
                     f'<td>{r["levels"][0]["passes"]}/18</td></tr>')
    parts.append("</table></section>")
    parts.append(evidence(data))
    for r in data["ranking"]:
        k = r["factor"]
        parts.append(f'<section id="{k}"><h2>{k.upper()} Â· {UNITS[k]}</h2>'
                     '<b style="color:#85530d">A Raw</b>ã€€<b style="color:#bf3462">B Smoothed mask</b>ã€€'
                     '<b style="color:#3161b5">C Refined</b>ã€€<b style="color:#007963">D Fitted</b>'
                     +chart(r)+'<p>Dashed lines mark 0.035 mm on the left and zero bias on the right. '
                     'Positive bias means excess material. Points are equally weighted case averages.</p>'
                     '<table><tr><th>Level</th><th>Valid</th><th>Pass</th><th>D worst mm</th>'
                     '<th>Max |pitch error| mm/px</th></tr>')
        for a in r["levels"]:
            label = a["level"] if a["level"] is not None else "off"
            parts.append(f'<tr><td>{label}</td><td>{a["valid"]}/18</td><td>{a["passes"]}/18</td>'
                         f'<td>{a["D"]["worst_mm"]:.5f}</td><td>{a["calibration_max_abs"]:.8f}</td></tr>')
        parts.append('</table><details><summary>Stage means in mm</summary><table><tr><th>Level</th>'
                     '<th>Reference</th><th>N</th><th>Signed</th><th>Mean</th><th>P95</th><th>Max</th></tr>')
        for a in r["levels"]:
            for s in (*STAGES,"fit"):
                label = a["level"] if a["level"] is not None else "off"
                parts.append(f'<tr><td>{label}</td><td>{s+" / CAD" if s!="fit" else "D / C"}</td>'
                             f'<td>{a[s]["count"]}</td>'+''.join(f'<td>{a[s][m]:.6f}</td>' for m in METRICS)+'</tr>')
        parts.append('</table></details></section>')
    return ''.join(parts)+'</html>'


def compile_study() -> None:
    """Combine raw measurements and derived summaries without timestamps."""
    def read(name: str) -> list:
        return json.loads((OUT/(name+".json")).read_text())
    rows = [r for seed in SEEDS for name in shapes() for r in read(f"{name}-{seed}")]
    ranking = sorted((summary(rows,k) for k in GRID),key=lambda r:-r["increase_mm"])
    data = dict(reference="A/B/C/D vs unwarped synthetic CAD, fit D vs C, mm",
                physical=None, rows=rows, ranking=ranking, controls=controls(),
                combined=read("combined"), ablation=read("ablation"), original=read("original"))
    data["removals"] = ablations(data["ablation"])
    Path("docs/attribution.json").write_text(json.dumps(data,indent=2,allow_nan=False),encoding="utf8")
    (OUT/"report.html").write_text(html(data),encoding="utf8")


if __name__=="__main__":
    compile_study()
