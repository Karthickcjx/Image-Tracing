# Noise-aware fairing and shared edges

In Guided, use Trace → Advanced → Inner border → Centreline. Balanced is the default smoothness. Snap shared lines is off by default. Exact uses the original graph engine and ignores snapping. Open build/fair/index.html or extract build/Filigree-fairing.zip and open index.html. The designer file is not redistributed.

## Same-code Rhino comparison

All measurements below come from tools.rhino_style on actual 3DM geometry. The reference is South Trousseau File Tikka.3dm, a different version of the design. Exclude 22 hidden closed curves and all non-curves and open paths. Use native mm for the designer. For the other files use one stored unit per nominal mm, equivalent to the export grid of 0.03 mm/px. These are UNSCALED files. This scale affects the density and curvature thresholds. No real-drawing accuracy claim is supported.

|Visible closed geometry|Loops|CP / 10 mm|Mean reversals at 0.01 / 0.02 / 0.05 per mm|Median at 0.02|Mean / maximum peak join jump per mm|
|---|---:|---:|---|---:|---|
|Designer|144|89.18|2.444 / 2.403 / 2.375|2|3.85 / 18.83|
|Graph or Exact|124|482.48|17.081 / 16.855 / 16.532|12|12.71 / 26.34|
|Previous inner border e1fb584|133|160.08|14.361 / 14.256 / 14.000|10|9.86 / 24.56|
|Balanced, snapping off or on|133|53.94|4.541 / 4.316 / 4.120|2|1.87 / 17.62|
|Smooth|133|48.97|3.985 / 3.729 / 3.519|2|1.66 / 17.41|

Convert each complete Rhino curve to NURBS for control counts. Divide total count by total planar length and multiply by ten. This differs from summing the separate pieces' control counts and avoids counting every shared end twice. It does not reproduce the independent 117 estimate. Sample each parameter span densely, then resample uniformly by arc length at ≤0.03 mm. Use signed turning angle per step, Gaussian smoothing σ 1.5 samples, wrapped at the seam. Ignore samples below each absolute threshold before counting cyclic sign changes. The earlier 13.70 used a higher threshold and polygon samples. Join jumps are sampled differences one step either side of a component boundary, polyline vertex or single-curve seam, including corners. They are not analytic G2 certificates. Each row reports the mean and maximum of per-loop maxima.

## Location audit and method

At 0.02/mm, all 1,896 previous reversals are in locations.json. Exclusive precedence was accepted gap within 5 px (0), graph junction within 8 px (1,213), wide-stroke bounds plus 2 px (1), corner within five samples of a 45° turn over eight samples (26), fit join within two samples (356), remaining run (300). Multiple tags are retained. 1,452 were near joins and 789 near corners including overlaps. The strongest association is with junctions containing many piece boundaries. Dense polylines put a join at almost every sample, so proximity alone cannot establish causation.

Measure noise by straight-run scatter after grayscale refinement. For the Tikka, σ was 0.02796 px. A four-pixel half-chord gives the small-sagitta threshold 2σ/4² in inverse pixels, about 0.1165 per nominal mm. This internal decision is independent of the reporting sweep. Candidate scoring penalises reversals below that threshold more heavily, penalises significant reversals, and minimises sampled squared curvature differences and control count. Natural cubic spans share derivatives between knots. Periodic fits join at the seam. Detected corners remain independent anchors. Mixed primitive candidates must match tangents away from corners. Odd reflection reduces endpoint bias. Refine knots only near missed samples. If offset clipping fails, fair the retained graph within its own budget and record the alternate reference. Never change an inferred completion silently.

This is a bounded candidate search. A significant reversal needs support of both signs. Weak reversals which the candidates cannot remove are reported separately, not certified as intentional. The cell logs for the lower crop still report 32 weak transitions for Balanced and 34 for Smooth. The count is based on the internal noise test, not the review threshold. One completed loop remains on its original representation.

## Geometry constraints and synthetic truth

Balanced reached 1.80× the designer mean, Smooth 1.55×. The maximum sampled border / independent offset fit deviations were 0.04448 / 0.04463 nominal mm for Balanced (0.045 budget) and 0.05931 / 0.05992 for Smooth (0.060 budget). These checks compare each stage to its own source. They exclude the intended half-width displacement. They are not a cumulative guarantee. Retained graph fits use graph deviation, not border truth. Smooth can exceed the separate 0.045 verification target. No double-contour candidates were detected on either new lower crop under the existing ink test.

On the five-loop synthetic control, Balanced had zero significant reversals at all thresholds and zero double-contour candidates. Maximum synthetic corner error stayed at 0.0049017436 mm, identical to e1fb584. This rounds to 0.0049 but exceeds a literal 0.0049000 limit by 0.00000174 mm. The sample is too small to generalise.

## Snapping and residual gaps

The previous-shifts.json file contains mean, P95 and maximum displacement for each of the 100 previously adjusted lower loops. Of 89 above 0.045, 18 exceeded their own mean estimated stroke width. All 89 had cell width estimates. The unflagged group includes eight global fallbacks. Maximum previous adjustment was 0.7291 nominal mm.

Snapping considers whole reversed line or cubic spans of original neighbours. It requires the control gap to be at most one quarter of the smaller minimum measured cell width. Both loops move to their arithmetic mean. Adjacent handles must preserve existing tangent continuity. Both the Bezier control displacement bound and sampled movement must fit the remaining independent offset and verification budgets. Each loop may participate once. Refusals are marked SHARED and recorded. Partial spans, incompatible knots and unsupported arcs remain unsnapped. On the full Tikka 240 candidate pairs had no compatible whole span and one failed the tangent budget. No snaps were applied. The synthetic shared edge did snap, with maximum sampled movements of 0.00273 and 0.00260 mm.

|Minimum distance between visible loops ≤1 mm|Pairs|≤0.05|Mean / P95 / max mm|
|---|---:|---:|---|
|Designer|450|231|0.245 / 0.832 / 0.992|
|Previous|508|280|0.302 / 0.916 / 0.999|
|Balanced off|501|251|0.302 / 0.908 / 0.997|
|Balanced on|501|251|0.302 / 0.908 / 0.997|
|Smooth off|498|246|0.300 / 0.907 / 0.996|

The 1 mm neighbour definition includes crossings and differs from the independent 632-pair selection. A close minimum does not imply shared geometry. A stricter test projects 34,460 fixed source samples from 215 graph-shared pairs onto both corresponding loops. Balanced off and on gave mean / P95 / max 0.0336 / 0.1115 / 0.2424 mm, with 9,249 above 0.045. Smooth gave 0.0370 / 0.1169 / 0.2448, with 10,176 above target. Previous sharing kept all samples inside target at the cost of excessive shape changes. This residual regression is the principal remaining tradeoff. There is no equivalent point correspondence for the designer file.

## Visual review and reproduction

The 20 annotated crops rank the previous reversals by peak-to-peak curvature in an eleven-sample window. Some events share a location. The graphs follow the same part ID and nearest location, reversing traversal if needed. They support visual inspection only. No designer session or same-image truth is implied.

Preserve the e1fb584 tools.smooth output files tikka-graph_UNSCALED.3dm and tikka-centre_UNSCALED.3dm plus their .report.json files in build/fair. Run python -m tools.rhino_style, python -m tools.inflections, python -m tools.fair_study and python -m tools.fair_review. Use the local original PNG and the designer 3DM in Downloads. The study holds the graph constant across modes. The complete suite passed 241 tests. The gates, capture and parts synthetic runs passed with unchanged tracked benchmark outputs and unchanged capture hash. The Fair build passed packaged export, MobileSAM and guided trace smoke checks.
