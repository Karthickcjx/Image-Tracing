"""Independent sign, capture and fine-pitch checks on the attribution study."""
import json

import numpy as np
import pytest

from tools import attribution as study
from tools.edge_controls import controls
from tools.heldout import stress_cases


def test_signed_material_growth() -> None:
    """Increasing an outer radius and shrinking a hole both add material."""
    unit = study.cad.UNIT
    truth = [unit*2,unit]
    larger = [unit*2.05,unit*.95]
    assert study.metrics(larger,truth)["signed_mm"] == pytest.approx(.05,abs=1e-6)
    assert study.metrics(truth,larger)["signed_mm"] == pytest.approx(-.05,abs=1e-6)


def test_clean_disk_floor() -> None:
    """Even the raw digital contour must pass at 5 microns per pixel."""
    image, truth = study.render("disk",137,.005)
    result = study.evaluate(image,truth,.005)
    assert all(result[k]["max_mm"]<.035 for k in "ABCD")


def test_repeated_exposure() -> None:
    """Seeded read and photon noise must produce identical complete reports."""
    def repeat() -> str:
        image,truth = study.render("band",211,.04)
        frame = study.expose(image,"noise",.8,211,.04)
        return json.dumps([study.calibrate("noise",.8,211,.04),
                           study.evaluate(frame,truth,.04)],allow_nan=False)
    assert repeat()==repeat()


def test_isophote() -> None:
    """Compare numerical half-contrast crossings to linear-light predictions."""
    for row in controls():
        if row["srgb"]:
            if row["shape"]=="straight" and row["sigma_px"]==3:
                assert row["bias_px"]<0
        elif row["shape"]=="thin_line":
            assert (row["bias_px"] is None)==(row["linear_bar_peak"]<.5)
        else:
            assert row["bias_px"]==pytest.approx(row["linear_prediction_px"],abs=.0004)


def test_sweep_contract() -> None:
    """Check paired controls, physical units, stress labels and design inventory."""
    assert len(study.shapes())>=6 and len(set(study.SEEDS))>=3
    assert len(study.GRID)==10 and all(len(set(v))>=6 for v in study.GRID.values())
    frame,_ = study.render("heart",137,.04)
    for k,levels in study.GRID.items():
        if k!="resolution":
            np.testing.assert_array_equal(study.expose(frame,k,levels[0],137,.04),frame)
    assert abs(study.calibrate("blur",0,137,.04)["error_mm_per_px"])<1e-5
    assert len(list(stress_cases()))==6


def test_stage_chart_and_crossings() -> None:
    """Include clean failures in denominators but distinguish new threshold crossings."""
    from xml.etree.ElementTree import fromstring
    from tools.attribution_report import summary, chart, METRICS
    rows = []
    for level in study.GRID["blur"]:
        for name in study.shapes():
            for seed in study.SEEDS:
                row = dict(factor="blur",level=level,name=name,seed=seed,
                           calibration=dict(error_mm_per_px=0.))
                for s in ("A","B","C","D","fit"):
                    error = .04 if name=="heart" else .001+level*(.02 if s=="D" else .001)
                    row[s] = dict.fromkeys(METRICS,error)
                rows.append(row)
    report = summary(rows,"blur")
    assert report["crossing"]==1.8
    assert report["stage"]=="D"
    assert report["levels"][0]["passes"]==15
    assert len(report["levels"][-1]["new_failures"])==15
    assert len(fromstring(chart(report)).findall("polyline"))==8

