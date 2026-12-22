# Shared centreline review

On the Guided Trace page, expand Advanced, choose **Shared centreline** under Parts mode, then choose Balanced, Smooth or Exact. The slider scales the preset from 50% to 150%, initially 100%. Studio exposes the same choice in Parts mode. The previous graph remains the default pending review. The fitted mode always uses the centreline. Edited loops without matching references require retracing before export.

## Self-referenced measurements

The comparison replays the full sapme.dxf export sidecar against the corresponding Tikka PNG. It holds the 148 parts and 34 open details fixed. The two-point scale is 50 mm or 0.01846542484 mm/px, with unknown uncertainty. The designer's visible 144 closed and 16 open curves are a different version in Rhino model millimetres. There is no same-image truth for accuracy claims.

| File | Bytes | Vertices or equivalent controls | Per 10 mm | Mean flips .01 / .02 / .05 per mm | Median at .02 | Within .02 mm | Raw crossing pairs |
|---|---:|---:|---:|---|---:|---:|---:|
| sapme.dxf | 3,678,532 | 73,637 | 754.79 | 22.69 / 22.43 / 22.01 | 18 | 69.89% | 45 |
| Balanced | 440,929 | 5,092 | 53.20 | 5.95 / 5.92 / 5.85 | 4 | 69.63% | 35 |
| Smooth | 374,318 | 4,161 | 43.66 | 4.86 / 4.84 / 4.77 | 4 | 69.62% | 37 |
| Exact | 1,611,100 | 21,924 | 226.30 | 16.11 / 15.89 / 15.73 | 14 | 69.83% | 45 |
| Designer style | 1,680,508 | 13,902 | 87.89 | 2.49 / 2.42 / 2.31 | 2 | 8.12% | 210 |

Each closed curve uses 600 equally spaced arc-length positions, a circular five-point moving average on XY, discrete signed curvature, removal of samples below or at threshold and circular sign changes. The supplied mean of 19.4 and median segment length of 0.0087 mm did not reproduce. Here the pooled previous segment median is 0.00534 mm. Curved geometry uses tessellation for segment statistics. Counts use stored spline controls, polyline vertices and nine equivalent controls for analytic DXF conics. The scanner measures planar modelspace geometry and visible Rhino curves. Blocks, nested drawings and arbitrary 3D projections are outside this measurement.

Mean / P95 displacement against a Gaussian copy at sigma 0.1 mm decreased from 0.00784 / 0.02944 to 0.00727 / 0.02824 mm for Balanced. A separate fresh trace of the PNG at the same scale and minimum area 0.05 mm² returned 148 parts, 34 details and 5.89 mean flips. The table uses the frozen graph for the controlled comparison.

## Construction and checks

The input is the Designer graph's displayed centreline boundaries. Common links are split at changes of owner, branches and coincident facet endpoints. Signed references select a single canonical fit. Per-part samples remain display caches. Unrelated open details keep their original short geometry. This does not reconstruct missing graph connections or infer occlusion from image content.

Balanced has 360 chains, 254 shared, and 156 aligned pairs within 30 degrees. Midpoints use opposed grayscale cell borders projected on local normals, tapered near nodes. Long straight runs can refine a common node by least-squares line intersection within the smaller of 2.4 px and the smoothing allowance. Relative to resampled graph positions 18,110 positions changed, with mean / P95 / maximum displacement of 0.069 / 0.296 / 2.177 px across all positions. The input graph includes prior fitting, so these shifts are relative to that graph.

Fitting tries primitives and cubic candidates and penalises curvature variation, weak sign changes and excess spans. Significance uses the measured noise divided by eight from a four-pixel half-window sagitta estimate. This is a local penalty. It does not guarantee removal of every weak reversal, global minimum controls or G2. Topology failures trigger local refits and are retained in the audit. All final loops passed closure and orientation. One Balanced loop required repair.

The measured noise floor is 0.02809 px (0.000519 mm) from 26,988 straight samples. Presets use the larger of that floor and 0.45, 2.4 or 3.45 px times the slider factor. Two-way continuous distance bounds apply to the final centreline estimate, including any logged rejection of midpoint evidence.

| Preset | Bound / smoothing allowance mm | Verification flags at .045 mm | G1 failures | Curvature jumps above 1/mm | Other crossings |
|---|---|---:|---:|---:|---:|
| Balanced | .044317 / .044317 | 0 | 0 | 84 | 0 |
| Smooth | .063687 / .063706 | 101 | 0 | 80 | 2 |
| Exact | .008309 / .008309 | 0 | 39 | 143 | 10 |

All presets had zero gap and zero overlap between distinct incident chains at canonical nodes. No shared control mismatch or new double-contour candidate was found. The proximity diagnostic stays high because closed objects repeat shared strokes. Each preset includes 32 shared-node contacts and three possible occluding pairs (2–3, 3–4 and 4–5). The overlap labels need visual confirmation. Unconnected open detail ends remain separate. For Balanced, open endpoints with another curve within 0.1 mm have mean nearest distance 0.01373 mm and maximum 0.09233 mm. Balanced paired curvature jump mean / P95 / maximum are 4.12 / 24.59 / 43.40 per mm.

Balanced stores 148 SPLINE, two CIRCLE, 11 LINE and 21 short open facet LWPOLYLINE entities. Closed fitted contours contain zero dense polylines. The 14.5-fold control reduction misses the orders-of-magnitude request. DXF, SVG and 3DM are reloaded and checked for units, closure, layers, metadata and defining geometry using 1e-7 absolute numeric tolerance, tighter than 0.001 mm. The Rhino check uses rhino3dm. Open Rhino desktop inspection remains a visual review step.

## Synthetic and visual review

The six-corner fixture at 0.03 mm/px had maximum errors of 0.06856 mm for the input graph, 0.00283 mm for Balanced and Smooth, and 0.07629 mm for Exact. Exact failed the corner goal and used measured-line fallback on 45 edges. The original and all three Tikka variants have zero double candidates under the existing ink-width heuristic.

Run `python -m tools.dxf_quality file.dxf file.3dm` for the raw measurements. Run `python -m tools.centreline_review` with the original Downloads inputs (or cached previous Rhino report) to recreate build/centreline/index.html, matched visual crops, curvature graphs, CAD files, event locations and JSON measurements. The original DXF and its sidecar must describe the same image and scale. Generated CAD remains local.

**Recommendation** Keep the feature branch for review. Smooth reaches approximately twice the designer mean but fails independent verification on some strokes. Balanced passes that check and still exceeds twice the reference. Exact needs more work on tight corners and tangent preservation. No visual equivalence or real-drawing accuracy is established.
