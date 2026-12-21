"""Offline synthetic capture grid. Run python -m tools.synth from the repository root."""
import argparse
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from engine.trace import trace, validate
from tools import jewellery
from tools.degrade import degrade
from tools.envelope import plot
from tools.render_cad import cases


def score(gray: np.ndarray, pitch: float, truth: list[np.ndarray], *, preprocess: bool = True) -> dict:
    """Evaluate against unwarped CAD, retaining end-to-end displacement errors."""
    result = trace(gray, pitch, jewellery.TOL, mode="advanced", preprocess=preprocess, corners=True)
    loops = result["loops"]
    validate(loops)
    if len(loops) != len(truth) or sum(loop["hole"] for loop in loops) != len(truth)-1:
        raise ValueError("Incorrect number of openings")
    if any(not s["metrics"]["passed"] for loop in loops for s in loop.get("segments", [])):
        raise ValueError("Segment outside fitting tolerance")
    output = [jewellery.outline(loop) for loop in loops]
    errors = np.concatenate([jewellery.directed(output, truth), jewellery.directed(truth, output)])
    return jewellery.statistics(errors)


def summarize(rows: list[dict], limit: float) -> dict:
    """Count rejected traces as failures even when deviation is unavailable."""
    first, levels = {}, {}
    for row in sorted(rows, key=lambda r: r["severity"]):
        name, severity = row["name"], row["severity"]
        first.setdefault(name, None)
        counts = levels.setdefault(str(severity), dict(total=0, valid=0, within_limit=0))
        counts["total"] += 1
        if "failure" not in row:
            counts["valid"] += 1
            if row["max_mm"] <= limit:
                counts["within_limit"] += 1
                continue
        if first[name] is None:
            first[name] = severity
    return dict(first_failure=first, levels=levels)


def save(path: Path, data: dict) -> None:
    """Write deterministic, portable JSON without non-finite values."""
    path.write_text(json.dumps(data, indent=2, allow_nan=False)+"\n", encoding="utf8")


def run(out: Path, pitch: float = .04, seed: int = 137, limit: float = .035,
        **controls: float) -> dict:
    """Save eight CAD references, six captures per reference and a measured envelope."""
    if not np.isfinite(limit) or limit <= 0:
        raise ValueError("Expected a positive maximum error in mm")
    out.mkdir(exist_ok=True, parents=True)
    rows = []
    for i, (name, image, truth) in enumerate(cases(pitch)):
        source = out/f"{name}.cad.json"
        save(source, dict(unit="mm", origin="top left, y down", closed=True,
                          outer=truth[0].tolist(), holes=[p.tolist() for p in truth[1:]]))
        for step in range(6):
            severity = step/5
            gray, params = degrade(image, severity, seed+i, **controls)
            path = out/f"{name}-{step}.png"
            if not cv2.imwrite(str(path), gray):
                raise OSError(path)
            row = dict(name=name, severity=severity, seed=seed+i, mm_per_px=pitch,
                       image=path.name, cad=source.name, controls=controls,
                       sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            try:
                try:
                    row.update(score(gray,pitch,truth,preprocess=pitch>.01))
                except ValueError:
                    if pitch>.01:
                        raise
                    row.update(score(gray,pitch,truth))
            except ValueError as exc:
                row["failure"] = str(exc)
            save(path.with_suffix(".json"), dict(**row, parameters=params))
            rows.append(row)
        print(name, flush=True)
    report = dict(engine="advanced", preprocess=True, corners=True, fit_mm=jewellery.TOL,
                  reference="unwarped synthetic CAD", limit_mm=limit, rows=rows,
                  **summarize(rows, limit))
    save(out/"results.json", report)
    (out/"envelope.svg").write_text(plot(rows, limit), encoding="utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pitch", type=float, default=.04, help="millimetres per pixel")
    parser.add_argument("--seed", type=int, default=137)
    parser.add_argument("--limit", type=float, default=.035, help="maximum end-to-end error in mm")
    parser.add_argument("--effect", action="append", default=[], metavar="NAME=STRENGTH")
    parser.add_argument("--out", type=Path, default=Path("build/synthetic"))
    parser.add_argument("--target", action="store_true", help="Run separate ChArUco camera bench")
    args = parser.parse_args()
    if args.target:
        from tools.target_study import run as target_run
        if args.effect or args.seed != 137 or args.limit != .035:
            parser.error("Target comparison uses the fixed baseline seed, limit and effects.")
        target_run(args.out/"targets",args.pitch)
        raise SystemExit(0)
    strengths = {k: float(v) for k, v in (entry.split("=", 1) for entry in args.effect)}
    data = run(args.out, args.pitch, args.seed, args.limit, **strengths)
    print(data["levels"], data["first_failure"])

