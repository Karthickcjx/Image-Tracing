# Task 0 · Frozen diagnosis

The local working tree includes the uncommitted application. [Baseline](baseline_before_next.json) records HEAD, source hashes, package versions, parameters and per-image results. The engine was unchanged. The first validation run caught an incorrect test expectation at 127.5. Correcting the assertion for round-to-even left the fixture hash unchanged. All 45 tests now pass (42 existing, three new).

| Gate | Prior | Rerun |
|---|---:|---:|
| Rings, both modes | 48 | 48/48 |
| Additional design loops, both modes | 21 | 21/21 |
| Native Classic / Advanced | 23 / 24 | 23 / 24 of 26 |
| Filled mean IoU, Classic / Advanced | 99.655 / 99.543% | unchanged |
| Manual pendant retries, both modes | 2 | 2/2 |
| Independent cases, both modes | new | 7/8 |

The 21 counts oval seat 2, thin wire 2, pendant 2, earring 2, floral 10, heart 1 and filigree 2. Rings 01–24 add two each. Both engines recovered **69 of 69** synthetic loops. Expected counts now survive rejected designs. Gap chains, held-out cases and supplied images are separate experiments without the same CAD loop definitions.

**Native failures.** Fine pendant, Otsu 215, no border contact, 179 contours, five filtered, 20 touching pairs among the remaining raw contours, five still intersecting after refinement and fitting. Both engines fail topology. Bold pendant, Otsu 178, 194 contours, five foreground pixels on the top edge. Both fail the frame guard before refinement. See [evidence](../build/diagnosis/pendants.json) and the adjacent image directories.

**Heart.** The upper notch is already 0.170000 mm off after rasterization and thresholding. Capture blur/noise raises this to 0.210950, engine blur and threshold to 0.250000. Subpixel refinement reduces it to 0.230466. Contour smoothing leaves it unchanged, geometry smoothing yields 0.231481 and fitting yields 0.231754. The [overlay](../build/diagnosis/heart.png) contradicts the proposed primary cause. Corner protection alone cannot recover missing pixels.

**Silhouettes.** Advanced is larger in 19 crops, smaller in two and unchanged in three. Of 602 differing pixels, 404 were added and 198 removed. Net area errors against the masks were −305 px² Classic and −99 px² Advanced. The relative expansion improves aggregate area bias while reducing overlap.

**Held out.** Both engines passed weights 3/6/12, pierced, low contrast, inverted, rotated, noisy and thin 1. Border contact failed. No physical measurements were made.
