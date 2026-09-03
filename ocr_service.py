"""
DocuSense AI - OCR service
-----------------------------
Wraps pytesseract + Pillow so that OCR is used only when needed (image
files, or PDF pages that contain no extractable text layer) and so that
the whole application keeps working when the optional Tesseract system
binary is not installed - it just reports OCR as unavailable instead of
crashing.
"""
from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass

from config import settings

logger = logging.getLogger("docusense.ocr")

_TESSERACT_BINARY = shutil.which("tesseract")

try:
    import pytesseract
    from PIL import Image

    _PYTESSERACT_IMPORTABLE = True
except ImportError:  # pragma: no cover - environment dependent
    _PYTESSERACT_IMPORTABLE = False
    pytesseract = None  # type: ignore
    Image = None  # type: ignore


@dataclass
class OCRResult:
    text: str
    success: bool
    engine: str
    message: str


def ocr_available() -> bool:
    return bool(settings.OCR_ENABLED and _PYTESSERACT_IMPORTABLE and _TESSERACT_BINARY)


def ocr_status_message() -> str:
    if not settings.OCR_ENABLED:
        return "OCR is disabled (OCR_ENABLED=false)."
    if not _PYTESSERACT_IMPORTABLE:
        return "OCR engine not installed (pytesseract/Pillow Python packages missing)."
    if not _TESSERACT_BINARY:
        return "OCR engine not installed (Tesseract system binary not found on PATH)."
    return "OCR engine available (Tesseract)."


def run_ocr_on_image_path(path: str) -> OCRResult:
    """Run OCR on an image file on disk. Never raises - always returns a
    controlled OCRResult so the caller can degrade gracefully."""
    if not ocr_available():
        return OCRResult(text="", success=False, engine="none", message=ocr_status_message())

    try:
        with Image.open(path) as img:
            img = img.convert("RGB")
            text = pytesseract.image_to_string(img)
        return OCRResult(text=text.strip(), success=True, engine="tesseract", message="OCR completed.")
    except Exception as exc:  # noqa: BLE001
        logger.warning("OCR failed for %s: %s", path, exc)
        return OCRResult(text="", success=False, engine="tesseract", message=f"OCR failed: {exc}")


def run_ocr_on_pil_image(img) -> OCRResult:
    if not ocr_available():
        return OCRResult(text="", success=False, engine="none", message=ocr_status_message())
    try:
        text = pytesseract.image_to_string(img.convert("RGB"))
        return OCRResult(text=text.strip(), success=True, engine="tesseract", message="OCR completed.")
    except Exception as exc:  # noqa: BLE001
        logger.warning("OCR failed on in-memory image: %s", exc)
        return OCRResult(text="", success=False, engine="tesseract", message=f"OCR failed: {exc}")
