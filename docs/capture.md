# Capture and camera calibration

Prefer a 600–1200 dpi flatbed scan. Include a ruler at the same height as the outline. Confirm the DPI against the ruler because software can replace image metadata. Unequal horizontal and vertical DPI values require resampling or rescanning. For photos use diffuse light and a fixed camera perpendicular to the work surface.

Capture warnings check contrast, image size, edge sharpness and clipping. They are heuristics. A high-contrast sketch can trigger clipping and a textured background can conceal blur. Inspect the jewellery edges at full resolution.

## Optional ChArUco workflow for photos

From the repository root with the Python environment active, generate two sheets.

~~~powershell
python -m tools.calibrate sheet board.png
python -m tools.calibrate sheet window.png --window
~~~

Print at 100% with scaling disabled. Each image is 130 × 110 mm including a 5 mm margin. Check the printed grid measures 120 × 100 mm and each square measures 10 mm. Wrong print size causes systematic scale error even when marker residuals are low.

1. For lens correction, photograph the complete board at 15–25 distinct tilts, distances and positions, including the frame edges. Keep resolution, orientation, focus and zoom fixed for calibration and subsequent photographs. Put these photos in a dedicated directory.
2. Place the piece inside the window sheet's white centre. Leave room around the outline. The output covers the central 58 × 38 mm. Keep all surrounding markers visible.
3. Estimate the lens profile once, then rectify each photo.

~~~powershell
$views = (Get-ChildItem .\views\*.jpg).FullName
python -m tools.calibrate lens camera.npz @views
python -m tools.calibrate photo pendant.jpg corrected.png --lens camera.npz
~~~

Omit `--lens camera.npz` to correct perspective alone. The lens command reports reprojection RMS in pixels. The photo command reports marker RMS in millimetres and records sampling density in PNG metadata. Open corrected.png in the desktop app. Verify a known physical dimension before export. A large residual relative to your tolerance calls for another capture. These residuals describe fit on the calibration points only. A raised object, warped paper or lens mismatch may still produce an inaccurate outline.
