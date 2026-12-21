# Advanced geometry milestone

## Desktop outline recovery

Newly opened raster files enable automatic preprocessing. Preserve saved project settings and explicit opt-out. Standard keeps a valid native trace and retries failed inputs with scale-aware padding. Recheck a frame-touching stroke at 600 DPI, 0.040 mm tolerance and 0.050 mm² minimum area. A margin cannot reconstruct anything cropped outside the source.

## What changed

The existing Qt desktop shell, calibration, thresholding, subpixel edge refinement and background trace job remain in place. No runtime dependencies were added. The mode selector defaults to Classic. Advanced works in millimetres and retains the dense refined reference separately from editable controls and display vertices.

| File | Responsibility |
| --- | --- |
| engine/trace.py | Existing calibration-to-contour pipeline, shared circle fit, fitting mode dispatch and nesting checks |
| engine/geometry.py | Arc-length sampling, Savitzky–Golay smoothing, multi-scale corner protection, primitive fitting and bidirectional distance checks |
| engine/topology.py | Symmetry, explicit gap checks, winding, segment joins, editable handles and display tessellation |
| engine/project.py | Reload the original fit and recompute the cached geometry and measurements |
| app.py and canvas.py | Settings, history, curve editing, red failed segments, deviation overlay and inspection |
| engine/export.py | Native CAD writers and format-specific read-back checks |
| tools/bench.py and tools/jewellery.py | Original ring gate and additional image-to-CAD benchmark |
| tests/test_geometry.py, test_advanced.py, test_jewellery.py and test_cad.py | Geometry, workflow, regression and file-format tests |

## Interpreting the fit limit

The reference is the refined contour in the calibrated image. A segment's maximum, mean and P95 describe forward distances to its fitted geometry. Hausdorff measures both directions. The displayed estimates use samples. To decide pass or fail, the engine adds a conservative bound for curve tessellation and subdivides ambiguous intervals using the distance function's Lipschitz bound. Circles surrounding their centre use radial extrema. A segment can fail if the bound remains inconclusive. The export report includes the actual bound. No failed advanced segment can be exported.

The seven additional designs produced 158 accepted primitives at a 0.035 mm fit limit. These comprised 42 lines, 43 arcs, 13 circles, 2 ellipses and 58 cubic spans. The highest sampled segment Hausdorff distance was 0.034558 mm. The largest acceptance bound was 0.034995 mm. The unweighted average of the 158 segment means was 0.008326 mm. These measurements concern fitting against the refined contour only.

## Synthetic results

Both modes use the same generated inputs. The original 24 simulated rings retained all 48 native circles. Both modes measured a maximum radial deviation of 0.001972 mm, an average of loop maxima of 0.001009 mm, a P95 of loop maxima of 0.001751 mm and a maximum relative diameter error of 0.033347%.

The expanded benchmark uses a 0.04 mm pixel pitch, seeded noise, blur, subpixel displacement and seven different designs. It compares the result with independently generated CAD references. Smooth references use 4,096 angular samples. Distances are measured in both directions at intervals up to 0.005 mm, with length weighting for the mean and P95. The diameter metric uses horizontal extent. Symmetry uses a known transform for each design with optional snapping off. Full per-design results are in [benchmarks.json](benchmarks.json).

| Metric | Classic | Advanced |
| --- | ---: | ---: |
| Designs passing topology and fit checks | 7/7 | 7/7 |
| Valid closed loops | 21/21 | 21/21 |
| Nodes under benchmark convention | 441 | 321 |
| Mean deviation (mm) | 0.009239 | 0.007860 |
| P95 deviation (mm) | 0.025769 | 0.024073 |
| Maximum deviation (mm) | 0.230466 | 0.231754 |
| Maximum horizontal dimension error (mm) | 0.087435 | 0.091219 |
| Maximum symmetry residual (mm) | 0.044255 | 0.045212 |

Advanced used 27.2% fewer nodes and improved mean and P95 deviations. Maximum deviation, maximum horizontal dimension error and maximum symmetry residual increased. The sharp heart cusp was the worst case for both modes. The image-derived contour already lost detail there. Inspect the original high-resolution image and verify dimensions independently before fabrication. The benchmark counts one node per circle, three per ellipse, one per classic polygon vertex and two, three or four controls per line, arc or cubic span respectively, including shared endpoints on both spans.

For explicit open chains the closure helper accepted a 0.023010 mm gap and rejected a 3.833919 mm missing section. The image tracer expects closed outlines and does not infer missing design sections.

## Verification at the original milestone (historical)

- All 37 automated tests passed on Windows with the pinned dependencies. The source and packaged smoke tests rendered the workspace, fitted the advanced rosette and exported all three formats.
- DXF read-back checked millimetres, layers, primitive types, endpoints, extrusion, spline controls and knots. SVG read-back checked physical dimensions, groups, native shapes and absolute path commands. 3DM read-back checked millimetres, layers, closed curves and homogeneous NURBS data.
- Installed Rhino 8.18 read the mixed 3DM fixture via Rhino.FileIO.File3dm. It reported millimetres and four valid closed objects, a PolyCurve, NurbsCurve, ArcCurve and PolylineCurve. DXF and SVG were checked by the automated readers. No interactive manufacturing workflow was tested.
- The desktop application runs locally. Studio integration tests reject Python network connections and DNS calls. This is not a system-wide audit of native network traffic.

## Limits and next checks

Primitive selection is local. TLS intersections anchor adjacent straight facets. Arcs use a constrained geometric fit. Cubics use single-span clamped B-splines in Bézier form. G1 matching applies to compatible smooth spline joins when revalidation succeeds. Optional periodic G2 fitting can fall back to mixed primitives. Rhino preserves rational conics and cubic NURBS. Free-weight NURBS optimization and a global minimum-control solution are outside this implementation.

Topology checks use analytic circles and finely tessellated curves at up to min(0.001 mm, tolerance/32) interpolation error. Sub-resolution tangencies remain a risk. Symmetry is per contour and restricted to axis reflections and half-turns. Snapping averages matching source samples before fitting. It does not constrain whole-design symmetry after fitting or manual edits. SVG native circles and ellipses carry no traversal direction.

Validate against physical scans, caliper measurements, thin near-contact features and under-resolved cusps before treating these results as production accuracy. A tighter fit limit alone cannot restore lost image detail.

## Task 0 design — instrument the unmodified pipeline

Freeze the working source hashes, HEAD, library versions, parameters and both engines' measurements. Count expected loops from CAD definitions before attempting a trace. Replay the actual image stages on the two pendants and the heart, saving diagnostic images, signed mask areas and stage distances to CAD. Keep the eight independent generated validation cases fixed across stages, including failures. Missing images, invalid topology and empty geometry must stay visible. These are measurements only, with no tracing changes.

[Task 0 findings](findings.md) and [frozen record](baseline_before_next.json).

## Task 1 design — automatic preprocessing

Input is uint8 luminance or RGB and optional pitch. Return a foreground mask, grayscale signal, reversible pixel-edge transform and decision report. Estimate background with morphological closing and polarity with border statistics. Use Otsu for uniform backgrounds or local means on an odd image-relative window for gradients. Filter small foreground components without filling holes, measure the lower tail of skeleton diameters and pad by max(16, four diameters). Lanczos enlargement targets 3 pixels with an 8× ceiling. Keep validated native fits intact on uniform images. On invalid topology retry from the mask, increasing integer sampling as needed within the ceiling. Translate and scale before fitting. Failed retries must surface the error. Reject empty masks. Compare each result against frozen inputs including no-op exports.

The automatic checkbox uses RGB luminance via OpenCV. Border median relative to Otsu sets polarity. Background uniformity is one minus the 5th-to-95th percentile range of closed background intensity divided by 255. Below 0.90 use a local mean minus 3 levels. Closing and adaptive windows use max(3, floor(short side/8) OR 1). Filter 8-connected foreground only at the selected area (unknown pitch defaults to one millionth of frame area). Measure 10th-percentile twice-distance on the thinned mask, subtracting one pixel on isolated ridges for odd-width centre bias. Pad by max(16, ceil(4 × width)). Enlarge with Lanczos and threshold at the binary midpoint. The report distinguishes proposed scale from applied scale. Valid native geometry has an identity mapping. Automatic recovery operates on the mask if native fitting fails. Very wide strokes can need substantial memory. Successful topology cannot certify continuity of a faint original stroke.

| Task 1 gate | Before | Automatic |
|---|---:|---:|
| Native Classic / Advanced | 23/26 · 24/26 | 26/26 · 26/26 |
| Unassisted pendants | 0/2 | 2/2 both |
| Held out | 7/8 | 8/8 both |
| Synthetic loops | 69/69 | 69/69 both |
| Tests | 45 | 60 |

The touching case recovered. All seven other held-out measurements and every previously successful benchmark row retained their numbers exactly. Native mean IoU now uses 26 pairs instead of 23. See tools/gates.py, tests/test_preprocess.py, engine/preprocess.py and engine/trace.py. Both modes passed the scale, border and 0.001 mm DXF invariance gates.

## Task 2 design — interpret ink explicitly

Given the prepared image, use topology-preserving thinning, a deterministic pixel graph and edge-normal intensity crossings to reconstruct stroke axes. Contract nearby junctions, prune short terminal spurs while preserving major paths and retain median widths. Force shared endpoints and fit open spans with the existing measured geometry helpers. Validate graph connectivity before export, including closed isolated cycles. Separately trace enclosed background components with the existing contour engine and flag close regions without inventing joins. Estimate intent from occupancy, relative stroke width and enclosed count. Always let the user override. Ambiguous branches, merged regions, raster fragmentation and missing closures are review conditions. Compare both interpretations with source ink and report failures explicitly.

| Task 2 | Standard before / after | Centreline Advanced | Region Advanced |
|---|---|---|---|
| Fine pendant | 74.67% both | 733 edges, 75.10% | 9 outlines, 0.74% |
| Bold pendant | 98.12% both | 556 edges, 84.96% | 182 outlines, 25.93% |
| Tests | 60 → 86 | 14 graph tests plus fitting and CAD | 2 region tests |

Use tools.designs --mode both. engine/centreline.py contracts short junction links, prunes below two local widths, and rechecks after midpoint correction. engine/linefit.py verifies shared endpoints, bounds and crossings. Graph control edits are disabled. Native CAD centreline paths retain edge metadata in JSON. engine/regions.py flags close pairs without merging. Sparse ink below 25% occupancy and 2.5% relative width suggests centreline. Region mode measures enclosed background. No enclosed area means rejection. Both graphs passed. Fine branch 255 from (247.83,500.17) to (246.22,501.92) measures 2.912 px after correction versus a 2.981 px pruning limit. The source shows an interrupted diagonal. This is a review candidate, not proof of branch intent. No other short candidates. Centreline is cleaner by Otsu ink coverage under median-width rendering versus 1 px region outlines. This comparison favours stroke reconstruction. Fine ink is visibly fragmented and region interpretation loses most faint enclosures. All eight held-out inputs passed standard and centreline modes. Region mode returned seven and explicitly rejected the solid touching bar with no enclosed cell. All original regression rows unchanged. See docs/heldout_lines.json.

## Task 3 design — protected corners

Opt-in Advanced only. Measure turning angles on the unmodified pixel chain across multiple offsets, compare with local regression noise and reject diffuse curvature. Scale protection by local sampling and stroke support. Exclude the tip from gradient displacement and Gaussian smoothing. Fit independent neighbouring arms, intersect extrapolated tangents and bound the inferred vertex displacement. Flag unsupported extrapolations. Preserve both the raw tip and inferred coordinates. Validate against the reconstructed reference and separately measure against synthetic truth. Sharp topology changes, undersampling and noise can invalidate an intersection. Reject unsafe geometry. No pass claim for a corner inferred beyond the measured silhouette without reporting displacement.

### Task 3 implementation

In engine/corners.py, the default support is 6, 12 and 24 chain steps. Require turns above 22° and three times the two-arm TLS noise angle, with each smaller-scale angle exceeding 70% of the next. These settings reject distributed bends. Adjacent candidates need independent 16-sample arm windows. The protected radius is one to three samples from local chord and step. Protected points are replaced by independent reconstructed arms, so the normal shifts and smoothing of the intermediate candidate do not supply the final tip. Reject straight-arm RMS above 0.2 px. Check another span for turns below 60°. For turns above 110° with monotonically widening arms, compare a semicubical cusp (depth proportional to separation to the power 2/3) against the straight separation model. Use the shared intercept only if it fits better. Limit extrapolation to 8 native pixels and flag the raw-vertex fallback. Semicubical contours reserve half the fit tolerance for extrapolation uncertainty.

Keep a reconstructed fit only after topology and tolerance checks, at most 2% additional nodes, and a strict reduction in disagreement with the original threshold mask. Below half a pixel diagonal, require no additional missed ink, extra ink or increased maximum fit deviation. These checks are image evidence, not CAD truth. Recovery masks and stroke interpretations do not use this extrapolation. Advanced users can enable Protect sharp corners. Classic ignores it.

| Synthetic metric | Before | Protected |
|---|---:|---:|
| Heart maximum, mm | 0.231754 | 0.024339 |
| Heart mean, mm | 0.012039 | 0.006132 |
| Heart P95, mm | 0.028297 | 0.013875 |
| Seven-design mean, mm | 0.007860 | 0.006766 |
| Seven-design P95, mm | 0.024073 | 0.021722 |
| Seven-design nodes | 321 | 304 |

The first prototype misclassified smooth lobes and increased the heart mean. Straight-arm support checks and the uncertainty reserve corrected these regressions. Even with protection, the independent 12° spike remains unresolved at 0.263636 mm (noisy version 0.251925 mm). The guard rejected its candidate. The heart's horizontal dimension error rose from 0.000571 to 0.001028 mm and the earring symmetry error rose by 0.000123 mm. These differences are below 0.012 source pixel. Neither change increased maximum, mean or P95 deviation. See [independent controls](corners.json).


Task 3 passed 89 tests (three added), 48/48 ring loops, 21/21 other loops, 26/26 native designs, 24/24 filled silhouettes and 8/8 held-out cases in each engine. Advanced native IoU rose from 81.709% to 82.046%. No new segment failures. Classic measurements were unchanged.

## Task 4 design — distances in a tolerance band

Use uniformly spaced samples of each path, including both endpoints for open paths and one copy of the seam for closed paths. Subdivide total arc length into ceil(length / spacing) equal intervals. Default maximum spacing is 0.5 source px or 0.005 mm. A KD-tree computes nearest sample distances in each direction. At inclusive tolerance t, precision is the fraction of trace samples within t of reference samples. Recall is the reverse fraction. F-score is their harmonic mean, zero when both vanish. Symmetric Chamfer is the average of the directed means. Hausdorff and HD95 are respectively the larger directed maximum and larger directed 95th percentile. Sampled distances include discretization error. Use 1, 2, 3 px for raster inputs and 0.02, 0.035, 0.05 mm for calibrated synthetic CAD. Paint missed reference samples red and excess trace samples blue at 1 px. Keep IoU as a secondary metric. Empty references and failed fits are explicit unavailable measurements.

Supplied inputs have no verified physical scale. Standard ink and silhouette outlines are compared with the boundary of the input threshold mask. Centreline uses a separately thinned input skeleton before pruning. Region mode uses the boundary of enclosed background in the input. These are self-referenced measures and depend on thresholding. Different reference types cannot be ranked as if they shared a target. The generated synthetic cases instead use the known analytic designs sampled independently of rasterization. Held-out evaluations retain the clean coverage mask as reference.


### Task 4 validation follow-up

The full report exposed an arm crossing after subpixel correction on Round. Retry the two adjacent samples at shared nodes first (reported zero shift factor there), then halve corrections on conflicting edges up to eight times before restoring the source. Always revalidate. For independently fitted paths, an intersection can hide between mesh vertices. Require clearance greater than the sum of their interpolation error bounds before accepting disjoint edges. Otherwise revert to verified source spans. Shared nodes still use the sampled intersection check because their clearance is zero by construction.

### Task 4 results

`tools/distances.py` computes directed sample distances. `tools/designs.py` and `tools/design_report.py` emit the [interactive report](../build/designs/index.html) and [JSON](designs.json). `tools/gates.py` checks the full case inventory and scores. Use `python -m tools.gates "$HOME/Downloads/New folder"` from PowerShell with the project environment active. The archived Task 2 line-art comparison used raw raster differences.

| Gate | Before Task 4 | After |
|---|---:|---:|
| Automated tests | 89 | 101 |
| CAD loops per engine | 69/69 | 69/69 |
| Native and silhouette per engine | 26/26 and 24/24 | unchanged |
| Padded retries per engine | 2/2 | 2/2 |
| Centreline and Region per engine | 26/26 each | 26/26 each |
| Three tolerance bands, both engines combined | unavailable | 208/208 |
| Held-out standard per engine | 8/8 | 8/8 |

Advanced, self-referenced against each mode's own input target. All distances below are in original pixels.

| Image and mode | Precision @1 | Recall @1 | F1 @1 | Chamfer | HD95 | Max |
|---|---:|---:|---:|---:|---:|---:|
| Fine centreline | .9990 | .9380 | .9675 | .3617 | 2.1388 | 13.8683 |
| Fine region | 1 | .6089 | .7569 | 12.4464 | 133.2560 | 172.1833 |
| Bold centreline | .9986 | .9964 | .9975 | .3174 | .6848 | 2.4975 |
| Bold region | 1 | .9885 | .9942 | .2850 | .6622 | 3.4430 |

The fine pendant has major missing enclosures. The bold pendant's region boundaries have slightly lower Chamfer and HD95 against their own reference. Centreline preserves the stroke interpretation in both. The Round Classic centreline IoU changed from .864994 to .865392 under the common junction correction. All other Task 2 line-mode IoUs are unchanged. Legacy Classic measurements match the baseline. All eight independent inputs pass both standard engines, including border contact. The new tests cover identical, shifted, missing and extra paths, overlays, the two line panels, arm ordering and clearance between sampled curves.

## Task 5 design — synthetic capture envelope

Use the first seeded ring and all seven centred CAD designs from the existing benchmarks. Render at 8× coverage sampling, default 0.04 mm/px across 20.48 mm. Preserve the actual input polygons as lossless mm coordinates alongside PNGs with seed and effect metadata. The analytic recipe in tools.jewellery.designs and tools.bench.cases defines the shapes behind those polygons. Use one clean control and five nonzero severity levels per design, fixed random fields per design, and independently adjustable perspective, radial distortion, directional blur, read and shot noise, gradient, soft shadow, glare, texture and JPEG quality. Run Advanced with recovery and corner protection. Compare the result directly to unwarped CAD, including capture displacement. Reject topology and fit failures, count them in the denominator and leave gaps in the plots. Measure bidirectional edge distances at up to 0.005 mm spacing with arc-length weighting. Report the first tested failure of maximum error ≤0.035 mm per design, including failures at the clean control. This grid cannot establish a continuous limit or real camera accuracy.

### Task 5 implementation and measured limits

Run `python -m tools.synth` to regenerate the [captures and sidecars](../build/synthetic/), [severity plots](../build/synthetic/envelope.svg) and [measurements](synthetic.json). Default seed 137 increments by design. `--pitch` selects mm per pixel and `--limit` sets the scoring threshold independently of the fitting tolerance. Use repeatable `--effect radial=0 --effect glare=0.5` controls. Names are perspective, radial, blur, gaussian, shot, gradient, shadow, glare, texture and jpeg. Each multiplies severity by a factor from 0 to 1, default 1. The field size rounds up to whole pixels. `tools/render_cad.py` stores each input as full precision vertices before rasterization. Curved CAD in these tests uses the existing 4096-angle discretization. Adjacent JSON files identify the shared CAD file, SHA-256 of the PNG and camera parameters.

`tools/degrade.py` uses an inverse perspective and radial map with normalized coordinates. At full severity the denominator is 1 + 0.007u − 0.005v and radial coefficient 0.009. Horizontal and vertical blur sigmas reach 1.4 and 0.7 px. Peak shadow attenuation is 21%, glare adds up to 80 grey levels, texture uses filtered noise, read noise reaches 3 levels RMS, white corresponds to 4096 photoelectrons and JPEG quality falls to 45. Seeded Poisson draws vary with signal. These settings define a stress test, with no calibration to a particular camera.

| Maximum error in mm | Clean | 0.2 | 0.4 | 0.6 | 0.8 | 1.0 | First failure |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ring 01 | .00308 | .00438 | .01487 | .02731 | .03719 | .04774 | .8 |
| Oval seat | .00319 | .01120 | .03040 | .04385 | .06123 | .07608 | .6 |
| Thin wire | .00302 | .01472 | .03764 | .05485 | .07545 | rejected | .4 |
| Pendant | .00862 | .00763 | .02108 | .08785 | .13052 | .12784 | .6 |
| Earring | .02825 | .02920 | .06488 | .03767 | .07085 | .07659 | .4 |
| Floral | .04122 | .03446 | .03622 | .07314 | .07834 | .09026 | clean |
| Heart | .03038 | .03071 | .19668 | .23070 | .26892 | .25010 | .4 |
| Filigree | .03708 | .03681 | .04936 | .05786 | .06778 | .07775 | clean |
| Within .035 mm | 6/8 | 7/8 | 3/8 | 1/8 | 0/8 | 0/8 | |

No tested level passes across all designs. Floral passes at 0.2 after failing clean, so a single success does not imply a monotonic threshold. The heart error jumps at 0.4. At 1.0 thin wire has an incorrect opening count and is excluded from distance estimates but counted as a failure. This is an additional stress test with different inputs from the original seven-design run.

| Gate | Before | After |
|---|---:|---:|
| Automated tests | 101 | 121 |
| Existing CAD loops per engine | 69/69 | 69/69 |
| Native, silhouette and padded per engine | 26, 24, 2 | 26, 24, 2 |
| Scored image cases | 208/208 | 208/208 |
| Standard held-out per engine | 8/8 | 8/8 |
| New capture set, valid topology | unavailable | 47/48 |
| New degraded only, within limit | unavailable | 11/40 |

New tests cover rendering, seed replay, individual controls, chart gaps, saved truth, topology rejection and breakdown counts. The independent weights, pierced, touching, low contrast, inverted, rotated, noisy and thin cases retain their prior standard results. No application code changed for this task.

Replay check on this Windows environment matched all 106 files byte for byte, including all 48 PNGs, their sidecars, eight CAD references, results and the SVG. Repeat with `python -m tools.synth --out build/synthetic-replay`. The CLI writes results.json under the selected output directory. The docs/synthetic.json file is a snapshot of the default run.

## Metrology Task 1 design — attribution only

Stop after the study. No engine changes. Compare Advanced Standard with sharp corner protection, default area 0.05 mm² and 0.035 mm segment limit against known unwarped CAD. Render independent fractional pixel translations from three fixed seeds at paired settings. Use a disk, band, thin filigree, floral, heart and pronged seat. Vary one factor at a time around clean linear coverage at 0.04 mm/px, including six pitches spanning 0.005 to 0.05, Gaussian sigma 0–3 px, pinhole tilt 0–8° about y at 100 mm working distance, normalized radial coefficient 0–0.009, lighting, noise, JPEG and a blend from linear light to full sRGB. Also replay the existing combined captures. Use a separate 10 mm horizontal calibration bar exposed to the same factor. Compare measured pitch to nominal, keeping nominal pitch for tracing so bar estimation error cannot leak into boundary measurements.

A uses raw Otsu foreground pixel centres. B uses the actual mask after the 5×5 sigma 0.8 engine blur and Otsu, before profile refinement. C uses the retained refined samples including the existing profile smoothing and accepted corner recovery. D samples fitted primitives. Compare all four to CAD in mm. Also compare D to C. Include vertices and sample edges every ≤0.005 mm with arc-length weights. Sign forward nearest-edge distances positive outside target material and negative inside, reversing on the return pass. This handles shrinking openings as positive material growth. Record failures, loop losses and topology mismatches separately. A and B follow inside pixel centres and are expected to have an inward offset. Isolate the actual 50% isophote separately using a straight step, convex disk and thin bar. Report a clean fine-pitch control floor of 0.035 mm on a disk at every stage, and disclose all design exceedances.

Rank by paired change in final maximum deviation over the sweep. Report clean failures separately and identify the largest stage increase relative to matched controls. No physical measurements are available.

For the 40 original degraded frames also rerender paired counterfactuals, disabling only perspective, radial, both warps, blur, lighting, noise and texture, or compression in turn. Use identical CAD, seeds, resolution and severity. Compare pass counts using the existing synthetic scorer. A change in pass count measures interaction with the remaining effects. It cannot allocate a unique fraction of responsibility. Original synthetic perspective uses a projective denominator and has no recorded physical tilt angle.

### Acquisition parameters and reproducibility

Run from the project root using the pinned local environment. No input files leave the workstation. These are numerical benchmarks only. Run `python -m tools.synth`, `python -m tools.attribution`, `python -m tools.capture_ablation` then `python -m tools.attribution_report`. Run `python -m tools.gates "$HOME/Downloads/New folder"` for the image, held-out, jewellery and ring checks, and `python -m pytest -q` for tests. The raw JSON records all six levels, stage summaries, calibration readings, synthetic replays, controls and paired removals. The HTML viewer is self-contained. Rerunning a command replaces its own generated results.

- The independent sweep uses seeded uniform translations ±0.5 pixel on each axis (137, 211, 307). The field rounds 20.48 mm to the nearest whole pixel count. Black and white paints have linear levels 35 and 230 out of 255. Rendering uses 8× area coverage only as the image formation model. All localisation in the native study uses the resulting sensor samples. The solver receives no CAD, blur or perturbation parameters. Cached equal rasters at equal pitch share results only within a design and seed.
- The pronged seat has six 0.36 mm wide radial rectangles extending to 7 mm from the centre of a 5 mm outer radius seat with a 4.1 mm bore. Disk radius 6 mm. Band radii 5 and 7 mm. Other inputs use the original full-precision CAD polygons. The study measures those supplied vertices and straight edges, so there is finite polygon approximation to a perfectly analytic smooth shape.
- Linear blur is isotropic in pixels. Tilt uses inverse projection from sensor coordinates x,y in mm relative to field centre to plane coordinates x/(cos θ · d), y/d with d = 1 − x tan θ / 100. Radial distortion uses inverse multiplier 1 + k(u²+v²) with u,v normalized to half the field. Its maximum gives a 0.9% shift at the mid-edge. This is an illustrative camera range. No lens was measured. Radial and perspective remapping model image formation, with the output treated as the observed pixels. No corrective warp or image alignment is performed.
- Illumination gradient is the coefficient of u − 0.5v. Shadow and glare use the synthetic camera's elliptical Gaussian patches. Noise scales both read and photon components, and JPEG runs from uncompressed through quality 25. The gamma axis mixes linear codes and sRGB-encoded codes, from 0 to 1. Only the endpoints are linear and standard sRGB. It is independent of optical blur in the main sweep. The separate controls cross transfer function and blur.
- Calibration uses a second target at the same phase, displaced 2 mm horizontally from centre. A five-row mean and linear interpolation across the fixed half-contrast threshold recover the bar width in pixels. The recovered scale equals 10 mm divided by that width. The signed pitch error is recovered minus nominal. These are sensitivity tests of a two-point calibration proxy. A global scalar cannot eliminate position-dependent warp. Earlier combined captures used declared pitch without a calibration target.
- The measured signed statistic is the weighted sum of oriented distances in both directions divided by combined sampled length. Positive means excess material. Signed cancellation can mask large local errors. Nearby features can attract each other's nearest samples. Report counts alongside distances. Fitted arcs and splines use the existing 0.0002 mm tessellation budget. Independent clean and degraded samples use the same code paths. Native tracing runs first and the harness defers unused recovery mask generation until native failure. The original synthetic benchmark is also rerun with eager preprocessing to cross-check.
- The numerical 50% control integrates the vertical Gaussian across disk slices and then convolves horizontally at 64 samples per pixel over six sigma. For a straight edge the symmetric kernel bisects the transition. For a convex disk the local boundary retreats by y²/(2R), so taking the Gaussian second moment predicts inward σ²/(2R) to first order. The peak for a width w stripe is 2Φ(w/(2σ)) − 1. Below half contrast no 50% crossing exists. The sRGB check thresholds at the midpoint of encoded endpoints. These controls isolate the isophote from Otsu, pixel-centre contour extraction and gradient peak finding.

### Metrology Task 1 results

The [findings](attribution_findings.md) contain before/after tables and the revised Task 2 proposal. The [viewer](../build/attribution/report.html) and [measurements](attribution.json) cover 1,080 single-factor rows, 48 original captures, 280 effect removals and seven original CAD designs. The fine disk control passed all four stages. In contrast, all three fine heart placements exceeded 0.035 mm maximum against synthetic CAD. Both engines retained 69/69 CAD loops, 26/26 native traces, 8/8 previous held-out cases and 5/6 new stresses. Glare lost an opening. The 128 passing automated tests include six new harness checks. No physical measurements were made. The implementation following this study is recorded below.

## Task 2 design — camera profile and independent planar checks

Use a printable 14 × 14 ChArUco frame with 2.56 mm squares, central 8 × 8 squares blank, and a separate full board for multi-view lens calibration. This small-field target is distinct from the existing 10 mm sheet. Estimate focal lengths, principal point and k1/k2 on at least 15 distinct views. Report pixel reprojection RMS and metric plane residuals. Reserve every fourth internal corner ID from intrinsics and per-frame homography estimation. With at least 12 fit and six check corners distributed around the window, undistort landmarks and solve directly for the map to mm. Validate independent lengths over horizontal, vertical and oblique spans of at least half the window. Record signed errors, local central input pitch, check scatter and the chosen output sampling separately. Reject a frame if held-out RMS exceeds 0.02 mm or if the window is unsupported. A missing or rejected target requires manual two-point scale. No silently assumed DPI.

Map output pixel centres directly through inverse homography and lens distortion to the captured raster for one Lanczos resampling. Keep the map with preprocessing and export metadata, measure geometry on the rectified grid. Use the same camera projection for synthetic board and piece. Compare the actual corrected capture to its own uncorrected central crop and separately to historical no-target results. Verify tilt 0–8°, edge phase, noise, occlusion and reproducibility. Measurements refer to a synthetic plane only.

### Camera workflow and definitions

Use the project Python environment. Generate `python -m tools.calibrate frame full.png` and `python -m tools.calibrate frame window.png --window`. Print at 100% with no driver scaling. The entire sheet is 40.96 mm square including its margin, and each square must measure 2.56 mm. Check both axes independently. The older 10 mm calibration sheet has a different layout. Capture at least 15 different tilted full-board views with the same lens, focus, resolution and orientation. Run `python -m tools.calibrate profile lens.json view01.png view02.png ...` with the actual file list. Keep the profile local. Photograph the jewellery within the blank window, exactly coplanar with the printed surface. Open that photo and choose **Rectify with camera profile**. Choose an output grid spacing from .004 to .2 mm/px. A finer output grid never adds sensor resolution. Automatic correction cannot remove out-of-plane parallax.

The five-term OpenCV lens model fixes tangential terms and k3 to zero. Fit RMS is a training residual. Separate reserved points provide check RMS in pixels and plane millimetres. On the photograph, corners are refined in 5 px half-windows. The homography maps undistorted pixel centres to board mm around the centre. Output x,y use the upper-left of the central window with y down before CAD axis conversion. With n = round(19.2 / pitch) after the window guard, metric output starts at (−n·pitch/2, −n·pitch/2) in board coordinates. The Transform holds this offset, lens, grid and homography. Trace preprocessing reverses its own pad and enlargement into this corrected grid before applying grid pitch. The project stores the corrected raster with the camera mapping. Recalibration or a new image clears the old verification. Reopen the original to rectify again.

Input pitch is the reciprocal square root of the absolute central area magnification in undistorted pixels²/mm². The two directional pitches are also recorded. Tilt ground truth for the central area pitch is nominal pitch divided by √cos(tilt). Uncertainty denotes input pitch times the standard deviation of fractional errors in independent long spans. These spans share points, so this is a descriptive scatter, not a confidence interval. The 0.02 mm held-out RMS rejection threshold is a configurable acquisition check. It cannot guarantee a particular error on the object's edges.

Run `python -m tools.synth --target` and `python -m tools.synth --target --pitch .01 --out build/synthetic/fine` for the separate 40-image sets, followed by `python -m tools.target_report` and `python -m tools.metrology_holdout`. Each synthetic rig has focal lengths twice the sensor width, centred principal point, k1 = −.32, k2 = .1 and 16 training poses with seed 185. Tilt is 8° times severity. Remaining effects use the existing model across the whole board. Warp generation is shared by the target and piece. For every observation compare its central crop at nominal pitch with the production single-pass correction. Background lighting patches are in frame-relative coordinates, so these are new exposures. Historical no-target results remain under build/synthetic.

**Window guard.** In the first raw-crop trial the sensor saw the printed frame inside the nominal blank area after projection. Reserve a quarter square (0.64 mm) on all four sides, leaving a 19.2 mm centred work area for both paths. The working grid uses n = round(19.2 / pitch) with the same centre. Subtract the known crop origin from the CAD reference, without any fitted registration. Warn users to keep parts within that work area.

### Task 2 results at the original 0.04 mm/px pitch

| Check | Before | After |
|---|---:|---:|
| Same 40 photos, D vs CAD max ≤ .035 mm | 3/40 central crop | 24/40 corrected |
| Historical no-target D vs CAD | 11/40 | 11/40 |
| Independent tilt lengths, maximum relative error | unavailable | .074871% |
| Central pitch error at 0–8° | unavailable | .009634% max |
| Automated tests | 128 | 138 |

16-view training RMS .11215 px. Reserved points .11449 px and .005526 mm RMS. The worst degraded-frame pitch error is .005624% and the largest held-out span error .091795%. Resampling the test edge through the full projection and correction moved the crossing by at most .034314 px (.001373 mm) across eight offsets, below the .05 px test ceiling. This is a sampled test, not an assertion of zero displacement. The corrected pass count equals the 24/40 historical no-warp rerender, on different inputs. Mean and P95 rose for floral-1, maximum rose for heart-1 and heart-3. No pass was lost. The 1,080 attribution rows, 69/69 loops, all 208 supplied comparisons and old 8/8 plus 5/6 stresses match previous reports. No physical validation. The [additional holdout](heldout_metrology.json) passes tilted, occluded, spike 24°, spike 38° and coarse band. Heart 811, heart 949, spike 13° and corner glare exceed the end-to-end CAD target (.081107, .085945, .229642 and .325287 mm). All nine are topology-valid.

## Task 3 design — allocate the requested end-to-end tolerance

For an optional Advanced Standard budget, request T and reserve calibration plus measurement allowances before fitting. Keep legacy settings untouched when disabled. Estimate profile location scatter from observed normal-gradient peak positions relative to the smoothed contour, in native pixels. Add a resolution term measured from smooth, clean A–D controls. Reserve worst independent fiducial length residual in mm or a user-entered allowance. Unknown calibration must remain unverified. A positive fit floor prevents an impossible fit request. Report the linear sum for a conservative allocation decision, and RSS only as a comparison since the terms can be correlated. Estimates are not hard upper bounds. Compare the same stored C samples at .035, .020, .015 and .010 mm. Measure controls, tangent continuity, analytic primitives, symmetry, failed fits and distances to synthetic CAD at the original and fine pitches.

### Task 3 allocation details

In Advanced Standard, the optional **Allocate end-to-end budget** checkbox requests T in mm. The existing fit setting establishes C once. On the accepted C loops, sample normal profiles at −2, −1, 0, 1, 2 pixels on the input grayscale grid using bilinear interpolation. Fit a parabola to the three centred absolute gradients at −1, 0 and +1. If the centre does not dominate, charge a one-pixel residual. Use the 95th percentile absolute peak offset in mm. The measurement allowance is the larger of that residual and .32 times the larger of sensor and working pitch. The .32 factor rounds up the worst measured fine disk and band C maximum from .001594 mm at .005 mm/px. This preliminary smooth-edge estimate does not cover unresolved tips. Calibration allowance is the maximum absolute reserved-span length error, or unknown if no target check is available. An unknown term is excluded from the displayed subtotal and prevents an allocated status.

Fit allowance = max(.005, min(fit cap, T − calibration − measurement)). The .005 mm numerical floor matches the fine CAD comparison sampling step, preventing an impossible request from producing a zero tolerance. The cap is user controlled. The sum uses the entire fitting allowance. RSS equals the square root of the sum of squared allowances. Only the linear estimate is used to assess allocation since each term could act in the same direction. This is an allocation status, not a measured accuracy certificate. All refits must pass topology and per-segment checks against C.

Run `python -m tools.budget_study` for the [curves](../build/synthetic/pareto.svg) and [numbers](budgets.json). G1 counts segment junctions with tangent mismatch at most 1°, including the seam. Single closed primitives do not contribute junctions. Count symmetry snaps that would be eligible on each measured loop separately using the same tolerance. This is a potential loss metric, as the actual fixed-C trials keep symmetry off. Record line, arc, circle, ellipse and spline counts. Flag every node count more than 25% above its baseline.

### Fixed-contour results

| Fit cap D vs C (mm) | Original seven nodes | G1 joins | Eligible symmetry loops | Floral D vs CAD max | Filigree D vs CAD max | Worst fine D vs CAD | Fine nodes |
|---|---:|---:|---:|---:|---:|---:|---:|
| .035 | 304 | 66/130 | 8 | .040965 | .039175 | .033464 | 746 |
| .020 | 363 | 52/167 | 6 | .027226 | .025780 | .019199 | 881 |
| .015 | 413 | 74/192 | 5 | .027226 | .024011 | .014580 | 1020 |
| .010 | 522 | 103/250 | 1 | .027226 | .020483 | .009411 | 1138 |

All 52 fits passed. The original seven kept 13 circles and two ellipses at all settings. Arc counts rose 49 → 77 → 98 → 149. Splines changed 53 → 50 → 52 → 52. The .020 cap brings both original cases below the .035 mm CAD target at +19.4% total nodes, with a reduction in G1 join rate and two fewer eligible symmetry snaps. **Node growth above 25%** occurred on the original heart (+60%, unchanged .024339 mm maximum) at .020, and on heart, floral and filigree at .015 and .010. Aggregate growth at the two tightest caps was 35.9% and 71.7%. Among fine-pitch cases, all three filigree phases exceed 25% growth at .020, and all six cases do so at .015 and .010. No tested tighter cap increased D vs CAD maximum, mean or P95 over its matching .035 fit. These are controlled fits on the same measured data. They cannot guarantee the requested end-to-end accuracy on another capture.

### Additional camera validation at fine pitch

The additional 40 captures at .01 mm/px improve from 3/40 before to 35/40 after production correction at .035 mm maximum D vs CAD. No fine-pitch case increased D vs CAD maximum, P95 or mean. All five misses are hearts with maxima .08010, .09004, .09860, .10670 and .11856 mm. At 0–8° the maximum pitch error was .000996% and independent span error .018176%. On the degraded observations the worst pitch error was .000925% and maximum individual span error .025294%. See [camera data](calibration.json) and [paired captures report](../build/synthetic/calibration.html). Reprojection errors describe landmarks and do not measure manufactured parts.

### Repeated validation protocol

For each milestone, rerun the full suite, `tools.gates`, `tools.attribution`, `tools.attribution_report`, `tools.synth` and `tools.metrology_holdout`. The baseline invocation of the synthetic, attribution and supplied-image tools intentionally preserves old settings. New opt-in modes have their own paired comparisons. The gate report IDs are identical when these JSON files reproduce their earlier byte sequences. The additional holdout uses its saved 9 case IDs, the original .035 mm D vs CAD criterion and a separate pass count from the 14 original and stress topology tests.

## Task 4 design — phase and rotation stability

Test a 12° spike, 30°, 60°, 90°, 120° and 150° vertices and a semicubical cusp at 12 subpixel offsets per rotation, four rotations and .01 / .04 mm per pixel. Preserve physical shape size across pitches. Compare the marked CAD vertex to the nearest fitted boundary and count a detected turn only within the local search window. For each fixed shape, pitch and rotation report the maximum minus minimum across all phases. Set the spread limit **before evaluation** to .035 mm (one requested end-to-end allowance), including flagged cases. A warning cannot turn a miss into a geometric pass. Include all three fine heart phases and the warp-removal example separately.

Add an opt-in Advanced Standard path. Estimate optical blur from resolved edge profiles. Fit the two arms independently by orthogonal regression at multiple distances and compare their inferred intersection, opening and residuals. Prefer the lowest residual consistent intersection. Refuse to extend across an unresolved tip, preserve measured samples and log the alternatives. For an ideal blurred wedge, the centre intensity fraction at axial depth zσ equals the Gaussian expectation of Φ(z − |Y| cot(θ/2)), with Y standard normal. Solve for half contrast. Add a pixel discretization allowance to the review estimate. Compare the point prediction to actual missing length, quantify warning recall and false alarms separately. Use amber tip overlays, hover tooltips and the export sidecar. Prediction on a curved cusp is only a local approximation.

Task 3 validation completed before the corner changes. Tests rose from 138 to 141. The original CAD loops, supplied cases, both previous held-out sets, 1,080 attribution measurements and original synthetic cases retained identical files. The new nine probes retained the same five passes and four misses listed for Task 2.

### Task 4 measurements

Use **Advanced → Standard → Stabilize and review tips** for the optional native path. It supersedes the earlier corner heuristic on that trace. Standard mask recovery reports when native tip checks were unavailable. The saved loop records keep each alternative and its arm residuals. Amber warnings describe the original measurement and should be revisited after manual edits.

`engine/tips.py` uses median turning evidence at 5, 9 and 14 samples with a 21° turn cutoff and 12-sample separation. TLS spans 10, 16 and 22 skip the first three samples. At least two must agree in angle within 5° and location within .6 px, each with ≤.2 px arm RMS. A 4 px shift ceiling and model prediction limit prevent unsupported extension. For narrow features, integrate native transverse profiles at quarter-pixel sampling and compare linear and semicubical width laws over 16, 24 and 32 samples. Flat width or less than half usable support is rejected. Accept consistent semicubical intercepts with lower residuals. Otherwise for a strongly eroded wedge with consistent width growth use the fitted half-height location, keeping the hidden apex out of CAD.

Estimate sigma from the median second moment of monotone normal profiles, subtracting 1/6 px² for linear interpolation. Include the engine blur in quadrature for digital contour estimates. For an unresolved width crossing use native sigma. The warning allowance adds half a pixel diagonal. This is an estimate, not a guaranteed bound. For a supported semicubical law the estimated retreat is the displacement of the observed sample. The independent optical check samples the original raster on the exact CAD axis. It is a different reference from the final fitted D tip.

Run `python -m tools.phase_study` then `python -m tools.tip_report`. The [phase data](phase.json) contain every individual error and flag, and the [additional probes](tip_holdout.json) use the optional path. Each group has 12 phases. The table reports the worst group spread and the worst designated tip distance from exact CAD to the fitted D boundary over both pitches and all rotations.

| Shape | Old spread mm | New spread mm | Old peak mm | New peak mm | Individual increases / 96 |
|---|---:|---:|---:|---:|---:|
| 12° | .099472 | .016972 | .268864 | .184116 | 0 |
| 30° | .115720 | .019654 | .117228 | .020253 | 28 |
| 60° | .004378 | .005719 | .004711 | .005951 | 45 |
| 90° | .015686 | .014955 | .015891 | .017245 | 55 |
| 120° | .003440 | .004642 | .003655 | .004933 | 45 |
| 150° | .032940 | .018817 | .033813 | .018969 | 49 |
| Cusp | .305937 | .000988 | .405933 | .002923 | 0 |

All 672 designated turns were detected and topology-valid. All 56 spreads were below .035 mm. 94/94 excessive tip errors were flagged, with 154/578 false alarms (26.64%). Every miss of the geometric target was a 12° spike. At .01 mm/px the average predicted 12° shortening was .04522 mm and the native optical crossing measured .04596 mm (MAE .00456 mm). At .04 mm/px those were .18416 and .18339 mm (MAE .01718 mm). The post-fit signed axial retreats were .04007 and .16349 mm. The optical estimate overpredicts on broader corners because of the extra contour blur. At .04 mm/px the 30° prediction .11209 mm exceeded the native .07526 mm. All controls are in optical_controls in the JSON.

The three original fine heart phases improved in D vs CAD maximum from .048880/.054163/.056128 to .015274/.014751/.014983 mm. For heart-1 the old selector accepted 29 controls and improved pixel disagreement from 262 to 173. Without warps the 30 → 32 control increase exceeded the 2% legacy budget despite disagreement improving from 263 to 135. That flipped the old error from .030713 to .196787 mm. The optional path gives .033952 (+.003239) and .034608 mm respectively, both below .035 mm against CAD. Some individual corners remain less accurate, including 60°, 90° and 120° peaks. The old selector and Classic are still available.

Additional Task 4 probes with tip stabilization enabled retained 8/8 original and 5/6 stress topologies, with the same edge-glare miss. The nine newer CAD checks improve from 5/9 to 7/9. Both extra heart placements now pass at .013933 and .014402 mm D vs CAD maximum. The 13° spike improves from .229642 to .133902 mm but still misses. Corner glare worsens from .325287 to .346646 mm. The two controlled camera shots and coarse band are unchanged. The 24° and 38° spikes improve. These checks are part of `python -m tools.metrology_holdout`.

## Task 5 design — empirical floor and conservative review status

Measure the 95th percentile of pixel-normalized errors with equal total weight for four experiments: all clean resolution sweep C maxima (including difficult tips), independent landmark RMS values from the 80 camera captures, all 13 fixed-C tightest fit end-to-end maxima, and phase-study D errors for unflagged tips. Treat each study as a group so repeating hundreds of phases cannot overwhelm the independent camera sample. Use that factor k times the larger of input and output pitch. This is a mixed empirical screening estimate, not a physical or worst-case guarantee. Reject verification for missing fiducial evidence, failed checks, manual edits, failed fits, unresolved tips, weak boundary samples or an incomplete budget. Distinguish calibration checks from actual physical error in Qt and JSON. Recommend at least ceil(25.4 k / T) DPI under flatbed assumptions. Preserve previous public outputs while adding a separate per-pitch study.

Task 4 validation reached 147 passing tests, up from 141. All 1,080 baseline stage measurements, 208 supplied rows, 69 CAD loops per engine, no-target captures and earlier 14 held-out cases retained their settings and report hashes. The nine additional baseline probes still passed 5/9. Results for the optional feature were recorded separately above.

### Task 5 evidence and use

`python -m tools.synth --pitch .01 --out build/synthetic/fine` generates the additional no-target set. `python -m tools.resolution` computes the [coefficient and comparisons](resolution.json). Four equal-weight groups contribute 108 measurement observations, 80 independent checks, 13 tight-fit cases and 424 unflagged tip observations. Within-group P95 values were 6.68088, .12784, 1.86466 and .28133 px respectively. The weighted empirical 95th percentile of the combined observations is **1.8821480011896647 px**. The curve measurements include the difficult heart phases. For transparency this statistic mixes RMS and maximum error observables and does not assert 95% coverage for any design. The coefficients are reproduced by an automated test. They do not determine the acceptance threshold used to measure synthetic CAD error.

| Input pitch | Estimated floor | No target D vs CAD | Raw paired crop | Rectified paired crop |
|---|---:|---:|---:|---:|
| .04 mm/px | .075286 mm | 11/40 | 3/40 | 24/40 |
| .01 mm/px | .018821 mm | 12/40 | 3/40 | 35/40 |

All pass counts use .035 mm maximum end-to-end D vs CAD and valid topology. The no-target and fiducial captures use different acquisition models. Only the last two columns compare the same sensor exposures. The extra fine no-target images increased mean/P95/max on 28/24/17 of 40 cases. Heart-1 lost a pass, as did the clean heart outside that denominator. See worse_at_fine_pitch in the JSON for every image and metric. Increasing sampling density does not fix camera displacement.

`engine/verification.py` uses the coarsest of the output grid and central input axes. A .035 mm request recommends 1366 DPI or higher on a flatbed. The warning triggers strictly below the estimated floor. At equality the other gates still apply. Without an explicit end-to-end budget, the fit setting provides only a screening comparison. A Verified status covers trace checks only. A target check with at least six reserved corners must pass, topology and fit must be valid, no manual edits or uncertain tips may remain, no confidence score may fall below .5 and the linear budget must fit. UI and export use the same decision. Physical error is unavailable.

On the first degraded target ring, selecting stabilized tips and a .015 mm fit cap with a .035 mm end-to-end request gave a .035000 mm predicted linear allocation on the coarse grid. Despite that allocation, the .075309 mm input-based floor correctly forced **Needs review**. On the fine grid the allocation was .020412 mm, the floor was .018829 mm and the same trace checks passed. Neither result measures physical error. The uncalibrated control fails independently of its sampling pitch.

A separate diagnostic reran only the five missed .01 mm/px heart PNGs under build/synthetic/fine/targets. Use the saved profile, native Advanced Standard at .035 mm, stabilized tips, request .035 mm and cap .015 mm, with the largest absolute independent span residual for calibration. Against each saved synthetic CAD outline the new D maxima in order were .006794, .008077, .093633, .010152 and .006592 mm. The third improved from .09860 mm but still failed. All five retained **Needs review**. This selected subset does not establish an aggregate success rate for combined settings.

## Task 6 design — local evidence in Advanced Standard

Keep the diagnostic optional and operate on the grayscale source after any camera correction. Use a robust background estimate and its median absolute deviation to isolate connected bright excursions and clipping near boundaries. Ordinary white paper is insufficient evidence. Compare the normal profile with a monotone step of the observed scene contrast and reduce the confidence of contaminated samples. Only interpolate short gaps with clean anchors, support at the interpolated location, nearly parallel tangents, no protected corner, bounded displacement and valid nesting. Retain original C for fit checks. Leave missing openings unresolved. Review flags block verification even after interpolation.

Probe narrow ridges directly in the source, including faint features outside the threshold mask. Fit the difference of two Gaussian CDFs to the transverse signal, jointly estimating centre, width and blur using an independently supported ink plateau. Reject inadequate support, competing edges, poor conditioning or high residuals. Retain accepted dimensions as measurements in the review report without inserting speculative CAD strokes. Test subpixel centres at and beyond sigma 2.4 px with and without a reliable reference. Compare geometry with the disabled path on all original, stress and new inputs. Leave gamma handling unchanged because this option has no independent encoding evidence.


### Task 6 evidence and limits

Task 5 finished with 150 tests (+3). All six baseline reports including attribution reproduced their previous hashes. The additional probes retained 5/9 default passes and 7/9 with stabilized tips. The verification label affects reporting only.

Choose **Advanced → Standard → Review glare and thin strokes** to run the checks after fitting and optional budget allocation. Inspect **Edge strength** and the profiles object in the export report. Coordinates in that object refer to the original measured image grid, after any rectification and before CAD axis conversion. They do not track subsequent node edits. Unresolved profiles force review. Run `python -m tools.profile_study` to reproduce [the measurements](profiles.json).

* For dark ink, take the border median as paper and 1.4826 times its median absolute deviation as background noise. Seek positive excursions over max(6 grey levels, 5 noise deviations) surviving a 3 × 3 opening. This catches clipped patches where paper has headroom. It cannot distinguish specular reflection from fully clipped white paper, nor detect glare reliably on a bright foreground. Within four pixels, weight edges by net profile rise divided by the larger of total variation and the 99.9th percentile ink depth. Below .85 multiply strength by half that ratio.
* Interpolate at most three consecutive samples flanked by clean support. Require tangent variation ≤15°, no overlap with a protected corner window, displacement ≤.5 px and ≤ the fit allowance, and a measured step ≥15% of estimated contrast. Skip symmetry-constrained loops. Recheck the proposed fit against C, validate the entire topology and keep warnings. No interpolation was accepted on the held-out glare inputs. The short-gap test exercises a supported interpolation and rejects missing support, protected corners and long gaps.
* The edge-glare fixture retains **six** of seven openings in both engines. The specular patch removes the separating wall from the mask. Two runs of 19 samples are suspect. Closing the wall would require creating an unsupported boundary. The 12 affected samples near the separate glare corner also exceed the bridge limit. Both remain failures. No new passes, lost passes or changes in sampled geometry occurred on the 23 inputs. Neither glare failure was incorrectly certified.
* Seek ridges below 56% contrast with at least 6 grey levels and six estimated noise deviations of signal after smoothing. Sample a representative maximum per 12 px tile in the direction of strongest negative curvature. Require support 3 px along the tangent. Fit 25 native transverse samples to a Gaussian-blurred stripe. Bound centre displacement to ±1.5 px, width .1–8 px and sigma .6–4 px. Require an independent ink plateau with at least nine positions surviving 7 × 7 erosion at 95% of peak. This assumes common ink contrast. Missing reference, active bounds, poor residuals, condition number above 100,000, centre standard error above .2 px or width uncertainty above 10% preclude reporting a dimension. The estimator can miss low-signal, crowded or short strokes. A fully blank trace cannot start this review.
* For a quantized 3 px stripe, three phases and sigma 2.4, 3 and 3.5 px, **0/9** images gave a half-contrast crossing. The model measured six locations on each image. Across 54 samples, maximum absolute error against synthetic stripe truth was .016452 px for centre and .013316 px for width (rounded up). Removing the independent reference produced uncertainty flags without dimensions. These are review measurements only. No stroke was inserted. The optional gamma experiment was omitted.

### Held-out ledger

For Tasks 2 through 6 the unchanged baseline uses the same settings on every run. P and F denote pass and fail. The original eight and stress six require correct outer and inner counts and passing fits against the measured contours. Their results apply to both engines. The last nine require valid topology and maximum D vs synthetic CAD ≤.035 mm. The tips column uses the separate Advanced Task 4 option. Profiles uses Advanced Task 6 with tips off, isolating that change. Task 3's fixed-C allocation trial is reported separately. Neither a pass in this table nor a passing budget is a claim about physical dimensions.

| Input | T2 | T3 | T4 | T5 | T6 | Tips | Profiles |
|---|---|---|---|---|---|---|---|
| weights_3_6_12 | P | P | P | P | P | P | P |
| pierced | P | P | P | P | P | P | P |
| touching | P | P | P | P | P | P | P |
| low_contrast | P | P | P | P | P | P | P |
| inverted | P | P | P | P | P | P | P |
| rotated | P | P | P | P | P | P | P |
| noisy | P | P | P | P | P | P | P |
| thin_1 | P | P | P | P | P | P | P |
| heavy_blur | P | P | P | P | P | P | P |
| very_low_contrast | P | P | P | P | P | P | P |
| strong_gradient | P | P | P | P | P | P | P |
| edge_glare | F | F | F | F | F | F | F |
| gamma_inverted | P | P | P | P | P | P | P |
| rotated_filigree | P | P | P | P | P | P | P |
| tilted | P | P | P | P | P | P | P |
| occluded | P | P | P | P | P | P | P |
| heart_811 | F | F | F | F | F | P | F |
| heart_949 | F | F | F | F | F | P | F |
| spike_13 | F | F | F | F | F | F | F |
| spike_24 | P | P | P | P | P | P | P |
| spike_38 | P | P | P | P | P | P | P |
| coarse | P | P | P | P | P | P | P |
| corner_glare | F | F | F | F | F | F | F |

See [original](heldout.json), [stress](heldout_stress.json), [nine additional exposures](heldout_metrology.json), [tip option](tip_holdout.json) and [profile review](profiles.json). The six additional stress cases and nine newer probes remain separate from the original eight.

### Desktop checks and error references

The source Qt workflow opened the fine ring through its camera profile with stabilized tips, profile review and budget allocation enabled. A saved project retained the settings. The exported SVG sidecar reproduced the panel's verification decision and .020412 mm linear estimate. The Windows executable passed its offscreen smoke test with DXF, SVG and 3DM export and read-back.

At the screenshot's 600 DPI setting and .040 mm fit limit, the supplied gateway pendant still reproduces the strict frame rejection with automatic preprocessing disabled. The two chain strokes meet the top edge. With automatic preprocessing, Classic returns 168 loops (147 inner) and Advanced with profile review returns 165 loops (144 inner). Their maximum D vs C errors were .039941 and .039931 mm respectively. Here C is derived from the recovered mask. These are fit checks only. Inspect closures along the image edge. No missing length can be reconstructed. The DPI setting has no independent calibration on this JPEG.

| Reference | What was established |
|---|---|
| C vs synthetic CAD | Original floral and filigree measurement maxima .020011 and .016853 mm |
| D vs C | All 52 fixed-contour refits passed their selected fit limits |
| D vs synthetic CAD | With the .020 mm cap, maxima on the same two designs fell to .027226 and .025780 mm |
| Calibration vs simulated scale | Through 8° tilt the worst independent relative span error was .074871% coarse and .018176% fine |
| Physical error | No external dimensions or certified device measurements were supplied |

The full methods are above. Reproduce the new checks with `python -m pytest -q`, `python -m tools.metrology_holdout`, `python -m tools.resolution` and `python -m tools.profile_study` after generating the referenced captures and study reports. Use the repository Python environment. Run `build.ps1` to package the local Windows build.

Task 6 finished with **157 passing tests** (+7). The original 24 rings and seven other designs retained all 69 loops per engine. The four supplied designs retained all 208 comparisons. The original synthetic results, 1,080 attribution rows with the combined report, designs, CAD benchmarks and both legacy held-out reports reproduced their earlier SHA-256 digests. Two runs of the separate profile study produced the same bytes. The profile option left all 21 non-glare and both glare geometries unchanged in the held-out ledger, with new review flags on the two glare cases. Physical accuracy remains unknown.
