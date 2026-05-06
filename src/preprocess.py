"""
preprocess.py
Image pre-processing utilities for Thai election OCR.
Handles PDF-to-image conversion, deskewing, denoising, contrast enhancement,
and score-column isolation.
"""

import cv2
import numpy as np
from PIL import Image, ImageEnhance
from pdf2image import convert_from_path
from pathlib import Path
from typing import Union
import logging

from .config import DPI, CONTRAST_FACTOR, SHARP_FACTOR, UPSCALE_MIN_W

log = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# PDF → IMAGE
# ──────────────────────────────────────────────

def convert_pdf_to_image(pdf_path: Union[str, Path],
                         page_num: int = 1,
                         dpi: int = DPI) -> Image.Image:
    """Render one page of a PDF to a PIL Image (page_num is 1-indexed)."""
    pages = convert_from_path(str(pdf_path), dpi=dpi)
    if page_num < 1 or page_num > len(pages):
        raise ValueError(
            f"page_num={page_num} out of range for {pdf_path} ({len(pages)} pages)"
        )
    return pages[page_num - 1]


# ──────────────────────────────────────────────
# DESKEW
# ──────────────────────────────────────────────

def deskew(img: np.ndarray) -> np.ndarray:
    """Correct slight rotation caused by scanning."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.bitwise_not(gray)
    coords = np.column_stack(np.where(gray > 50))
    if len(coords) == 0:
        return img
    angle = cv2.minAreaRect(coords)[-1]
    if angle < -45:
        angle += 90
    if abs(angle) < 0.5:
        return img
    (h, w) = img.shape[:2]
    center = (w // 2, h // 2)
    M = cv2.getRotationMatrix2D(center, angle, 1.0)
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_REPLICATE)


# ──────────────────────────────────────────────
# FULL PRE-PROCESS PIPELINE
# ──────────────────────────────────────────────

def preprocess(image: Image.Image) -> Image.Image:
    """
    Full pre-processing pipeline:
      deskew → denoise → contrast/sharpen → upscale to min 1200 px wide
    """
    img = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)

    img = deskew(img)

    img = cv2.fastNlMeansDenoisingColored(img, h=8, hColor=8,
                                          templateWindowSize=7,
                                          searchWindowSize=21)

    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    pil = ImageEnhance.Contrast(pil).enhance(CONTRAST_FACTOR)
    pil = ImageEnhance.Sharpness(pil).enhance(SHARP_FACTOR)

    w, h = pil.size
    if w < UPSCALE_MIN_W:
        scale = UPSCALE_MIN_W / w
        pil = pil.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
        log.debug(f"upscaled ×{scale:.1f}")

    return pil


# ──────────────────────────────────────────────
# ADAPTIVE THRESHOLDING
# ──────────────────────────────────────────────

def binarize(img: np.ndarray, method: str = "adaptive") -> np.ndarray:
    """
    Convert to a clean black/white image.
    'adaptive' handles uneven lighting (scanned forms).
    'otsu'     works well when lighting is uniform.
    """
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if len(img.shape) == 3 else img
    if method == "adaptive":
        return cv2.adaptiveThreshold(
            gray, 255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            blockSize=31,
            C=12
        )
    else:
        _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        return bw


def morphological_clean(bw: np.ndarray) -> np.ndarray:
    """Remove small noise dots while preserving digit strokes."""
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
    cleaned = cv2.morphologyEx(bw, cv2.MORPH_OPEN, kernel, iterations=1)
    kernel2 = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 2))
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_CLOSE, kernel2, iterations=1)
    return cleaned


# ──────────────────────────────────────────────
# SCORE-COLUMN CROPPER (configurable)
# ──────────────────────────────────────────────

def crop_score_column(pil_img: Image.Image,
                      col_x_pct: float = 0.62,
                      col_w_pct: float = 0.22,
                      margin_px: int = 8) -> Image.Image:
    """
    Crop only the 'ได้คะแนน' (score) column from the table image.
    Defaults assume the score column occupies ~62–84 % of image width.
    """
    w, h = pil_img.size
    x0 = max(0, int(w * col_x_pct) - margin_px)
    x1 = min(w, int(w * (col_x_pct + col_w_pct)) + margin_px)
    return pil_img.crop((x0, 0, x1, h))


def crop_cell(pil_img: Image.Image,
              row_index: int, total_rows: int,
              col_x_pct: float = 0.62, col_w_pct: float = 0.22,
              header_pct: float = 0.12) -> Image.Image:
    """Crop a single score cell by row index."""
    w, h = pil_img.size
    data_h = h * (1 - header_pct)
    cell_h = data_h / total_rows
    y0 = int(h * header_pct + row_index * cell_h)
    y1 = int(y0 + cell_h)
    x0 = int(w * col_x_pct)
    x1 = int(w * (col_x_pct + col_w_pct))
    return pil_img.crop((x0, y0, x1, y1))


# ──────────────────────────────────────────────
# SCORE-COLUMN ENHANCEMENT (configurable crop)
# ──────────────────────────────────────────────

def enhance_score_cells(pil_img: Image.Image,
                        upscale: int = 3,
                        binarize_method: str = "adaptive") -> Image.Image:
    """
    Aggressive enhancement pipeline for the configurable score column:
      isolate → upscale → denoise → binarize → morphological clean
    Returns enhanced PIL image ready for OCR.
    """
    col = crop_score_column(pil_img)

    w, h = col.size
    col = col.resize((w * upscale, h * upscale), Image.LANCZOS)

    img = cv2.cvtColor(np.array(col), cv2.COLOR_RGB2BGR)
    img = cv2.fastNlMeansDenoisingColored(img, h=6, hColor=6,
                                          templateWindowSize=7,
                                          searchWindowSize=21)

    bw = binarize(img, method=binarize_method)
    bw = morphological_clean(bw)

    rgb = cv2.cvtColor(bw, cv2.COLOR_GRAY2RGB)
    return Image.fromarray(rgb)


# ──────────────────────────────────────────────
# SCORE-COLUMN ENHANCEMENT (rightmost 35 %)
# ──────────────────────────────────────────────

def enhance_score_column(image: Image.Image) -> Image.Image:
    """
    Crop the rightmost 35 % of the image (the score column area), then apply
    upscale ×3 → adaptive threshold → morphological open+close.
    Returns an RGB PIL Image ready for OCR.
    """
    w, h = image.size
    x0 = int(w * 0.65)
    col = image.crop((x0, 0, w, h))

    new_w, new_h = col.size
    col = col.resize((new_w * 3, new_h * 3), Image.LANCZOS)

    img = cv2.cvtColor(np.array(col), cv2.COLOR_RGB2BGR)
    img = cv2.fastNlMeansDenoisingColored(img, h=6, hColor=6,
                                          templateWindowSize=7,
                                          searchWindowSize=21)

    bw = binarize(img, method="adaptive")
    bw = morphological_clean(bw)

    rgb = cv2.cvtColor(bw, cv2.COLOR_GRAY2RGB)
    return Image.fromarray(rgb)


# ──────────────────────────────────────────────
# QUICK TEST
# ──────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python preprocess.py <pdf_path>")
        sys.exit(1)

    page = convert_pdf_to_image(sys.argv[1])
    result = enhance_score_column(page)
    out = "enhanced_scores.png"
    result.save(out)
    print(f"Saved → {out}")
