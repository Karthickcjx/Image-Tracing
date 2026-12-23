# DeepSketch review experiment

The [authors' repository](https://github.com/Nauhcnay/Deep-Sketch-Vectorization)
uses the spelling `Nauhcnay`. This experiment reads files only. The existing
Components trace fits shared edges, completes loops and proposes ink repairs.
Stroke continuity alone cannot identify the owner of a shared edge or recover
a gap covered by ink. All repair decisions remain with the reviewer.

## Expected input

Target the [batch CLI](https://github.com/Nauhcnay/Deep-Sketch-Vectorization/blob/main/predict_s1.py#L1006-L1159)
CPU workflow with `--refine --rdp`, no resize, thinning, extraction or Bézier
fitting. Use `svg_full/input_final.svg` for an exact copy named `input.png`.
The [writer](https://github.com/Nauhcnay/Deep-Sketch-Vectorization/blob/main/predict_s1.py#L445-L483)
produces strokes. The adapter accepts plain UTF-8 SVG with direct unfilled
paths, one absolute M and explicit L commands per path, no transforms,
comments or DTDs. Limits are 8 MiB, 10,000 paths and 250,000 points.

[Preprocessing](https://github.com/Nauhcnay/Deep-Sketch-Vectorization/blob/main/predict_s1.py#L252-L286)
crops each dimension down to a multiple of eight. The CLI doubles the refined
coordinates. We expect the final viewBox to start at zero and span twice those
cropped dimensions. Divide by two and leave the right and bottom strips uncovered.
This assumption has only been tested with fixtures. Matching dimensions cannot
verify image identity, orientation or registration. Reject misaligned previews.

## Pendant benchmark after approval

1. Record the Tikka PNG hash, dimensions, orientation, software revisions and
   weight hashes. Use fresh isolated input and output directories per run.
   Preserve the original and prior reports. Repeat the [documented settings](components.md)
   with Components + overlaps, Balanced 114%, minimum 1 mm², gap factor 5 and
   the same 50 mm calibration. Verify scale separately before reporting mm.
2. Before viewing predictions, have a designer label intended gaps, intentional
   joins, overlaps and unknowns on this exact raster. Include pinched tips,
   shared bands, drops and the central stone. Mark visible reference curves
   and desired closed parts. Exclude unknowns from accuracy denominators and
   report their count. Include synthetic joined and separated pairs with known geometry.
3. Verify registration at the top, centre and both lower sides on clear strokes.
   Record pixel offsets and crop loss. Stop for systematic drift or scale mismatch.
   Confirm that toggling alone leaves exported geometry and project state identical.
4. Compare two fresh copies of the same trace with and without the overlay.
   Counterbalance review order across reviewers and score edits blind to condition.
   Record correct separations per intended gap, false splits per intended join,
   missed splits, closed non-self-intersecting parts matched one-to-one, 95th
   percentile visible edge error in pixels, review time and manual edit count.
   Report paired counts by region. Track stroke coverage separately.
5. Pursue further trials only if correct separations improve without extra false
   splits, invalid loops or worse visible edge error. One pendant cannot establish
   manufacturing accuracy or justify automatic repairs.
