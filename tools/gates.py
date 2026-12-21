"""Run all image gates and compare each previously accepted case against Task 0."""
import json
from pathlib import Path

from tools import designs, heldout, validation
from tools.design_report import Report


def compare(old: dict, new: dict, label: str) -> None:
    """Require exact retention of pre-existing measurements in recovery mode."""
    if "failure" in old:
        return
    for key, value in old.items():
        if isinstance(value, dict):
            compare(value, new[key], f"{label}.{key}")
        elif new.get(key) != value:
            raise AssertionError(f"{label}.{key}: {value} -> {new.get(key)}")


def run(folder: Path) -> None:
    """Save fresh machine-readable reports only after per-image comparisons."""
    before = json.loads(Path("docs/baseline_before_next.json").read_text())
    options = dict(preprocess=True, corners=True)
    synthetic = validation.synthetic(**options)
    compare(before["synthetic"]["classic"], synthetic["classic"], "classic")
    compare(before["synthetic"]["advanced"]["rings"], synthetic["advanced"]["rings"], "rings")
    old_j = before["synthetic"]["advanced"]["jewellery"]
    new_j = synthetic["advanced"]["jewellery"]
    for key in old_j["cases"]:
        for metric in ("mean_mm","p95_mm","max_mm","nodes"):
            old, new = old_j["cases"][key], new_j["cases"][key]
            if new[metric] > old[metric]*(1.02 if metric=="nodes" else 1):
                raise AssertionError((key, metric, old[metric], new[metric]))
    independent = heldout.benchmark(**options)
    stress = heldout.benchmark(stress=True, **options)
    compare(before["heldout"], independent, "heldout")
    print({key: [v["valid"] for v in row.values()] for key,row in independent.items()}, flush=True)
    report = Report()
    data = designs.benchmark(folder, report.add, ("centreline","region"), **options)
    compare(before["designs"]["source_sha256"], data["source_sha256"], "sources")
    expected = {"native": 26, "silhouette": 24, "padded 3x": 2, "centreline": 26, "region": 26}
    for variant, count in expected.items():
        rows = [r for r in data["cases"] if r["variant"] == variant]
        assert len({(r["file"], r["name"]) for r in rows}) == len(rows) == count
        for row in rows:
            for engine in ("classic", "advanced"):
                result = row[engine]
                assert "failure" not in result, (variant, row["name"], engine, result["failure"])
                distances = result["distances"]
                assert [band["t"] for band in distances["bands"]] == [1, 2, 3]
                for band in distances["bands"]:
                    assert all(0 <= band[k] <= 1 for k in ("precision", "recall", "f_score"))
                assert all(distances[k] >= 0 for k in ("chamfer", "hausdorff", "hd95"))
    standard = [r for r in data["cases"] if r["variant"] not in ("centreline", "region")]
    for old, row in zip(before["designs"]["cases"], standard, strict=True):
        assert (old["file"],old["variant"],old["name"]) == (row["file"],row["variant"],row["name"])
        compare(old["classic"], row["classic"], row["name"])
        a, b = old["advanced"], row["advanced"]
        if "failure" not in a:
            for metric in ("precision","recall","iou"):
                if b[metric] < a[metric]:
                    raise AssertionError((row["name"], metric, a[metric], b[metric]))
            if b["nodes"] > a["nodes"]*1.02 or b["fit_max_px"] > a["fit_max_px"]:
                raise AssertionError(row["name"])
    out = Path("build/designs")
    out.mkdir(exist_ok=True, parents=True)
    for file, obj in [(Path("docs/heldout_stress.json"), stress),
                      (Path("docs/benchmarks.json"), synthetic), (Path("docs/designs.json"), data),
                      (out/"results.json", data), (Path("docs/heldout.json"), independent)]:
        file.write_text(json.dumps(obj, indent=2, allow_nan=False), encoding="utf8")
    report.save(out/"index.html", data)
    print(data["summary"])


if __name__ == "__main__":
    import sys
    run(Path(sys.argv[1]))
