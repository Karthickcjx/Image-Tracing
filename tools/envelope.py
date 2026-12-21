"""Standalone capture severity charts for the offline synthetic benchmark."""
from html import escape
from math import ceil, floor, log10


def plot(rows: list[dict], limit: float) -> str:
    """Plot the eight CAD designs, breaking traces at missing or rejected captures."""
    colours = ("#116ca3", "#bf490f", "#008564", "#8b4496",
               "#536315", "#c12252", "#4349b5", "#896436")
    names = sorted({r["name"] for r in rows})
    levels = sorted({r["severity"] for r in rows})
    lookup = {(r["name"], r["severity"]): r for r in rows}
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1020" height="1100" '
           'viewBox="0 0 1020 1100" font-family="Segoe UI, sans-serif" '
           'font-size="15" fill="#183d40">',
           '<title>Deviation from synthetic CAD by capture severity</title>',
           '<rect width="100%" height="100%" fill="white"/>',
           '<text x="42" y="42" font-size="26" font-weight="bold">End-to-end error against synthetic CAD</text>',
           f'<text x="42" y="74">CAD limit {limit:g} mm on the maximum. Physical error unknown. '
           'Gaps indicate failed or missing traces. Hover over a point for details.</text>']
    for i, name in enumerate(names):
        x, y = 48 + 232*(i % 4), 109 + 29*(i // 4)
        svg.append(f'<rect x="{x}" y="{y-11}" width="22" height="10" fill="{colours[i]}"/>'
                   f'<text x="{x+31}" y="{y}">{escape(name)}</text>')

    panels = (("max_mm", "Maximum"), ("mean_mm", "Mean"), ("p95_mm", "95th percentile"))
    for index, (key, label) in enumerate(panels):
        top = 205 + index*300
        bottom = top + 192
        peak = max([limit] + [r[key] for r in rows if "failure" not in r])
        unit = 10**floor(log10(peak / 4))
        step = ceil(peak / (4*unit))*unit
        svg.append(f'<text x="42" y="{top-22}" font-size="19" font-weight="bold">{label} (mm)</text>')
        for k in range(5):
            y = bottom - k*48
            svg.append(f'<path d="M100 {y}H955" stroke="#cfdddd"/>'
                       f'<text x="90" y="{y+5}" text-anchor="end">{k*step:.6g}</text>')
        for level in levels:
            x = 100 + 855*level
            svg.append(f'<text x="{x:g}" y="{bottom+23}" text-anchor="middle">{level:g}</text>')
        svg.append(f'<text x="528" y="{bottom+47}" text-anchor="middle">Capture severity</text>'
                   f'<path d="M100 {bottom-48*limit/step:.3f}H955" stroke="#546568" stroke-dasharray="7 5"/>')
        for name, colour in zip(names, colours):
            previous = None
            for level in levels:
                row = lookup.get((name, level))
                if row is None or "failure" in row:
                    previous = None
                    continue
                x, y = 100 + 855*level, bottom - 48*row[key]/step
                if previous:
                    svg.append(f'<line x1="{previous[0]:.3f}" y1="{previous[1]:.3f}" '
                               f'x2="{x:.3f}" y2="{y:.3f}" stroke="{colour}" stroke-width="2"/>')
                svg.append(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="4" fill="{colour}">'
                           f'<title>{escape(name)} · {level:g} · {row[key]:.6f} mm</title></circle>')
                previous = (x, y)
    return "\n".join(svg + ["</svg>"])
