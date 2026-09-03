"""
DocuSense AI - Analysis service
------------------------------------
Orchestrates the document intelligence pipeline:

    VALIDATION -> TEXT/OCR EXTRACTION -> DOCUMENT TYPE DETECTION ->
    STRUCTURE ANALYSIS -> ENTITY/FIELD EXTRACTION -> TABLE EXTRACTION ->
    AI ANALYSIS -> STRUCTURED RESULT -> (EXPORT/REPORT handled in app.py)

Deterministic (regex/heuristic) extraction ALWAYS runs and is stored as
"Raw Extraction". AI analysis is additive and clearly separated as
"AI Interpretation" (spec section 26). If no AI provider is configured or
all providers fail, the deterministic results are still fully usable -
the app never blocks on AI.
"""
from __future__ import annotations

import json
import logging
import time

from sqlalchemy.orm import Session

import document_processor
from ai_router import ai_router
from extraction import classifier, field_extractor, table_extractor
from extraction.entity_extractor import extract_entities
from models import (
    AILog,
    Document,
    DocumentAnalysis,
    DocumentEntity,
    DocumentField,
    DocumentPage,
    DocumentTable,
    ProcessingJob,
)
from schemas import AIQuestionAnswer, AIStructuredResult

logger = logging.getLogger("docusense.analysis")


def _set_status(db: Session, document: Document, stage: str, message: str | None = None) -> None:
    document.status = stage
    document.status_message = message
    db.add(document)
    db.add(ProcessingJob(document_id=document.id, stage=stage, message=message))
    db.commit()


def run_extraction_pipeline(db: Session, document: Document, file_path: str) -> None:
    """Stage 1-6 of the pipeline: extraction, classification, entities,
    fields, tables. Always runs synchronously (fast, local, no AI)."""
    _set_status(db, document, "extracting", "Extracting text from document...")

    result = document_processor.extract(file_path, document.file_extension)

    if result.ocr_used:
        _set_status(db, document, "ocr", "Running OCR on scanned content...")

    document.raw_text = result.full_text
    document.page_count = result.page_count
    document.character_count = result.character_count
    document.word_count = result.word_count
    document.extraction_method = result.extraction_method
    document.extraction_status = result.extraction_status
    document.ocr_used = result.ocr_used

    for page in result.pages:
        db.add(DocumentPage(
            document_id=document.id, page_number=page.page_number,
            text=page.text, char_count=len(page.text), extraction_method=page.method,
        ))

    if result.extraction_status == "failed":
        _set_status(db, document, "failed",
                     "; ".join(result.warnings) or "Text extraction failed.")
        return

    _set_status(db, document, "analyzing", "Classifying document and extracting fields...")

    # --- Deterministic classification ---------------------------------
    classification = classifier.classify_text(result.full_text)
    document.document_type = classification["document_type"]
    document.classification_confidence = classification["confidence"]
    document.classification_evidence = classification["evidence"]

    # --- Deterministic entities -----------------------------------------
    entities = extract_entities(result.full_text)
    for entity_type, values in entities.items():
        for value in values:
            db.add(DocumentEntity(
                document_id=document.id, entity_type=entity_type, value=value,
                source="regex", confidence="medium",
            ))

    # --- Deterministic key fields ----------------------------------------
    fields = field_extractor.extract_fields_for_type(document.document_type, result.full_text)
    for field_name, value in fields.items():
        db.add(DocumentField(
            document_id=document.id, field_name=field_name,
            field_value=value, raw_value=value,
            confidence="medium" if value else None,
            source="regex",
        ))

    # --- Tables --------------------------------------------------------
    tables = list(result.tables)
    if not tables and document.file_extension == ".pdf":
        tables = table_extractor.try_extract_pdf_like_tables(result.full_text)

    for t in tables:
        db.add(DocumentTable(
            document_id=document.id,
            table_number=t["table_number"], rows=t["rows"], columns=t["columns"],
            headers=json.dumps(t["headers"]), data=json.dumps(t["data"]),
            extraction_method=t["method"],
        ))

    if result.warnings:
        document.status_message = "; ".join(result.warnings)[:500]

    db.commit()
    _set_status(db, document, "completed", document.status_message or "Extraction and classification complete.")


ANALYSIS_INSTRUCTIONS = """\
Analyze the untrusted document content supplied below and respond with a
single JSON object EXACTLY matching this shape (use null/empty values, not
placeholders, when information is not present):

{
  "document_type": one of ["invoice","receipt","contract","cv_resume","policy",
      "report","letter","meeting_notes","form","academic_document",
      "technical_document","financial_document","legal_document","other"],
  "confidence": number between 0 and 1,
  "classification_evidence": short string explaining the classification,
  "short_summary": one or two sentence summary,
  "detailed_summary": a thorough multi-sentence summary,
  "key_points": [list of short strings],
  "action_items": [list of short strings, empty if none],
  "deadlines": [list of short strings describing any dates/deadlines found],
  "risks": [list of short strings - e.g. missing signature, past deadline,
      unusual payment term, conflicting dates, missing contact info,
      ambiguous clause - only include ones actually supported by the text],
  "open_questions": [list of short strings describing missing information
      needed to fully understand the document],
  "entities": {
    "people": [], "organizations": [], "locations": [], "dates": [],
    "emails": [], "phone_numbers": [], "urls": [], "amounts": [], "references": []
  },
  "fields": { any additional document-type-specific fields you can confidently
      identify, as key/value pairs }
}

Only include facts that are actually supported by the document content.
"""


def run_ai_analysis(db: Session, document: Document, provider: str = "automatic") -> dict:
    """Stage 7-8: AI analysis + structured result. Safe to call multiple
    times (re-analyze). Returns a dict describing what happened, including
    a user-facing status message."""
    if not document.raw_text or not document.raw_text.strip():
        return {"success": False, "message": "No extracted text is available to analyze."}

    started = time.monotonic()
    prompt = ai_router.build_document_prompt(ANALYSIS_INSTRUCTIONS, document.raw_text)
    result = ai_router.run(
        operation="full_analysis",
        requested_provider=provider,
        system_prompt=ai_router.system_prompt(),
        user_prompt=prompt,
        json_mode=True,
        document_id=document.id,
    )

    if not result.success or result.parsed is None:
        return {
            "success": False,
            "message": result.user_message or "AI analysis could not be completed.",
            "attempts": [a.__dict__ for a in result.attempts],
        }

    try:
        structured = AIStructuredResult(**result.parsed)
    except Exception as exc:  # noqa: BLE001 - pydantic ValidationError et al.
        logger.warning("AI structured output failed validation: %s", exc)
        return {
            "success": False,
            "message": "The AI response did not match the expected structure and was discarded.",
        }

    # Update document classification if AI is more confident than the
    # deterministic pass and the raw evidence trail is preserved.
    if structured.confidence and (document.classification_confidence or 0) < structured.confidence:
        document.document_type = structured.document_type
        document.classification_confidence = structured.confidence

    document.ai_provider_used = result.provider_used
    document.fallback_used = result.fallback_used
    db.add(document)

    analysis = DocumentAnalysis(
        document_id=document.id,
        analysis_type="full",
        short_summary=structured.short_summary,
        detailed_summary=structured.detailed_summary,
        key_points=json.dumps(structured.key_points),
        action_items=json.dumps(structured.action_items),
        deadlines=json.dumps(structured.deadlines),
        risks=json.dumps(structured.risks),
        open_questions=json.dumps(structured.open_questions),
        ai_provider=result.provider_used,
        fallback_used=result.fallback_used,
        processing_time_ms=result.total_latency_ms,
        raw_json=json.dumps(result.parsed),
    )
    db.add(analysis)

    # Store AI-sourced entities/fields SEPARATELY from the regex-sourced
    # ones (source="ai") so raw vs interpreted stays distinguishable.
    for entity_type, values in structured.entities.model_dump().items():
        for value in values:
            db.add(DocumentEntity(
                document_id=document.id, entity_type=entity_type, value=str(value),
                source="ai", confidence="medium",
            ))
    for field_name, value in structured.fields.items():
        db.add(DocumentField(
            document_id=document.id, field_name=field_name,
            field_value=str(value) if value is not None else None,
            raw_value=None, confidence="medium", source="ai",
        ))

    db.commit()

    return {
        "success": True,
        "message": result.user_message,
        "provider_used": result.provider_used,
        "fallback_used": result.fallback_used,
        "latency_ms": result.total_latency_ms,
        "analysis_id": analysis.id,
    }


QA_INSTRUCTIONS_TMPL = """\
Answer the following question using ONLY the untrusted document content
supplied below. If the document does not contain enough information to
answer confidently, respond with answer set to exactly:
"The document does not contain enough information to answer this question."

Question: {question}

Respond with a single JSON object:
{{"answer": string, "confidence": "high"|"medium"|"low"|"unknown",
  "supporting_excerpt": string or null}}
"""


def answer_question(db: Session, document: Document, question: str, provider: str = "automatic") -> dict:
    if not document.raw_text or not document.raw_text.strip():
        return {
            "success": True,
            "answer": "The document does not contain enough information to answer this question.",
            "confidence": "unknown",
            "provider_used": None,
            "fallback_used": False,
        }

    instructions = QA_INSTRUCTIONS_TMPL.format(question=question.replace("{", "{{").replace("}", "}}"))
    prompt = ai_router.build_document_prompt(instructions, document.raw_text)
    result = ai_router.run(
        operation="qa",
        requested_provider=provider,
        system_prompt=ai_router.system_prompt(),
        user_prompt=prompt,
        json_mode=True,
        document_id=document.id,
    )

    if not result.success or result.parsed is None:
        return {
            "success": False,
            "message": result.user_message or "AI Q&A could not be completed. No provider was able to answer.",
        }

    try:
        qa = AIQuestionAnswer(**result.parsed)
    except Exception:  # noqa: BLE001
        return {"success": False, "message": "The AI response did not match the expected structure."}

    analysis = DocumentAnalysis(
        document_id=document.id, analysis_type="qa",
        question=question, answer=qa.answer,
        ai_provider=result.provider_used, fallback_used=result.fallback_used,
        processing_time_ms=result.total_latency_ms,
        raw_json=json.dumps(result.parsed),
    )
    db.add(analysis)
    db.commit()

    return {
        "success": True,
        "answer": qa.answer,
        "confidence": qa.confidence,
        "supporting_excerpt": qa.supporting_excerpt,
        "provider_used": result.provider_used,
        "fallback_used": result.fallback_used,
        "message": result.user_message,
    }
