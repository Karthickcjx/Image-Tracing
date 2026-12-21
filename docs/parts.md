# Parts design and validation

The original validation ledger is retained for comparison. The current [interactive report](../build/parts/index.html) shows 152 closed parts, 28 open curves and 32 dashed completion suggestions. See the Task B–E sections for the current scoring, review and export rules.

Parts is a separate Advanced workspace. The existing outline, region and graph outputs stay unchanged. Use source millimetres with y down. The drawing has no verified scale. Its report uses an explicit nominal .03 mm/pixel. Never align this image with the different Rhino version.

Before measurements, set the synthetic acceptance test to strictly above 95% recall and precision through 30% hidden, with a .035 mm maximum visible boundary error against synthetic design truth. Match one-to-one by maximum visible polygon IoU (minimum .50). Measure both directions on observed outline runs, excluding occluder closure chords and modelled intervals. Count missing parts separately and report inference error and coverage separately. Test 0 to 60% hidden at multiple stroke widths. Keep an independent composition aside. No physical reference is available.

1. Read native 3DM curves from the component near the model origin. Exclude the distant lettering, dimension and planes. Sample parametric curves and use strict geometric containment for hierarchy.
2. Work on the preprocessed native mask. Join only skeleton endpoint pairs within the configured Euclidean distance, logging endpoints and distance. Extract bounded faces and recover the drawing axes. Use medial widths for stroke bodies.
3. Estimate descriptors and label conservatively. Compare local tangent continuity on shared interfaces. Complete only supported interruptions with tangent-continuous splines, retaining the visible cell and unresolved flags. Keep facet lines open.
4. Export one polyline object per boundary with embedded identifiers, hierarchy and completion intervals. Reopen and compare geometry, units, layers and metadata before publishing. Keep a separate editor history and audit trail.


## Junction diagnostics before circular refitting

The initial cell comparison had eight visible misses among the 192 low-overlap truth objects. Three were the front bead at a touching or crossing stroke. Their medial axes showed a short spur, while the 90th percentile circle residual stayed below one pixel. For a round candidate involved in a junction, test a least-squares circular fit only when the 90th percentile residual is at most one pixel and the entire correction stays within half the measured stroke plus half a pixel of sampling uncertainty. Keep the measured cell for inspection. Skip inferred parts, and retain all original cases for comparison. This is a geometric fit and cannot restore a separated fragment.


## Using the workspace

Open line art, confirm the scale, then click **Parts** beside the canvas tools. The dialog asks for a gap limit in mm. Zero disables joins. Foreground, threshold and minimum area come from the main window. Parts runs independently of the current outline, centreline or region result. Scale is inherited from the open image, including any rectification already applied. The offline report uses .01 mm² minimum area. To reproduce the supplied PNG in the desktop set .03 mm/px (846.67 nominal DPI), .01 mm², automatic threshold, automatic polarity and zero gap. The source has no DPI evidence. Do not use these dimensions for production.

The list starts with the lowest confidence. Hover for area and flags. Click a boundary or a row and scroll to zoom. Teal shows observed parts, red shows low confidence, blue shows selection and amber marks an inferred bridge. Violet lines represent detail. Checkboxes affect preview only. Export includes hidden parts. Unaccepted bridges are excluded from export. The old nominal Tikka CAD files predate this check and must not be used as verified dimensions.

* Rename or relabel one row. Front and Back change its stacking order. Delete removes selected parts and their associated detail.
* Ctrl-select two touching or overlapping parts and merge. The union must produce one valid ring. Split with two clicks on opposite sides. Redraw by clicking the start, replacement points and end, then right-click or press Enter. The shorter boundary run between the projected endpoints is replaced. Escape cancels the drawing tool.
* Accept keeps a flagged bridge and its recorded range. Reject restores the measured cell. Editing an outline manually replaces its completion status. Ctrl+Z and Ctrl+Y step through session history. The export sidecar stores the actions, including undo and redo. The separate Parts session is not embedded in the host .jewel project. Export before closing.

## Evidence, parameters and limitations

**Reference.** `python -m tools.rhino_reference` reads the Tikka model from Downloads, or accepts a path. The source was only read. Its lettering curves start more than 100 mm to the right of the model origin. That crop is specific to this reference. Ignore non-curves. Sample 32 intervals per native span and preserve PolyCurve segment counts or the native span count for single curves. The [sampled reference](reference_tikka_parts.json) has 161 curves on two layers spanning 31.6584 × 85.9455 mm, 144 closed, 17 open, and median sampled closed area 2.9933 mm². Counting larger polygons containing each start point reproduces 91 / 40 / 8 / 5 at depths 0–3. Complete polygon coverage gives 136 / 4 / 1 / 3. Some curves cross or coincide. The smallest larger covering polygon defines the parent. Coverage of the first vertex alone would confuse overlap with containment.

**Cells and bodies.** Work on the padded native grid after polarity and threshold selection. Thin the ink and pair free endpoints nearest first without reusing an endpoint. The Euclidean centre-to-centre limit is stricter than measuring the blank space alone. Each join records its pixel endpoints and distance in pixels and mm. No morphological closing is applied to the whole drawing. Thinning gives the outline axis for the four-connected bounded background cells. Use the outer perimeter of each face and preserve independent nested faces. Reject areas smaller than the configured minimum or three squared median medial radii in pixels. A thin separator by itself does not make a part. A wide medial run must have radius at least 3 px and twice the typical radius. Grow its medial disks back within the ink, rejecting short or tiny bodies. Isolated broad ink without a cell uses its exterior. This method can miss a short wide run or confuse a filled motif with a band. Discarded cells are counted. An open mark that never creates a cell can remain an open centreline.

**Descriptors.** Measure oriented aspect ratio, area, circularity, convexity, reflection IoU about the major axis, centroid taper and turning on 64 equal-arclength samples. Record relative size, body evidence and parent area ratio. Roundness, elongation, taper and concavity drive the rules in engine/parts.py. Contextual checks look for small caps above large round forms and concave frames wrapping a stone. Unrecognised candidates remain other. Scores rank review priority and have no calibrated probabilistic interpretation. The original review threshold was .55. Task B replaces that rule.

**T-junctions.** Compare samples along the two incident cell perimeters within 1.65 px. Require six samples of contact, ten remaining, average continuation cosine ≥.64 with at least .28 advantage and both ends above .24. Use the continuing stroke as the foreground. Resolve ordering strongest first and flag inconsistent cycles. Model only the longest common interface on each pair. Leave ambiguous or long gaps closed along the visible cell. Limit an inferred run to 42% of sample count. Fit a cubic with collinear endpoint handles along the measured chords. Reject unsupported tangents, crossings, loss of over 1% of observed area, growth past 2.25× or a bridge outside a 2 px buffer of the occluder. Keep at most one bridge per part. This is a local heuristic. Several fragments of one hidden part can remain separate. Cubic tangent continuity applies to the saved analytic bridge. For interoperability, the output polylines approximate it to a chord sampling setting of .08 px. The stored intervals refer to travelled mm along the serialized outline from its first vertex, including the closing edge. The report keeps the original closed visible outline, bridge control points, sampled path and review flags.

**Stone detail.** Reuse the centreline graph adjacency and path walk. With typical width ≥4 px, group at least three near-straight branches of width ≤68% of the typical width, close within 1.65 stroke widths. Associate cells overlapping the network hull and touching its branches. Accept a single sufficiently convex union that covers the branch network within one stroke width. Merge internal subdivisions and retain simplified open line chains under their owner. The local buffer when dissolving facet cell seams operates on the selected cells only. Equal-weight facet ink, short segments and discontinuous edges can be missed or counted separately. A stone label is a hypothesis.

**Export.** The CAD coordinate transform reverses y about the image height. SVG uses a metric viewBox with y down. DXF writes LWPOLYLINE with FILIGREE XDATA, SVG writes grouped polygon/polyline objects with data-part attributes and 3DM writes PolylineCurve with Filigree user text. Metadata carries name, ID, parent, z order and inferred intervals. Open curves identify the owner. Validate each boundary separately because overlap is intended, recompute parent links, check units, closure, coordinate sequence, layer, record count and metadata on read-back in a temporary directory. Round-trip checks prove serialization consistency only. Model object IDs, timestamps and other native CAD container metadata may vary. The measurable reproducibility checks are on the sampled geometry, JSON, SVG and HTML.

## Validation ledger

Run from the repository root with the existing environment. After loading the reference, run `python -m tools.synth_parts`, `python -m tools.parts_report`, then `python -m pytest -q`. The report commands write the [interactive page](../build/parts/index.html), [per-design metrics](parts_synthetic.json), [manual queue](parts_review.json) and [open-curve audit](open_curves_audit.json). Ground truth arrays and their original rasters are paired under build/parts/synthetic. No new dependencies or online services are required.

The 36 compositions use .01 mm/px, fixed rotation seeds, OpenCV pen settings 2, 3 and 5 px and six back shapes. Each level includes the six shapes in turn behind a round foreground with a nested detail. The pen setting covaries with back shape. Coverage is limited to this family. Hidden fraction is the intersection area divided by the back part area. The held-out six-bead arrangement has a different layout without overlap.

Use maximum-weight bipartite IoU assignment with a .50 cutoff on visible polygons. For observed runs, compare matched visible outlines to the true perimeter outside the known occluder. Suppress the artificial closure along the occluding face using a .012 mm guard on the predicted side. For hidden runs compare only the inferred bridge to the true hidden perimeter. Sample at most .005 mm apart in both directions and take the larger directed maximum. This samples a distance and is not an analytic error bound. Unsupported completions stay unscored, with coverage reported. Labels and parent accuracy count correctly matched identities. Z order requires the correct directed relationship, including failures to find a relation.

| Stage | 0–30% hidden, before → after | Checks added to the 157-test baseline |
|---|---|---|
| Reference and cells | No previous part output → 192/192 matched, 196 candidates, 184/192 visible passes | Inventory, hard gap limit, cell hierarchy and thin dividers |
| Bodies | 196 → 196 candidates on these drawings, including four excess fragments | Wide ink and isolated open axis |
| Labels | No semantic labels → 142/192 correct, 73.96% | Repeatable descriptors and output |
| Overlap | 0 → 15/18 ordered pairs, 0 → 8 bridges, 184 → 187 visible passes after circular fitting | Tangent continuity and full 36-piece accounting |
| Stone detail | Synthetic visible results unchanged. PNG 188 → 152 closed, 0 → 54 open | Stone ownership |
| CAD | No Parts writer → all three formats passed for the PNG and synthetic controls | Three round trips and rejection of stale nesting |
| Editor | Read-only → transactional edits and visible inference review | Split/merge/redraw, acceptance history and offscreen Qt |

The stage comparisons are actual pipeline prefixes replayed on the same captures. Test counts are cumulative by coverage, 160, 161, 162, 164, 165, 168 and 171. The full suite was run on the integrated feature. It was not independently rerun on seven historical checkouts.

| Synthetic reference | 0–30% hidden | 45–60% hidden | Held-out |
|---|---:|---:|---:|
| Recall | 192/192 | 96/96 | 6/6 |
| Precision | 192/196 (97.96%) | 96/97 (98.97%) | 6/6 |
| Visible ≤.035 mm | 187/192 | 85/96 | 6/6 |
| Worst visible vs CAD | .680706 mm | .291839 mm | .007997 mm |
| Inferred coverage | 8/18 | 2/12 | none applicable |
| Worst inferred vs hidden CAD | .112863 mm | .047779 mm | unavailable |
| Classification | 142/192 | 67/96 | 6/6 |
| Parent | 192/192 | 96/96 | 6/6 |
| Z order | 15/18 | 12/12 | none applicable |

**Acceptance is partial.** Both detection targets passed. The visible maximum failed. Low-overlap misses by zero-based design ID were band 5 (.036013 mm), scroll 16 (.423758), band 17 (.053398), scroll 22 (.056673) and band 23 (.680706). In design 16 the true visible scroll itself has multiple components. In design 23 finite stroke thickness divides a narrow surviving strip. One-to-one matching penalizes separated pieces. Other misses occur around thick merged strokes. The 45–60% group has a higher miss rate and much less inference coverage. A lower maximum there does not mean that heavier occlusion helps. No bridge was scored against an unoccluded matched part. Fully hidden portions without two credible ends cannot be measured.

**PNG review.** The [overlay](../build/parts/index.html) numbers each candidate. Open the 20 lowest scores in order using its buttons. IDs are 108, 116, 107, 118, 67, 70, 47, 62, 64, 78, 79, 106, 119, 120, 54, 72, 128, 136, 137 and 138. Of 152 closed candidates, 32 have inferred ranges and 113 are low confidence. There are two suspected facet clusters. Relative to Rhino there are eight extra closed and 37 extra open curves. Counting each junction-to-junction line separately accounts for part of the structural mismatch. Applying the same simple shape rules on both sides, the PNG has 31 fewer bead candidates and 28 more unknown forms. The Rhino model includes overlapping closed curves, while many PNG cells follow clipped edges. Rule-derived types are not designer annotations. Do not treat the reference as a truth mask.

**Other error references.** Source-axis fit residuals on selected round junctions are recorded in descriptors. There is no global analytic fit guarantee for Parts. Visible and inferred errors above compare sampled output to synthetic truth. The PNG has no independently measured pixel-level truth or scale. Physical error remains unknown. Regression reruns reproduced the previous digests for rings and other CAD controls, the four supplied design results, original and stress held-outs and 40 degraded synthetic captures. The nine additional metrology probes retained five baseline passes. No legacy trace algorithm was changed.


## Task A design — registered region benchmark

Read only curves on the requested layers in Rhino world XY, retaining the zero-based file object index as part ID. Sample spans, record open curves separately and assign the smallest larger covering parent. Ignore planes and annotations in matching. For a conventional uncropped Rhino picture plane use its UV rectangle only if the linked bitmap identifies the PNG. Otherwise supply 3–4 manual pairs. Reflect the vertical coordinate once for image y down. Fit a similarity to the first two pairs, reserve the rest, and label the entire benchmark registration unreliable if the maximum independent residual exceeds 1 px. Image edge coordinates start at (0,0) at the top left. The registration scale converts pixel differences to reference-plane mm. It does not calibrate a physical object.

Run Parts on the full image without cropping its input or aligning predictions to references. Score only the chosen region. Use one-to-one Hungarian matching at IoU ≥.50 and separately report one-to-many and many-to-one coverage including unmatched parts. Use the measured visible outline instead of the inferred completion. Explicit front/back annotations can remove hidden regions from both sides before evaluating distances. Keep the two directed summaries and a balanced combined summary with equal arc-length sampling. Compare only supplied labels. Check deterministic reruns, registration quality, nesting, matching conflicts and known offsets on synthetic controls.

The earlier South Trousseau design is a different drawing. A cross-version diagnostic, even after registering landmarks, is ineligible for hand-trace accuracy or confidence training. Its five picture planes refer to PDF JPGs, none to the supplied PNG.


### Task A results and reproduction

**Registration unreliable. Cross-version diagnostic only.** South Trousseau is a different design and cannot provide accuracy for this PNG. The two withheld landmarks disagree by 27.8206 and 5.3557 px (0.91916 and 0.17695 reference-plane mm). Both exceed 1.0 px. The report forbids treating this comparison as hand-traced accuracy. Eight unrelated curves in the full reference self-intersect, so select only the 18 closed pearl and cap objects. Four additional frame cells have centroids in the rectangular image region. No cherry-picking by match quality. Object names on these layers do not supply verified type labels.

| Check | Before | Region harness |
|---|---|---|
| Independent registration residual | None | Maximum 27.8206 px, registration unreliable |
| Different-version comparison | Counts only | 8 eligible pairs out of 18 Rhino and 22 Parts, 10 and 14 unmatched respectively |
| Candidate merges / splits | None reported | 5 / 1, diagnostic only |
| Exact-image hand-traced truth | Missing | Still pending |
| Four separate synthetic controls | Not available | 16/16 matched, 15/16 correctly typed, zero held-out plane residual |
| Physical error | Unknown | Unknown |

[Region overlay](../build/groundtruth/index.html) and [machine-readable diagnostic](groundtruth.json) use the same settings. This PowerShell invocation records the manual choice of the left and right bottom loop tips for fitting, then the central loop tip and pointed cap tip for checking. The landmarks were read from the drawing and Rhino coordinates before matching. Nominal .03 mm/px for segmentation keeps the earlier Parts settings. The registration, 0.03303885 reference mm/px, is used only to express distances against this different drawing.

```powershell
.venv/Scripts/python -m tools.groundtruth "$HOME/Downloads/South Trousseau File Tikka.3dm" "$HOME/Downloads/Gemini_Generated_Image_66f0c33319cfb4b8.png" --objects 29 30 31 32 33 34 118 119 120 121 122 123 124 125 126 127 128 184 --pair -10.738241 -52.218836 340 2577 --pair 10.737013 -52.218836 990 2577 --pair -0.000614 -58.834912 667 2805 --pair -0.000614 -53.376243 667 2617 --roi 170 2310 1160 2310 1160 2854 170 2854 --source-pitch .03 --cross-version
```

For another model, omit --cross-version when it is genuinely a hand trace of the PNG. Repeat --layer for full Rhino layer paths and optionally select --objects by zero-based file index. Supply a simple --roi polygon as alternating image x and y coordinates, or omit it for the entire frame. Both sides use centroid inclusion. Parts crossing the boundary are kept whole. Use --labels with a UTF-8 CSV with headers part_id,type for selected IDs. This overrides recognized layer names. The default assumption is that the traced perimeter represents the visible cell. For fully drawn overlapping boundaries use repeated --behind BACK_ID FRONT_ID arguments to remove their hidden runs. The harness uses visible_outline, never the completion spline. It cannot independently infer which parts of a human trace were reconstructed. Registration errors and any undeclared occlusions can dominate the reported differences.

Without --pair, the loader requires one matching bitmap or picture object name, a full uncropped XY rectangle and standard UV orientation. The two bottom UV corners check the fit from the top pair. They are reserved features of the same plane, not independent physical landmarks. For manual input, specify 3–4 distinct pairs of Rhino XY in mm and PNG edge positions in px. A maximum withheld residual strictly above 1 px disables hand-accuracy eligibility. The loader supports mm, cm, metres, feet and inches. Non-polylines use 96 intervals per span. Boundary summaries sample runs every .25 px or finer and measure against continuous polyline segments. The pooled summary combines samples from both directions. Merge and split candidates require majority coverage (at least 50%) of two or more non-nested counterparts. Assignment maximizes the number of eligible pairs then total IoU, with sorted file and prediction IDs for deterministic ties.

Run `python -m tools.groundtruth_controls` for [four separate held-out controls](groundtruth_controls.json). New controls are synthetic circular compositions at .05 mm/px. Worst observed boundary deviations from synthetic CAD were .032740, .049390, .041491 and .047425 mm. Three designs exceeded .035 mm. They remain separate from the original Parts benchmark and are excluded from calibration. Ten new tests cover loader filtering, unit conversion through registration, an exact identity comparison, shift, conflicts, two independent controls, explicit occlusions, read-only inputs, layer and CSV labels and deterministic reports. This stage changes no tracing geometry.


### Task A gate

The diagnostic harness passed on the selected region. Both registration controls were unreliable for this different version. Manual accuracy remains pending. The full suite rose from 171 to 181 passing tests. The Rhino input stayed read-only. Repeated runs reproduced the HTML and diagnostic and control JSON bytes. Existing rings and CAD controls, four designs, original and stress holdouts, 40 synthetic captures and the existing Parts study retained identical report hashes. Additional metrology probes remained at five of nine baseline passes. No legacy metric worsened.

At this point the first run stopped before Task B. The exact PNG is available but its corresponding independently hand-traced 3DM region is missing. A different-version design, raw pixels and the application's own exported curves are all unsuitable for calibrating the real error labels. No calibrated confidence, open-curve audit, expanded inference study or scale-export changes are claimed in this stage.


## Task B design — provisional synthetic calibration

Continue with synthetic calibration only. The different-version diagnostic and its 18 reference objects are excluded. Retain the original rule score as evidence. Use per-prediction labels from the original 36 drawings and new seeded variations. Reserve entire designs for validation and test before fitting. Four independent Task A controls and the original held-out six-bead piece are test-only. Do not assign a false positive to a missing prediction. Unmatched predictions, visible maxima over .035 mm vs synthetic truth, incorrect types and majority split/merge events count as failures. No inferred error enters this target.

Fit ridge-regularized logistic models to three separate failure events and their union. Inputs include original score, unknown class, shape and junction descriptors. Store coefficients and a training data digest. Select the most sensitive validation threshold within a 30% review budget, counting all completions as requiring review. Never force a quota on the PNG or use its unknown labels for tuning. Report held-out AUROC and reliability bins and show the distinct reasons in Qt. Retain geometric flags and score provenance in exported records.

## Task D design — controlled occlusion study

The new generator will also support the completion study. Use independent seeds and 48 designs at each of six hidden area fractions, balanced across six shape families and with both smooth and clipped corners. Randomize angle, stroke width, exposed side and occluder placement. Save the full CAD arrays. Compare only the selected bridge to the hidden CAD run and to a chord through the same endpoints. Report angular tangent mismatch, absolute area error and refusals. In order of increasing hidden fraction require evidence of accepted completions and maximum error ≤.035 mm against hidden CAD plus better mean error than the chord. Stop trusting at the first failing level. A production estimate of hidden area cannot be known exactly. For unsupported classes or estimates use dashed suggestions by default.


### B measurements and scoring rules

Before calibration, shape rules assigned .90 for round beads, .64 or .90 for pearls, .71 for teardrops or bands, .68 for petals, .72 for wires, .65 for scrolls, .57 for nested stones and .34 for unknowns. Wide bodies started at .74, grouped stones .75, contextual seats .65 and caps .61. The first ambiguous junction multiplied confidence by .85, each unresolved overlap by .70 and a completion by .72. The cutoff was .55. Of 113 flagged parts on the unlabelled Tikka, 84 had ambiguous junctions, 67 unresolved occlusions, 57 unknown type and 32 completions. These causes overlap.

The [versioned parameters](../engine/parts_risk_v1.json) include all feature names, logistic coefficients and the SHA-256 of training rows. Loss is summed logistic loss plus .25 times squared non-intercept coefficients. One hundred eight compositions use a fixed split by design ID modulo five (0 test, 1 validation, others training) plus the separate six-bead test. Variations use pens 1–6 and fractional area occlusion .025–.60. The union probability threshold is .7388464. All inferred parts get COMPLETED. Above threshold show BOUNDARY, TYPE and TOPOLOGY events at risk ≥.5 or the most likely cause if none clears .5. Original input flags remain in the tooltip. Scores are evidence at detection time. Review any manually edited geometry separately.

| Synthetic reference | Review before → after | Wrong caught before → after | After precision | AUROC before → after |
|---|---|---|---|---|
| Whole-design test | 58 → 53 / 185 | 56 → 51 / 58 | 96.23% | .9841 → .9889 |
| Validation | 57 → 53 / 178 | 51 → 47 / 52 | 88.68% | .9834 → .9936 |
| Original designs, all splits | 93 → 90 / 293 | 90 → 86 / 92 | 95.56% | .9907 → .9971 |
| Varied, all splits | 187 → 180 / 582 | 176 → 169 / 181 | 93.89% | .9724 → .9946 |

The held-out synthetic target passes at 87.93% recall and 28.65% flagged. Seven wrong parts escaped review versus two before. Test precision decreased from 96.55%. The mixed train/test totals exceed the 30% workload target. Tikka falls from 113 to 94/152 (61.84%), still failing the workload target. There are 64 TYPE, 36 BOUNDARY, 32 COMPLETED and 10 TOPOLOGY flags, with overlap. Recall on that drawing is unknown. The dominant synthetic error is an unknown label on a true petal or teardrop. That distribution does not represent the complex real design. The [reliability plots](../build/parts/confidence.html) and [per-prediction truth](parts_confidence.json) are generated by python -m tools.calibrate_parts. No real labels were substituted.

## Task C design — open-curve evidence

Snapshot all raw open branches and preserve one-based source IDs. Check ownership against measured stone cells. Suppress a branch only with strong perimeter duplication evidence. Clip slight protrusions at cell edges and retain ambiguous exceptions for inspection. Follow the straightest continuation at shared junctions, joining endpoints at most one measured stroke width apart only if the connector stays inside the stone and on source ink. Never aim for the other file's count. Report source branches, removed items, combined chains and closed-loop identity checks.


### Task C measurements

The original 54 open objects all came from two facet networks. Six (1, 41, 45, 46, 51, 52) duplicate ≥90% of their measured owner's perimeter locally within two pixels, measured as a fraction of branch length. Suppress these six and clip protruding fragments to their owner. Of the remaining 48, combine aligned junctions in order of angular mismatch plus normalized gap. Require ≤28° direction change, gap ≤1 stroke width and connecting pixels on foreground within the measured stone. The result is 28 open candidates. Outputs 1, 2, 3, 5, 6, 12 and 16 include short branches ≤1.5 times the measured stroke width and remain ambiguous. All 152 closed parts match the pre-audit parts exactly. No independent verification of genuine facets is available. No extra free strokes, proven broken outlines, failed closures or pruning spurs were established among these 54. Do not remove additional lines to force 17. See the [numbered evidence](../build/parts/open_curves.svg) and [complete branch disposition](open_curves_audit.json). A free isolated stroke stays open with a review mark.

Task B added three tests (184 total) and C added three (187 total). All passed. Both original Parts benchmark hashes were unchanged.

### Task D measurements

Run python -m tools.completion_study for the [tables](../build/parts/completion.html), [machine-readable hidden results](completion_study.json) and 288 raster/CAD pairs. Every level includes eight rotated variants for each shape, with randomized size, offset, occluder radius and pen. Area fractions are found by bisection. A hidden vertex turning over 20° marks a corner. Synthetic truth is the actual polygon before rasterization. G1 and chord share endpoints and observed run. Pool directed distance samples per case at ≤.0025 mm intervals, average case means and case P95s separately and take the worst maximum. Tangent error is the smaller unoriented angle against the nearest CAD tangent estimated over ±.005 mm. Area error is absolute percentage difference from the complete true part.

| Hidden area | Accepted / 48 | G1 mean | Chord mean | G1 mean P95 | G1 maximum | G1 no better |
|---|---:|---:|---:|---:|---:|---:|
| 10% | 20 | .04535 | .10003 | .07778 | .17648 | 4 |
| 20% | 23 | .06444 | .13167 | .12022 | .47940 | 2 |
| 30% | 20 | .03892 | .18448 | .08941 | .33784 | 0 |
| 40% | 14 | .03437 | .22452 | .06987 | .18247 | 0 |
| 50% | 5 | .05796 | .14518 | .14518 | .37286 | 0 |
| 60% | 1 | .14183 | .34535 | .20373 | .20516 | 0 |

All distances in this table are mm against hidden synthetic CAD only. G1 reduced mean .164141 → .049158 mm (70.05%), average P95 .258990 → .096588 mm, maximum .730242 → .479403 mm, mean tangent 57.65° → 9.50°, mean absolute area 20.96% → 6.64%. 205/288 (71.18%) received no matched completion, including one unmatched part. Two bridges on other parts are not credited. The six worse mean cases were circles 6/18/42 and ellipse 7 at 10%, ellipse 19 and teardrop 38 at 20%. Five involved corners. Coverage is 44/158 with corners and 39/130 without. Zero of 48 scrolls had supported completions. Comparing only accepted cases biases the apparent error downward.

**Hard policy.** Circle, ellipse, teardrop, petal, scroll and band each have a 0% automatic trust limit. None met the maximum error gate from 10% upward. Unknown classes default to the same policy. Every inferred bridge is a dashed suggestion marked DO NOT TRUST. Only its measured cell is exported unless a human accepts the bridge. The sidecar keeps proposed evidence separately from exported_objects. Legacy research measurements still score the proposal before manual intervention.

## Task E design — explicit scale evidence

Permit uncalibrated previews on a clearly labelled provisional grid. Require scale provenance at both CAD entry points, including command-line generators. Record the two picked image points, length and note. Offer a second independent comparison and show a warning for disagreement above 0.5%. Trust scanner metadata only after confirmation. Require deliberate opt-in for unscaled output. Use unitless CAD, filename suffix, machine-readable metadata, external CAD text and sidecar warnings. Reopen each file and verify units and annotations alongside the existing geometry checks. Preserve the source in projects and distinguish an uncertainty estimate from a dimension check.


### Task E measurements

| Check and reference | Earlier behaviour | Current behaviour |
|---|---|---|
| Tikka PNG without a known dimension | Export at nominal .03 mm/px | Preview only by default. Both writers reject missing or nominal scale. |
| Synthetic 200 px reference spanning 10 mm | No shared provenance requirement | .05 mm/px preserved in the saved project with both picked points, note and second dimension |
| Synthetic 10 × 4 mm rectangle reopened from disk | No common six-case test | DXF, SVG and 3DM each within .001 mm on both axes in Outline and Parts |
| Deliberately unscaled control | No shared warning requirement | All six readbacks verify unitless output, _UNSCALED suffix and report. DXF and 3DM also verify the label above the geometry. |

Scale acceptance passed for software readback. The 0.5% check did not warn at the limit and warned at −1%. It leaves the original scale unchanged. A second measurement does not establish physical uncertainty. Choose **Scale**, click two points a known distance apart, enter millimetres and optionally check another dimension. Confirm a scanner DPI only if independently known. Earlier tikka.3dm, tikka.dxf and tikka.svg files remain obsolete and unsuitable for manufacturing. Running `python -m tools.parts_report` now produces a preview without issuing CAD.

### Final verification

Task D added two tests (189 passing). Its synthetic comparison passed on mean error, with six losses to the straight chord and no shape qualifying for automatic trust. Task E added 16 tests (205 passing in 37.74 seconds). The previous studio tests now answer the scanner confirmation explicitly, including cancellation. The packaged Windows smoke test passed. Legacy ring, design, held-out, stress, 40-capture and Parts benchmark reports reproduced their baseline SHA-256 digests. Additional metrology probes retained 5/9 passes.

The synthetic CAD studies measure algorithm behaviour. The Tikka counts are self-referenced. The [cross-version diagnostic](../build/groundtruth/index.html) cannot provide same-image hand-traced accuracy or real flag recall. No physical measurements were made.
