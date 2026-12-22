# Filigree workspace audit

Before implementation, Qt offscreen Fusion at 1320 × 860 gave 31 visible button, spin and combo targets including layer switches, excluding scrollbars and canvas. 10 setting inputs were visible (six more layer switches). See build/ux/before, captured by tools.ux_before. The mode, scroll and Parts screens are real widget captures. Transient prompts and portable file dialogs are reconstructed examples, not native Windows captures. There was one fixed light appearance and no five separate steps.

## Ranked friction

1. Scale competes with scan and camera settings. From an open image the shortest measured Parts route by walkthrough takes 10 clicks (Scale, two points, length OK, note OK, decline second check, Parts, gap OK, Export, Save). Six decisions beyond picking points include calibration route, note, cross-check, tracing route, gap and destination. Assumes accepted default format, no replacement.
2. Outline and Parts workflows compete, with separate export paths. A first-time user must know which result they want before starting.
3. Ten technical terms by inspection of the initial screen include DPI, mm/px, rectify, camera profile, foreground, threshold, fit limit, designer graph, centreline and preprocessing.
4. Review splits flags, layer visibility, AI and corrections across multiple panels. No persistent progress.
5. Names, model management and diagnostic overlays have equal prominence.

## Control disposition

Each comma-separated name in a row gets the same decision. Original commands remain accessible through Advanced.

|Decision|Controls|
|---|---|
|Keep visible by step|Open, Sample, Scale, Parts, Fit, Measure, Merge, Split, Redraw, Accept|
|Rename|Export CAD → Export, Source → Image, SAM select → Smart pick, Suggest groups → Suggestions, Retrain locally → Learn from my corrections, Relabel → Change type|
|Move to right-click|Rename, Relabel shortcut, Delete, Accept suggestion, Reject|
|Move to menu|Save project, Undo, Redo, Pan (space drag), part visibility via Layers|
|Move to Advanced|Rectify, Nodes, Outer, Inner, Edge strength, Deviation, Original, scan DPI, Apply scan DPI, Rectify with camera profile, Check outer width, second dimension, scale note, grid spacing, rectangle width and height|
|Move to Advanced|Foreground, Threshold, Fit limit, Min area, Curve fitting, Parts mode, Outline position, Gap angle, endpoint gap, Interpretation, Flag gaps, Automatic preprocessing, Allocate end-to-end budget, Request, Fit cap, Smoothing, Corner sensitivity, Snap symmetry, Prefer G2 continuity, Protect sharp corners, Stabilize tips, Review glare, Trace outlines, segment review|
|Move to Advanced|part checkboxes, Load AI preview, Show closed gaps, Show unexplained ink, Verify measured parts, Front, Back, Mark as space, Finish, queue filter, layer threshold, Undo prompt, Model versions, Accept group, Reject group, Accept AI type|
|Remove duplicate in guided view|Parts Fit, Parts Undo and Redo, Parts Export|
