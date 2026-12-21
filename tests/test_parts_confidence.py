import json
from pathlib import Path

from engine import confidence
from engine.parts import segment
from tools.calibrate_parts import evaluate,fit
from tools.synth_parts import compose


def test_production_scores_and_geometry():
    image = compose(6)[0]
    legacy = segment(image,.01,calibrated=False)
    reviewed = segment(image,.01)
    assert [p.outline for p in legacy.parts]==[p.outline for p in reviewed.parts]
    assert any("COMPLETED" in p.review for p in reviewed.parts)
    for old,p in zip(legacy.parts,reviewed.parts):
        assert p.rule_score==old.confidence
        assert 0<=p.confidence<=1 and set(p.review)<=set(confidence.EVENTS)|{"COMPLETED"}


def test_split_and_provenance():
    data = json.loads(Path("docs/parts_confidence.json").read_text())
    rows = data["rows"]
    assert len({r["piece"] for r in rows})==109
    assert not any(r["source"]=="prior_holdout" and r["fold"]!="test" for r in rows)
    assert evaluate([r for r in rows if r["fold"]=="test"])==data["summary"]["test"]["after"]
    assert data["tikka"]["recall"] is None
    raw = [{k:v for k,v in r.items() if k not in ("risk","review")} for r in rows]
    assert fit(raw)["training_hash"]==confidence.model()["training_hash"]


def test_tied_auroc_and_missing_class():
    rows = [dict(rule=.7,wrong=v) for v in (True,False)]
    assert evaluate(rows,True)["auroc"]==.5
    assert evaluate(rows[1:],True)["auroc"] is None
