from pathlib import Path
from typing import BinaryIO

import cv2
import numpy as np
from PIL import Image, ImageOps

MIN_RECEIPT_SHARE = 0.1  # of the photo area
MIN_RECTANGULARITY = 0.85  # outline area / its tightest rectangle
MIN_BRIGHT_INSIDE = 0.9  # share of bright pixels the crop must keep
MIN_EDGE_CONTRAST = 40  # gray levels between the paper and its surroundings


def prepare(src: Path | BinaryIO) -> Image.Image:
    """Return the photo upright, cropped to the receipt and with more contrast."""
    with Image.open(src) as photo:
        img = ImageOps.exif_transpose(photo).convert("RGB")
    box = _find_receipt(img)
    if box is not None:
        img = img.crop(box)
    return ImageOps.autocontrast(img, cutoff=1, preserve_tone=True)


def _find_receipt(img: Image.Image) -> tuple[int, int, int, int] | None:
    """Return the receipt's bounding box, or None when its borders are unclear."""
    gray = cv2.GaussianBlur(np.asarray(img.convert("L")), (5, 5), 0)
    _, bright = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    contours, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None

    outline = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(outline)
    if area < MIN_RECEIPT_SHARE * gray.size:
        return None
    _, (rect_w, rect_h), _ = cv2.minAreaRect(outline)
    if area < MIN_RECTANGULARITY * rect_w * rect_h:
        return None

    x, y, w, h = cv2.boundingRect(outline)
    kept = np.count_nonzero(bright[y : y + h, x : x + w])
    if kept < MIN_BRIGHT_INSIDE * np.count_nonzero(bright):
        return None
    if not _has_sharp_edge(gray, outline):
        return None

    margin = round(0.01 * max(img.size))
    return (
        max(x - margin, 0),
        max(y - margin, 0),
        min(x + w + margin, img.width),
        min(y + h + margin, img.height),
    )


def _has_sharp_edge(gray: np.ndarray, outline: np.ndarray) -> bool:
    """Tell a paper edge from a gradual change in lighting."""
    mask = np.zeros_like(gray)
    cv2.drawContours(mask, [outline], -1, 255, cv2.FILLED)
    size = max(5, round(0.02 * max(gray.shape))) | 1
    kernel = np.ones((size, size), np.uint8)
    inside = (mask > 0) & (cv2.erode(mask, kernel) == 0)
    outside = (mask == 0) & (cv2.dilate(mask, kernel) > 0)
    if not inside.any() or not outside.any():
        return False
    return gray[inside].mean() - gray[outside].mean() >= MIN_EDGE_CONTRAST
