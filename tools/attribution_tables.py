"""Reproducible audit tables for the attribution report."""
from collections import Counter
from pathlib import Path
import json


def ablations(records: list[dict]) -> list[dict]:
    """List gains and losses per camera ablation against paired original captures."""
    source = json.loads(Path("docs/synthetic.json").read_text())
    baseline = {r["image"]:r for r in source["rows"]}
    groups = []
    for key in dict.fromkeys(r["disabled"] for r in records):
        rows = [r for r in records if r["disabled"]==key]
        assert len(rows)==40
        changes = []
        for row in rows:
            name = row["image"]
            old = baseline[name]
            was = old.get("max_mm",float("inf"))
            now = row.get("max_mm",float("inf"))
            worse = [k for k in ("mean_mm","p95_mm","max_mm") if
                     row.get(k,float("inf"))>old.get(k,float("inf"))]
            changes.append(dict(image=name,passed=now<=.035,gained=now<=.035<was,
                                lost=was<=.035<now,worse=worse))
        groups.append(dict(disabled=key,passes=sum(c["passed"] for c in changes),
                           gained=sum(c["gained"] for c in changes),
                           lost=[c["image"] for c in changes if c["lost"]],
                           worse=dict(Counter(k for c in changes for k in c["worse"])),
                           changes=changes))
    return sorted(groups,key=lambda x:-x["passes"])


def evidence(data: dict) -> str:
    """Describe direct paired comparisons and analytical controls in the HTML viewer."""
    html = ["""<section><h2>Original captures · effect removals</h2>
<p>Baseline 11 of 40. Each row is an independent rerender using the original seeds.
Pass requires valid topology and a maximum deviation from CAD of at most 0.035 mm.
Counts of increased maxima include smaller changes that did not cross the limit.</p>
<table><tr><th>Removed</th><th>Pass</th><th>Gained</th><th>Lost</th><th>Max increased</th></tr>"""]
    for group in data["removals"]:
        loss = ", ".join(group["lost"]) or "—"
        html.append(f'<tr><td>{group["disabled"]}</td><td>{group["passes"]}/40</td>'
                    f'<td>{group["gained"]}</td><td>{loss}</td><td>{group["worse"]["max_mm"]}</td></tr>')
    html.append("""</table></section><section><h2>Original designs · maximum deviations in mm</h2>
<p>A and B are foreground pixel centres. C includes grayscale refinement and corner handling.
D is final geometry. The last column compares the fitted curves to the measured contour.</p>
<table><tr><th>Design</th><th>A / CAD</th><th>B / CAD</th><th>C / CAD</th>
<th>D / CAD</th><th>D / C</th></tr>""")
    for row in data["original"]:
        html.append(f'<tr><td>{row["name"]}</td>'+''.join(f'<td>{row[s]["max_mm"]:.6f}</td>'
                                                        for s in ("A","B","C","D","fit"))+'</tr>')
    html.append("""</table></section><section><h2>Half-contrast controls · edge bias in pixels</h2>
<p>Positive values expand the dark material. Radius 40 px, stripe width 3 px.
The stripe column measures its right boundary. An absent crossing means the stripe vanished
at this threshold. These numerical profiles isolate thresholding from the tracing engine.</p>
<table><tr><th>σ px</th><th>Encoding</th><th>Straight</th><th>Disk</th>
<th>Disk prediction, linear</th><th>Stripe</th></tr>""")
    controls = data["controls"]
    for sigma in dict.fromkeys(r["sigma_px"] for r in controls):
        for gamma in (False,True):
            values = [r["bias_px"] for r in controls if r["sigma_px"]==sigma and r["srgb"]==gamma]
            values.insert(2,None if gamma else -sigma**2/80)
            cells = "".join("<td>"+(f"{v:.6f}" if v is not None else "—")+"</td>" for v in values)
            html.append(f'<tr><td>{sigma}</td><td>{"sRGB" if gamma else "linear"}</td>{cells}</tr>')
    return "".join(html)+"</table></section>"
