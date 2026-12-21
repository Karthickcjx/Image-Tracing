"""A synthetic openwork pendant with known scale, generated entirely locally."""
import cv2
import numpy as np


def pendant():
    mask = np.zeros((1200, 1400), np.uint8)
    center = (700, 656)
    def disk(x, y, radius, value=255):
        cv2.circle(mask, (round(x), round(y)), radius, value, -1, cv2.LINE_AA)
    disk(700, 179, 94)
    disk(700, 179, 55, 0)
    disk(*center, 425)
    disk(*center, 388, 0)
    angles = np.arange(16) * np.pi / 8
    for angle in angles:
        x, y = np.array(center) + 283 * np.array([np.cos(angle), np.sin(angle)])
        disk(x, y, 126)
    disk(*center, 185)
    for angle in angles:
        direction = np.array([np.cos(angle), np.sin(angle)])
        disk(*(np.array(center) + 379 * direction), 10, 0)
        pos = np.array(center) + 250 * np.array([np.cos(angle), np.sin(angle)])
        cv2.ellipse(mask, tuple(np.round(pos).astype(int)), (109, 36),
                    np.degrees(angle), 0, 360, 0, -1, cv2.LINE_AA)
    disk(*center, 90, 0)
    for angle in angles:
        disk(*(np.array(center) + 118 * np.array([np.cos(angle), np.sin(angle)])), 12, 0)
    y, x = np.indices(mask.shape, dtype=np.float32)
    bevel = cv2.GaussianBlur(mask.astype(np.float32), (0, 0), 4)
    shine = np.clip((np.gradient(bevel, axis=0) + np.gradient(bevel, axis=1))*1.5, -36, 27)
    gold = 18*np.sin((x+y)*0.018) + 11*np.cos((x-y)*0.032) + shine
    metal = np.clip(np.array([176, 110, 40]) + gold[..., None], 15, 224)
    rgb = 247 + (metal - 247) * (mask[..., None]/255)
    return np.uint8(rgb), 0.04


