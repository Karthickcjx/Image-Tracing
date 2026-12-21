"""End-to-end controls and breakdown accounting for synthetic captures."""
import json

import cv2
import numpy as np
import pytest

from tools import synth


def test_first_failure_includes_rejections_and_clean_control() -> None:
    rows = [dict(name="a", severity=.6, max_mm=.01),
            dict(name="a", severity=0., failure="missing"),
            dict(name="b", severity=.6, max_mm=.036),
            dict(name="b", severity=0., max_mm=.035)]
    result = synth.summarize(rows, .035)
    assert result["first_failure"] == {"a": 0., "b": .6}
    assert result["levels"]["0.0"] == dict(total=2, valid=1, within_limit=1)


def test_replay_and_score(tmp_path, monkeypatch) -> None:
    """Replay the saved settings and verify that measuring uses unwarped mm."""
    case = next(synth.cases(.08))
    monkeypatch.setattr(synth, "cases", lambda pitch: [case])
    report = synth.run(tmp_path, .08, 42, radial=0.)
    assert len(report["rows"]) == 6
    clean = report["rows"][0]
    assert clean["max_mm"] < .035
    with pytest.raises(ValueError, match="openings"):
        synth.score(case[1], .08, case[2][:1])
    for row in report["rows"]:
        path = tmp_path/row["image"]
        params = json.loads(path.with_suffix(".json").read_text())["parameters"]
        image, _ = synth.degrade(case[1], params["severity"], params["seed"], **params["controls"])
        np.testing.assert_array_equal(cv2.imread(str(path), 0), image)
    truth = json.loads((tmp_path/clean["cad"]).read_text())
    np.testing.assert_array_equal(truth["outer"], case[2][0])
    np.testing.assert_array_equal(truth["holes"][0], case[2][1])

