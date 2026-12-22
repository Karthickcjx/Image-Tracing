# Optional Deep Vectorization trial

In Guided, open Trace → Advanced → Deep Vectorization · trial export. Choose curve or line and a new .3dm or .svg filename. This exports separate editable open predictions, without replacing the current trace. It needs a calibrated scale or the explicit unscaled option. It never writes over an existing trial output. No drawing is uploaded.

The trial uses an external Python worker. The button is available only in a checkout with the worker, local CPU environment, upstream source and both checkpoints. Copying the app folder alone keeps the normal modes but does not transfer the model. Keep the trial executable under dist/<edition>/Filigree and retain these local files.

- tools/deep_predict.py
- build/deep-vectorization/cpu/Scripts/python.exe
- build/deep-vectorization/upstream from the [official repository](https://github.com/Vahe1994/Deep-Vectorization-of-Technical-Drawings/tree/0e7db1c34f24564939c8fb0cac4a2ed2d9b9a17f)
- build/deep-vectorization/curve.weights and line.weights from the [official curve](https://disk.yandex.ru/d/yOZzCSrd-QSACA) and [line](https://disk.yandex.ru/d/FKJuMvNJuy-K9g) links. SHA-256 digests are pinned in the worker.

## Compatibility and scope

Tested on Windows with Python 3.12, torch 2.10.0+cpu and torchvision 0.25.0+cpu in the separate environment. Only PyTorch, torchvision and their dependencies were installed from the official CPU index and PyPI. The app environment and its ONNX Runtime installation remain separate. The official implementation documents Linux and pins torch 1.7.1, torchvision 0.8.2 and older numerical libraries. Its full pipeline also depends on Cairo, pycairo and chamferdist and calls CUDA directly. This adapter uses the upstream model definitions with strict, weights-only CPU loading. It does not run their cleaning, differentiable refinement or merging pipeline.

Prediction uses non-overlapping white-padded 64 px patches with ten outputs each. Empty patches are skipped. The worker produces coordinates, width and score. The CAD adapter discards probabilities below 0.5, nonpositive widths and endpoint distances below half a pixel, elevates quadratic curves to equivalent cubic Béziers and verifies the written geometry. No claim is made that a predicted segment is supported by the drawing. Patch seams and overlapping fragments remain. The Guided button uses an automatic foreground mask before inference.

## Same-image experiment

| Input and estimator | Open curves | Ink recall | Off ink |
|---|---:|---:|---:|
| Original grayscale, curve | 4,089 | 64.41% | 67.21% |
| Original grayscale, line | 9,293 | 76.82% | 78.57% |
| Automatic mask, curve | 2,405 | 62.83% | 42.75% |
| Automatic mask, line | 2,240 | 85.89% | 28.52% |

All four trials produced zero closed parts. The sample is the full Tikka PNG. The comparison uses one-pixel rasterized centrelines, dark ink below 128, and the same half-stroke recall radius as the component check. These are image-support measurements, not accuracy against a designer. The line model improves with masking but remains substantially less supported than the geometry mode. Prefer Components + overlaps for editable jewelry.

For saved worker predictions in build/deep-vectorization, run `python -m tools.deep_review input.png sample.3dm.report.json new-output-folder` from Filigree's project environment. The optional `--masked` flag reads curve_mask.npz and line_mask.npz. Use a new output folder for each run.

## License assessment

The upstream repository declares [MPL 2.0](https://www.mozilla.org/en-US/MPL/2.0/). Internal use is permitted. If distributing covered software outside the organization, preserve notices, provide corresponding covered source including modifications under MPL, and tell recipients how to obtain it. Separate files containing no MPL code can have other terms. See the [Mozilla FAQ](https://www.mozilla.org/en-US/MPL/2.0/FAQ/). Treat external checkpoint redistribution as unresolved because the model links do not establish separate weight terms. The executable does not bundle upstream code, the isolated environment or the weights.
