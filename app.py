"""
DocuSense AI - FastAPI application entrypoint
--------------------------------------------------
This is the file Render (and `uvicorn app:app`) looks for. It wires
together the storage layer, the deterministic extraction pipeline, the
multi-provider AI router, and a Jinja2 + vanilla-JS frontend.

Run locally:
    uvicorn app:app --host 127.0.0.1 --port 8000 --reload

Run on Render:
    uvicorn app:app --host 0.0.0.0 --port $PORT
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import logging
import os
import re
import traceback

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlalchemy.orm import Session

import analysis_service
import comparison_service
import document_processor
import ocr_service
from ai_router import ai_router
from config import settings
from database import get_db, init_db, session_scope
from document_processor import CorruptFileError, EmptyFileError, FileTooLargeError, UnsupportedFileTypeError
from extraction.classifier import DOCUMENT_TYPES, label_for
from extraction.table_extractor import table_to_csv_string
from models import (
    AILog,
    Document,
    DocumentAnalysis,
    DocumentComparison,
    DocumentEntity,
    DocumentField,
    DocumentTable,
    ProcessingJob,
)
from schemas import AnalyzeRequest, CompareRequest, HealthResponse, QuestionRequest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("docusense.app")

app = FastAPI(
    title=settings.APP_NAME,
    description=settings.APP_SUBTITLE,
    version=settings.VERSION,
)

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=TEMPLATES_DIR)
templates.env.globals["app_name"] = settings.APP_NAME
templates.env.globals["app_subtitle"] = settings.APP_SUBTITLE
templates.env.globals["author"] = settings.AUTHOR
templates.env.globals["doc_type_label"] = label_for


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    logger.info("%s v%s starting up. OCR: %s", settings.APP_NAME, settings.VERSION, ocr_service.ocr_status_message())


# =====================================================================
# Global error handling - never leak raw stack traces to the client
# =====================================================================
@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled error on %s %s: %s\n%s", request.method, request.url.path, exc, traceback.format_exc())
    if request.url.path.startswith("/api/"):
        return JSONResponse(status_code=500, content={"error": "An unexpected server error occurred."})
    return templates.TemplateResponse(
        "error.html",
        {"request": request, "message": "An unexpected error occurred. Please try again."},
        status_code=500,
    )


# =====================================================================
# Serialization helpers
# =====================================================================
def _safe_json(raw: str | None, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def doc_summary(d: Document) -> dict:
    return {
        "id": d.id,
        "original_filename": d.original_filename,
        "file_extension": d.file_extension,
        "file_size_bytes": d.file_size_bytes,
        "page_count": d.page_count,
        "status": d.status,
        "status_message": d.status_message,
        "extraction_status": d.extraction_status,
        "document_type": d.document_type,
        "document_type_label": label_for(d.document_type) if d.document_type else "Unclassified",
        "classification_confidence": d.classification_confidence,
        "ai_provider_used": d.ai_provider_used,
        "fallback_used": d.fallback_used,
        "ocr_used": d.ocr_used,
        "created_at": d.created_at.isoformat() if d.created_at else None,
    }


def doc_detail(db: Session, d: Document) -> dict:
    entities = db.query(DocumentEntity).filter(DocumentEntity.document_id == d.id).all()
    fields = db.query(DocumentField).filter(DocumentField.document_id == d.id).all()
    tables = db.query(DocumentTable).filter(DocumentTable.document_id == d.id).order_by(DocumentTable.table_number).all()
    analyses = db.query(DocumentAnalysis).filter(
        DocumentAnalysis.document_id == d.id, DocumentAnalysis.analysis_type == "full"
    ).order_by(DocumentAnalysis.created_at.desc()).all()
    qa_history = db.query(DocumentAnalysis).filter(
        DocumentAnalysis.document_id == d.id, DocumentAnalysis.analysis_type == "qa"
    ).order_by(DocumentAnalysis.created_at.desc()).all()

    entities_grouped: dict[str, list[dict]] = {}
    for e in entities:
        entities_grouped.setdefault(e.entity_type, []).append(
            {"value": e.value, "source": e.source, "confidence": e.confidence}
        )

    fields_grouped = {"regex": [], "ai": []}
    for f in fields:
        bucket = "ai" if f.source == "ai" else "regex"
        fields_grouped[bucket].append({
            "field_name": f.field_name, "field_value": f.field_value,
            "raw_value": f.raw_value, "confidence": f.confidence,
        })

    tables_out = [{
        "id": t.id, "table_number": t.table_number, "rows": t.rows, "columns": t.columns,
        "headers": _safe_json(t.headers, []), "data": _safe_json(t.data, []),
        "extraction_method": t.extraction_method,
    } for t in tables]

    latest_analysis = None
    if analyses:
        a = analyses[0]
        latest_analysis = {
            "id": a.id,
            "short_summary": a.short_summary,
            "detailed_summary": a.detailed_summary,
            "key_points": _safe_json(a.key_points, []),
            "action_items": _safe_json(a.action_items, []),
            "deadlines": _safe_json(a.deadlines, []),
            "risks": _safe_json(a.risks, []),
            "open_questions": _safe_json(a.open_questions, []),
            "ai_provider": a.ai_provider,
            "fallback_used": a.fallback_used,
            "processing_time_ms": a.processing_time_ms,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }

    base = doc_summary(d)
    base.update({
        "character_count": d.character_count,
        "word_count": d.word_count,
        "extraction_method": d.extraction_method,
        "classification_evidence": d.classification_evidence,
        "raw_text": d.raw_text,
        "updated_at": d.updated_at.isoformat() if d.updated_at else None,
        "entities": entities_grouped,
        "fields": fields_grouped,
        "tables": tables_out,
        "analysis": latest_analysis,
        "qa_history": [
            {"question": q.question, "answer": q.answer, "provider": q.ai_provider,
             "created_at": q.created_at.isoformat() if q.created_at else None}
            for q in qa_history
        ],
    })
    return base


def _get_document_or_404(db: Session, document_id: str) -> Document:
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    return doc


# =====================================================================
# Background processing
# =====================================================================
def process_document_background(document_id: str, provider: str) -> None:
    with session_scope() as db:
        document = db.get(Document, document_id)
        if not document:
            logger.warning("Background task: document %s no longer exists.", document_id)
            return
        file_path = str(settings.UPLOAD_DIR / document.stored_filename)
        try:
            analysis_service.run_extraction_pipeline(db, document, file_path)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Extraction pipeline failed for %s", document_id)
            document.status = "failed"
            document.status_message = f"Processing failed: {exc}"
            db.add(document)
            db.commit()
            return

        if document.status == "completed" and document.raw_text and document.raw_text.strip():
            try:
                ai_result = analysis_service.run_ai_analysis(db, document, provider=provider)
                if not ai_result.get("success"):
                    note = ai_result.get("message", "AI analysis unavailable.")
                    document.status_message = ((document.status_message + " | ") if document.status_message else "") + note
                    db.add(document)
                    db.commit()
            except Exception:  # noqa: BLE001
                logger.exception("AI analysis failed for %s", document_id)


# =====================================================================
# Frontend page routes
# =====================================================================
@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    total = db.query(func.count(Document.id)).scalar() or 0
    completed = db.query(func.count(Document.id)).filter(Document.status == "completed").scalar() or 0
    failed = db.query(func.count(Document.id)).filter(Document.status == "failed").scalar() or 0
    ocr_docs = db.query(func.count(Document.id)).filter(Document.ocr_used.is_(True)).scalar() or 0
    ai_analyses = db.query(func.count(DocumentAnalysis.id)).filter(DocumentAnalysis.analysis_type == "full").scalar() or 0

    type_counts_rows = db.query(Document.document_type, func.count(Document.id)).group_by(Document.document_type).all()
    type_counts = {label_for(t or "other"): c for t, c in type_counts_rows}

    provider_rows = db.query(Document.ai_provider_used, func.count(Document.id)).filter(
        Document.ai_provider_used.isnot(None)
    ).group_by(Document.ai_provider_used).all()
    provider_counts = {p: c for p, c in provider_rows}

    date_rows = db.query(func.date(Document.created_at), func.count(Document.id)).group_by(func.date(Document.created_at)).order_by(func.date(Document.created_at)).all()
    over_time = [{"date": str(d), "count": c} for d, c in date_rows]

    recent = db.query(Document).order_by(Document.created_at.desc()).limit(8).all()

    def count_type(key: str) -> int:
        return db.query(func.count(Document.id)).filter(Document.document_type == key).scalar() or 0

    context = {
        "request": request,
        "active_nav": "dashboard",
        "stats": {
            "total": total,
            "completed": completed,
            "failed": failed,
            "invoices": count_type("invoice"),
            "contracts": count_type("contract"),
            "cvs": count_type("cv_resume"),
            "reports": count_type("report"),
            "ocr_docs": ocr_docs,
            "ai_analyses": ai_analyses,
            "success_rate": round((completed / total) * 100, 1) if total else 0,
        },
        "type_counts": type_counts,
        "provider_counts": provider_counts,
        "over_time": over_time,
        "recent_documents": [doc_summary(d) for d in recent],
        "any_ai_configured": ai_router.any_configured(),
    }
    return templates.TemplateResponse("dashboard.html", context)


@app.get("/documents", response_class=HTMLResponse)
def documents_page(request: Request, db: Session = Depends(get_db)):
    docs = db.query(Document).order_by(Document.created_at.desc()).all()
    return templates.TemplateResponse("documents.html", {
        "request": request, "active_nav": "documents",
        "documents": [doc_summary(d) for d in docs],
        "document_types": DOCUMENT_TYPES,
    })


@app.get("/upload", response_class=HTMLResponse)
def upload_page(request: Request):
    return templates.TemplateResponse("upload.html", {
        "request": request, "active_nav": "upload",
        "max_upload_mb": settings.MAX_UPLOAD_MB,
        "allowed_extensions": sorted(settings.ALLOWED_EXTENSIONS),
        "ocr_status": ocr_service.ocr_status_message(),
        "providers": ai_router.provider_status(),
    })


@app.get("/documents/{document_id}", response_class=HTMLResponse)
def document_detail_page(document_id: str, request: Request, db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if not doc:
        return templates.TemplateResponse("error.html", {
            "request": request, "message": "Document not found."
        }, status_code=404)
    return templates.TemplateResponse("document_detail.html", {
        "request": request, "active_nav": "documents",
        "doc": doc_detail(db, doc),
        "providers": ai_router.provider_status(),
    })


@app.get("/extract", response_class=HTMLResponse)
def extract_page(request: Request, db: Session = Depends(get_db)):
    docs = db.query(Document).order_by(Document.created_at.desc()).all()
    return templates.TemplateResponse("extract.html", {
        "request": request, "active_nav": "extract",
        "documents": [doc_summary(d) for d in docs],
    })


@app.get("/compare", response_class=HTMLResponse)
def compare_page(request: Request, db: Session = Depends(get_db)):
    docs = db.query(Document).filter(Document.status == "completed").order_by(Document.created_at.desc()).all()
    return templates.TemplateResponse("compare.html", {
        "request": request, "active_nav": "compare",
        "documents": [doc_summary(d) for d in docs],
    })


@app.get("/qa", response_class=HTMLResponse)
def qa_page(request: Request, db: Session = Depends(get_db)):
    docs = db.query(Document).filter(Document.status == "completed").order_by(Document.created_at.desc()).all()
    return templates.TemplateResponse("qa.html", {
        "request": request, "active_nav": "qa",
        "documents": [doc_summary(d) for d in docs],
    })


@app.get("/reports", response_class=HTMLResponse)
def reports_page(request: Request, db: Session = Depends(get_db)):
    docs = db.query(Document).filter(Document.status == "completed").order_by(Document.created_at.desc()).all()
    return templates.TemplateResponse("reports.html", {
        "request": request, "active_nav": "reports",
        "documents": [doc_summary(d) for d in docs],
    })


@app.get("/providers", response_class=HTMLResponse)
def providers_page(request: Request):
    return templates.TemplateResponse("providers.html", {
        "request": request, "active_nav": "providers",
        "providers": ai_router.provider_status(),
        "fallback_chain": settings.FALLBACK_CHAIN,
    })


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request):
    return templates.TemplateResponse("settings.html", {
        "request": request, "active_nav": "settings",
        "settings": {
            "MAX_UPLOAD_MB": settings.MAX_UPLOAD_MB,
            "OCR_ENABLED": settings.OCR_ENABLED,
            "OCR_STATUS": ocr_service.ocr_status_message(),
            "PRIMARY_AI_PROVIDER": settings.PRIMARY_AI_PROVIDER,
            "DATABASE_URL": _mask_db_url(settings.DATABASE_URL),
            "ENV": settings.ENV,
        },
        "providers": ai_router.provider_status(),
    })


def _mask_db_url(url: str) -> str:
    return re.sub(r"://([^:]+):([^@]+)@", r"://\1:****@", url)


# =====================================================================
# API - health
# =====================================================================
@app.get("/api/health", response_model=HealthResponse)
def health():
    return HealthResponse(
        status="healthy", application=settings.APP_NAME, version=settings.VERSION,
        timestamp=dt.datetime.utcnow(),
    )


# =====================================================================
# API - documents
# =====================================================================
@app.post("/api/documents/upload")
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    provider: str = Form("automatic"),
    db: Session = Depends(get_db),
):
    try:
        stored_filename, ext, size, path = await document_processor.save_upload(file)
    except (UnsupportedFileTypeError, FileTooLargeError, EmptyFileError, CorruptFileError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    document = Document(
        original_filename=os.path.basename(file.filename or "unnamed"),
        stored_filename=stored_filename,
        file_extension=ext,
        mime_type=file.content_type,
        file_size_bytes=size,
        status="uploaded",
        extraction_status="pending",
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    db.add(ProcessingJob(document_id=document.id, stage="uploaded", message="File received and validated."))
    db.commit()

    background_tasks.add_task(process_document_background, document.id, provider)

    return {
        "id": document.id,
        "original_filename": document.original_filename,
        "status": document.status,
        "message": "Upload accepted. Processing started in the background.",
    }


@app.get("/api/documents")
def list_documents(q: str | None = None, document_type: str | None = None, status: str | None = None,
                    db: Session = Depends(get_db)):
    query = db.query(Document)
    if q:
        query = query.filter(Document.original_filename.ilike(f"%{q}%"))
    if document_type:
        query = query.filter(Document.document_type == document_type)
    if status:
        query = query.filter(Document.status == status)
    docs = query.order_by(Document.created_at.desc()).all()
    return {"count": len(docs), "documents": [doc_summary(d) for d in docs]}


@app.get("/api/documents/{document_id}")
def get_document(document_id: str, db: Session = Depends(get_db)):
    doc = _get_document_or_404(db, document_id)
    return doc_detail(db, doc)


@app.get("/api/documents/{document_id}/status")
def get_document_status(document_id: str, db: Session = Depends(get_db)):
    doc = _get_document_or_404(db, document_id)
    return {
        "id": doc.id, "status": doc.status, "status_message": doc.status_message,
        "extraction_status": doc.extraction_status, "document_type": doc.document_type,
        "ocr_used": doc.ocr_used,
    }


class RenameBody(dict):
    pass


@app.patch("/api/documents/{document_id}")
async def rename_document(document_id: str, request: Request, db: Session = Depends(get_db)):
    doc = _get_document_or_404(db, document_id)
    body = await request.json()
    new_name = (body or {}).get("filename", "").strip()
    if not new_name:
        raise HTTPException(status_code=400, detail="A non-empty filename is required.")
    doc.original_filename = os.path.basename(new_name)[:512]
    db.add(doc)
    db.commit()
    return {"id": doc.id, "original_filename": doc.original_filename}


@app.delete("/api/documents/{document_id}")
def delete_document(document_id: str, db: Session = Depends(get_db)):
    doc = _get_document_or_404(db, document_id)
    file_path = settings.UPLOAD_DIR / doc.stored_filename
    try:
        resolved = file_path.resolve()
        if settings.UPLOAD_DIR.resolve() in resolved.parents and resolved.exists():
            resolved.unlink()
    except Exception:  # noqa: BLE001
        logger.warning("Could not remove stored file for document %s", document_id)

    db.query(DocumentComparison).filter(
        (DocumentComparison.document_a_id == document_id) | (DocumentComparison.document_b_id == document_id)
    ).delete(synchronize_session=False)
    db.delete(doc)
    db.commit()
    return {"success": True, "message": "Document deleted."}


# =====================================================================
# API - analysis
# =====================================================================
@app.post("/api/documents/{document_id}/analyze")
def analyze_document(document_id: str, body: AnalyzeRequest, db: Session = Depends(get_db)):
    doc = _get_document_or_404(db, document_id)
    result = analysis_service.run_ai_analysis(db, doc, provider=body.provider)
    if not result.get("success"):
        return JSONResponse(status_code=200, content={"success": False, "message": result.get("message")})
    return result


@app.post("/api/documents/{document_id}/summarize")
def summarize_document(document_id: str, body: AnalyzeRequest, db: Session = Depends(get_db)):
    doc = _get_document_or_404(db, document_id)
    result = analysis_service.run_ai_analysis(db, doc, provider=body.provider)
    return result


@app.post("/api/documents/{document_id}/extract")
def re_extract_document(document_id: str, db: Session = Depends(get_db)):
    """Re-runs the deterministic (non-AI) extraction pipeline: text/OCR
    extraction, classification, entities, fields, tables."""
    doc = _get_document_or_404(db, document_id)
    file_path = str(settings.UPLOAD_DIR / doc.stored_filename)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=410, detail="The original file is no longer available on this server.")

    db.query(DocumentEntity).filter(DocumentEntity.document_id == doc.id, DocumentEntity.source == "regex").delete()
    db.query(DocumentField).filter(DocumentField.document_id == doc.id, DocumentField.source == "regex").delete()
    db.query(DocumentTable).filter(DocumentTable.document_id == doc.id).delete()
    db.commit()

    analysis_service.run_extraction_pipeline(db, doc, file_path)
    return doc_detail(db, doc)


@app.post("/api/documents/{document_id}/question")
def ask_question(document_id: str, body: QuestionRequest, db: Session = Depends(get_db)):
    doc = _get_document_or_404(db, document_id)
    result = analysis_service.answer_question(db, doc, body.question, provider=body.provider)
    return result


# =====================================================================
# API - comparison
# =====================================================================
@app.post("/api/compare")
def compare_documents_endpoint(body: CompareRequest, db: Session = Depends(get_db)):
    doc_a = _get_document_or_404(db, body.document_a_id)
    doc_b = _get_document_or_404(db, body.document_b_id)
    comparison = comparison_service.compare_documents(db, doc_a, doc_b, provider=body.provider)

    det = getattr(comparison, "deterministic", {})
    return {
        "id": comparison.id,
        "document_a": doc_summary(doc_a),
        "document_b": doc_summary(doc_b),
        "similarity_score": comparison.similarity_score,
        "similarities": _safe_json(comparison.similarities, []),
        "differences": _safe_json(comparison.differences, []),
        "changed_dates": _safe_json(comparison.changed_dates, []),
        "changed_financial_values": _safe_json(comparison.changed_financial_values, []),
        "added_sections": _safe_json(comparison.added_sections, []),
        "removed_sections": _safe_json(comparison.removed_sections, []),
        "changed_obligations": getattr(comparison, "changed_obligations", []),
        "summary_of_changes": comparison.summary_of_changes,
        "ai_provider": comparison.ai_provider,
        "ai_success": getattr(comparison, "ai_success", False),
        "ai_message": getattr(comparison, "ai_message", ""),
    }


# =====================================================================
# API - export
# =====================================================================
@app.get("/api/documents/{document_id}/export/json")
def export_json(document_id: str, db: Session = Depends(get_db)):
    doc = _get_document_or_404(db, document_id)
    payload = doc_detail(db, doc)
    buf = io.StringIO(json.dumps(payload, indent=2, ensure_ascii=False))
    filename = f"{doc.original_filename.rsplit('.', 1)[0]}_docusense_export.json"
    return StreamingResponse(iter([buf.getvalue()]), media_type="application/json",
                              headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.get("/api/documents/{document_id}/export/csv")
def export_csv(document_id: str, db: Session = Depends(get_db)):
    doc = _get_document_or_404(db, document_id)
    detail = doc_detail(db, doc)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Field", "Value", "Source", "Confidence"])
    for bucket in ("regex", "ai"):
        for f in detail["fields"][bucket]:
            writer.writerow([f["field_name"], f["field_value"], bucket, f.get("confidence") or ""])
    writer.writerow([])
    writer.writerow(["Entity Type", "Value", "Source"])
    for etype, values in detail["entities"].items():
        for v in values:
            writer.writerow([etype, v["value"], v["source"]])
    filename = f"{doc.original_filename.rsplit('.', 1)[0]}_docusense_export.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                              headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.get("/api/documents/{document_id}/export/markdown")
def export_markdown(document_id: str, db: Session = Depends(get_db)):
    doc = _get_document_or_404(db, document_id)
    detail = doc_detail(db, doc)
    md = _build_markdown_report(detail)
    filename = f"{doc.original_filename.rsplit('.', 1)[0]}_docusense_report.md"
    return StreamingResponse(iter([md]), media_type="text/markdown",
                              headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.get("/api/documents/{document_id}/tables/{table_number}/csv")
def export_table_csv(document_id: str, table_number: int, db: Session = Depends(get_db)):
    doc = _get_document_or_404(db, document_id)
    table = db.query(DocumentTable).filter(
        DocumentTable.document_id == doc.id, DocumentTable.table_number == table_number
    ).first()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found.")
    csv_text = table_to_csv_string(_safe_json(table.headers, []), _safe_json(table.data, []))
    filename = f"{doc.original_filename.rsplit('.', 1)[0]}_table_{table_number}.csv"
    return StreamingResponse(iter([csv_text]), media_type="text/csv",
                              headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def _build_markdown_report(detail: dict) -> str:
    lines = [
        f"# DocuSense AI - Document Analysis Report",
        "",
        f"**Document:** {detail['original_filename']}  ",
        f"**Date:** {dt.datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}  ",
        f"**Document Type:** {detail.get('document_type_label', 'Unclassified')} "
        f"(confidence: {detail.get('classification_confidence') or 'unknown'})  ",
        f"**AI Provider Used:** {detail.get('ai_provider_used') or 'None'}"
        f"{' (fallback used)' if detail.get('fallback_used') else ''}  ",
        f"**Pages:** {detail.get('page_count')} | **Words:** {detail.get('word_count')} | "
        f"**OCR Used:** {'Yes' if detail.get('ocr_used') else 'No'}",
        "",
        "## Summary",
        "",
    ]
    analysis = detail.get("analysis")
    if analysis:
        lines += [analysis.get("short_summary") or "_No summary available._", "",
                   analysis.get("detailed_summary") or "", ""]
        for title, key in [("Key Points", "key_points"), ("Action Items", "action_items"),
                            ("Deadlines", "deadlines"), ("Risks", "risks"),
                            ("Open Questions / Missing Information", "open_questions")]:
            items = analysis.get(key) or []
            lines.append(f"## {title}")
            lines.append("")
            if items:
                lines += [f"- {i}" for i in items]
            else:
                lines.append("_None identified._")
            lines.append("")
    else:
        lines.append("_No AI analysis is available for this document._")
        lines.append("")

    lines.append("## Extracted Fields (Raw)")
    lines.append("")
    for f in detail["fields"]["regex"]:
        lines.append(f"- **{f['field_name']}**: {f['field_value'] if f['field_value'] is not None else '_unavailable_'}")
    if not detail["fields"]["regex"]:
        lines.append("_No document-type-specific fields were detected._")
    lines.append("")

    lines.append("## Entities")
    lines.append("")
    for etype, values in detail["entities"].items():
        if values:
            lines.append(f"**{etype.replace('_', ' ').title()}:** " + ", ".join(v["value"] for v in values[:20]))
    lines.append("")

    if detail["tables"]:
        lines.append("## Tables")
        lines.append("")
        for t in detail["tables"]:
            lines.append(f"### Table {t['table_number']} ({t['rows']} rows x {t['columns']} columns, "
                          f"method: {t['extraction_method']})")
            if t["headers"]:
                lines.append("| " + " | ".join(t["headers"]) + " |")
                lines.append("|" + "---|" * len(t["headers"]))
            for row in t["data"][:30]:
                lines.append("| " + " | ".join(str(c) for c in row) + " |")
            lines.append("")

    lines.append("---")
    lines.append(f"_Generated by {settings.APP_NAME} - {settings.APP_SUBTITLE}. "
                  f"AI output is an automated interpretation and is not professional legal or financial advice._")
    return "\n".join(lines)


# =====================================================================
# API - AI providers
# =====================================================================
@app.get("/api/ai/providers")
def ai_providers_status():
    return {
        "providers": ai_router.provider_status(),
        "fallback_chain": settings.FALLBACK_CHAIN,
        "any_configured": ai_router.any_configured(),
    }


@app.post("/api/ai/test/{provider}")
def ai_test_provider(provider: str):
    if provider == "all":
        return {"results": [ai_router.test_provider(name) for name in ("openai", "anthropic", "gemini")]}
    if provider not in ("openai", "anthropic", "gemini"):
        raise HTTPException(status_code=400, detail="Unknown provider.")
    return ai_router.test_provider(provider)


# =====================================================================
# API - analytics
# =====================================================================
@app.get("/api/analytics")
def analytics(db: Session = Depends(get_db)):
    total = db.query(func.count(Document.id)).scalar() or 0
    completed = db.query(func.count(Document.id)).filter(Document.status == "completed").scalar() or 0
    failed = db.query(func.count(Document.id)).filter(Document.status == "failed").scalar() or 0
    processing = db.query(func.count(Document.id)).filter(
        Document.status.in_(["uploaded", "extracting", "ocr", "analyzing"])
    ).scalar() or 0
    ocr_docs = db.query(func.count(Document.id)).filter(Document.ocr_used.is_(True)).scalar() or 0

    type_rows = db.query(Document.document_type, func.count(Document.id)).group_by(Document.document_type).all()
    by_type = {(t or "unclassified"): c for t, c in type_rows}

    date_rows = db.query(func.date(Document.created_at), func.count(Document.id)).group_by(
        func.date(Document.created_at)
    ).order_by(func.date(Document.created_at)).all()
    over_time = [{"date": str(d), "count": c} for d, c in date_rows]

    provider_rows = db.query(AILog.provider_used, func.count(AILog.id)).filter(
        AILog.provider_used.isnot(None), AILog.success.is_(True)
    ).group_by(AILog.provider_used).all()
    provider_usage = {p: c for p, c in provider_rows}

    fallback_count = db.query(func.count(AILog.id)).filter(AILog.fallback_used.is_(True)).scalar() or 0
    ai_calls_total = db.query(func.count(AILog.id)).scalar() or 0
    ai_calls_success = db.query(func.count(AILog.id)).filter(AILog.success.is_(True)).scalar() or 0

    return {
        "documents": {
            "total": total, "completed": completed, "failed": failed, "processing": processing,
            "ocr_used": ocr_docs,
            "success_rate": round((completed / total) * 100, 1) if total else 0,
        },
        "by_type": by_type,
        "over_time": over_time,
        "ai": {
            "provider_usage": provider_usage,
            "fallback_used_count": fallback_count,
            "calls_total": ai_calls_total,
            "calls_success": ai_calls_success,
            "success_rate": round((ai_calls_success / ai_calls_total) * 100, 1) if ai_calls_total else 0,
        },
    }
