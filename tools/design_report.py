"""Standalone local comparison of sampled distances and raster coverage."""
from base64 import b64encode
from html import escape
from pathlib import Path

import cv2
import numpy as np


def picture(pixels: np.ndarray, alt: str) -> str:
    """Embed the image so no web service or external asset is needed."""
    encoded = b64encode(cv2.imencode(".png", pixels)[1]).decode()
    return f'<img loading="lazy" alt="{escape(alt)}" src="data:image/png;base64,{encoded}">'


def metrics(result: dict) -> str:
    """Present all bands separately from the engine's own fitting error."""
    d = result.get("distances", {})
    if not d or "unavailable" in d:
        return '<p>Distances unavailable. ' + escape(d.get("unavailable", "")) + '</p>'
    unit = escape(d["unit"])
    bands = "".join(
        f"<tr><th>{b['t']:g} {unit}</th><td>{b['precision']:.2%}</td>"
        f"<td>{b['recall']:.2%}</td><td><b>{b['f_score']:.2%}</b></td></tr>"
        for b in d["bands"])
    return f"""<table><thead><tr><th>Band</th><th>Precision</th><th>Recall</th><th>F-score</th></tr></thead>
      <tbody>{bands}</tbody></table>
      <dl><dt>Chamfer</dt><dd>{d['chamfer']:.4f} {unit}</dd>
      <dt>Hausdorff</dt><dd>{d['hausdorff']:.4f} {unit}</dd>
      <dt>Hausdorff P95</dt><dd>{d['hd95']:.4f} {unit}</dd></dl>"""


class Report:
    """Collect local comparisons, including rejected traces and missing references."""

    def __init__(self) -> None:
        self.cards = []
        self.groups = []

    def add(self, row: dict, source: np.ndarray, reference: np.ndarray,
            masks: dict, overlays: dict | None = None) -> None:
        """Render either the supplied distance-band overlays or legacy raster differences."""
        label = escape(row["name"])
        group = row["variant"]
        if group not in self.groups:
            self.groups.append(group)
        kind = group
        if group == "auto":
            kind = next((row[m]["preprocess"]["used"] for m in masks
                         if "preprocess" in row[m]), "standard")
        ref = {"centreline": "Unpruned input skeleton",
               "region": "Enclosed background boundaries",
               "silhouette": "Filled mask boundary"}.get(kind, "Threshold mask boundary")
        cells = [f"""<div><b>Input</b>{picture(source, row["name"])}
                  <small>Self-referenced<br>{ref}</small></div>"""]
        for mode, mask in masks.items():
            result = row[mode]
            title = escape(mode.title())
            if mask is None:
                reason = escape(result.get("failure", "No trace available"))
                cells.append(f'<div><b>{title}</b><p class="bad">{reason}</p>Metrics unavailable</div>')
                continue
            pixels = (overlays or {}).get(mode)
            caption = "Tolerance overlay · 1 px"
            if pixels is None:
                pixels = np.full((*mask.shape, 3), 255, np.uint8)
                pixels[reference & mask] = [65, 68, 28]
                pixels[reference & ~mask] = [67, 52, 225]
                pixels[mask & ~reference] = [225, 106, 22]
                caption = "Pixel differences only"
            cells.append(f"""<div><b>{title}</b>{picture(pixels, title + " " + caption)}
                <small>{caption}</small>{metrics(result)}
                <small>IoU {result['iou']:.2%} · {result['loops']} paths · {result['nodes']} nodes
                <br>Max fit deviation {result['fit_max_px']:.4f} px</small></div>""")
        status = "failed" if any(m is None for m in masks.values()) else "valid"
        self.cards.append(f"""<section data-group="{escape(group)}" data-status="{status}">
          <h2>{label} <small>{escape(group.title())} · {escape(row['file'])}</small></h2>
          <article>{''.join(cells)}</article></section>""")

    def save(self, path: Path, data: dict) -> None:
        """Write the interactive viewer with engine totals for each variant."""
        stats = []
        for group, row in data["summary"].items():
            def score(mode: str) -> str:
                item = row[mode]
                iou = item["paired_mean_iou"]
                mean = f"{iou:.2%}" if iou is not None else "—"
                return f"<td>{item['valid']}/{row['cases']}</td><td>{mean}</td><td>{item['paired_nodes']}</td>"
            stats.append(f"<tr><th>{escape(group.title())} ({row['paired']} pairs)</th>{score('classic')}{score('advanced')}</tr>")
        options = "".join(f'<option value="{escape(g)}">{escape(g.title())}</option>'
                          for g in self.groups + ["failed", "all"])
        path.write_text(f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Filigree · Design benchmark</title>
<style>
body{{margin:3% auto;width:94%;max-width:1240px;background:#edf3f1;color:#1c4441;font:16px/1.55 Segoe UI,sans-serif}}
h1,h2{{letter-spacing:-.03em;margin:0 0 12px}}h2{{font-size:22px}}small{{font-weight:400;color:#496267;letter-spacing:0}}
section,header{{background:white;border:1px solid #d5e3de;padding:22px;margin:14px 0;border-radius:12px}}
article{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px;text-align:center}}
article>div,.scroll{{overflow:auto}}article>div{{font-size:15px}}
img{{display:block;margin:12px auto;width:100%;max-height:560px;object-fit:contain;image-rendering:pixelated}}
table{{width:100%;border-collapse:collapse;text-align:right;font-variant-numeric:tabular-nums}}
th:first-child{{text-align:left}}td,th{{border-bottom:1px solid #d5e3de;padding:6px}}thead{{background:#edf5f1}}
article table{{margin:10px auto;font-size:14px}}dl{{display:grid;grid-template-columns:1fr auto;text-align:left}}
dd{{font-weight:600;text-align:right;font-variant-numeric:tabular-nums}}
nav{{position:sticky;top:0;background:#1c4441;color:white;border-radius:8px;padding:10px 14px}}
select,input{{font:inherit;padding:3px 8px;margin-right:12px;max-width:100%;box-sizing:border-box}}.bad{{color:#bf2733}}
@media(max-width:1050px){{article{{grid-template-columns:1fr 1fr}}article>div:first-child{{grid-column:1/-1}}
article>div:first-child img{{max-height:240px}}}}@media(max-width:740px){{article{{display:block}}article>div{{margin-bottom:20px}}
section,header{{padding:12px}}nav{{position:static}}h2{{overflow-wrap:anywhere}}}}
</style><header><small>FILIGREE &nbsp; / &nbsp; SELF-REFERENCED RASTER BENCHMARK</small>
<h1>24 gemstone cuts and two pendants</h1>
<p>Fit limit {data['tolerance_px']} source px · minimum area {data['min_area_px2']} px².
Compare engines within each interpretation. The input supplies a different reference for each mode.
These scores cannot establish physical accuracy.</p>
<div class="scroll"><table><thead><tr><th>Variant</th><th colspan="3">Classic</th><th colspan="3">Advanced</th></tr>
<tr><th>Matched cases</th><th>Valid</th><th>IoU</th><th>Nodes</th><th>Valid</th><th>IoU</th><th>Nodes</th></tr></thead>
<tbody>{''.join(stats)}</tbody></table></div>
<details><summary>How to read the measurements</summary>
<p>Arc-length samples are at most 0.5 px apart. Precision counts the fraction of trace samples within the indicated distance of the reference. Recall reverses the direction. F-score is their harmonic mean. Chamfer averages the two directional means. Hausdorff and its P95 take the larger directional maximum or 95th percentile, respectively. The fit deviation compares a curve with its own measured source.</p>
<p>Valid counts accepted traces, including open centreline paths. Mean ink intersection over union (IoU) and node totals count paired successes only. Native crops exclude labels. Silhouettes fill exterior contours below grey level 190. The separate pendant retry uses 10 px padding, threshold 160 and 3× nearest-neighbour enlargement.</p></details>
<a href="results.json">Detailed measurements</a></header>
<nav><select aria-label="Variant">{options}</select><input type="search" aria-label="Design name" placeholder="Find a design">
<span style="color:#ffadb4">Red · missing</span> &nbsp; <span style="color:#92cbff">Blue · extra</span>
&nbsp; <output aria-live="polite"></output></nav>
{''.join(self.cards)}
<script>
const menu=document.querySelector('select'), search=document.querySelector('input');
function filter(){{
 let shown=0;
 document.querySelectorAll('section').forEach(c=>{{
 c.hidden=!['all',c.dataset.group,c.dataset.status].includes(menu.value)||
 !c.querySelector('h2').textContent.toLowerCase().includes(search.value.trim().toLowerCase());
 if(!c.hidden) shown++;
 }});
 document.querySelector('output').value=shown+' shown';
}}
menu.onchange=search.oninput=filter;filter();
</script></html>""", encoding="utf8")
