"""Seeded synthetic camera model. All light levels are in grayscale units."""
import cv2
import numpy as np


EFFECTS = ("perspective", "radial", "blur", "gaussian", "shot", "gradient",
           "shadow", "glare", "texture", "jpeg")


def degrade(gray: np.ndarray, severity: float, seed: int,
            **controls: float) -> tuple[np.ndarray, dict]:
    """Return a same-size capture and replay metadata, leaving the source intact.

    Each name in EFFECTS accepts a multiplier from zero (off) to one (default).
    Multiply by severity in [0, 1] to obtain effective strengths. Coordinates
    u,v span roughly [-1,1] on each axis. The inverse camera map combines a
    projective denominator and first-order radial distortion in one resampling.
    Noise fields use separate seeded streams so disabling one leaves others fixed.
    """
    if gray.ndim != 2 or gray.dtype != np.uint8 or gray.size == 0:
        raise ValueError("Expected a nonempty 8-bit grayscale image")
    if set(controls) - set(EFFECTS):
        raise ValueError(f"Unknown control. Choose from {EFFECTS}")
    if any(not 0 <= x <= 1 for x in (severity, *controls.values())):
        raise ValueError("Severity and controls must be in [0, 1]")
    levels = {key: float(controls.get(key, 1)) for key in EFFECTS}
    s = {key: float(severity)*value for key, value in levels.items()}
    texture, read, shot = [np.random.default_rng(k) for k in np.random.SeedSequence(seed).spawn(3)]
    h, w = gray.shape
    y, x = np.indices(gray.shape, dtype=np.float32)
    u, v = (2*x+1)/w-1, (2*y+1)/h-1
    a, b = .007*s["perspective"], -.005*s["perspective"]
    k = .009*s["radial"]
    scale = (1+k*(u*u+v*v))/(1+a*u+b*v)
    image = cv2.remap(gray.astype(np.float32), x+(scale-1)*u*w/2, y+(scale-1)*v*h/2,
                      cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    # Paper grain, illumination gradient and elliptical light patches.
    grain = 4*s["texture"]
    image += grain*cv2.GaussianBlur(texture.standard_normal(gray.shape), (3, 3), .55)
    image *= 1+.08*s["gradient"]*(u-.5*v)
    image *= 1-.21*s["shadow"]*np.exp(-.5*(((u+.52)/.45)**2+((v-.35)/.68)**2))
    image += 80*s["glare"]*np.exp(-.5*(((u-.45)/.21)**2+((v+.25)/.14)**2))
    sx, sy = 1.4*s["blur"], .7*s["blur"]
    if sx:
        image = cv2.GaussianBlur(image, (0, 0), sx, sigmaY=sy)

    # Poisson variance in DN² = gain * signal. At full severity a white
    # pixel produces 4096 photoelectrons. Gaussian read noise is additive.
    gain = (255/4096)*s["shot"]**2
    if gain:
        # Ignore sub-resolution shot noise when the expected electron count
        # would exceed NumPy's int64 Poisson sampler range.
        signal = np.maximum(image, 0).astype(float)
        if gain <= signal.max() / (np.iinfo(np.int64).max / 2):
            gain = 0.
        else:
            image = shot.poisson(signal/gain)*gain
    sigma = 3*s["gaussian"]
    image = np.clip(np.rint(image+sigma*read.standard_normal(gray.shape)), 0, 255).astype(np.uint8)
    quality = round(100-55*s["jpeg"]) if s["jpeg"] else None
    if quality is not None:
        ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not ok:
            raise OSError("JPEG encoding failed")
        image = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)

    return image, dict(seed=int(seed), severity=float(severity), controls=levels,
                       perspective_uv=[a,b], radial_k=k, blur_sigma_px=[sx,sy],
                       grain_sigma=grain, gradient_uv=[.08*s["gradient"], -.04*s["gradient"]],
                       shadow_depth=.21*s["shadow"], glare_peak=80*s["glare"],
                       shot_gain=gain, read_sigma=sigma, jpeg_quality=quality)
