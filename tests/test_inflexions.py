import numpy as np
from engine.parts import Part,curve
from engine.shared_border import constrain
from engine.smooth import trace_border,variation
from tools.rhino_style import flips
from tools.smooth import synthetic


def test_cyclic_reversals_and_noise_floor():
    assert flips(np.array([1.,-.01,.3,-1]),.02).tolist()==[0,3]
    assert not len(flips(np.zeros(8),.02))
    wave = [dict(type="spline",points=[[0,0],[5,.1],[10,-.1],[15,0]]),
            dict(type="line",points=[[15,0],[0,0]])]
    assert variation(wave,.4)[0]<=variation(wave,.001)[0]


def test_bounded_midpoint_and_rejection():
    original = {1:np.array([[0.,0],[20,0],[20,20],[0,20]]),
                2:np.array([[20.,0],[40,0],[40,20],[20,20]])}
    for delta in (.5,2):
        parts = []
        for i,q in original.items():
            loop = curve((q+[(-delta if i==1 else delta),0])*.03)
            parts.append(Part(i,loop,loop))
        report = {"stroke_px":8}
        constrain(parts,original,.03,1.5,.045,report)
        if delta==2:
            assert report["unsnapped"] and not report["shared_adjustments"]
            assert all("SHARED" in p.review for p in parts)
        else:
            assert len(report["shared_adjustments"])==2
            assert all(np.isclose(r["offset_change_mm"]["maximum"],.015) for r in report["shared_adjustments"])
            assert all(x==20 for x,y in report["shared_seams"][0]["mean_points_px"])


def test_default_independent_and_explicit_snap():
    result = trace_border(synthetic(),.03)
    assert not result.report["snap_requested"]
    assert "shared_adjustments" not in result.report
    assert result.report["tolerances"]["noise_px"]>0
    snapped = trace_border(synthetic(),.03,snap=True)
    assert snapped.report["snap_requested"]
    assert snapped.report["shared_adjustments"]
    assert all(a["offset_change_mm"]["maximum"]<=.045 for a in snapped.report["shared_adjustments"])

