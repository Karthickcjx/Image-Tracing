"""Generate ChArUco sheets, estimate lens parameters and rectify photographs."""

import argparse

import cv2
import numpy as np
from PIL import Image

from engine.capture import load_image, rectify


BOARD = cv2.aruco.CharucoBoard((12, 10), 10, 7,
                               cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_100))


def sheet(blank_center):
    pixels = BOARD.generateImage((2600, 2200), marginSize=100)
    if blank_center:
        pixels[700:1500, 700:1900] = 255
    return Image.fromarray(pixels)


def landmarks(rgb):
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    points, ids, _, _ = cv2.aruco.CharucoDetector(BOARD).detectBoard(gray)
    if ids is None or len(ids) < 12 or BOARD.checkCharucoCornersCollinear(ids):
        raise ValueError("Need at least 12 spread-out board corners. Check focus and framing.")
    return BOARD.matchImagePoints(points, ids)


def calibrate(views, output):
    if len(views) < 15:
        raise ValueError("Provide 15 or more calibration views.")
    objects, images = [], []
    size = None
    for path in views:
        rgb, _ = load_image(path)
        if size and size != rgb.shape[1::-1]:
            raise ValueError("All views must have the same resolution and orientation.")
        size = rgb.shape[1::-1]
        world, pixels = landmarks(rgb)
        objects.append(world)
        images.append(pixels)
    rms, matrix, distortion, _, _ = cv2.calibrateCamera(objects, images, size, None, None)
    np.savez(output, matrix=matrix, distortion=distortion, size=size, rms=rms)
    print(f"Lens reprojection RMS {rms:.4f} px")


def rectify_sheet(rgb):
    world, pixels = landmarks(rgb)
    mm = world.reshape(-1, 3)[:, :2]
    matrix, _ = cv2.findHomography(pixels, mm)
    if matrix is None:
        raise ValueError("Cannot fit a plane to detected markers.")
    predicted = cv2.perspectiveTransform(pixels.reshape(-1, 1, 2), matrix).reshape(-1, 2)
    rms = np.sqrt(np.mean(np.sum((predicted - mm) ** 2, axis=1)))
    # Discard 1 mm on each side of the 60 x 40 mm blank window.
    window = np.float32([[[31, 31], [89, 31], [89, 69], [31, 69]]])
    corners = cv2.perspectiveTransform(window, np.linalg.inv(matrix))[0]
    if np.any(corners < 0) or np.any(corners >= rgb.shape[1::-1]):
        raise ValueError("Keep the full central window in frame.")
    image, pitch = rectify(rgb, corners, 58, 38)
    return image, pitch, rms


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    board = commands.add_parser("sheet")
    board.add_argument("output")
    board.add_argument("--window", action="store_true")
    lens = commands.add_parser("lens")
    lens.add_argument("output")
    lens.add_argument("views", nargs="+")
    photo = commands.add_parser("photo")
    photo.add_argument("input")
    photo.add_argument("output")
    photo.add_argument("--lens")
    frame = commands.add_parser("frame")
    frame.add_argument("output")
    frame.add_argument("--window",action="store_true")
    profile = commands.add_parser("profile")
    profile.add_argument("output")
    profile.add_argument("views",nargs="+")
    args = parser.parse_args()
    if args.action in ("frame","profile"):
        import json
        from pathlib import Path
        from engine import fiducial
        if args.action=="frame":
            dpi = 25.4*128/fiducial.SQUARE
            Image.fromarray(fiducial.target(window=args.window)).save(args.output,dpi=(dpi,dpi))
        else:
            data = fiducial.calibrate(load_image(path)[0] for path in sorted(args.views))
            Path(args.output).write_text(json.dumps(data,indent=2,allow_nan=False),encoding="utf8")
        return
    if args.action == "sheet":
        sheet(args.window).save(args.output, dpi=(508, 508))
    elif args.action == "lens":
        calibrate(args.views, args.output)
    else:
        rgb, _ = load_image(args.input)
        if args.lens:
            with np.load(args.lens) as lens:
                if tuple(lens["size"]) != rgb.shape[1::-1]:
                    parser.error("Lens profile does not match photo size.")
                rgb = cv2.undistort(rgb, lens["matrix"], lens["distortion"])
        image, pitch, rms = rectify_sheet(rgb)
        Image.fromarray(image).save(args.output, dpi=(25.4 / pitch,) * 2)
        print(f"Marker RMS {rms:.4f} mm, sample spacing {pitch:.6f} mm/px")


if __name__ == "__main__":
    main()
