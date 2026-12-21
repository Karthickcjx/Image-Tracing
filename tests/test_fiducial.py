"""Independent calibration and sampling checks on known planar cameras."""
import json

import cv2
import numpy as np
import pytest

from engine import fiducial as fid
from tools.target_study import photograph, rig, scene, verify, views


@pytest.fixture(scope="module")
def profile() -> dict:
    return fid.calibrate(views(rig()))


def test_independent_scale(profile: dict) -> None:
    checks = verify(rig(),profile)
    assert len(checks)==9
    assert max(r["heldout_max_pct"] for r in checks)<.1
    assert max(abs(r["error_pct"]) for r in checks)<.1
    assert profile["check_rms_px"]<.2
    assert profile["check_rms_mm"]<.01
    assert abs(profile["distortion"][0]+.32)<.02


@pytest.mark.parametrize("tilt,roll,radial,z",[(0,0,0,1.1),(0,6,0,1),(8,0,0,1),
                                                (0,0,-.32,1),(7,4,-.32,1.04)])
def test_camera_modes(tilt,roll,radial,z) -> None:
    cam = rig(radial=radial)
    frame = photograph(fid.target(64),cam,tilt,roll,z=z)
    image,t = fid.rectify(frame,cam)
    assert t.plane["check_rms_mm"]<.01
    assert image.shape==(480,480)
    assert abs(t.plane["input_pitch"]/(.04*z/np.sqrt(np.cos(np.deg2rad(tilt))))-1)<.001


def test_independent_noise_and_occlusion() -> None:
    frame = fid.target(64)
    frame[:200,:300]=255
    _,t = fid.rectify(frame,rig(radial=0))
    assert t.plane["check_count"]>=6
    world,px,check = fid.detect(frame)
    noisy = px.copy()
    noisy[check] += np.random.default_rng(98).normal(0,.12,px[check].shape)
    result = fid.estimate(world,noisy,check,rig(radial=0))
    assert result["homography"]==t.plane["homography"]
    assert result["check_rms_mm"]>t.plane["check_rms_mm"]
    noisy[check] += 3
    with pytest.raises(ValueError,match="Independent"):
        fid.estimate(world,noisy,check,rig(radial=0))
    with pytest.raises(ValueError,match="Too few"):
        fid.rectify(np.full_like(frame,255),rig())


def test_preserve_edge_and_repeat(profile: dict) -> None:
    """Linear half-height interpolation on a resolved edge across pixel phases."""
    errors = []
    for phase in np.arange(8)/8:
        x = np.arange(512)-218-phase
        step = np.tile(np.clip(np.rint(128+50*x),28,228),(512,1)).astype("uint8")
        photo = photograph(scene(step),rig(),8)
        result,t = fid.rectify(photo,profile)
        signal = result[236:276].mean(axis=0)
        errors.append(np.interp(128,signal[198:208],np.arange(198,208))-202-phase)
    assert max(abs(np.array(errors)))<.05, errors
    duplicate,u = fid.rectify(photo,profile)
    np.testing.assert_array_equal(duplicate,result)
    assert json.dumps(u.plane)==json.dumps(t.plane)


def test_insufficient_views() -> None:
    with pytest.raises(ValueError,match="15 different"):
        fid.calibrate([fid.target(64,False)])

def test_offline_camera_panel(profile: dict, tmp_path, monkeypatch) -> None:
    """Verify both recovery paths, project persistence and the CAD sidecar."""
    from app import QApplication, Studio, QFileDialog, QInputDialog
    qt = QApplication.instance() or QApplication([])
    window = Studio()
    errors = []
    monkeypatch.setattr(window,"warn",errors.append)
    def finish():
        assert window.job.wait(30000)
        qt.processEvents()
        assert not window.busy and window.result and not errors
    finish()
    lens = tmp_path/"lens.json"
    lens.write_text(json.dumps(profile))
    monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(lens),""))
    monkeypatch.setattr(QInputDialog,"getDouble",lambda *a:(.04,True))
    window.install(np.full((1024,1024,3),255,np.uint8),"Blank")
    window.camera_photo()
    assert errors and not window.scale and window.view.mode=="Scale"
    errors.clear()
    window.reset_scale(.04,"Two points")
    assert fid.MANUAL in window.calibration.text()
    gray = np.full((512,512),230,np.uint8)
    cv2.circle(gray,(256,256),45,35,-1)
    photo = photograph(scene(gray),rig(),5)
    window.install(cv2.cvtColor(photo,cv2.COLOR_GRAY2RGB),"Target")
    window.camera_photo()
    assert window.plane and window.scale==.04
    window.fit_mode.setCurrentText("Advanced")
    window.split_budget.setChecked(True)
    window.run_trace()
    finish()
    assert window.result["budget"]["calibration_mm"]>0
    path = tmp_path/"test.jewel"
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a:(str(path),""))
    window.save()
    assert not errors and path.exists(), errors
    monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(path),""))
    window.open_file()
    path = tmp_path/"test.svg"
    window.write()
    assert not errors
    report = json.loads((tmp_path/"test.svg.report.json").read_text())
    assert report["budget"]["fit_mm"]==window.params["tolerance"]
    assert window.split_budget.isChecked()
    assert report["target_transform"]==window.plane
    assert report["calibration_residual_mm"]<.02
    window.close()
