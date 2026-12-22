"""Isolated CPU worker for the official Deep Vectorization patch estimators."""
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image


HASHES = {
    "curve":"bac97280f52fa049e9f7f6a03dbc6921f2e67709b505a7139a7768f88038dc26",
    "line":"c92f62f1d6582efe9f51df8d991d6a561a424a46051be2f1b54d9fd326b9363e",
}


def load(root,kind):
    import torch
    weights = root/(kind+".weights")
    with weights.open("rb") as file:
        if hashlib.file_digest(file,"sha256").hexdigest()!=HASHES[kind]:
            raise ValueError("Checkpoint hash does not match the official download.")
    upstream = root/"upstream"
    sys.path.insert(0,str(upstream.resolve()))
    from vectorization import load_model
    size = 8 if kind=="curve" else 6
    spec, = [p for p in (upstream/"vectorization/models/specs").glob("*.json")
             if json.loads(p.read_text())["output"]["out_features"]==size]
    model = load_model(str(spec))
    # Legacy optimizer statistics include NumPy scalars. Permit only the
    # scalar constructors needed for these two hash-checked checkpoints.
    allowed = [(np._core.multiarray.scalar,"numpy.core.multiarray.scalar"),np.dtype,
               type(np.dtype("float64")),type(np.dtype("float32")),type(np.dtype("int64"))]
    with torch.serialization.safe_globals(allowed):
        checkpoint = torch.load(weights,map_location="cpu",weights_only=True)
    state = {k.replace("hidden.transformer","hidden.decoder.transformer"):v
             for k,v in checkpoint["model_state_dict"].items()}
    model.load_state_dict(state,strict=True)
    return model.eval()


def predict(model,image):
    import torch
    # Non-overlapping 64 px patches with white padding on the outer edges.
    h,w = image.shape
    padded = np.pad(image,((0,-h%64),(0,-w%64)),constant_values=255)
    y,x = np.mgrid[1:65,1:65].astype("float32")/64
    patches = []
    origins = []
    for j in range(0,h,64):
        for i in range(0,w,64):
            ink = 1-padded[j:j+64,i:i+64].astype("float32")/255
            if ink.max()==0:
                continue
            mask = ink>0
            patches.append(np.stack([ink,x*mask,y*mask]))
            origins.append((i,j))
    if not patches:
        raise ValueError("No foreground")
    with torch.inference_mode():
        out = [model(torch.from_numpy(np.stack(patches[i:i+16])),10).numpy()
               for i in range(0,len(patches),16)]
    vectors = np.concatenate(out)
    if not np.isfinite(vectors).all():
        raise ValueError("Non-finite model output")
    vectors[:,:,:-1] *= 64
    return np.array(origins),vectors


if __name__=="__main__":
    import torch
    root,kind,path,dest = sys.argv[1:]
    torch.set_num_threads(min(4,torch.get_num_threads()))
    model = load(Path(root),kind)
    print("Loaded",kind,torch.__version__,flush=True)
    image = np.asarray(Image.open(path).convert("L"))
    origins,vectors = predict(model,image)
    np.savez(dest,origins=origins,vectors=vectors,shape=image.shape)
    print(kind,len(origins),"patches",np.count_nonzero(vectors[:,:,-1]>=.5),"predictions")
