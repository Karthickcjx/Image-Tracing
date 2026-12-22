"""Compare stored CPU worker predictions to the corresponding thresholded source."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from engine.deep import measure,primitives,write_predictions,MODELS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image",type=Path)
    parser.add_argument("report",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--masked",action="store_true")
    args = parser.parse_args()
    data = json.loads(args.report.read_bytes())
    image = cv2.imread(str(args.image),0)
    args.output.mkdir(exist_ok=True,parents=True)
    results = {}
    for kind in ("curve","line"):
        archive = MODELS/(kind+("_mask.npz" if args.masked else ".npz"))
        segments = list(primitives(archive,kind,image.shape))
        distance,off = measure(segments,image)
        results[kind] = dict(open=len(segments),closed=0,off_ink_pct=off,
                             recall_pct=100*float(np.mean(distance<=data["report"]["stroke_px"]/2)))
        print(kind,results[kind],flush=True)
        for ext in (".3dm",".svg"):
            write_predictions(args.output/(kind+ext),archive,kind,image,data["report"]["pitch"],data["scale_source"],masked=args.masked)
    (args.output/"comparison.json").write_text(json.dumps(results,indent=2))


if __name__=="__main__":
    main()
