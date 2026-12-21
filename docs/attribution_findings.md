# Filigree · Where the dimensional error enters

**Task 1 conclusion.** Camera geometry had the largest effect on the original degraded set. The two original floral and filigree failures have a different explanation. Their refined boundaries are within 0.035 mm of synthetic CAD. Fitting pushes the final maximum above that value. The engine already uses grayscale gradient peaks after masking. Replacing thresholding alone would miss both problems.

[Interactive evidence](../build/attribution/report.html) · [Raw measurements](attribution.json) · [Methods](geometry.md#metrology-task-1-design--attribution-only) · [Priorities](next_steps.md)

## What changed

Only measurement tools, tests and documentation changed in this study. `tools/attribution.py` renders the paired inputs, measures calibration and records each stage. `tools/edge_controls.py` checks 50% crossings. `tools/capture_ablation.py` removes effects from the original captures. `tools/attribution_report.py` and `tools/attribution_tables.py` produce the viewer and tables. `tools/heldout.py` and `tools/gates.py` retain the original eight checks and score six new images separately. No tracing or export code changed.

## Original degraded captures

All comparisons use the same unwarped synthetic CAD and nominal pitch. A pass requires correct topology and a maximum deviation at or below 0.035 mm. Each row is a separate experiment. Removing an effect changes subsequent sampling and may alter which corner candidate the engine selects.

| Effect removed | Pass / 40 | Gained | Lost | Cases worse by mean / P95 / max |
|---|---:|---:|---:|---:|
| None | 11 | — | — | — |
| Both geometric warps | 24 | 15 | 2 | 4 / 4 / 4 |
| Perspective | 22 | 12 | 1 | 2 / 2 / 5 |
| Radial distortion | 17 | 7 | 1 | 9 / 8 / 9 |
| Noise and texture | 13 | 2 | 0 | 11 / 14 / 17 |
| Blur | 12 | 1 | 0 | 6 / 12 / 10 |
| Gradient, glare and shadow | 12 | 1 | 0 | 19 / 17 / 15 |
| JPEG | 12 | 1 | 0 | 12 / 16 / 16 |

With both warps removed, maximum error rose for pendant-1 (.007634 → .009397 mm), floral-1 (.034459 → .041398), floral-2 (.036217 → .037025) and heart-1 (.030713 → .196787). Floral-1 and heart-1 crossed the limit. Perspective removal alone lost heart-1, radial removal alone lost floral-1. The JSON `removals[].changes` identifies every worsening by file and metric. The original thin-wire capture at severity 1 still loses an opening. These are counterfactual rerenders. No correction has been applied to the production images.

## Single-factor ranking

1,080 rows, six designs × three seeded pixel phases × ten factors × six levels. Each row passed topology and fit checks. The resolution control starts at .005 mm/px. Other sweeps start clean at .04 mm/px. Only 6/18 of those clean cases already meet the CAD maximum, so a first loss is the earliest tested level that makes a previously passing pair fail. All per-pair first failures, including clean failures, are recorded in the JSON. The mean of the 18 maxima already exceeds .035 mm at the standard clean baseline.

| Factor | Peak tested setting | Increase in mean maximum vs CAD, mm | First new loss | Largest stage increase |
|---|---:|---:|---|---|
| Perspective tilt | 8° | .086705 | 4.8° | A |
| Gaussian blur | σ 3 px | .061508 | σ 2.4 px | A |
| Pitch | .05 mm/px | .045839 | .02 mm/px | A |
| Radial | .009 | .018978 | none | A |
| JPEG | quality 65 | .003770 | none | C |
| Read and shot noise | .6 | .001675 | none | A |
| Gradient | .08 | .001540 | none | A |
| Shadow | .168 | .001325 | none | A |
| Glare | clean | 0 | none | no net increase |
| sRGB | linear | 0 | none | no net increase |

A is raw foreground pixel centres, B after engine blur and threshold, C after profile refinement and corner handling, D fitted geometry. Each stage is compared with CAD. For each factor take the paired rise in the mean maximum at the worst final setting. Credit A with its initial rise, then take successive differences of rises for B–D. A includes acquisition and discretization, so a large A term cannot by itself prove threshold bias. For tilt the A increase is .10509 mm, then B–D reduce it by .00730, .00560 and .00549 mm. Different stages can have different worst points. This decomposition describes the observed errors and cannot uniquely identify their physical causes.

| Final geometry vs CAD, mm | Signed mean | Mean absolute | P95 | Maximum |
|---|---:|---:|---:|---:|
| Clean .005 mm/px | +.001519 | .005373 | .013517 | .019736 |
| Clean .04 mm/px | +.002805 | .007181 | .018773 | .053465 |
| Clean .05 mm/px | +.003642 | .007878 | .020250 | .065575 |
| Tilt 8° | −.010420 | .030959 | .100717 | .140171 |
| Blur σ 3 | +.003111 | .008982 | .025382 | .114973 |
| Full sRGB | −.000892 | .006697 | .016571 | .042152 |

These columns average the 18 individual case statistics, including the maximum column. Worst individual maxima appear in the HTML. The 8° tilt test lost all six clean passes by 4.8°. A calibration bar at 8° showed an absolute pitch error up to .00061444 mm/px, about 1.54% of the nominal pitch. For radial distortion the peak was .00013645 mm/px. The bar is a separate simulated measurement. Only nominal pitch was used in tracing.

## Original seven-design replay

| Design and reference, mm | Signed mean | Mean absolute | P95 | Maximum |
|---|---:|---:|---:|---:|
| Floral, refined C vs CAD | +.002640 | .005385 | .011512 | .020011 |
| Floral, fitted D vs C | +.002914 | .008925 | .025847 | .032891 |
| Floral, fitted D vs CAD | +.005542 | .010566 | .029274 | .040965 |
| Filigree, refined C vs CAD | +.000700 | .003932 | .009528 | .016853 |
| Filigree, fitted D vs C | +.000433 | .009703 | .025396 | .034558 |
| Filigree, fitted D vs CAD | +.001133 | .010501 | .027205 | .039175 |
| Heart, refined C vs CAD | +.002903 | .003894 | .008445 | .024339 |
| Heart, fitted D vs C | −.000189 | .004953 | .010726 | .015916 |
| Heart, fitted D vs CAD | +.002715 | .006132 | .013875 | .024339 |

The two maxima need not occur at the same point. A .035 mm allowance against C can consume nearly the entire desired CAD budget. The earring also worsened from .015562 to .033255 mm, still below target. Heart peak stayed fixed while mean and P95 rose. The viewer includes all seven.

## Threshold hypothesis

- **Straight edge.** A half-contrast threshold in linear light stayed centred to numerical precision throughout the blur sweep. A universal straight-edge shrinkage claim is refuted.
- **Convex disk.** At R = 40 px and σ = 3 px the numerical bias was −.112765 px versus −.112500 px predicted by −σ²/(2R). Curvature bias is confirmed in the control.
- **Thin line.** A 3 px stripe narrowed to 2.3914 px at σ = 1.8. Its peak fell below 50% at σ = 2.4 and 3, removing the crossing. This supports joint-edge modelling.
- **Gamma.** At σ = 3, thresholding the midpoint of sRGB-encoded endpoints shifted the straight edge inward .9844 px and the disk 1.0986 px. The isolated sRGB sweep on otherwise sharp drawings actually improved average final maximum. Gamma is a conditional bias source. The original synthetic degradation generator did not apply sRGB encoding.

## Acceptance and independent checks

| Check | Before | Study rerun |
|---|---:|---:|
| Automated tests | 122 | 128 passed |
| CAD loops per engine | 69/69 | 69/69 |
| Native / filled / padded, each engine | 26 / 24 / 2 | unchanged |
| Scored supplied combinations | 208/208 | 208/208 |
| Original held-out, each engine | 8/8 | 8/8 |
| New held-out, each engine | unavailable | 5/6 |
| Original degraded within CAD limit | 11/40 | 11/40 |

The disk at .005 mm/px passed the predeclared .035 mm control floor at every stage. Worst A/B/C/D maxima over three seeds were .004816/.004880/.001594/.000369 mm. Across all six designs 15/18 fine-pitch cases passed the final CAD limit. All three heart placements failed, reaching .048880, .054163 and .056128 mm. The original heart result does not generalize to these pixel phases. Sharp-tip estimates remain necessary.

Both engines passed weights 3/6/12, pierced, touching, low contrast, inverted, rotated, noisy, thin 1, heavy blur, very low contrast, strong gradient, inverted gamma and rotated filigree. Both failed edge glare with six of seven openings. See [original cases](heldout.json) and [new cases](heldout_stress.json). These are topology and segment checks against labelled raster inputs.

Six tests cover material sign, clean disk, exact repeated exposure, half-contrast controls, sweep inventory and chart/crossing accounting. The original benchmark, design, held-out and combined capture result files retained their hashes. All 47 valid combined traces reproduced the original maximum, mean and P95 within 10⁻¹² mm and the same frame failed topology. Recompiling the report twice produced identical HTML and JSON. No physical measurements exist.

## Stop point and revised Task 2 proposal

Study complete. First isolate lens calibration and planar rectification with independent fiducial checks. Next reserve separate measurement and fitting budgets and test tighter fitting on the existing C contours before changing profile models. Then evaluate linear-light and paired-edge refinements on the same corrected inputs, protecting sharp tips and flagging glare. This order separates acquisition displacement, fitting allowance and edge bias. This was the original stopping point. See [subsequent implementation and measurements](geometry.md#task-2-design--camera-profile-and-independent-planar-checks) for the follow-up.
