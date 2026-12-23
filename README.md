# Filigree

A local Windows desktop application for tracing flat jewellery into 2D CAD outlines. It uses Python, PySide6 and OpenCV. No account, inference service or model download is required to run the built app.

## Start

Open **dist/Guided/Filigree/Filigree.exe**. Keep the adjacent _internal folder with it. Drop an image onto the window and choose Next. Click two endpoints, enter their distance in mm and choose Next. Choose a preset and trace. Check the list with Enter, F and S, then select a format and export. The destination defaults to a new filename beside your drawing. Skipping scale creates an UNSCALED preview only. Use Ctrl+S to save a guided .filigree project. The menu opens Settings, History and Advanced. Press ? for shortcuts.

See [the design and measured results](docs/ui_design_system.md) and [the designer session guide](docs/usability_test.md).

### Review overlapping parts

Choose **Components + overlaps** and trace again to apply these checks to a new result. In **Check the parts**, enable **Suggestions**, select a part and press **Z**. An orange dashed edge shows the proposed hidden path. The list gives the proposed foreground part numbers. **Preview** stays out of CAD until you accept it. **Included** is already in the export. Use **Enter** to accept or **Fix → Reject suggestion** to return to the observed outline.

The estimate uses continuing strokes at junctions, exposed arcs and foreground coverage. Several different stacks can produce the same image. Check narrow tip clearances and the proposed order before using the curves. The inspection report records candidate foreground IDs, crossed outlines, reasons for review and measured and proposed tip clearances in pixels. Saved projects keep their existing geometry until retraced.

### Review merged ink

In **Components + overlaps**, retrace the image and open **Check the parts**. The list puts **Merged ink** items first. Turn on **Suggestions**, select an item and press **Z**. Purple dashes preview a possible repair. Orange dashes show a separate hidden-edge suggestion.

Press **Enter** to see the affected part numbers. Choose **Yes** to apply the repair across the shared curves, **No** to keep the current fit, or **Cancel** to decide later. You can also use **Fix**. Undo restores the previous curves. A pending repair never changes the CAD export. A dark contact alone cannot establish whether the designer intended a gap. Review the drawing and the proposed clearance before accepting. Existing saved traces need a fresh trace to generate these proposals.

Isolated tips stay at their fitted positions until you accept a repair. A tip or pinched-loop proposal can separate an intentional join. Keep the original if the parts should touch. The tracer checks contacts against open details, other boundaries and retained hidden edges. It withholds a shared-band repair if it would sharpen a join on another outline. This can leave visible bends in a crowded junction. After a manual edit, a conflicting proposal may be refused when you apply it.

### Compare DeepSketch strokes (experimental, source checkout)

In **Check the parts → Layers → Load DeepSketch SVG**, select an existing
`*_final.svg` from the same image. Toggle the pink preview in Layers. Hide Parts
to inspect strokes against the original ink. Check alignment at several landmarks
before using it to guide manual review. The preview clears on image or project
load. Failed imports leave the previous view intact.

Filigree runs no model here. The strokes supply no part ownership or reliable
evidence of a gap. They cannot be selected, accepted, saved or exported.
See the [supported SVG subset and pendant benchmark plan](docs/deepsketch.md).

### Inspect a drawing in Guided

In **Check the parts**, select a component in the drawing or list and click **Part** or press **Z** to fill the canvas with the selection. Ctrl-click multiple parts to inspect them together. The same view transform applies to the image, traced curves and edit points.

- Scroll or Ctrl-scroll over a detail to zoom around the pointer. Use **+** and **−** for centered zoom.
- Click the percentage or press **1** for 100%. **Fit** or **0** restores the whole image and automatic fitting on resize.
- Toggle **Pan**, hold Space while dragging, or drag with the middle mouse button. Click the overview in the upper left to jump across the drawing. Selecting an editing tool exits Pan.

Zoom changes the view only. It does not change calibration or exported geometry. Opening an image or project starts with the drawing fitted.

## Advanced workspace

Choose **Menu → Advanced → Outline workspace** or start with `--advanced`. Keep the adjacent _internal folder with the executable. A source checkout requires the build steps below. The app opens a generated rosette with a known scale. Choose **Curve fitting → Advanced** and **Trace outlines** to fit CAD primitives. Classic remains the default for existing workflows.

1. **Open** a scan, photo, sketch or saved .jewel project. Use a plain background with a clear margin around every object.
2. **Calibrate** before tracing. Apply the scanner DPI only if you know it is correct. The field uses 600 as a fallback when metadata is absent. For a known length, choose **Scale**, click its ends and enter millimetres. Save an optional note and use a second dimension to check for disagreement over 0.5%. The verification panel and status bar show the active scale source. **Rectify** instead uses the corners of a known rectangle clockwise from top left, then crops to it. Keep your original image separately. See the [camera guide](docs/capture.md) for lens correction.
3. **Trace outlines** runs automatic thresholding or the chosen threshold (−1 means Auto). Set polarity for light or dark foreground. Minimum area filters small contours in mm². After changing settings, run the trace again to apply them. A failed trace leaves the last successful geometry in place.
4. **Review** the green outer and blue inner outlines. Edge strength highlights weak gradients in red, moderate ones in orange and strong ones in green. Check the overall width against an independent caliper reading. **Measure** reads a two-point distance. **Nodes** lets you drag vertices, with Ctrl+Z and Ctrl+Y for undo and redo. Editing a circle converts it to a polygon. Press Escape to pan.
5. **Save project** stores the working RGB image, scale, settings, original fit and node history in a portable ZIP with JSON and PNG data. **Export CAD** writes all traced layers, including hidden ones, to DXF, SVG or Rhino 3DM. A read-back check compares coordinates, layer names, closure and units. The adjacent .report.json records the settings and fit results. Reusing a filename replaces its report. Without a scale, only an explicitly acknowledged **Export unscaled** is available. The resulting file uses arbitrary units, has an **_UNSCALED** suffix, and carries a warning in the file and report. Do not manufacture from this preview.

### Edge contact and dimensional checks

For the pendant whose chain reaches the top of the photograph, enable **Automatic preprocessing** and run **Trace outlines** again. Filigree supplies a temporary margin and maps the result back to the original image. Check any closure at the border before cutting. A cropped chain cannot reveal its missing length.

Use **Rectify with camera profile** for images that include the matching coplanar ChArUco board. The camera and image dimensions must match. Manual scale alone leaves perspective unverified. In **Advanced** with **Standard** interpretation, enable **Allocate end-to-end budget** to set the requested total and maximum fit allowance, and **Stabilize and review tips** for corner warnings. Select **Review glare and thin strokes** to check for damaged edges and faint ridges. Inspect **Edge strength** and the `profiles` section of the exported JSON. Filigree leaves missing cutouts unresolved when the image cannot support a repair. **Verified** covers software checks only. The exported report lists the reasons for review. See [measurements and limitations](docs/geometry.md#task-2-design--camera-profile-and-independent-planar-checks) and the [paired camera study](build/synthetic/calibration.html).

## Designer parts

Open a drawing, confirm the scale and choose **Parts** in the canvas toolbar. Set the gap limit to zero to preserve open ends. The separate editor lists closed components, keeps stone detail open and marks inferred ranges in amber. Review those ranges and export from **inside Parts** before closing. Parts edits are separate from the outline project.

In **AI and selection**, use **Smart pick** to pick graph faces, **Suggestions** to review component sets and **Model versions** to choose the base synthetic forest or roll back to rules. **Learn from my corrections** uses correction logs from the project folder. See [setup, local storage and evaluation](docs/ai_data.md) and [Designer comparisons](build/parts/review_v2.html).

See the [Tikka review and 20 lowest-confidence candidates](build/parts/index.html), [validation results and editor controls](docs/parts.md), and [per-part synthetic measurements](docs/parts_synthetic.json). The drawing has no independent scale. The review page uses a nominal 0.03 mm/px for segmentation only. Earlier exports named tikka.3dm, tikka.dxf and tikka.svg used a guessed scale and are obsolete. Only accepted hidden curves are exported. Dashed suggestions remain excluded. See the [confidence plots](build/parts/confidence.html), [numbered open-curve audit](build/parts/open_curves.svg) and [hidden CAD study](build/parts/completion.html). Five of 192 synthetic parts at 0–30% hidden exceeded the 0.035 mm visible-boundary limit against CAD.

### Compare a traced region

Use `python -m tools.groundtruth --help` to select a read-only Rhino trace, drawing and matching controls. The [region comparison](build/groundtruth/index.html) for the three Tikka pearls is a cross-version diagnostic only. Registration is unreliable. The largest withheld control discrepancy is 27.82 px. No accuracy against a hand trace of this PNG has been established. See the [reproduction command and input conventions](docs/parts.md#task-a-results-and-reproduction).

## Choosing what to trace

**Standard** traces ink boundaries. **Automatic preprocessing** is enabled for newly opened images. It retries failed outlines with a temporary margin, preserving scale. If a saved project reports foreground touching the frame, check this option and click **Trace outlines** again. An already valid native result stays unchanged. **Centreline** fits the axes of strokes and preserves open endpoints. Its paths are read-only and export on the CENTRELINE layer with width and junction metadata in the JSON report. **Region outline** follows enclosed background cells and flags nearby boundaries without joining them. A filled shape without a cell needs Standard. **Auto** selects an interpretation based on ink coverage and stroke width. You can override the suggestion.

**Protect sharp corners** is available for native Advanced outlines. Review extrapolated tips against the original image. A fit limit constrains the fit to the inferred contour. It cannot guarantee missing detail was recovered correctly.

## Advanced fitting

**Smoothing** and **Corner sensitivity** range from 0 to 1. Increasing sensitivity protects more turns as corners. **Prefer G2 continuity** tries periodic cubic splines on smooth closed shapes. **Snap symmetry** tests a reflection of X or Y coordinates or a 180° rotation around each outline's bounding-box centre. Matching is conservative and can reject uneven sampling. The review panel reports applied changes. The export report includes the measured residual or rejection reason.

Use **Original** to compare the purple refined boundary with the fit. **Deviation** colours each segment green through 75% of the fit limit, amber above it and red for a failed bound. Choose a segment in **Review** to centre it and see its primitive, measured distances, bound, node count and score. Failed segments sort first and disable export. The score is the fraction of sampled Hausdorff tolerance remaining, clamped at zero. It is not a probability.

**Nodes** edits shared endpoints, arc through-points, cubic controls, centres and axes. Edits are checked against the original measurements. Undo or adjust a failed edit to export. Ctrl+Z and Ctrl+Y also switch between successive fits of the same calibrated image during the session. A saved project keeps the current fit, original refined contours and its node history. Recalibration or replacing the image starts a new history.

## Accuracy and scope

The fit limit bounds deviation against sampled, refined contours. It cannot account for lighting, perspective, calibration or segmentation error. Manual edits invalidate the original fit metric. Edge strength is a visual inspection aid without a calibrated probability model. Verify physical dimensions before manufacturing.

The original regression gate uses 24 simulated rings. The [expanded benchmark](docs/benchmarks.json) compares seven further designs and two gap cases. The independent sharp spike remains a [known limitation](docs/next_steps.md). See the [geometry report](docs/geometry.md) for the methodology, measurements and limitations.

This build uses the Qt alternative from the [architecture proposal](docs/architecture.md). It runs locally using the existing dependencies. The offline tests block Python socket connections and DNS during sample workflows. They do not audit native libraries or operating-system traffic.

## Benchmark the supplied designs

Run `.\.venv\Scripts\python -m tools.gates "$HOME/Downloads/New folder"` from the repository root with the four original files present. It runs both engines, checks the frozen baseline, and writes a local [visual comparison](build/designs/index.html) plus [measurements](docs/designs.json). The report embeds images and is excluded from version control. For just the supplied designs run `.\.venv\Scripts\python -m tools.designs "$HOME/Downloads/New folder" --preprocess --mode both`.

The comparison uses 12 plain outlines, 12 faceted cuts and two complete pendants. Chart coordinates in `tools/design_charts.py` exclude text. The original ink test uses a 0.5 source-pixel fit limit and a 4 px² minimum area. No physical scale is inferred from screen DPI. Both engines in Standard mode trace stroke boundaries, so a closed thin line can produce two contours. Valid means the geometry passed the engine checks. The intersection-over-union score compares the rendered trace with Otsu-thresholded ink at pixel centres. It measures raster agreement only. Averages and node totals include only cases both modes accepted.

The two extra trials are reported separately. The silhouette trial removes internal facets by filling external contours below grey level 190. The pendant retry pads the original by 10 white pixels, thresholds at 160, and enlarges 3× with nearest-neighbour sampling. Its reference remains the padded original. This retry was selected after inspecting failures, so its results are exploratory. Neither trial establishes manufacturing accuracy.

## Develop and build on Windows

Use Python 3.12 and PowerShell. Installing the pinned dependencies requires a package source or a populated local cache.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python app.py
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m tools.bench
.\.venv\Scripts\python -m tools.jewellery
.\build.ps1 -Edition Guided
(Start-Process .\dist\Advanced\Filigree\Filigree.exe -ArgumentList '--smoke-test' -WindowStyle Hidden -Wait -PassThru).ExitCode
~~~

The smoke test renders the workspace and writes and reopens all three formats in a temporary directory. Exit code 0 means success. The Windows executable is unsigned.

## Synthetic capture benchmark

Run `python -m tools.synth` in the project environment for 40 degraded images and eight controls with CAD references. Open [the plots](build/synthetic/envelope.svg) and [measured limits](docs/geometry.md#task-5-implementation-and-measured-limits). See [validation priorities](docs/next_steps.md) before applying these results to physical parts.

## Calibrated photos and tolerance allocation

Generate a full board and a window with `python -m tools.calibrate frame full.png` and `python -m tools.calibrate frame window.png --window`. Print each complete image at 40.96 mm square. Check that the printed squares measure 2.56 mm. Take at least 15 different photos of the full board at varied orientations with the same camera settings, then pass the paths to `python -m tools.calibrate profile lens.json` after the output filename. Keep the design and printed target coplanar, with the design inside the central 19.2 mm square. Open the window photograph and choose **Rectify with camera profile**. Keep the entire target visible. The sampling grid does not set the source resolution.

For closed outlines select **Advanced**, **Standard**, then **Allocate end-to-end budget**. Choose a requested total and a fit cap. The initial fit limit controls the first trace. Filigree measures the resulting contour again and fits it using the remaining allowance. The displayed calibration and measurement allowances are estimates. An unsatisfied or incomplete budget requires review. Files include a JSON report alongside the CAD output.

See [methods](docs/geometry.md), [calibration comparisons](build/synthetic/calibration.html) and [fit tradeoffs](build/synthetic/pareto.svg). No physical accuracy claim has been validated.
