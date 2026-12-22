# Parts design and validation

The original validation ledger is retained for comparison. The current [interactive report](../build/parts/index.html) shows 152 closed parts, 34 open curves and 32 dashed completion suggestions. See the Task B–E sections for the current scoring, review and export rules.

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

## Parts completion milestone, Task 1 design

Recount matched labels from the original low-occlusion synthetic CAD rows. Publish the full confusion matrix, class precision and recall and ordered errors. Audit the 54 source IDs against their 28 output IDs and draw the latter over the original image crops. Challenge perimeter suppression with known interior facets near the stone edge and retain an explicit audit failure if genuine lines disappear. Quarantine old nominal exports and their reports. Reuse the previous hidden-range study with its original denominators. Stop at the first unmet acceptance gate.

### Task 1 results

Synthetic CAD truth, original 24 designs with 0?30% hidden. Rows are true types and columns are assigned types. Precision uses matched predictions only. Four unmatched predictions are excluded. Correct labels remain 142/192 (73.96%).

|True type|band|bead|other|petal|scroll|teardrop|Precision|Recall|
|---|---|---|---|---|---|---|---|---|
|band|24|0|0|0|0|0|100.0%|100.0%|
|bead|0|70|2|0|0|0|98.6%|97.2%|
|other|0|0|0|0|0|0|0.0%|n/a|
|petal|0|1|25|22|0|0|100.0%|45.8%|
|scroll|0|0|0|0|24|0|100.0%|100.0%|
|teardrop|0|0|22|0|0|2|100.0%|8.3%|

|True type|Assigned type|Errors|
|---|---|---:|
|petal|other|25|
|teardrop|other|22|
|bead|other|2|
|petal|bead|1|

|Check|Before|After|Reference|
|---|---|---|---|
|Open curves|54|28 (6 suppressed, 20 net reductions through joining)|Tikka source ink|
|Closed parts|152|152|Tikka source ink|
|Near-edge facet coverage within 2 px|101/101 samples|3/101|Known synthetic facet at x=24 px|
|Obsolete nominal CAD files with sendable extensions|3|0 (renamed along with their three sidecars)|Local filesystem|

Visual inspection of [stone 84](../build/parts/open_outputs_stone_84.png) shows uncovered diagonal ink at both lower corners. The [stone 168 overlay](../build/parts/open_outputs_stone_168.png) shows coverage of the inner facet network with ambiguous junctions near the rim. The overlays alone cannot attribute missing ink to a particular processing stage. Each output and all 26 reductions are indexed in [the audit](open_curves_audit.json).

Facet preservation failed on the synthetic control. Proximity to a measured perimeter alone is insufficient evidence for deleting a branch. The isolated open-stroke control passes. The existing Task D study above covers all six occlusion levels and the hidden-range comparisons. Tasks 2?6 are pending the preservation gate.
The full suite returned 205 passes and one new failing regression. The control ledger suppresses both halves of the x=24 facet (source IDs 1 and 2) as duplicate perimeter. Its remaining three covered samples come from the crossing stroke.

### Facet preservation correction

The audit now retains branches close to the estimated perimeter for review. Their geometry is preserved because proximity alone cannot identify duplicate ink. Five distinct width/offset combinations that previously lost most of a facet now retain 101/101 synthetic CAD samples in each case. With a 5 px pen and 4 px inset, only 3/101 samples were recovered even before the audit: the rasterized strokes touch. On the PNG, both lower corner diagonals of stone 84 are visible in the corrected overlay. Six additional branches increase the review workload. The Tikka has 34 open curves and 152 closed parts.

## Task 2 design

Compare observed loops with the image in pixel coordinates. Rasterize boundaries and fill band bodies, estimate the pen radius from the image, measure residual ink and attribute enclosed cells by interior samples to the smallest enclosing part. Use part-level geometry for topology, containment, overlap and symmetry checks. Display inferred counts separately. Exercise deleted, split, merged and open geometry on fixed synthetic controls. Count a fault only when the expected check identifies the affected region or part.

### Task 2 measurements

The PNG results use source ink at its native resolution. Ink support uses a four-pixel radius. Area thresholds use the provisional segmentation grid. The verification command is `python -m tools.parts_checks image.png --pitch 0.03`. The Parts editor recomputes findings for the current geometry with **Verify measured parts**.

| Self-referenced check | Tikka result |
|---|---:|
| Unexplained foreground ink | 4.914% |
| Uncovered enclosed cell probes | 7 |
| Cell probes with multiple non-nested owners | 0 |
| Observed boundaries exceeding 4 px from an ink edge or centreline | 0 |
| Separate inferred suggestions | 32 |
| Open part loops / self-intersections / duplicate parts / undersized parts | 0 / 0 / 0 / 0 |
| Outer loops with opposite winding / inconsistent parents | 2 / 0 |
| Mirror axis / reflected ink IoU | x = 666.5 px / .6793 |
| Potential missing mirror partners | 22 |
| Possible merged / split parts | 2 / 47 |
| Unique ranked part IDs | 57 |

The [ranked list](../build/parts/checks.json) includes per-part maximum distance to the nearer ink edge or centreline and the [red overlay](../build/parts/unexplained.png) shows unexplained pixels. Distance samples are taken along observed polygon outlines on the source pixel grid. Each enclosed cell uses a maximally interior probe with nested ownership resolved to the smallest enclosing part. A cell partially covered away from its probe can escape this check. The symmetry test evaluates a vertical axis only. Merge, split and symmetry flags require inspection.

| Fault in synthetic controls | Detected / injected |
|---|---:|
| Delete one panel | 6 / 6 |
| Merge two panels | 6 / 6 |
| Split one panel | 3 / 6 |
| Open a previously closed loop | 6 / 6 |
| Total | 21 / 24 (87.5%) |

Three pen widths and two divider conditions produced 24 faults. All clean controls had zero ranked warnings. Each missed split coincided with drawn detail. The two resulting loops have valid topology and full ink support. Detecting intended ownership in these ambiguous controls requires additional context. Detection is **below the 90% gate**. Per-case evidence is in [parts_check_faults.json](parts_check_faults.json). Work stopped before Task 3 as requested.

#### Historical open-curve dispositions

Original 54-to-28 audit. Output IDs in this table refer to the earlier run. The current ledger assigns fresh IDs to all 34 outputs.

|Source branch|Disposition in earlier run|
|---|---|
|1|Suppressed as a perimeter duplicate; restored for review by the correction.|
|3|Joined output 1 along measured ink.|
|5|Joined output 2 along measured ink.|
|12|Joined output 4 along measured ink.|
|13|Joined output 5 along measured ink.|
|14|Joined output 5 along measured ink.|
|15|Joined output 5 along measured ink.|
|19|Joined output 2 along measured ink.|
|20|Joined output 2 along measured ink.|
|23|Joined output 1 along measured ink.|
|27|Joined output 16 along measured ink.|
|28|Joined output 4 along measured ink.|
|30|Joined output 8 along measured ink.|
|31|Joined output 16 along measured ink.|
|32|Joined output 8 along measured ink.|
|35|Joined output 18 along measured ink.|
|36|Joined output 8 along measured ink.|
|37|Joined output 16 along measured ink.|
|38|Joined output 16 along measured ink.|
|39|Joined output 14 along measured ink.|
|40|Joined output 15 along measured ink.|
|41|Suppressed as a perimeter duplicate; restored for review by the correction.|
|45|Suppressed as a perimeter duplicate; restored for review by the correction.|
|46|Suppressed as a perimeter duplicate; restored for review by the correction.|
|51|Suppressed as a perimeter duplicate; restored for review by the correction.|
|52|Suppressed as a perimeter duplicate; restored for review by the correction.|

The full suite passed all 207 tests. Legacy ring, four-design, held-out, synthetic capture and Parts measurements reproduced their baseline reports. The worst observed Tikka boundary distance to the nearer stroke edge or centreline was 1.40 px. The Windows executable in dist/FacetFix passed its export smoke test. The default Advanced executable was open during packaging.
## Designer tracing v2

First freeze the region output on the lower half. Assign one ID per visible closed loop, independent detail line and inferred suggestion. Measure near-parallel noncoincident boundaries with foreground between samples. Count unsupported straight spans separately from logged endpoint joins. Labels are visual triage hypotheses. Next polygonize the subpixel skeleton, preserving a shared edge registry and nested shells. Compare with legacy components and use explicit reasons for fallback and review. Validate endpoint joins on local widths, directions and intersections. Use a reflected profile only where a symmetric stone has sufficient exposed shoulders and matching occlusion evidence. Keep unsupported proposals out of automatic export. Audit residual ink and inspect ranked crops.

### Designer graph results

Use **Parts mode → Designer graph**, choose **Outline position → Centreline**, then click **Parts** above the drawing. The gap prompt uses multiples of local stroke width, default 2. The angle setting defaults to 30 degrees at each endpoint. Zero disables joining. **Legacy regions** retains the previous millimetre gap setting. The diagnostic Tikka runs used a provisional 0.03 mm/px and minimum area 0.01 mm². Neither value establishes physical scale.

**Task 1.** Rebuild with `python -m tools.designer_review` from the project root with the supplied PNG in Downloads. The [original numbered plate](../build/parts/region_numbered.png) and [frozen region audit](double_contour_audit.json) use a separate sequence from editor part IDs. Any path touching the lower half counts once, including suggestions. The audit examines the full path for each such object. It uses dark pixels below 160 and an 8 px pen estimate. For closed outlines, a pair requires 65% of samples on the shorter boundary to be 4 to 12 px away from the other with dark midpoint support. Coincident shared strokes and short local contacts are excluded by this test. A straight gap candidate requires eight consecutive blank samples in a single closed polygon segment. There were also zero 4–7 px runs under that rule. These checks can miss several short segments forming a detour. Type “other” is a proxy for a possible negative space, so neither this class nor the part class establishes designer intent.

| Lower-half source-image check | Legacy regions | Designer graph |
|---|---:|---:|
| Part candidates | 74 | 73 |
| Possible negative spaces | 49 | 49 |
| Curves in possible duplicate pairs | 0 | 2 |
| Facet candidates | 13 | 13 |
| Gap-bridge candidates | 0 | 0 |
| Dashed proposals | 24 | 1 |
| Total paths | 160 | 138 |
| Paired paths / all paths | 0% | 1.45% |

**Task 2.** The full graph stores 544 subpixel edge chains with widths, incident node IDs and fits. The existing corner-aware fitter operates on shared chains before polygonization. Independent rings can use circles, ellipses, arcs, lines and splines. Regions sharing fitted edges reference coincident vertices and Qt draws each shared interval once. Separate closed CAD polylines still include their common span in each object's boundary. Inner and outer modes shift local normals by the distance to background. Topology fallback is logged. Grouping uses the existing stone network detector. The full drawing returned 154 closed candidates and 34 open facet candidates, compared with 152/34 in Legacy and 144/17 in the different Rhino design. Every prior visible region found a distinct match above 0.85 IoU. Genuine component retention still requires human review. Pair detection worsened by one pair, IDs 2 and 14. Inspect the small cell near the junction before merging.

**Task 3.** Endpoints must have graph degree one. Both tangents must agree with the chord. The shorter local width sets the limit. Crossings and reused endpoints are refused. In the full Tikka report 434 pairs exceeded the distance limit and one failed the angle test. Zero joins were inserted. The magenta overlay shows accepted joins. A 4 px cut across a 5 px synthetic rectangle stroke closed. Disabling the option and widening the cut both left the loop open. Tests also cover orthogonal and crossing refusals.

**Task 4.** The graph omits generic region arcs. The tall stone, part 70, uses symmetric upper shoulder insets, measured side tangents and a horizontal base at the deepest observed extent. Cubic shoulders meet the extrapolated sides and base tangentially. This estimates a symmetric profile, not the true hidden silhouette. The dashed proposal spans 350.07 source px. Sampled peak curvature is 0.0249 per px. The adjacent-face support test allows a three-pixel margin. About 0.017% of added area fell outside this support. Eleven foreground boundary crossings prevent automatic acceptance. The proposed curve requires explicit review and confirmation. Before acceptance the CAD object uses the original measured closed cell, including the detour. The UI shows only the measured sides and dashed proposal for the stone. The crossing-free completion target remains unmet.

**Task 5.** The review overlay marks 14 wide-stroke candidates in blue and 229 possible noise fragments in red. No residual met the solid rule here. Width profiles remain in the graph. Residual classifications use area, local ink thickness and compactness. They require inspection, especially on junctions. A synthetic filled disc produced one closed solid. Use **Show unexplained ink** for boxes and **Verify measured parts** for pixel coverage.

**Task 6.** [Review the comparisons](../build/parts/review_v2.html) with the original crop on the left, the legacy rendering in the middle and graph output on the right. The 20 sites use the longest original lower-half suggestions because there were no legacy pairs or long blank spans. Additional close-ups cover the stone and suspected pair. Check rim facets, scroll interiors, small enclosed spaces, wide ink and the base behind the rose. Inspect all unresolved endpoints in the [graph report](../build/parts/designer.json). Visual approval is pending.

| Synthetic CAD comparison | Legacy | Designer |
|---|---:|---:|
| Matched through 30% hidden | 192/192 | 192/192 |
| Visible maximum within .035 mm | 187/192 | 187/192 |
| Worst visible distance | .68071 mm | .67875 mm |
| Correct type | 142/192 | 142/192 |
| Correct overlap order | 15/18 | 15/18 |
| Inferred ranges through 30% hidden | 8 | 0 |
| Visible pass at 45–60% hidden | 85/96 | 85/96 |
| Inferred ranges at 45–60% hidden | 2 | 0 |
| Six-bead holdout matches | 6/6 | 6/6 |

The new conservative policy loses generic completion coverage on these synthetic designs. No inferred-distance comparison is available for those zero proposals. The [Designer results](designer_synthetic.json) use the existing synthetic scene generator and matcher. Existing ring, four-design, held-out and Parts reports retained baseline data. The synthetic capture digest also matched. Nine new tests bring the suite to 216 passing. The packaged Windows export smoke test exited 0. Temporary unitless round trips reopened all 188 Tikka objects in each of DXF, SVG and 3DM. No matching hand trace or physical reference was available.

### Local AI design

Use the supplied manual screenshot as a style reference for the shallow curved stone base and overlapping rose. Only graph geometry and explicit user edits determine coordinates. Preserve projected crossings as review warnings until manual approval. Phase 0 stores local append-only actions and immutable candidate snapshots. Phase 1 evaluates deterministic OpenCV RTrees on separated drawings with validation-only temperature scaling. Keep the classifier experimental and off by default until real labelled drawings support a paired evaluation.

### Local AI preview results

The later manual screenshot shows an overlapping stone and rose with a shallow curved base. The revised geometry uses symmetric cubic halves, a horizontal centre tangent and a radius limited by the remaining side length. The Tikka proposed hidden length changed from 349.85 to 336.03 px, and projected foreground crossings changed from 11 to 9. The centre dips 10.60 px. This self-referenced proposal remains dashed and requires explicit confirmation. The lower-half counts stayed at 138 displayed paths and two pair candidates. [Inspect the revised stone](../build/parts/stone_Designer.png).

Phase 0 added local edit logging, registered Rhino import, deterministic crop and mask records, and drawing-level partitions. Two independent synthetic builds yielded identical SHA-256 hashes for the dataset, model and evaluation. Phase 1 added a hash-verified, optional OpenCV classifier. The raw synthetic top-one score rose from 44 to 78 correct categories out of 80 on eight held-out drawings. Real evidence remains at zero matched hand-traced faces, zero real correction labels and zero physical measurements. No model was promoted. [Dataset, results and usage](ai_data.md).

Six additional tests brought the suite to 222 passes. The Windows executable in dist/LocalAI passed its export smoke test without the optional model. A separate offscreen Qt check loaded the forest, preserved coordinate buffers, reopened all three export formats and logged an override while Python connection and DNS entry points were blocked. Zero attempts were observed through those entry points. This was a process-level test. The optional XML stays in build/ai.


### Local assistance phases 2–5 design

Keep grouping as optional metadata with explicit accept and reject events. Evaluate candidate pairs on entire held-out synthetic compositions. Snap prompts by mask overlap to immutable graph face IDs. Cache source features per image. Retrain in a separate process with a pinned descriptor-only synthetic baseline, replayed corrections, disjoint validation and test drawings, signed-off-by-user model selection and conservative adoption. Preserve the rule fallback. Check every format by geometry ID and verify runtime behaviour with networking blocked.

### StudioAI release checks

The [local assistance guide](ai_data.md) records grouping, CPU MobileSAM, project retraining, rollback, review filters and the export policy. Four additional tests brought the suite to 226 passes. The packaged launch, MobileSAM click, three CAD format checks, and a packaged training process exited successfully. A second packaged launch and export test with all ONNX files absent also exited successfully. The StudioAI directory measured 488,156,625 bytes, an increase of 79,960,202 bytes over the Designer build. This includes runtime libraries, licence notices, both ONNX files and compressed synthetic descriptors. Cached embeddings and locally generated versions take additional space.

The [selection and grouping results](assist_study.json) cover ten held-out synthetic pair layouts, twelve synthetic circle prompts and twenty Tikka graph probes. There is no independent manual selection truth. The synthetic correction trial produced an inactive candidate as required. The user-facing model controls are opt-in. The remaining checks requiring real data are grouping precision on a registered manual region, prompt hit rate against intended real parts, and comparative evaluation across labelled project drawings.
