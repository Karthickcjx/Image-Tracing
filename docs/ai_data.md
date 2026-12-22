# Local Parts labels and experimental face classifier

## Use in Filigree

Open an image or saved project, then choose **Parts**. Rules work immediately. **Load AI preview (synthetic)** opens a local file chooser. The experimental file generated here is `build/ai/face-preview.xml`. The app validates its length and SHA-256 against the packaged [registry](../models/registry.yaml) before OpenCV reads a private temporary copy. The registry uses JSON syntax, a YAML subset. The weights stay outside the executable. **Turn off AI preview** restores the rules. A missing file or hash mismatch leaves the rules active.

An AI row shows the two highest scores. Hover to see the version, estimated part probability and the three largest changes in the winning probability when one descriptor is replaced by its training median. Scores are calibrated on synthetic drawings. The existing percentage next to the normal type is the rule score. A margin below 0.15 prompts review and places unresolved exports on the “needs type” layer. **Relabel** overrides the suggestion. **Mark as space** records an explicit negative and retains the geometry. Use **Delete** separately to remove geometry. The classifier receives numeric descriptors only. Geometry always comes from the graph or user edits.

## Local storage and supervision

For an opened raster, the containing folder acts as the project directory until a project is saved. After saving, newly opened Parts sessions use the directory of the .jewel file. Sample sessions without a file have no persistent log. Corrections are appended under `.filigree/<image_sha256>/corrections.jsonl` and excluded from Git. Each action contains a session ID, timestamp in UTC, SHA-256 of decoded image shape and pixels, selected IDs, action value, visible AI alternatives, before rows and affected geometry hashes. Undo and redo are append-only events replayed within a session. Logging failures abort the edit.

Each dataset line contains the following fields.

| Field | Meaning |
|---|---|
| drawing_id, image_sha256, face_id, geometry_sha256 | Drawing split key, canonical decoded image digest, graph face ID and boundary digest |
| descriptors | Area, axis ratio, convexity, solidity, angular extrema and tip statistics, ellipse residual, symmetry, relative size, axis distance, nesting and neighbouring rule types |
| gray, mask | Base64 PNG channels, 64 × 64 each, aspect-preserving crop with a four-pixel margin on the longer axis. The binary mask is generated from the measured loop. |
| labels | is_part, type, group_id and z_order. Null means unknown. |
| label_source | hand_traced, editor_correction, synthetic or rule_default |
| annotator, timestamp | Local annotator or generator, and UTC time. Synthetic rows use a null timestamp for reproducibility. |
| rule | Pre-edit type used for comparison |

Relabel supplies a positive and a type. Mark as space supplies a negative. Reordering supplies a depth observation. Split, merge, delete, completion decisions and redraw are logged without assuming a semantic type or a grouping label. Rule defaults cannot serve as truth. Corrections do not establish physical accuracy. The source image and correction log stay local.

## Reproduce

Run from the repository root in the existing Python environment.

```powershell
.venv/Scripts/python -m tools.ai_data --synthetic 36 --out build/ai
.venv/Scripts/python -m tools.ai_eval --folder build/ai
```

The builder accepts `--project <directory>` and `--pairs <manifest.json>`. Keep new studies in a separate output folder. A manifest is an array of records like this one.

```json
[{"png":"drawing.png","model":"trace.3dm","annotator":"designer","timestamp":"2026-12-21T00:00:00Z","layers":["bead","petal"]}]
```

Use the exact source PNG and its full-frame named picture plane. Each physical part should have one closed planar Rhino curve. Optional fields include labels (CSV path with part_id,type), roi (polygon of pixel pairs), pairs (three or four Rhino x,y mm and PNG u,v px controls), and behind (back and front object IDs). The existing registration harness checks independent residuals, rejects cross-version references and supplies registered polygons. The importer rematches Designer faces by one-to-one IoU ≥0.50. Only identified matches supply supervision. Ambiguous or unmatched faces need manual review. The earlier South Trousseau reference stays excluded. The supplied screenshot guides the appearance of overlapping curves.

## Evaluation and limitations

The [dataset inventory](ai_dataset.json) contains 36 synthetic drawings and 360 matched faces. There are **zero eligible real hand-traced faces and zero real editor corrections**. All types fall below 20 real examples. Synthetic counts are bead 108, band 72, petal 72, teardrop 36, scroll 36 and space 36. Each composition includes a synthetic rim and a known void. The largest represented class has three times as many instances as the smallest. Six types have no examples. Known stone, stone seat, cap, pearl and wire rule labels stay on the rule path. Unknown “other” faces can receive experimental suggestions.

Drawing-level training, calibration and testing use 21, 7 and 8 drawings. A seeded 96-tree CPU forest uses a maximum depth of eight and minimum sample count of three. Temperature 0.6 minimizes validation log loss on a fixed grid. The two rows below compare the raw classifier and rule predictions before UI overrides. Rule predictions treat all candidate loops as parts. The rule path emits a single label.

| Synthetic holdout, 80 candidates | Rules | Forest |
|---|---:|---:|
| Correct category including space | 44/80 | 78/80 |
| Top two | unavailable | 80/80 |
| Correct type among true parts | 44/72 | 71/72 |
| Part versus space | 72/80 | 79/80 |

The drawing-bootstrap top-one difference was +42.5 percentage points (95% interval +40.0 to +46.25, 2,000 resamples). The model confused one bead with a petal and one space with a band. These synthetic splits share shape templates. The [evaluation JSON](ai_evaluation.json) contains split IDs, both confusion matrices, per-class precision, recall and reliability bins. With at least two eligible real drawings, the evaluator runs leave-one-drawing-out experiments with synthetic calibration. Real adoption remains blocked. This preview stays inactive by default.

| Reliability bin | Count | Mean confidence | Observed correctness |
|---|---:|---:|---:|
| 30–40% | 1 | 34.9% | 100% |
| 40–50% | 2 | 45.2% | 50% |
| 50–60% | 3 | 53.3% | 66.7% |
| 70–80% | 3 | 76.8% | 100% |
| 80–90% | 2 | 87.3% | 100% |
| 90–100% | 69 | 99.1% | 100% |

On the Tikka, 123 of 154 faces received previews. Of those, 43 had low margins. The full preview loaded and refreshed in about 0.94 seconds on this machine. The first unguarded trial called the central stone a teardrop, motivating the unsupported-class guard. These observations describe model behaviour only. No same-image hand trace or physical measurement supports an accuracy estimate. The local 615,933-byte XML was generated from project synthetic controls. OpenCV uses Apache-2.0. No external model weights were used.


## Phases 2–5 / StudioAI

Open an image, select Parts and use the **AI and selection** tab. Choose **Model versions → Base synthetic forest** to reconstruct and verify the registered base model locally, or use **Load AI preview** with its XML. The **Base rules** version turns off the classifier. The default review order weights uncertainty by part area and neighbour count. The filter offers AI-labelled, low-margin and user-corrected items. The layer threshold defaults to 0.80. With the preview enabled, unconfirmed high-scoring type proposals can assign export layers. Lower probabilities or margins below .15 go to **needs type**. A space prediction never removes a face. **Accept AI type** records the top suggestion. **Relabel** overrides it. Earlier Phase 1 instructions about the margin alone describe the earlier build.

### Component groups

**Suggest groups** fits a small seeded synthetic logistic model locally on demand unless a selected version includes a verified pair model. Features are shared perimeter, adjacency, area ratio, containment, reflection, repetition, separation and type counts. Pair scores ≥.93 form complete-link groups. All within-group pairs must pass. Purple halos are proposals. Choose a suggestion or Ctrl-select two or more faces and use **Accept group** or **Reject group**. Group membership assigns a shared export layer and retains the individual curves. A group layer takes priority over auto-layering. Group decisions are replayed with undo and redo. Project corrections are training evidence and the current Parts session holds the edited geometry.

The training generator uses 30 synthetic bead layouts. Ten additional layouts produced 120 candidate pairs, 83 suggestions, 80 true positives and 3 false positives (96.39% pair precision, 100% recall). This narrow control tests pair decisions before clustering. Eight proposals on the Tikka are self-referenced and await manual review. There are zero matched hand-traced group labels.

### MobileSAM

Enable **SAM select**, left-click inside a component, Shift-click for another positive point or right-click to exclude an area. A fresh click starts a new selection. **Undo prompt** restores the last selection. Dragging a rectangle supplies a centre point and two negative corner points and clips the mask to that rectangle. This approximates box prompting with the point-only decoder. If selection misses, turn off SAM, select the outline and use **Split** or **Redraw** in Edit.

Both model files are SHA-256 verified against the [registry](../models/registry.yaml) before CPU inference. The app loads them lazily. The per-image embedding cache lives under `~/.filigree/cache` and includes the decoded source hash and model revision in its name. Only face IDs reach selection. The gate requires at least 55% of a rasterized face to lie in the predicted mask. Click mode takes the highest coverage satisfying prompt membership and breaks ties by intersection pixels. Box mode can return several existing faces. No mask geometry enters the CAD writer.

| Reference | First click | Two nearby positive points | Initial setup | Median / max click |
|---|---:|---:|---:|---:|
| Synthetic circles, one drawing | 12/12 | 12/12 | 1.08 s | 33 / 40 ms |
| Tikka graph IDs, one drawing | 17/20 | 17/20 | 1.05 s | 41 / 51 ms |
| Same-image manual trace | unavailable | unavailable | — | — |

Tikka IDs 73, 89 and 153 selected 54, 82 and 54 respectively on both attempts. Overlapping candidate interiors can satisfy the same prompt. These probes use graph representative points. No real one-click accuracy claim follows. The [raw trials](assist_study.json) were generated by `python -m tools.assist_study`. Later runs may use cached embeddings.

The Windows build includes [Comet3D MobileSAM ONNX](https://huggingface.co/comet3d/mobile-sam-onnx) at the revision recorded in the registry, Apache-2.0, 44,445,414 bytes total. CPU ONNX Runtime 1.23.2 is MIT licensed. Runtime files are local and startup does not download them. Rebuilding with SAM requires the two registered ONNX files and Apache licence in `build/ai/sam`. Build with `./build.ps1 -Edition StudioAI`. If weights are absent, normal Parts and export remain available.

### Local training and rollback

Open a drawing from the project directory and click **Retrain locally**. Training runs in a child process. **Cancel training** stops it. **Model versions** selects a previously trained version, the original forest or the base rules. The active selection and immutable candidate versions live under `~/.filigree/models`. The classifier and grouping models use separate files with their own digests and the run records its training hash, versions and metrics. Manual selection of an inactive version is an explicit experimental override.

The base data is descriptor-only. Face training uses the same 21/7/8 synthetic drawing partition. Project drawings whose first eight SHA-256 hex digits modulo five are zero are held out consistently across runs. Validation and test image hashes from the synthetic split are excluded from additional training. Auto-adoption requires at least three held-out labelled project drawings, improved top-one versus the active forest, a positive lower drawing-bootstrap bound versus the rules, no measured type recall loss above two percentage points, and no synthetic top-one loss. Project evaluation only covers labelled corrections. The pair model uses labelled acceptance and rejection events and has a separate synthetic report. The adoption gate evaluates the face classifier. Group suggestions always require manual acceptance.

The [correction trial](assist_retrain.json) used one synthetic ring drawing, one relabel and one grouping decision. Synthetic held-out category performance moved from 78/80 to 79/80. Zero held-out project drawings qualified, so the version remained inactive. No real corrections or physical measurements backed this experiment.

### Runtime checks

The [offline workflow test](assist_offline.json) ran startup, face inference, SAM selection, edits, retraining, version loading, rollback and three CAD writers with Python DNS and socket connection calls blocked. It recorded zero attempts through those hooks. Windows working set measured 233 MiB at startup, 237 MiB after forest activation and 634 MiB after SAM. Startup took 2.14 s and first AI-ready state took 3.55 s including creation of the sample drawing and initial selection. These are single-run measurements. The hooks do not inspect native network traffic. Geometry buffers were identical by object ID. Layer grouping can change record order and metadata.
