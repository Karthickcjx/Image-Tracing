# Inner-border study

This branch adds an opt-in Parts mode. In Guided, open Trace → Advanced → Parts mode → Inner border. In the technical workspace use Parts mode → Inner border, then Parts. Select Centreline (default), Inner edge or Outer edge. Balanced is the default smoothness. Exact dispatches to the unchanged Designer graph engine at the requested position. Legacy regions remains available. No new dependency or model is required.

[Local comparison and curvature combs](../build/smooth/index.html) · [Tikka measurements](../build/smooth/tikka.json) · [Synthetic measurements](../build/smooth/synthetic.json)

**Decision.** Keep Designer graph as the default. The offset method meets the measured shared-line and double-contour targets on the tested centreline examples. It does not establish an end-to-end tolerance guarantee. The common geometry constraint moved 89 of 133 lower Tikka loops beyond 0.045 nominal mm relative to the independent offset proposal. Largest shift 0.7291. That stage is recorded separately and marked SHARED for review. Fit error alone understates this risk. The designer's different-version Rhino file supplied style context only.

## Method

1. Preserve the graph's parts, open curves, facet associations and completion evidence. Find positive-area hole contours in the padded ink mask. Use them as seeds for the grayscale gradient-peak interpolation along local normals in engine.trace. Resample by arc length. Match refined cells to graph faces by overlap. Extra cells get their own IDs. A second match or existing completion keeps the graph interpretation and records the decision. The minimum area and six-sample filter, rejected fits, near-junction handling and topology exceptions are logged in cell_log. The three modes can therefore contain different numbers of loops. Existing graph adjacency remains source evidence, not a recomputed overlap classification.
2. Measure scatter using 1.4826 × median absolute deviation of normal residuals from a two-pixel Gaussian trend on low-turn runs. This is after edge refinement. It can underestimate original capture noise. With no straight support, noise is unknown. Balanced uses max(1.5 px, 3 × scatter). Smooth uses max(2 px, 5 × scatter). The verification target defaults to 0.045 mm independently. On Tikka, scatter was 0.028 px from 27,225 samples. Balanced was 1.5 px or 0.045 nominal mm. The synthetic scatter was 0.0063 px. These settings are engineering choices.
3. Fit the existing lines, arcs, conics and cubic candidates. Also try straight-run intersections and decreasing knot intervals for periodic or natural cubic runs separated at corner peaks. Minimise a bounded penalty combining control count, mean squared first differences of signed curvature and mean deviation among admissible candidates. This finite search does not prove global knot minimality. Within each cubic run the interpolant is C2. Real corners and retained graph joins may have tangent breaks. Check both directions against the input polyline at sampled vertices. Curves are sampled with a 0.025 px chord allowance. This is a sampled gate, not an analytic Hausdorff certificate.
4. Probe the ink distance transform across each refined border normal. Flag implausible widths, off-centre peaks and broad or truncated profiles. Use nearest good samples around the closed run, or the global stroke estimate if none survive. Apply a five-sample median and Gaussian low pass over approximately one stroke width. The report gives unreliable sample indices and fallback. Evaluate the fitted primitives and their analytic derivatives, using 0, 0.5 or 1 times that width along the outward normal. Intersect translated tangents at joins, limit extreme miters and clip invalid offsets. Record clip reasons, islands and holes. Significant topology or area changes retain source geometry. Refit each offset and audit deviation against the offset separately.
5. Identify shared runs by identical original graph edges. If independently fitted loops already agree within target, keep them. Otherwise use both projected proposals to displace the original run along its normal, limit movement relative to the graph, and hold junction endpoints fixed. Fit an open cubic chain with adaptive knots or a simplified line chain. Reuse the same geometry reversed on the other face. shared_seams records the common runs. Invalid or out-of-budget patches lock incident spans to lightly simplified source vertices and retry. Exceptions retain prior geometry. The full Tikka run logged 250 seam records including 55 locked runs. This prioritises graph connectivity over an unconstrained offset. It can reintroduce junction noise. The raw offset change lives in shared_adjustments.
6. Parts 3DM exports use native line, arc, ellipse and cubic pieces for accepted fits. Read-back compares closure, type-independent NURBS degree, knots and homogeneous controls as well as source samples and metadata. Original graph loops, fallbacks, edited polygons and open details remain polylines. DXF and SVG retain their previous sampled Parts representations. The experimental mode adds CPU time. Guided mode can cancel the local worker.

## Tikka · self-reference

The image is the local PNG ending in 66f0c33319cfb4b8. Fit the full image, then retain entire curves touching the lower half and necessary parents. The files are explicitly UNSCALED. All mm labels here use 0.03 mm/px provisionally. No physical scale or same-image manual ground truth was supplied.

|Variant|Loops|Controls / 10 mm|Inflections / loop|Peak sampled Δκ|G1 / G2 breaks|Double candidates|Shared P95 mm|
|---|---:|---:|---:|---:|---:|---:|---:|
|Designer graph|124|481.53|15.98|15.89|35146 / 35146|0%|0|
|Inner|132|42.98|4.53|13.29|2501 / 2649|34.85%|0.3544|
|Centreline offset + sharing|133|167.78|13.70|15.00|7004 / 7025|0%|<0.0001|
|Outer|133|83.42|5.46|14.83|6233 / 6344|22.56%|0.2710|

The centreline density fell 65.2%. Its maximum pre-sharing fit error was 0.0445 nominal mm. Nearest-border distances including the intentional offset were mean 0.1190, P95 0.1599 and max 0.4304 nominal mm. Of 215 fixed original shared pairs, 0 of 34,460 sampled projections exceeded 0.045, with max 0.0244. Wider proximity screening including unrelated near parts produced a maximum 0.3564 mm. The retained reference graph already shared its strokes exactly. The unconstrained prototype gave 99.44 controls per 10 mm but missed the gap target at 8,958 samples. Sharing trades some smoothness for continuity. Two closed shapes remained unfitted in the lower centreline export, IDs 70 and 118.

## Synthetic truth

Seed 410 generates a circle, two ellipses and two adjacent rectangular cells. Curved strokes vary sinusoidally with random jitter. All shapes receive blur and Gaussian intensity noise. The five ideal contours have zero inflections. The six unique rectangle corners are known in pen-centre coordinates. Distances use the nearest recovered large-turn vertex. The design is a small diagnostic set.

|Variant|Controls / 10 mm|Inflections / loop|Peak sampled Δκ|Maximum corner distance mm|Shared P95 mm|
|---|---:|---:|---:|---:|---:|
|Graph|75.53|4.4|9.29|0.0686|0|
|Inner|31.80|8.8|5.43|0.1991|0.2804|
|Centreline offset|4.34|0|5.43|0.0049|0.0052|
|Outer|4.13|0|5.44|0.1926|0.2713|

Centreline passed all 189 shared samples with maximum 0.0055 mm. Maximum fit error was 0.0422 mm. Double candidates were zero for all four variants. Advanced Standard with protected corners and 0.04 mm fit limit measured 0.1959 mm maximum on its hole edges against the same centre targets. The difference includes half the stroke width. This is not an isolated comparison of corner estimators. Inner increased inflections over the graph on this set.

## Reading the report

Counts use exported graph vertices or primitive control budgets per piece, including both endpoints of each cubic. Shared copies count on each loop. Before counts refer to the initial border fit when available. Measurements exclude open details. Inflections count changes of curvature sign outside ±0.003 per pixel, after a common 1 px sampling and 1.5 px Gaussian analysis filter. Peak sampled Δκ is the largest one-sample change in inverse mm. The separate join checks use 1 degree and 0.01 inverse mm thresholds, including intentional corners. A polyline has zero finite curvature along each segment and undefined curvature at its corners. Its maximum finite jump alone cannot compare smoothness. The curvature comb is a sampled visual aid. Select a part in the local HTML to save a PNG.

The double-contour heuristic flags closed paths with at least 65% support at 0.5–1.5 pen widths across ink. Shared P95 uses projection onto both counterpart loops from the same original graph samples, at least eight per pair. Missing counterparts are listed. The inner variant lacks some crop counterparts. Summary border distances measure the nearest refined border rather than registration to a designer trace.

**Visual review.** The ten spaced maxima in the graph comparison include the flower junction, shoulders and hanging attachments. Offset-only edges can separate or overlap there. Some locked spans retain visible kinks, particularly around the lower connector. Inspect these in Rhino before accepting. No human review scores are claimed.

## Reproduce

Run the following in the repository virtual environment with the source PNG in Downloads.

    python -m tools.smooth
    python -m tools.smooth_report
    python -m pytest -q
    powershell -File build.ps1 -Edition InnerBorder

Open build/smooth/index.html. Each variant links to a 3DM and overlay. Per-file .report.json files retain the full tracing evidence. The local build uses dist/InnerBorder/Filigree/Filigree.exe. In the local run all 238 tests passed. tools.gates, tools.synth and tools.synth_parts passed with no tracked benchmark changes and unchanged synthetic capture hash. The packaged --smoke-test --sam-test and --guided-test --guided-trace-test exited 0, including the new border 3DM read-back. No new dependency was installed.
