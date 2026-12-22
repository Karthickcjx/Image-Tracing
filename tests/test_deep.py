import numpy as np
import pytest

from engine.deep import primitives,write_predictions


@pytest.mark.parametrize("kind",["curve","line"])
def test_patch_coordinates_and_export(tmp_path,kind):
    path = tmp_path/"trial.npz"
    rows = np.zeros((1,10,8 if kind=="curve" else 6))
    rows[0,0] = [1,2,3,6,7,2,1,.9] if kind=="curve" else [1,2,7,2,1,.9]
    shape = (128,128)
    np.savez(path,origins=[[64,0]],vectors=rows,shape=shape)
    seg, = primitives(path,kind,shape)
    p = seg["points"]
    np.testing.assert_allclose(p[[0,-1]],[[65,2],[71,2]])
    if kind=="curve":
        np.testing.assert_allclose(np.array([1,3,3,1])@p/8,[67.5,4])
    for ext in ("svg","3dm"):
        args = (tmp_path/("trial."+ext),path,kind,np.zeros(shape),.02,dict(method="Synthetic",mm_per_px=.02))
        assert write_predictions(*args).is_file()
        with pytest.raises(ValueError,match="new filename"):
            write_predictions(*args)
    with pytest.raises(ValueError,match="Unexpected"):
        list(primitives(path,kind,(127,128)))
