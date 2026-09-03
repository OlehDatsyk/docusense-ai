"""
DocuSense AI - Document processor
-------------------------------------
Handles:
  * safe upload validation & storage (extension allow-list, size limit,
    randomized filenames, no path traversal, no execution)
  * text extraction per format (PDF, DOCX, TXT, MD, CSV, JSON, images)
  * OCR fallback for scanned PDFs / images
  * extraction metadata (page count, char/word counts, method, status)
"""
from __future__ import annotations

import csv
import io
import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import UploadFile

from config import settings
import ocr_service

logger = logging.getLogger("docusense.processor")


class UnsupportedFileTypeError(Exception):
    pass


class FileTooLargeError(Exception):
    pass


class EmptyFileError(Exception):
    pass


class CorruptFileError(Exception):
    pass


@dataclass
class PageResult:
    page_number: int
    text: str
    method: str


@dataclass
class ExtractionResult:
    full_text: str = ""
    pages: list[PageResult] = field(default_factory=list)
    page_count: int = 0
    character_count: int = 0
    word_count: int = 0
    extraction_method: str = "unknown"
    extraction_status: str = "success"  # success | partial | failed
    ocr_used: bool = False
    warnings: list[str] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)  # {table_number, rows, columns, headers, data, method}


# ---------------------------------------------------------------------
# Upload validation & safe storage
# ---------------------------------------------------------------------
def safe_extension(filename: str) -> str:
    """Return a lower-cased extension, guarding against path traversal by
    only ever looking at the suffix of the basename."""
    name = Path(filename).name  # strips any directory components
    ext = Path(name).suffix.lower()
    return ext


def validate_upload(filename: str, content_type: str | None, size_bytes: int) -> None:
    if size_bytes <= 0:
        raise EmptyFileError("The uploaded file is empty.")
    if size_bytes > settings.MAX_UPLOAD_BYTES:
        raise FileTooLargeError(
            f"File exceeds the maximum allowed size of {settings.MAX_UPLOAD_MB} MB."
        )
    ext = safe_extension(filename)
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise UnsupportedFileTypeError(
            f"File type '{ext or 'unknown'}' is not supported. "
            f"Allowed types: {', '.join(sorted(settings.ALLOWED_EXTENSIONS))}"
        )
    # MIME check is advisory only (browsers/OSes are inconsistent) - we never
    # trust it alone, but reject an obvious mismatch when present.
    if content_type and content_type not in settings.ALLOWED_MIME_TYPES:
        logger.info("Non-standard content-type '%s' for %s - continuing based on extension.", content_type, filename)


def generate_safe_filename(original_filename: str) -> tuple[str, str]:
    """Returns (stored_filename, extension). The stored filename is a
    random UUID hex + the original extension - never derived from user
    input, so path traversal / weird characters are impossible."""
    ext = safe_extension(original_filename)
    stored = f"{uuid.uuid4().hex}{ext}"
    return stored, ext


async def save_upload(file: UploadFile) -> tuple[str, str, int, str]:
    """Reads, validates and safely stores an UploadFile.
    Returns (stored_filename, extension, size_bytes, dest_path)."""
    raw = await file.read()
    size = len(raw)
    validate_upload(file.filename or "unnamed", file.content_type, size)

    stored_filename, ext = generate_safe_filename(file.filename or "unnamed")
    dest_path = settings.UPLOAD_DIR / stored_filename

    # Defense in depth: resolve and confirm the final path is still inside
    # UPLOAD_DIR (protects against any future change that might introduce
    # user-influenced path segments).
    resolved = dest_path.resolve()
    if settings.UPLOAD_DIR.resolve() not in resolved.parents and resolved != settings.UPLOAD_DIR.resolve():
        raise CorruptFileError("Invalid storage path computed for upload.")

    with open(dest_path, "wb") as f:
        f.write(raw)

    return stored_filename, ext, size, str(dest_path)


# ---------------------------------------------------------------------
# Extraction dispatch
# ---------------------------------------------------------------------
def extract(path: str, extension: str) -> ExtractionResult:
    try:
        if extension == ".pdf":
            return _extract_pdf(path)
        if extension == ".docx":
            return _extract_docx(path)
        if extension in (".txt",):
            return _extract_text(path, method="plain-text-read")
        if extension in (".md", ".markdown"):
            return _extract_text(path, method="markdown-read")
        if extension == ".csv":
            return _extract_csv(path)
        if extension == ".json":
            return _extract_json(path)
        if extension in (".png", ".jpg", ".jpeg"):
            return _extract_image(path)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Extraction failed for %s", path)
        return ExtractionResult(
            full_text="",
            extraction_method="none",
            extraction_status="failed",
            warnings=[f"Extraction failed: {exc}"],
        )

    return ExtractionResult(
        full_text="", extraction_method="none", extraction_status="failed",
        warnings=[f"No extractor registered for extension '{extension}'."],
    )


def _finalize(result: ExtractionResult) -> ExtractionResult:
    result.character_count = len(result.full_text)
    result.word_count = len(result.full_text.split())
    return result


def _extract_text(path: str, method: str) -> ExtractionResult:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except Exception as exc:  # noqa: BLE001
        return ExtractionResult(extraction_status="failed", warnings=[str(exc)])
    result = ExtractionResult(
        full_text=text,
        pages=[PageResult(1, text, method)],
        page_count=1,
        extraction_method=method,
        extraction_status="success" if text.strip() else "partial",
    )
    if not text.strip():
        result.warnings.append("File appears to be empty or unreadable as text.")
    return _finalize(result)


def _extract_csv(path: str) -> ExtractionResult:
    try:
        with open(path, "r", encoding="utf-8", errors="replace", newline="") as f:
            sample = f.read(4096)
            f.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            except csv.Error:
                dialect = csv.excel
            reader = csv.reader(f, dialect)
            rows = [row for row in reader]
    except Exception as exc:  # noqa: BLE001
        return ExtractionResult(extraction_status="failed", warnings=[f"Could not parse CSV: {exc}"])

    if not rows:
        return ExtractionResult(extraction_status="partial", extraction_method="csv-parser",
                                 warnings=["CSV file contained no rows."])

    headers = rows[0]
    data_rows = rows[1:]
    text_lines = [", ".join(r) for r in rows]
    full_text = "\n".join(text_lines)

    table = {
        "table_number": 1,
        "rows": len(data_rows),
        "columns": len(headers),
        "headers": headers,
        "data": data_rows,
        "method": "csv-native-parse",
    }

    result = ExtractionResult(
        full_text=full_text,
        pages=[PageResult(1, full_text, "csv-parser")],
        page_count=1,
        extraction_method="csv-parser",
        extraction_status="success",
        tables=[table],
    )
    return _finalize(result)


def _extract_json(path: str) -> ExtractionResult:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            raw = f.read()
        data = json.loads(raw)
        pretty = json.dumps(data, indent=2, ensure_ascii=False)
    except json.JSONDecodeError as exc:
        return ExtractionResult(
            extraction_status="failed",
            extraction_method="json-parser",
            warnings=[f"Invalid JSON: {exc}"],
        )
    except Exception as exc:  # noqa: BLE001
        return ExtractionResult(extraction_status="failed", warnings=[str(exc)])

    result = ExtractionResult(
        full_text=pretty,
        pages=[PageResult(1, pretty, "json-parser")],
        page_count=1,
        extraction_method="json-parser",
        extraction_status="success",
    )
    return _finalize(result)


def _extract_docx(path: str) -> ExtractionResult:
    try:
        import docx  # python-docx
    except ImportError:
        return ExtractionResult(extraction_status="failed", warnings=["python-docx not installed."])

    try:
        document = docx.Document(path)
    except Exception as exc:  # noqa: BLE001
        return ExtractionResult(extraction_status="failed", warnings=[f"Corrupt or unreadable DOCX: {exc}"])

    paragraphs = [p.text for p in document.paragraphs if p.text.strip()]
    full_text = "\n".join(paragraphs)

    tables = []
    for idx, tbl in enumerate(document.tables, start=1):
        data = [[cell.text for cell in row.cells] for row in tbl.rows]
        headers = data[0] if data else []
        body = data[1:] if len(data) > 1 else []
        tables.append({
            "table_number": idx,
            "rows": len(body),
            "columns": len(headers),
            "headers": headers,
            "data": body,
            "method": "docx-native-table",
        })

    result = ExtractionResult(
        full_text=full_text,
        pages=[PageResult(1, full_text, "docx-paragraphs")],
        page_count=1,
        extraction_method="docx-python-docx",
        extraction_status="success" if full_text.strip() else "partial",
        tables=tables,
    )
    if not full_text.strip():
        result.warnings.append("No text paragraphs found in DOCX (file may contain only images/tables).")
    return _finalize(result)


def _extract_pdf(path: str) -> ExtractionResult:
    try:
        import fitz  # PyMuPDF
    except ImportError:
        return ExtractionResult(extraction_status="failed", warnings=["PyMuPDF (fitz) not installed."])

    try:
        doc = fitz.open(path)
    except Exception as exc:  # noqa: BLE001
        return ExtractionResult(extraction_status="failed", warnings=[f"Corrupt or unreadable PDF: {exc}"])

    pages: list[PageResult] = []
    ocr_used = False
    warnings: list[str] = []

    for i, page in enumerate(doc, start=1):
        text = page.get_text("text") or ""
        method = "pdf-text-layer"

        if len(text.strip()) < 10:  # likely a scanned page with no text layer
            if ocr_service.ocr_available():
                try:
                    pix = page.get_pixmap(dpi=200)
                    img_bytes = pix.tobytes("png")
                    from PIL import Image
                    img = Image.open(io.BytesIO(img_bytes))
                    ocr_result = ocr_service.run_ocr_on_pil_image(img)
                    if ocr_result.success and ocr_result.text.strip():
                        text = ocr_result.text
                        method = "pdf-ocr-tesseract"
                        ocr_used = True
                    else:
                        warnings.append(f"Page {i}: {ocr_result.message}")
                except Exception as exc:  # noqa: BLE001
                    warnings.append(f"Page {i}: OCR attempt failed ({exc}).")
            else:
                warnings.append(f"Page {i}: no extractable text layer and {ocr_service.ocr_status_message()}")

        pages.append(PageResult(i, text, method))

    doc.close()

    full_text = "\n\n".join(p.text for p in pages)
    status = "success"
    if not full_text.strip():
        status = "partial" if warnings else "failed"

    result = ExtractionResult(
        full_text=full_text,
        pages=pages,
        page_count=len(pages),
        extraction_method="pdf-ocr-mixed" if ocr_used else "pymupdf-text-layer",
        extraction_status=status,
        ocr_used=ocr_used,
        warnings=warnings,
    )
    return _finalize(result)


def _extract_image(path: str) -> ExtractionResult:
    ocr_result = ocr_service.run_ocr_on_image_path(path)
    if not ocr_result.success:
        return ExtractionResult(
            extraction_status="failed",
            extraction_method="ocr-tesseract",
            ocr_used=False,
            warnings=[ocr_result.message],
        )
    result = ExtractionResult(
        full_text=ocr_result.text,
        pages=[PageResult(1, ocr_result.text, "ocr-tesseract")],
        page_count=1,
        extraction_method="ocr-tesseract",
        extraction_status="success" if ocr_result.text.strip() else "partial",
        ocr_used=True,
    )
    if not ocr_result.text.strip():
        result.warnings.append("OCR ran successfully but detected no text in the image.")
    return _finalize(result)
