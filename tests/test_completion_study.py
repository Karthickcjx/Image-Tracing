import json
from pathlib import Path
import numpy as np
from engine.parts import segment
from engine.part_edit import History
from engine.part_export import records
from tools.synth_parts import compose,occlusion


def test_level_coverage_and_policy():
    data = json.loads(Path("docs/completion_study.json").read_text())
    assert len(data["rows"])==288
    assert all(abs(r["area_hidden_pct"]-r["level"])<1e-6 for r in data["rows"])
    assert all(v["n"]>=40 for v in data["groups"]["level"].values())
    assert len(data["groups"]["corner"])==2 and not any(data["policy_pct"].values())
    for r in data["rows"]:
        assert r["accepted"]==("g1" in r)==("chord" in r)
    assert np.array_equal(occlusion(60,4)[0],occlusion(60,4)[0])


def test_suggestions_excluded_until_accepted():
    h = History(segment(compose(6)[0],.01))
    p = next(p for p in h.result.parts if p.completed)
    def exported():
        return next(r for r in records(h.result,6) if r[-1]["id"]==p.id)
    assert p.suggestion and np.array_equal(exported()[2],p.visible_outline["points"])
    assert exported()[-1]["suggestion_excluded"]
    h.edit("accept",[p.id])
    assert np.array_equal(exported()[2],p.outline["points"]) and exported()[-1]["completed"]
    h.restore()
    assert exported()[-1]["suggestion_excluded"]
