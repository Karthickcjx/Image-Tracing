# Complete components

In Guided, open the advanced controls on Trace and select **Components + overlaps**. Studio has the same Parts mode. Start with Balanced. Existing modes retain their previous behavior.

This mode includes inferred geometry in exports. Review orange hidden spans with Suggestions enabled. Select **Fix → Reject suggestion** to restore the visible boundary. Undo restores the proposal. Review the exported sidecar before using reconstructions. They are design hypotheses.

## How it works

A separate detail pass caps the configured minimum area at three squared median stroke widths in physical units. It preserves small faces independently of curve smoothing. Unrepresented open graph strokes must be at least three stroke widths long and mostly separated from existing output. Labels on a chart can pass these geometry tests too.

The mode uses shared centreline fitting, then checks interrupted outlines. A long measured arc can support a complete ellipse. Other candidates use a tangent-matched cubic where foreground strokes continue across both ends of a shared interval. The proposed extension must stay behind neighboring geometry and pass area, orientation and simplicity checks. An existing mirrored-shoulder estimate can also be converted into editable curves. These heuristics cannot determine all depth orders or reconnect every interrupted component.

Each part has an independent closed CAD curve. A completed part retains its measured loop for rejection. File metadata identifies the inference method and review state. Join diagnostics from the shared network describe the pre-completion geometry. Crossings of inferred geometry are recorded separately in the completion report.

## Offline checks

Run `python -m tools.component_review input.png sample.3dm designer.3dm` with the matching sample sidecar in the same folder. Run `python -m tools.component_suite <image-folder>` for additional designs and deterministic layered drawings with and without grayscale noise. Outputs are local to build/components. No Rhino desktop session is required.

On the supplied Tikka the 50 mm calibration implies 0.0185115 mm/px. The saved sample used 1 mm² minimum area, gap factor 5 and Balanced at 114%. The comparison uses the same requested settings. The detailed graph uses the same stroke-based cutoff as the new mode.

| Same-image diagnostic | Saved sample | Detailed graph | Components |
|---|---:|---:|---:|
| Closed / open curves | 63 / 13 | 146 / 32 | 146 / 42 |
| Observed ink recall | 74.20% | 95.66% | 97.55% |
| Small islands matched | 5/99 | 79/99 | 79/99 |
| Controls | 3,118 | 72,847 | 4,550 |
| Mean inflections per closed curve | 8.48 | 23.37 | 5.05 |
| Mean displacement vs 0.1 mm Gaussian copy | 0.00558 mm | 0.00781 mm | 0.00691 mm |

The coverage check reads the exported 3DM. It counts thresholded ink skeleton pixels within half the reported stroke width of an on-ink CAD pixel, removing marked inferred spans from the prediction first. Small islands are white connected regions between three squared stroke widths and 1 mm², matched one-to-one by interior point and comparable area. This is a proxy. Facet spaces need not be standalone parts. Inflections use 600 samples, a five-point circular mean and a 0.02/mm threshold. The sparser original has less absolute Gaussian displacement but omits substantial detail.

The 19 inferred components include the three lower drops and central stone. About 0.20% of observed curve pixels lie outside the dark mask, rising to 3.66% with hidden spans. The earlier designer model has 2.42 mean inflections per closed loop, for style comparison only. The saved sample and screenshots do not provide a matched editable reference for hidden-geometry accuracy.

## Broader coverage and failure analysis

The first run on the thin drawing failed inside shared-edge fitting. The two sides of a narrow face simplified to a single chord and the polygon constructor received only two vertices. This now triggers local refitting before polygon construction, including in Shared centreline. A synthetic lens reproduces the failure.

Components limits curve displacement on thin strokes. Automatic thresholding also tests a more permissive threshold on uniform backgrounds with fragmented hairlines. It accepts the alternative only when most components were tiny, the component count more than halves and ink growth stays below 2.5 times the initial mask. Explicit thresholds are retained. On the thin drawing, the original Otsu mask broke connected artwork into specks. Simply returning open strokes produced 625 fragments. Reconnecting the raster first reduced that to 42.

All four designs use 0.03 mm/px for comparison, automatic polarity, Balanced at 100%, and a 0.05 mm² requested cutoff. Shared centreline here includes the polygon guard. This suite measures the visible loops before inferred completions, unlike the final CAD read-back check above.

| Drawing | Shared recall | First components run | Final components recall | Mean flips, Shared / Components |
|---|---:|---:|---:|---:|
| Thumbnail pendant | 80.52% | 82.55% | 96.88% | 3.56 / 5.93 |
| Faceted cut chart | 49.13% | 62.77% | 78.72% | 3.16 / 5.97 |
| Shape outline chart | 39.10% | 55.05% | 73.70% | 0.46 / 1.35 |
| Thin pendant | 2.40% | failed | 80.42% | 0.93 / 6.14 |

Coverage increased at a cost in inflections. Text and tiny facet cells can become components. The 358 closed loops on the cut chart are not 358 separate gemstones. The thresholded skeleton check includes labels and is sensitive to pixel rounding on hairlines.

The synthetic suite uses six layered scenes, varying pen widths, rotations, overlap and shape families including beads, petals, bands, scrolls and drops. Each was also tested with blur and Gaussian noise. One-to-one visible IoU of at least 0.5 matched 48/48 parts in each group with one extra loop per group. Mean recall was 99.95% clean and 99.88% noisy. Mean flips increased from 1.23 to 1.35. These scenes produced no automatic completions. They test visible recovery, not hidden-geometry success. The separate obscured-circle regression checks the actual reconstructed curve against known full geometry.
