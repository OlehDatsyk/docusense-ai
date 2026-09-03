"""
Deterministic document-type classification.

A keyword-scoring heuristic runs first and is cheap/fast/offline. When the
result is ambiguous (top two scores close, or nothing scores meaningfully),
the caller (analysis_service) may additionally ask an AI provider to
classify - but the deterministic pass always runs and its evidence is
always shown, per spec section 9.
"""
from __future__ import annotations

import re

DOCUMENT_TYPES = [
    "invoice", "receipt", "contract", "cv_resume", "policy", "report",
    "letter", "meeting_notes", "form", "academic_document",
    "technical_document", "financial_document", "legal_document", "other",
]

_KEYWORDS: dict[str, list[str]] = {
    "invoice": ["invoice", "invoice number", "bill to", "amount due", "remit payment", "vat number", "tax invoice"],
    "receipt": ["receipt", "cash tender", "change due", "thank you for your purchase", "till", "cashier"],
    "contract": ["agreement", "hereinafter", "party of the first part", "termination clause", "governing law",
                 "effective date", "whereas", "indemnif", "shall not"],
    "cv_resume": ["curriculum vitae", "resume", "work experience", "education", "professional summary",
                  "skills", "references available", "objective"],
    "policy": ["policy", "policy number", "coverage", "premium", "insured", "underwrit", "claims"],
    "report": ["executive summary", "findings", "recommendations", "methodology", "conclusion", "annual report"],
    "letter": ["dear", "sincerely", "yours faithfully", "yours sincerely", "to whom it may concern", "regards"],
    "meeting_notes": ["agenda", "minutes of meeting", "attendees", "action items", "next meeting", "action item"],
    "form": ["please fill", "signature:", "date of birth", "applicant", "checkbox", "please tick"],
    "academic_document": ["abstract", "references", "bibliography", "hypothesis", "literature review", "university"],
    "technical_document": ["api", "configuration", "installation", "requirements", "architecture", "specification"],
    "financial_document": ["balance sheet", "profit and loss", "revenue", "fiscal year", "income statement",
                            "cash flow"],
    "legal_document": ["plaintiff", "defendant", "jurisdiction", "statute", "court", "witnesseth"],
}

_LABELS = {
    "invoice": "Invoice",
    "receipt": "Receipt",
    "contract": "Contract",
    "cv_resume": "CV / Resume",
    "policy": "Policy",
    "report": "Report",
    "letter": "Letter",
    "meeting_notes": "Meeting Notes",
    "form": "Form",
    "academic_document": "Academic Document",
    "technical_document": "Technical Document",
    "financial_document": "Financial Document",
    "legal_document": "Legal Document",
    "other": "Other",
}


def label_for(doc_type: str) -> str:
    return _LABELS.get(doc_type, "Other")


def classify_text(text: str) -> dict:
    """Returns {"document_type", "confidence", "evidence", "scores"}"""
    if not text or not text.strip():
        return {
            "document_type": "other",
            "confidence": 0.0,
            "evidence": "No extracted text was available to classify.",
            "scores": {},
        }

    lowered = text.lower()
    scores: dict[str, list[str]] = {}
    for doc_type, keywords in _KEYWORDS.items():
        hits = [kw for kw in keywords if kw in lowered]
        if hits:
            scores[doc_type] = hits

    if not scores:
        return {
            "document_type": "other",
            "confidence": 0.2,
            "evidence": "No strong keyword signals were found for a known document type.",
            "scores": {},
        }

    ranked = sorted(scores.items(), key=lambda kv: len(kv[1]), reverse=True)
    top_type, top_hits = ranked[0]
    total_possible = len(_KEYWORDS[top_type])
    confidence = min(0.95, 0.35 + 0.6 * (len(top_hits) / max(total_possible, 1)))

    # Reduce confidence when the runner-up is close (ambiguous document)
    if len(ranked) > 1:
        second_type, second_hits = ranked[1]
        if len(second_hits) >= len(top_hits) - 1 and len(second_hits) > 0:
            confidence *= 0.8

    evidence = f"Matched keywords: {', '.join(top_hits[:6])}"
    return {
        "document_type": top_type,
        "confidence": round(confidence, 2),
        "evidence": evidence,
        "scores": {k: len(v) for k, v in scores.items()},
    }
