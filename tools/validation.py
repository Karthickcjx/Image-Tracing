"""Record the reproducible numeric gates. Run from the repository root."""
import hashlib
import json
import platform
import subprocess
from importlib.metadata import version
from pathlib import Path

from tools import bench, jewellery


def synthetic(**options) -> dict:
    """Evaluate both engines and count independent CAD ground-truth loops."""
    results = {}
    for mode in ("classic", "advanced"):
        rings = bench.benchmark(mode, **options)
        jewels = jewellery.benchmark(mode, **options)
        results[mode] = dict(rings=rings, jewellery=jewels)
        print(mode, "rings 01-24: 2 each", rings["valid_loops"], "/", rings["expected_loops"])
        for name, case in jewels["cases"].items():
            print(name, case.get("loops", 0), "/", case["expected_loops"])
        print(jewels["summary"])
    results["gaps"] = jewellery.gaps()
    return results


def freeze() -> None:
    """Combine freshly generated reports with the working tree provenance."""
    from tools.heldout import benchmark
    files = sorted(p for folder in ("engine", "tools") for p in Path(folder).glob("*.py"))
    record = dict(
        head=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        git_status=subprocess.check_output(["git","status","--short"], text=True).splitlines(),
        working_sha256={p.as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
        python=platform.python_version(),
        packages={key:version(key) for key in (line.split("==")[0] for line in
                  Path("requirements.txt").read_text().splitlines() if line.strip())},
        settings=dict(rings=dict(seed=7, mm_per_px=.05, tolerance_mm=.02),
                      jewellery=dict(seed=43, mm_per_px=.04, tolerance_mm=.035),
                      trace=dict(smoothing=.5, sensitivity=.5, polarity="auto", threshold="otsu",
                                 min_area_mm2=.05, symmetry="off", g2=False),
                      designs=dict(min_area_px2=4, tolerance_px=.5, pad=10, enlarge=3,
                                   pendant_threshold=160, silhouette_threshold=190)),
        synthetic=json.loads(Path("docs/benchmarks.json").read_text()),
        designs=json.loads(Path("build/designs/results.json").read_text()),
        heldout=benchmark())
    output = Path("docs/baseline_before_next.json")
    with output.open("x", encoding="utf8") as stream:
        json.dump(record, stream, indent=2, allow_nan=False)


if __name__ == "__main__":
    Path("docs/benchmarks.json").write_text(json.dumps(synthetic(), indent=2, allow_nan=False))

