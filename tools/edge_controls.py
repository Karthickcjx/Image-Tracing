"""Isolate the half-contrast contour independently from Otsu and CAD fitting."""
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.special import ndtr

from tools.attribution import GRID, encode


def controls(radius: float = 40., width: float = 3., density: int = 64) -> list[dict]:
    """Numerically convolve local half-planes, circle slices and a stripe in pixel units."""
    rows = []
    for sigma in GRID["blur"]:
        # Integrate vertical slices with a Gaussian, then convolve along x.
        # x is measured away from the true right edge. Six sigma support.
        x = np.arange(-18*density,18*density+1)/density
        w = np.exp(-.5*(x/sigma)**2) if sigma else (x==0).astype(float)
        w /= w.sum()
        cap = np.sqrt(radius**2-x*x)-radius
        disk = np.zeros_like(x)
        for dx, weight in zip(cap,w):
            disk += weight*np.clip(.5+density*(dx-x),0,1)
        edge = np.clip(.5-density*x,0,1)
        bar = edge*np.clip(.5+density*(x+width),0,1)
        for name, profile in (("straight",edge),("disk",disk),("thin_line",bar)):
            if sigma:
                profile = gaussian_filter1d(profile,sigma*density,truncate=6,mode="nearest")
            for gamma in (False, True):
                signal = (230-195*profile)/255
                ends = np.array([35,230])/255
                if gamma:
                    signal, ends = encode(signal), encode(ends)
                crossing = np.flatnonzero(signal<=ends.mean())
                offset = None
                if len(crossing):
                    i = crossing[-1]
                    offset = np.interp(ends.mean(),signal[i:i+2],x[i:i+2])
                rows.append(dict(shape=name,sigma_px=sigma,srgb=gamma,bias_px=offset,
                                 width_px=2*offset+width if name=="thin_line" and offset is not None else None,
                                 linear_prediction_px=-sigma**2/(2*radius) if name=="disk" else
                                 0 if name=="straight" else None,
                                 linear_bar_peak=(2*ndtr(width/(2*sigma))-1 if sigma else 1.)
                                 if name=="thin_line" else None))
    return rows
