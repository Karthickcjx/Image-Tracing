import numpy as np
import pytest

from engine.components import trace_components
from engine.ink import pending
from engine.part_edit import History
from engine.parts import curve
from engine.strokes import resolve, sample_loop
from test_ink import drawing


def with_hidden_band():
    data = trace_components(drawing(),.03)
    edges = data.report["edges_fitted"]
    band = data.parts[1]
    # Keep both sides of the repaired junction in an alternate completion,
    # replacing the far perimeter of the right-hand panel with a hidden arc.
    perimeter,*shared = band.visible_outline["edge_ids"]
    seq = resolve(edges,[perimeter])
    a,b = seq[0]["points"][0],seq[-1]["points"][-1]
    hidden = dict(type="spline",points=[a,[7.,2.],[7.,7.],b])
    idx = len(edges)+1
    edges.append(dict(id=idx,owners=[band.id],segments=[hidden],inferred=True))
    ids = shared+[idx]
    band.outline = dict(curve(sample_loop(resolve(edges,ids))),edge_ids=ids,
                        component_fit="arc",review_only=True,front_ids=[1])
    band.completed = True
    band.inferred = [a,b]
    return data


@pytest.mark.parametrize("decision",["accept","reject"])
def test_hidden_and_ink_decisions_commute(decision):
    data = with_hidden_band()
    results = []
    for actions in [[(decision,2),("repair ink",3)],[("repair ink",3),(decision,2)]]:
        h = History(data)
        for action,key in actions:
            h.edit(action,[key])
        band = h.result.parts[1]
        assert band.visible_outline!=data.parts[1].visible_outline
        for loop in (band.visible_outline,band.displayed):
            seq = resolve(h.result.report["edges_fitted"],loop["edge_ids"])
            assert np.array_equal(sample_loop(seq),loop["points"])
        if decision=="accept":
            assert band.displayed!=band.visible_outline
            assert band.completed_ranges and band.displayed["front_ids"]==[1]
            assert band.z_order<h.result.parts[0].z_order
        else:
            assert band.displayed==band.visible_outline and not band.completed_ranges
        results.append(h.result.parts)
        h.restore()
        h.restore()
        assert pending(h.result,3) and h.result.parts[1].suggestion
    assert results[0]==results[1]


def test_deleted_ink_owner_cannot_be_repaired():
    h = History(with_hidden_band())
    h.edit("delete",[2])
    before = h.result
    with pytest.raises(ValueError):
        h.edit("repair ink",[3])
    assert h.result is before
