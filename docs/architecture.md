# Jewellery Image-to-CAD Tracer: Detailed Architecture

A **local-first desktop application** that converts photos, scans, and sketches of jewellery into clean, dimensionally accurate CAD geometry (DXF, SVG, 3DM). It has its own tracing engine, geometry pipeline, and user interface. All AI runs **on the user's machine**: no cloud inference, no uploads, no telemetry.

**Two non-negotiables drive every decision in this document:**

1. **Everything runs locally.** Models, geometry, storage, and UI all work fully offline.
2. **Accuracy beats speed.** Every stage carries a measurable error budget, and the software reports its own uncertainty instead of hiding it.

---

## Table of Contents

1. Design Principles
2. Accuracy Strategy and Error Budget
3. System Overview
4. Application Shell and Process Model
5. Layer 1: Capture and Calibration
6. Layer 2: Preprocessing
7. Layer 3: Local AI Perception
8. Layer 4: Subpixel Boundary Refinement
9. Layer 5: Geometry Pipeline
10. Layer 6: Uncertainty and Verification
11. Layer 7: Export
12. Layer 8: User Interface
13. Data Model and Project Format
14. Local AI Runtime and Hardware Tiers
15. Packaging and Offline Guarantees
16. Testing and Accuracy Validation
17. Repository Layout
18. Build Roadmap
19. Risks and Open Decisions

---

## 1. Design Principles

1. **AI perceives, geometry decides.** Models propose regions and edges. Deterministic, auditable code produces the final curves. A model never writes a coordinate that reaches the export file directly.
2. **Millimetres from the first step.** Every image is calibrated to physical scale before any tracing. Pixels never appear in exported geometry.
3. **Coarse by AI, fine by signal processing.** A neural mask is accurate to a few pixels at best. The final boundary is refined against the actual image gradient at subpixel precision.
4. **Every number has an uncertainty.** Each curve point carries a confidence value. Low-confidence regions are flagged for human review.
5. **Verifiable against reality.** The user can enter known dimensions (ring inner diameter, band width) and the software checks the traced result against them.
6. **Pure, cacheable stages.** Each stage maps typed input artifacts to typed output artifacts. Re-running with the same inputs and parameters gives identical results (fixed seeds, pinned model weights).
7. **Human in the loop.** The editor is as important as the engine. Corrections are first-class and non-destructive.
8. **No hidden network access.** The application makes zero outbound connections. This is enforced and testable (see section 15).

---

## 2. Accuracy Strategy and Error Budget

Accuracy is built up by controlling error sources in the order they occur.

### 2.1 Error sources and mitigations

| # | Error source | Typical magnitude | Mitigation |
|---|---|---|---|
| 1 | Lens distortion | 0.5-3% at image edges | Per-camera calibration (checkerboard / ChArUco); undistort before anything else |
| 2 | Perspective | Can exceed 5% | Homography from fiducial markers on a calibration sheet; or use a flatbed scanner |
| 3 | Scale error | Depends on reference | Two-point or marker-based px→mm with residual check; known-dimension cross-check |
| 4 | Pixel quantization | 1 px = (field of view / image width) | Require minimum resolution; report mm-per-pixel and warn when too coarse |
| 5 | Segmentation boundary error | 1-5 px for neural masks | Subpixel refinement against image gradient (Layer 4) |
| 6 | Reflections, shadows, glare | Variable, can be large | Capture guidance, multi-exposure option, shadow-aware segmentation, uncertainty flagging |
| 7 | Curve fitting error | Chosen by user tolerance | Orthogonal-distance fitting with hard tolerance bound |
| 8 | Topology errors | Binary (broken or not) | Topology validation; fail loudly rather than export broken loops |
| 9 | Export/unit errors | Rare but costly | Round-trip tests; re-import and compare after export |

### 2.2 Error budget example

For a piece captured at ~100 pixels per mm (a 40 mm field of view across a 4000 px image):

| Stage | Budget (mm) |
|---|---|
| Pixel quantization | 0.01 |
| Calibration residual | 0.01 |
| Boundary localization (after subpixel refinement) | 0.01-0.02 |
| Curve fitting tolerance (user-set) | 0.02 |
| **Total worst case (root-sum-square)** | **about 0.03-0.04 mm** |

These numbers are targets to validate against your benchmark, not guarantees. Real results depend on capture quality. A flatbed scanner or a fixed copy stand with a calibration sheet will get much closer to these numbers than a handheld phone photo.

### 2.3 Capture recommendations the software enforces

- **Best:** flatbed scanner at 600-1200 dpi (scale is intrinsically accurate, no perspective, no lens distortion).
- **Good:** camera on a fixed copy stand, perpendicular to a ChArUco calibration sheet, diffuse lighting, piece lying flat.
- **Acceptable with warnings:** handheld phone photo with a printed calibration sheet in frame.
- The capture-quality check (section 5.3) scores each image and tells the user what is limiting accuracy.

---

## 3. System Overview

```
┌─────────────────────────────────────────────────────────────────────┐
│  UI LAYER  (Tauri shell + React/TypeScript)                         │
│  Canvas viewer · Click-to-segment · Curve editor · Deviation heatmap│
└──────────────────────────────┬──────────────────────────────────────┘
                               │  local IPC (localhost, loopback only)
┌──────────────────────────────▼──────────────────────────────────────┐
│  ENGINE SERVICE  (Python, runs as a bundled local sidecar process)  │
│                                                                     │
│  ┌───────────┐  ┌────────────┐  ┌────────────┐  ┌────────────────┐  │
│  │ 1 Capture │→ │ 2 Preproc  │→ │ 3 AI Per-  │→ │ 4 Subpixel     │  │
│  │ & Calib   │  │ undistort, │  │ ception    │  │ Refinement     │  │
│  │           │  │ rectify    │  │ (local)    │  │                │  │
│  └───────────┘  └────────────┘  └────────────┘  └───────┬────────┘  │
│                                                         │           │
│  ┌───────────┐  ┌────────────┐  ┌────────────┐  ┌───────▼────────┐  │
│  │ 7 Export  │← │ 6 Verify & │← │ 5 Geometry │← │ Raw contours   │  │
│  │ DXF/SVG/  │  │ Uncertainty│  │ Pipeline   │  │ + confidence   │  │
│  │ 3DM       │  │            │  │            │  │                │  │
│  └───────────┘  └────────────┘  └────────────┘  └────────────────┘  │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
┌──────────────────────────────▼──────────────────────────────────────┐
│  LOCAL RESOURCES                                                    │
│  Project files (SQLite + content-addressed blobs) · Model weights   │
│  (bundled, hash-pinned) · Hardware accelerators (CPU/GPU/NPU)       │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 4. Application Shell and Process Model

### 4.1 Technology choices

| Concern | Choice | Reason |
|---|---|---|
| Desktop shell | **Tauri** (Rust) | Small footprint, native webview, strict permission model that makes "no network" enforceable |
| UI | React + TypeScript + canvas/WebGL (PixiJS) | Smooth rendering of large images and dense curve overlays |
| Engine | **Python 3.11+** sidecar | Best ecosystem for CV, geometry, and ML; fastest path to a correct engine |
| IPC | HTTP + WebSocket on `127.0.0.1` with a random per-launch token; or stdio JSON-RPC | Keeps UI and engine decoupled; loopback only |
| Hot paths | Rust or C++ via PyO3/pybind11, added only after profiling | Avoid premature optimization |

*Alternative:* PySide6 (Qt) gives a single-process, all-Python app. It is simpler to package but a less flexible UI. Choose it if front-end polish is lower priority than getting the engine right.

### 4.2 Processes

1. **UI process** (Tauri webview): rendering and interaction only. No heavy computation.
2. **Engine process** (Python): orchestrates pipeline stages, owns the project database.
3. **Inference workers** (Python subprocesses): one per loaded model family, so a crash or out-of-memory error in a model does not take down the engine.
4. **Job scheduler** (inside the engine): a simple priority queue. Interactive requests (click-to-segment) preempt background jobs (full re-trace).

### 4.3 Concurrency rules

- Interactive calls must return in under ~300 ms after the image embedding is cached.
- Long jobs stream progress and are cancellable.
- All stages are idempotent and keyed by input hash, so a crashed job can resume.

---

## 5. Layer 1: Capture and Calibration

### 5.1 Input types

| Type | Characteristics | Path |
|---|---|---|
| Flatbed scan | Orthographic, uniform scale | Skip perspective correction; verify dpi metadata and a ruler/known dimension |
| Calibrated photo | Perspective + lens distortion | Full undistort + homography |
| Sketch (pencil/ink) | Line art, paper texture | Sketch path (section 6.3) |
| CAD screenshot / render | Clean synthetic | Light preprocessing only |

### 5.2 Calibration methods

1. **Camera intrinsics (one-time per camera):** capture 15-25 views of a checkerboard or ChArUco board; solve with OpenCV `calibrateCamera`; store camera matrix and distortion coefficients with the reprojection RMS error. Reuse for every photo from that camera and lens.
2. **Per-image rectification:** detect ArUco/ChArUco markers on the calibration sheet printed at a known size; compute the homography to a metric plane. Report the marker reprojection residual in mm.
3. **Manual fallback:** the user clicks two points and enters their real distance. Residual cannot be computed, so the app warns about perspective.
4. **Known-dimension check (optional but recommended):** the user enters one measured dimension of the piece (for example ring inner diameter 17.3 mm). After tracing, the app compares and reports the difference.

### 5.3 Capture quality score

Computed before tracing and shown to the user:

- Resolution (mm per pixel) vs. target tolerance
- Focus/sharpness (variance of Laplacian on the piece region)
- Exposure clipping and glare fraction
- Marker detection residual
- Perspective angle estimate

Output: a score plus specific advice ("glare on the upper-right band will reduce accuracy; retake with diffuse light").

---

## 6. Layer 2: Preprocessing

### 6.1 Photo path

1. Decode, apply EXIF orientation, convert to a linear working colour space for edge analysis.
2. Undistort with stored camera intrinsics.
3. Rectify to the metric plane using the homography; resample to a fixed mm-per-pixel grid (for example 0.01 mm/px) using high-quality (Lanczos) interpolation.
4. Optional shading correction (flat-field) if a reference is available.
5. Optional super-resolution (Real-ESRGAN) **only for visual aid**, never as the data source for edge localization, because generative upscaling can invent edges. Boundary refinement always runs on the original rectified pixels.

### 6.2 Large images

Images up to ~100 MP are handled with tiled processing: tiles overlap by a margin larger than the largest filter kernel, and results are stitched without seams.

### 6.3 Sketch path

1. Normalize paper background (illumination correction), binarize adaptively.
2. Skeletonize strokes, then recover stroke centrelines (not edges) as the geometric intent.
3. Gap-closing: join endpoints within a user-set distance using direction-aware matching.
4. Detect closed loops, build the hierarchy.
5. Optional small local model for pencil-sketch cleanup (trained on the user's own data).

---

## 7. Layer 3: Local AI Perception

All models run through **ONNX Runtime** (primary) with optional PyTorch for fine-tuning. Weights ship with the app or are installed from a local file, never downloaded at runtime.

### 7.1 Model roles

| Task | Candidate open-source models | Notes |
|---|---|---|
| Interactive segmentation | Segment Anything (SAM 2 family), MobileSAM / EdgeSAM for low-end hardware | Image embedding computed once and cached; each click is cheap |
| Salient object / background removal | BiRefNet, U²-Net | Produces an initial silhouette for the whole piece |
| Edge / contour probability | DexiNed, HED-style edge networks | Gives an edge-strength map, used to guide refinement |
| Region classification | Small CNN, trained on your jewellery data | Labels regions: outer boundary, inner cutout, stone seat, engraving, background |
| Sketch cleanup (later) | Small U-Net | Optional |

*Check the current release and license of each model before locking in. Some weights are research-only.*

### 7.2 Multi-hypothesis perception

To measure uncertainty, run perception several ways and compare:

- Multiple models (for example SAM + BiRefNet) produce independent masks.
- Test-time augmentation: run the same model on flipped/rotated/rescaled copies and un-transform results.
- The **disagreement** between masks becomes a per-pixel uncertainty map. Where models agree, boundaries are trusted. Where they differ, the region is flagged.

### 7.3 Interaction model

- **Auto mode:** salient-object mask plus automatic region classification.
- **Guided mode:** the user clicks positive/negative points or draws a box; SAM returns a mask; the user accepts or refines.
- Every accepted mask is stored with its source (`auto`, `sam_click`, `user_painted`) and prompts, so results are reproducible.

### 7.4 What AI is never trusted with

- Final coordinates
- Scale or units
- Topology decisions without validation
- Filling in missing geometry (no generative inpainting of the piece)

---

## 8. Layer 4: Subpixel Boundary Refinement

This is the main accuracy lever. Neural masks give a boundary within a few pixels; this layer relocates it to where the image data says the edge actually is.

### 8.1 Method

1. **Initial contour:** extract from the AI mask with marching squares (subpixel interpolation along the mask's soft probability, not a thresholded binary).
2. **Normal sampling:** at each contour point, sample the image intensity (and the edge-probability map) along the normal within ±N pixels.
3. **Edge localization:** find the position of maximum gradient along each normal using a parametric edge model (for example fit an error-function step edge to the profile). This yields subpixel positions and a **fit quality** for each point.
4. **Regularization:** smooth the displacement field with a penalty that preserves real corners. Techniques: active contour / snake with curvature term, or a graph-based optimal-surface formulation (dynamic programming across normal profiles).
5. **Iterate** until the contour stops moving (typically 3-10 iterations).

### 8.2 Handling hard cases

| Case | Approach |
|---|---|
| Polished metal reflecting the background | Use the edge-probability map from a learned model; down-weight points whose gradient profile does not look like a clean step |
| Soft shadows next to the piece | Shadow-invariant colour features (chromaticity ratios); user-selectable edge polarity |
| Fine prongs and thin wires | Higher-resolution local re-processing around thin structures |
| Pavé stones and dense small features | Treat stone seats as separate region class; trace circles/ovals with dedicated fitting |
| Transparent or semi-transparent materials | Flag as low confidence; rely on user guidance |

### 8.3 Outputs

- `refined_contours[]`: dense, subpixel points in mm
- Per-point `edge_strength`, `fit_residual`, and `model_agreement`
- These flow forward as the uncertainty signal used by Layer 6.

---

## 9. Layer 5: Geometry Pipeline

Turns dense noisy points into minimal, smooth, manufacturable CAD curves. Pure deterministic code, fully unit-tested.

### 9.1 Stages

1. **Resampling:** uniform arc-length resampling for stable curvature estimates.
2. **Denoising:** curvature-preserving smoothing (for example Savitzky-Golay along arc length, or total-variation on curvature), with corner protection.
3. **Corner detection:** multi-scale turning-angle analysis, with thresholds that depend on local uncertainty (a weak, noisy edge needs stronger evidence to declare a corner).
4. **Segmentation of the contour:** split at corners into smooth runs.
5. **Primitive fitting per run**, trying in order and accepting the simplest one within tolerance:
   - Line (total least squares)
   - Circular arc (Taubin or geometric fit, refined with Levenberg-Marquardt)
   - Full circle / ellipse (for stone seats and round cutouts)
   - Cubic B-spline / NURBS (least squares with adaptive knot insertion until the max orthogonal distance is under tolerance)
6. **Continuity enforcement:** snap G1 (tangent) continuity at joins where the data supports it; optionally G2 (curvature) for smooth organic shapes.
7. **Symmetry detection and snapping:** detect mirror and rotational symmetry from the contour set; average paired geometry; snap only if the residual is within tolerance, and report what was snapped.
8. **Topology repair and validation:**
   - Close gaps within tolerance
   - Remove self-intersections and slivers
   - Enforce winding (outer CCW, holes CW)
   - Verify nesting (holes inside outer loops, no crossing between loops)
   - **Fail loudly** if a valid closed loop cannot be guaranteed.
9. **Tolerance verification:** compute the true bidirectional distance between the fitted curves and the refined contour (Hausdorff and mean), reported per curve.

### 9.2 Key data structures

```
Contour      { points[N] (mm), confidence[N], hierarchy_level, closed }
Segment      { type, params, start, end, max_err_mm, mean_err_mm }
Curve        { segments[], closed, layer, source_contour_id }
CurveSet     { curves[], tolerance_mm, tolerance_report, symmetry_report }
```

### 9.3 Libraries

NumPy, SciPy (optimization, B-splines), Shapely (topology validation), scikit-image, OpenCV, and `geomdl` or SciPy B-splines for NURBS. Move hot loops to Rust or C++ only after profiling shows a real bottleneck.

### 9.4 Jewellery-specific rules

- Minimum feature size warnings (for example, wall thickness under a user-set manufacturing limit).
- Optional clean-up presets: "ring band", "pendant", "earring stud" adjust default tolerances and symmetry expectations.
- Node-count minimization is a quality metric: fewer nodes with the same error means better CAD.

---

## 10. Layer 6: Uncertainty and Verification

### 10.1 Per-point uncertainty

Combined from: edge strength, subpixel fit residual, multi-model disagreement, local image quality (glare, blur), and calibration residual at that image location. Stored as a value per curve segment.

### 10.2 User-facing views

- **Confidence heatmap** overlaid on the traced curves (green = trusted, red = review).
- **Deviation view:** colour-coded distance between final curves and the refined contour.
- **Dimension checks:** user-entered known dimensions vs. traced values with the difference in mm.
- **Review queue:** the app lists the N least-confident regions and steps the user through them.

### 10.2 Automated verification checks

| Check | Pass condition |
|---|---|
| All loops closed | Yes |
| No self-intersections | Yes |
| Max deviation | Under user tolerance |
| Known-dimension match | Within a set fraction of tolerance |
| Calibration residual | Under threshold |
| Export round trip | Re-imported geometry matches within tolerance |

A trace is labelled **Verified**, **Needs review**, or **Failed**, and the export dialog shows this status.

---

## 11. Layer 7: Export

| Format | Library | Notes |
|---|---|---|
| DXF | `ezdxf` | LINE, ARC, CIRCLE, SPLINE entities; layers by region class; explicit units (mm) |
| SVG | `svgwrite` or hand-written | Path commands with arcs and cubic Béziers; mm viewBox |
| 3DM (Rhino) | `rhino3dm` | Native NURBS curves with correct unit system |
| STEP/IGES (later) | OpenCascade bindings | Optional, if CAM workflows need it |

Export rules:

- Units and scale are written explicitly; never assumed.
- Layer names follow a documented convention (`OUTER`, `INNER`, `STONE_SEAT`, `DETAIL`).
- After writing, the app re-imports the file and runs the round-trip check.
- A sidecar `report.json` (or embedded metadata) records tolerance, calibration residual, model versions, and parameters used.

---

## 12. Layer 8: User Interface

### 12.1 Main views

| View | Purpose |
|---|---|
| **Project home** | Recent projects, new project, camera calibration manager |
| **Capture check** | Quality score and advice for the loaded image |
| **Calibration** | Marker detection, manual scale, known-dimension entry |
| **Trace workspace** | Main canvas with source image, masks, curves, heatmaps |
| **Review** | Step through low-confidence regions |
| **Export** | Format, layers, status, report |

### 12.2 Trace workspace tools

- Pan/zoom to 1000%+ with pixel-accurate rendering
- Layer panel (outer, inner, stone seats, detail, source, masks, heatmap)
- Click-to-segment (positive and negative points, box)
- Mask brush and eraser
- Curve editor: move/insert/delete nodes, convert segment type (line/arc/spline), enforce tangent, set symmetry axis
- Parameter panel: tolerance, smoothing, corner sensitivity, with live re-run on the selected region only
- Measure tool (point-to-point, radius, area) reading real mm
- Undo/redo as a command stack

### 12.3 UI principles

- All displayed numbers are in mm with sensible precision (for example 0.01).
- Edits are non-destructive; the original refined contour is always recoverable.
- Re-tracing a region never silently discards user edits; conflicts are shown.

---

## 13. Data Model and Project Format

### 13.1 Storage

- **Project file:** a folder (or single zip) with an SQLite database plus content-addressed blobs (images, masks, embeddings, exports).
- **Why SQLite:** local, transactional, no server, easy to back up and inspect.

### 13.2 Core tables

```
projects        (id, name, created_at, units)
images          (id, project_id, hash, kind, width, height, camera_id)
cameras         (id, name, matrix, distortion, rms_error, calibrated_at)
calibrations    (id, image_id, method, mm_per_px, residual_mm, homography)
masks           (id, image_id, label, source, prompt_json, blob_hash)
contours        (id, image_id, level, points_blob, confidence_blob)
curve_sets      (id, project_id, version, tolerance_mm, report_json)
curves          (id, curve_set_id, type, params_json, layer, closed, confidence)
edits           (id, curve_set_id, command, payload_json, ts)
jobs            (id, project_id, stage, params_hash, model_versions, status)
corrections     (id, image_id, before_json, after_json, ts)   -- training log
```

### 13.3 Reproducibility record

Every result stores: input hashes, stage parameters, model name/version/weights hash, library versions, random seeds. Re-running reproduces the same output.

---

## 14. Local AI Runtime and Hardware Tiers

### 14.1 Runtime

- **ONNX Runtime** with execution providers selected at startup: CUDA (NVIDIA), DirectML (Windows GPUs), CoreML (Apple Silicon), OpenVINO (Intel), CPU fallback.
- Models stored as FP16 or INT8-quantized ONNX where accuracy loss has been verified on the benchmark. Keep an FP32 reference for validation.
- Model registry (`registry.yaml`): name, version, license, weights SHA-256, input/output spec, supported providers.

### 14.2 Hardware tiers

| Tier | Hardware | Models | Expected experience |
|---|---|---|---|
| **Basic** | Laptop CPU, 8-16 GB RAM | MobileSAM / EdgeSAM, small BiRefNet variant, classical edge detector | Usable; embedding takes several seconds; slower full-image passes |
| **Standard** | Mid GPU (6-8 GB VRAM) or Apple Silicon | SAM 2 small/base, BiRefNet, DexiNed | Interactive clicks, full trace in seconds to tens of seconds |
| **High** | 12 GB+ VRAM | SAM 2 large, ensembles, test-time augmentation | Best uncertainty estimates and robustness |

The app detects hardware at first launch and chooses the tier; the user can override. **Accuracy-critical steps (subpixel refinement, geometry) are CPU algorithms and give identical results on every tier.** Only the perception stage varies.

### 14.3 Memory management

- Lazy-load models; unload after idle.
- Cache SAM image embeddings on disk, keyed by image hash.
- Tiled inference for large images to bound VRAM use.

### 14.4 Local fine-tuning (later phase)

- Use the `corrections` table plus synthetic data to fine-tune a small segmentation or edge model locally (LoRA or full fine-tune of a small model).
- Fine-tuned weights are versioned and benchmarked against the base model; they are adopted only if benchmark accuracy improves.

---

## 15. Packaging and Offline Guarantees

### 15.1 Packaging

- Tauri bundles the UI; the Python engine is frozen with PyInstaller or Nuitka into a sidecar binary.
- Model weights ship in an `assets/models/` folder with SHA-256 verification at load.
- Targets: Windows, macOS, Linux installers.

### 15.2 Enforcing "no network"

- Tauri allowlist grants no network access to the webview beyond the local engine address.
- The engine binds to `127.0.0.1` only and requires a per-launch random token.
- No auto-update, analytics, crash reporting, or model downloading at runtime. Updates are installer-based.
- Model installation from local files only.
- **Test:** an integration test runs the full pipeline in a network-isolated container and asserts zero outbound connection attempts.

### 15.3 Privacy

Jewellery designs are commercially sensitive. Nothing leaves the machine; project files are plain, user-owned folders.

---

## 16. Testing and Accuracy Validation

### 16.1 Three kinds of ground truth

1. **Synthetic with exact truth (the most valuable).** Take known CAD geometry (rings, pendants, earrings), render it into synthetic "photos" with simulated perspective, lens distortion, lighting, shadows, noise, and texture, then trace the result and compare to the exact original curves. This gives true error numbers in mm.
2. **Calibrated physical pieces.** Measure real pieces with calipers or a micrometer; capture them with the full workflow; compare traced dimensions to measured ones.
3. **Hand-traced benchmark.** A set of 30+ real images with expert hand-traced outlines, covering matte gold, polished silver, stones, thin prongs, sketches, and glare.

### 16.2 Metrics

| Metric | Meaning |
|---|---|
| Max deviation (Hausdorff) | Worst-case error in mm |
| Mean deviation | Typical error in mm |
| 95th-percentile deviation | Robust worst case |
| Dimension error | Traced vs. measured known dimensions |
| Node count | Geometry compactness |
| Loop-closure rate | Percentage of loops valid and closed |
| Symmetry error | Residual after symmetry snapping |
| Confidence calibration | Do low-confidence flags actually correlate with high error? |

### 16.3 Test layers

- **Unit tests:** each geometry function (fitting, corner detection, topology).
- **Property-based tests:** for example, fitted curves never exceed tolerance; closed loops stay closed; export then import round-trips.
- **Regression gate in CI:** benchmark metrics must not worsen beyond thresholds.
- **Determinism tests:** same inputs and seeds produce bit-identical output on the same machine.
- **Cross-hardware tests:** subpixel refinement and geometry outputs match across CPU, CUDA, and CoreML runs.
- **Manual release check:** open exported DXF/3DM in Rhino at real scale and verify against calipers.

### 16.4 Calibration of the uncertainty itself

Plot predicted confidence against actual error on the synthetic set. If low-confidence regions do not actually have higher error, the uncertainty model needs retraining. Do not ship an uncertainty display that has not been validated this way.

---

## 17. Repository Layout

```
jewel-tracer/
├── apps/
│   └── desktop/               # Tauri shell + React/TS UI
├── engine/
│   ├── api/                   # Local IPC server (FastAPI or JSON-RPC)
│   ├── stages/
│   │   ├── capture/           # Quality scoring, camera calibration
│   │   ├── preprocess/        # Undistort, rectify, tiling
│   │   ├── perception/        # Model wrappers, multi-hypothesis logic
│   │   ├── refine/            # Subpixel boundary refinement
│   │   ├── geometry/          # Fitting, corners, symmetry, topology
│   │   ├── verify/            # Uncertainty, checks
│   │   └── export/            # DXF, SVG, 3DM writers
│   ├── runtime/               # ONNX session manager, hardware detection
│   ├── storage/               # SQLite, blob store, project I/O
│   └── scheduler/             # Job queue, cancellation, caching
├── assets/
│   └── models/                # Bundled weights + registry.yaml
├── tools/
│   ├── synth/                 # Synthetic-photo generator from CAD
│   ├── calibrate/             # Camera calibration CLI
│   └── bench/                 # Benchmark runner and report
├── data/
│   ├── synthetic/
│   ├── physical/              # Caliper-measured pieces
│   └── handtraced/
├── tests/
│   ├── unit/
│   ├── property/
│   ├── regression/
│   └── offline/               # Network-isolation tests
├── packaging/                 # PyInstaller/Nuitka + Tauri build configs
├── .github/workflows/
└── docs/
    └── architecture.md
```

---

## 18. Build Roadmap

| Phase | Goal | Deliverable | Accuracy gate |
|---|---|---|---|
| **0** | Foundations | Repo, CI, synthetic-image generator, first 20 benchmark pieces | Benchmark runner reports metrics |
| **1** | Calibration + classical trace | Undistort, ChArUco rectify, threshold-based tracing on flat scans, DXF export | Scale error under 0.1% on scans |
| **2** | Subpixel refinement | Normal-profile edge localization, regularized contours | Boundary error under 0.5 px vs. synthetic truth |
| **3** | Geometry core | Corner detection, line/arc/spline fitting, topology repair, tolerance report | All fitted curves within tolerance; 100% closed loops on benchmark |
| **4** | Local AI perception | ONNX runtime, BiRefNet auto mask, SAM click-to-segment, embedding cache | Matches or beats classical on photos with glare |
| **5** | Editor UI | Canvas, layers, node editing, measure tool, undo/redo | Usability test with real jewellery images |
| **6** | Uncertainty + verification | Multi-model disagreement, confidence heatmap, review queue, known-dimension check | Confidence correlates with error on synthetic set |
| **7** | Symmetry, stones, detail | Mirror/rotational snapping, circle/ellipse stone seats, interior edge detail | Symmetry error reduced without exceeding tolerance |
| **8** | Learning loop | Correction logging, local fine-tuning, benchmark-gated model adoption | Fine-tuned model improves benchmark |
| **9** | Packaging | Installers, offline test, 3DM export, docs | Zero network calls; cross-platform smoke tests pass |

### MVP definition

A flat scan or calibrated photo goes in, the scale is verified, outer and inner outlines are traced with subpixel refinement, fitted into clean curves within a stated tolerance, shown with a confidence overlay, and exported as DXF that opens in Rhino at the correct size, all offline.

---

## 19. Risks and Open Decisions

| Risk / Decision | Mitigation |
|---|---|
| Reflective polished metal confuses boundaries | Edge-probability models, uncertainty flagging, diffuse-lighting capture guidance, user-guided correction |
| Photo perspective and lens errors dominate accuracy | Require ChArUco sheet or flatbed; warn when residuals are high |
| Real accuracy depends on capture quality, not just software | Capture quality score; recommended capture setups; document realistic accuracy per setup |
| Local compute limits (low-end laptops) | Hardware tiers; smaller models; classical fallback path; accuracy-critical stages are CPU-based and tier-independent |
| Model license restrictions | Track in `registry.yaml`; review before any distribution |
| Neural super-resolution inventing edges | Use only for display; never for boundary localization |
| Overfitting uncertainty display | Validate confidence against real error on synthetic set before shipping |
| Python packaging size and startup time | Lazy imports, model lazy-loading, consider Rust ports of hot paths |
| Tauri vs. Qt | Tauri for UI flexibility; Qt if one-language simplicity matters more |
| 3DM compatibility across Rhino versions | Use `rhino3dm`; always offer DXF as a fallback; test on target Rhino versions |
| Scope creep into 3D modelling | Keep v1 strictly 2D outlines; treat depth/3D as a separate future project |
