# Guided Filigree

Open [the local comparison gallery](../build/ux/index.html) or [the executable](../dist/Guided/Filigree/Filigree.exe). Keep the entire Filigree folder together. The comparison gallery and app are local build outputs. Small Windows references live in tests/ux.

## Measured results

|Metric|Original|Guided|
|---|---|---|
|Initial visible controls|31 including 13 canvas actions and toggles, 18 without those|6 without canvas, 7 including Fit|
|Non-canvas controls by step|One workspace|Open 6, Scale 6, Trace 5, Review 8, Export 8|
|Clicks after opening an image to first scaled export|10 from a walkthrough|7 tested with DXF|
|Default technical setting inputs on first screen|10|0|
|Default trace settings|Multiple inputs in the sidebar|1 preset|
|Terms from the audit glossary on initial screen|10|0|
|Sample-ready time in the capture harness|275 ms|221 ms|
|Working set at that point|192.0 MiB|194.9 MiB|

Counts include disabled controls, the menu, Back and the forward action. A list counts once. Exclude drawing interactions, scrollbars, temporary messages, open drawers and menus. The review canvas adds six tool buttons, Fit and Layers. The button positions stay fixed. The forward button names the action when it traces or exports.

The scaled route takes Next, two endpoint clicks, typing a length, Next, Trace, Next, Export. Typing is excluded. The three main choices are reference distance, preset and output. The preset and destination have defaults. This assumes an unused destination, no edits and no optional checks. Review can be pending at export. A completed review means a person acknowledged the parts. It does not certify dimensions or change the engine's verification report. Unscaled output requires confirmation and is marked by the original exporter.

Startup measurements use one local run per workspace, Qt Fusion offscreen with Windows fonts at 1320 × 860, from constructing a window to the first usable sample after imports. The old workspace also finishes a sample outline trace. The guided workspace waits for a Trace request. The 2.9 MiB working-set increase and timing difference are single observations, not cold-start or peak-memory guarantees. Previous technical terms remain in Advanced and inspection reports. Format names, AI, units and jewellery terms are excluded from the glossary.

## Components

The native Qt workspace uses guided_ui.py and ui/theme.qss. Theme tokens select paper, ink, muted text, canvas, borders, selected background, focus, warning, error and teal accent. System follows Qt colour scheme changes. Settings can force Light or Dark. Use 12 pt body text, 20 pt headings, 21 pt wordmark, 10 px gaps, 22 px insets and 7 px corners. The inspector shadow is a Qt effect with 22 px blur. Controls use a 32 logical px minimum height and 46 px tool buttons. Buttons use primary, outlined or quiet treatments. Original SVGs use a 24-unit grid and 1.7-unit strokes. See ui/LICENSE.txt for the CC0 dedication.

The image provides the open-step preview. Scale height estimates the bounding extent of contrasting pixels. Stray marks and labels affect that estimate. The actual calibration always comes from the selected points. The preset choices below pass existing controls to the designer graph. They are starting values, not validated jewellery-specific accuracy improvements.

|Preset|Minimum area in mm²|Gap in stroke widths|
|---|---|---|
|Pendant or Custom|0.05|2|
|Ring|0.05|1|
|Earring|0.025|1.5|
|Filigree|0.01|1|
|Sketch|0.05|3|

Advanced on Trace exposes position, minimum area, gap and angle. Menu → Advanced opens the technical outline workspace for legacy .jewel projects, camera correction, scanner calibration, verification, detailed curve fitting, alternate segmentation and node editing. This separate window takes a copy of the drawing. Its edits do not sync back. The Advanced Parts editor provides overlays, visibility, grouping, learning, thresholds and rollback. Close that dialog to resume the guided review. Advanced retains its original styling and dense controls.

Review follows the engine's priority order, with reviewed entries last. The list names each part with a thumbnail and reason. Confidence is on hover. High-confidence acceptance marks only clear, classified, unflagged parts scoring at least 90% without suggestions or risks. It does not approve inferred geometry. Blue marks stones and beads, purple marks petals and scrolls, teal marks other types and orange marks the selection. Names and types are also shown on hover. Dashes and badges distinguish suggestions. The Layers popover includes the legend. Use Enter, F and S in the list. Use Shift and arrows on the canvas for larger pointer movements. Press ? for the guide.

## Local state and safety

Guided projects use .filigree ZIP archives containing PNG and JSON. Save via Ctrl+S. Recovery runs at 60-second intervals for dirty projects while idle. A pending recovery is offered at startup. History includes point picks, calibration, traces, edits and review decisions for the current session. It does not undo file writes, app settings or model changes. Use Model versions for rollback. Normal text fields use Qt editing. Copy diagnostics writes a local ZIP and copies its path. The bundle may contain paths and exception text. Nothing is submitted.

Smart pick uses MobileSAM only on request. Suggestions and Learn from my corrections are in the Review menu's AI panel. Learning uses the existing local process, shows busy progress and compares synthetic sample accuracy when metrics exist. The app keeps the existing adoption rules. The Guided build checks both ONNX hashes against models/registry.yaml and requires the licence. The packaged decoder is 16,462,477 bytes and the encoder is 27,982,937 bytes. The corresponding files in _internal/models/sam matched the local SHA-256 hashes. The runtime reads local files, checks hashes and uses CPU inference with telemetry disabled. No model fetch path was found. Tests deny Python socket connections for the guided workflow. This is not a system-wide packet capture.

## Reproduction and limits

Install requirements-dev.txt for tests. pytest-qt is excluded from packaging. Run python -m pytest -q, python -m tools.ux_before and python -m tools.ux_after. Windows screenshot tests compare all ten reduced images with a tolerance for font rendering. The original fixed appearance is shown with both system scheme requests. Some before prompts are reconstructed Qt examples. Screenshot coverage does not include every transient error or native OS picker.

Build with .\build.ps1 -Edition Guided. Run Filigree.exe --guided-test and Filigree.exe --smoke-test --sam-test. Repeat --guided-test --without-models and --smoke-test on a separate copy omitting both ONNX files. All four checks exited 0. The export smoke exercises both export paths for DXF, SVG and 3DM. The guided interaction tests include DXF and unscaled SVG. The full suite passed 233 tests. tools.gates, tools.synth, tools.synth_parts, tools.bench and tools.jewellery completed. Compared benchmark reports were unchanged. The existing five visible-boundary misses among 192 synthetic parts remain. No physical or same-image hand-trace accuracy claim is made.

Guided tracing runs in a disposable local process supervised by a worker thread. Cancel stops this process and retains the prior result. Process startup and transferring the image add overhead and temporarily increase memory use. The packaged --guided-test --guided-trace-test also passed with and without MobileSAM. Loading, geometry edits, Smart pick, saving and exporting use worker threads. Cancelling a load or Smart pick still waits for the current call to return. File writes and committed edits finish before further actions. Dense overlays and legacy dialogs can still take UI time. No universal responsiveness or accessibility guarantee has been tested. Keyboard and 150% scale checks are automated. Physical pinch gestures, screen readers, crash interruption during disk writes and designer sessions still need real-device evaluation. See [the session script](usability_test.md).
