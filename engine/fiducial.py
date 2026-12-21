"""ChArUco calibration and single-pass planar correction for a 20.48 mm window."""
import cv2
import numpy as np

from .preprocess import Transform

SQUARE = 2.56
WINDOW = 8*SQUARE
GUARD = SQUARE/4
BOARD = cv2.aruco.CharucoBoard((14,14), SQUARE, .7*SQUARE,
                                cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_100))
MANUAL = "scale unverified; perspective uncorrected"


def target(cell: int = 128, window: bool = True) -> np.ndarray:
    """Render with a one-square white margin. Print at 25.4*cell/SQUARE DPI."""
    sheet = BOARD.generateImage((16*cell,16*cell),marginSize=cell)
    if window:
        sheet[4*cell:12*cell,4*cell:12*cell] = 255
    return sheet


def detect(image: np.ndarray) -> tuple[np.ndarray,np.ndarray,np.ndarray]:
    """Return board-plane millimetres, sensor pixel centres and reserved IDs."""
    gray = cv2.cvtColor(image,cv2.COLOR_RGB2GRAY) if image.ndim==3 else image
    corners, ids, _, _ = cv2.aruco.CharucoDetector(BOARD).detectBoard(gray)
    if ids is None or len(ids)<18:
        raise ValueError("Too few ChArUco corners.")
    order = np.argsort(ids.ravel())
    ids = ids.ravel()[order]
    world = BOARD.getChessboardCorners()[ids,:2].astype(float)-7*SQUARE
    points = corners[order].reshape(-1,2).copy()
    cv2.cornerSubPix(gray,points,(5,5),(-1,-1),(cv2.TERM_CRITERIA_COUNT|cv2.TERM_CRITERIA_EPS,40,.001))
    return world,points.astype(float),ids%4==0


def project(points: np.ndarray, h: np.ndarray) -> np.ndarray:
    """Transform pixel centres or metric landmarks by a homogeneous matrix."""
    return cv2.perspectiveTransform(np.asarray(points,float).reshape(-1,1,2),h).reshape(-1,2)


def undistort(pixels: np.ndarray, camera: dict) -> np.ndarray:
    """Remove lens distortion while keeping units in undistorted pixels."""
    k = np.array(camera["matrix"],float)
    return cv2.undistortPoints(pixels.reshape(-1,1,2),k,np.asarray(camera["distortion"],float),
                               P=k).reshape(-1,2)


def rms(delta: np.ndarray) -> float:
    """Euclidean RMS over corresponding landmarks."""
    return float(np.sqrt(np.mean(np.sum(delta**2,axis=1))))


def calibrate(views) -> dict:
    """Fit intrinsics on full board views, excluding all independent check IDs."""
    objects, images, checks = [], [], []
    size = None
    for view in views:
        if size is not None and size!=view.shape[1::-1]:
            raise ValueError("Keep camera resolution fixed.")
        size = view.shape[1::-1]
        mm, px, check = detect(view)
        if check.sum()<6 or (~check).sum()<12:
            raise ValueError("Insufficient spread of calibration landmarks.")
        objects.append(np.column_stack((mm[~check],np.zeros(sum(~check)))).astype("f"))
        images.append(px[~check].astype("f"))
        checks.append((mm[check],px[check]))
    if len({p.tobytes() for p in images})<15:
        raise ValueError("Use at least 15 different full-board views.")
    error,k,d,rot,trans = cv2.calibrateCamera(objects,images,size,None,None,
        flags=cv2.CALIB_ZERO_TANGENT_DIST|cv2.CALIB_FIX_K3)
    profile = dict(matrix=k.tolist(),distortion=d.ravel().tolist(),size=list(size),
                   views=len(images),fit_rms_px=error)
    pixels, metric = [], []
    for (mm,px),r,t in zip(checks,rot,trans):
        pred = cv2.projectPoints(np.column_stack((mm,np.zeros(len(mm)))),r,t,k,d)[0]
        pixels.append(pred.reshape(-1,2)-px)
        plane = k @ np.column_stack((cv2.Rodrigues(r)[0][:,:2],t))
        metric.append(project(undistort(px,profile),np.linalg.inv(plane))-mm)
    profile.update(check_rms_px=rms(np.vstack(pixels)),check_rms_mm=rms(np.vstack(metric)))
    return profile


def estimate(world: np.ndarray, pixels: np.ndarray, check: np.ndarray, camera: dict,
             residual_limit: float = .02) -> dict:
    """Use disjoint landmarks to estimate and independently check the metric map."""
    if check.sum()<6 or (~check).sum()<12:
        raise ValueError("Need 12 fit and six check corners.")
    for group in (world[check],world[~check]):
        if np.any(np.ptp(group,axis=0)<WINDOW):
            raise ValueError("Insufficient board coverage.")
    fixed = undistort(pixels,camera)
    h,_ = cv2.findHomography(fixed[~check],world[~check],0)
    if h is None or not np.isfinite(h).all():
        raise ValueError("Invalid plane.")
    measured = project(fixed[check],h)
    ref = world[check]
    residual = rms(measured-ref)
    if not np.isfinite(residual) or residual>residual_limit:
        raise ValueError(f"Independent check RMS {residual:.5f} mm exceeds limit.")
    i,j = np.triu_indices(len(ref),1)
    lengths = np.linalg.norm(ref[i]-ref[j],axis=1)
    keep = lengths>=WINDOW/2
    i,j,lengths = i[keep],j[keep],lengths[keep]
    errors = np.linalg.norm(measured[i]-measured[j],axis=1)-lengths
    # Equal-area central pitch in the undistorted image. Directional
    # foreshortening remains visible in the two separate axes.
    inv = np.linalg.inv(h)
    probes = project(np.array([[-.5,0],[.5,0],[0,-.5],[0,.5]]),inv)
    axes = probes[1::2]-probes[::2]
    pitch = 1/np.sqrt(abs(np.linalg.det(axes)))
    return dict(camera=camera,homography=h.tolist(),path="ChArUco",fit_count=int(sum(~check)),
                check_count=int(sum(check)),check_rms_mm=residual,limit_mm=residual_limit,
                input_pitch=pitch,axis_pitch=(1/np.linalg.norm(axes,axis=1)).tolist(),
                uncertainty_mm_per_px=pitch*np.std(errors/lengths),
                check_points_mm=ref.tolist(),pairs=np.column_stack((i,j)).tolist(),
                lengths_mm=lengths.tolist(),signed_errors_mm=errors.tolist())


def source_pixels(mm: np.ndarray, mapping: dict) -> np.ndarray:
    """Inverse metric plane to original OpenCV pixel centres, including radial distortion."""
    cam = mapping["camera"]
    k = np.array(cam["matrix"])
    rays = project(mm,np.linalg.inv(np.array(mapping["homography"]) @ k))
    xyz = np.column_stack((rays,np.ones(len(rays))))
    return cv2.projectPoints(xyz,np.zeros(3),np.zeros(3),k,np.array(cam["distortion"]))[0].reshape(-1,2)


def rectify(image: np.ndarray, camera: dict, pitch: float = .04,
            residual_limit: float = .02) -> tuple[np.ndarray,Transform]:
    """Verify a photograph and rectify its window at the requested grid spacing."""
    if list(image.shape[1::-1])!=camera["size"]:
        raise ValueError("Camera profile resolution mismatch.")
    if not .004<=pitch<=.2:
        raise ValueError("Choose a grid from .004 to .2 mm/px.")
    mapping = estimate(*detect(image),camera,residual_limit)
    n = round((WINDOW-2*GUARD)/pitch)
    mapping.update(grid_mm_per_px=pitch,origin_mm=[-n*pitch/2]*2)
    transform = Transform(0,1,n,n,pitch,mapping)
    output = np.empty((n,n)+image.shape[2:],dtype=image.dtype)
    for start in range(0,n,128):
        y,x = np.mgrid[start:min(start+128,n),:n]
        xy = np.column_stack((x.ravel(),y.ravel()))
        uv = source_pixels(transform.to_mm(xy+.5)+mapping["origin_mm"],mapping)
        if not np.isfinite(uv).all() or np.any(uv<0) or np.any(uv>=camera["size"]):
            raise ValueError("Retain the full window in the photograph.")
        output[start:start+128] = cv2.remap(image,uv.reshape(*x.shape,2).astype("f"),None,
                                           cv2.INTER_LANCZOS4,borderMode=cv2.BORDER_REPLICATE)
    return output,transform
