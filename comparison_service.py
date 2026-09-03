"""
DocuSense AI - Comparison service
--------------------------------------
Compares two documents (e.g. "Policy v1 vs Policy v2", "Draft A vs Draft
B"). Uses a deterministic line-level diff (difflib) for similarities/
differences/added/removed sections - this part never depends on AI and
always works. An AI pass is layered on top (when available) to produce a
narrative summary of changes and to spot changed obligations, which is
harder to do reliably with pure text diffing.
"""
from __future__ import annotations

import difflib
import json

from sqlalchemy.orm import Session

from ai_router import ai_router
from extraction.entity_extractor import extract_entities
from models import Document, DocumentComparison
from schemas import AIComparisonResult

MAX_CHUNK_LINES_FOR_AI = 400


def _chunk_lines(text: str) -> list[str]:
    return [line.rstrip() for line in (text or "").splitlines() if line.strip()]


def deterministic_diff(text_a: str, text_b: str) -> dict:
    lines_a = _chunk_lines(text_a)
    lines_b = _chunk_lines(text_b)

    sm = difflib.SequenceMatcher(a=lines_a, b=lines_b, autojunk=False)
    similarity_score = round(sm.ratio(), 3)

    added, removed, similar = [], [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            similar.extend(lines_a[i1:i2])
        elif tag == "insert":
            added.extend(lines_b[j1:j2])
        elif tag == "delete":
            removed.extend(lines_a[i1:i2])
        elif tag == "replace":
            removed.extend(lines_a[i1:i2])
            added.extend(lines_b[j1:j2])

    entities_a = extract_entities(text_a)
    entities_b = extract_entities(text_b)

    changed_dates = _symmetric_diff_summary(entities_a["dates"], entities_b["dates"], "date")
    changed_amounts = _symmetric_diff_summary(entities_a["amounts"], entities_b["amounts"], "amount")

    return {
        "similarity_score": similarity_score,
        "added_sections": added[:100],
        "removed_sections": removed[:100],
        "similar_sections_count": len(similar),
        "changed_dates": changed_dates,
        "changed_financial_values": changed_amounts,
    }


def _symmetric_diff_summary(list_a: list[str], list_b: list[str], label: str) -> list[str]:
    set_a, set_b = set(list_a), set(list_b)
    only_a = sorted(set_a - set_b)
    only_b = sorted(set_b - set_a)
    out = []
    for v in only_a:
        out.append(f"{label.title()} removed in B: {v}")
    for v in only_b:
        out.append(f"{label.title()} added in B: {v}")
    return out[:40]


COMPARISON_INSTRUCTIONS = """\
Compare Document A and Document B (both supplied below as untrusted
content) and respond with a single JSON object matching this shape:

{
  "similarities": [short strings],
  "differences": [short strings],
  "changed_dates": [short strings],
  "changed_financial_values": [short strings],
  "added_sections": [short strings describing sections/clauses only in B],
  "removed_sections": [short strings describing sections/clauses only in A],
  "changed_obligations": [short strings describing changed duties/terms],
  "summary_of_changes": "a concise paragraph summarizing what changed between A and B"
}

Only report differences actually supported by the text. Do not speculate.
"""


def run_ai_comparison(doc_a_text: str, doc_b_text: str, provider: str = "automatic") -> dict:
    combined_prompt = ai_router.build_document_prompt(
        COMPARISON_INSTRUCTIONS + "\n\n=== DOCUMENT A ===",
        doc_a_text,
    ) + "\n\n" + ai_router.build_document_prompt("=== DOCUMENT B ===", doc_b_text)

    result = ai_router.run(
        operation="compare",
        requested_provider=provider,
        system_prompt=ai_router.system_prompt(),
        user_prompt=combined_prompt,
        json_mode=True,
    )

    if not result.success or result.parsed is None:
        return {"success": False, "message": result.user_message or "AI comparison could not be completed."}

    try:
        parsed = AIComparisonResult(**result.parsed)
    except Exception:  # noqa: BLE001
        return {"success": False, "message": "The AI comparison response did not match the expected structure."}

    return {
        "success": True,
        "result": parsed.model_dump(),
        "provider_used": result.provider_used,
        "fallback_used": result.fallback_used,
        "message": result.user_message,
    }


def compare_documents(db: Session, doc_a: Document, doc_b: Document, provider: str = "automatic") -> DocumentComparison:
    text_a = doc_a.raw_text or ""
    text_b = doc_b.raw_text or ""

    det = deterministic_diff(text_a, text_b)
    ai_result = run_ai_comparison(text_a, text_b, provider=provider) if (text_a.strip() and text_b.strip()) else {
        "success": False, "message": "One or both documents have no extracted text to compare."
    }

    ai_data = ai_result.get("result", {}) if ai_result.get("success") else {}

    comparison = DocumentComparison(
        document_a_id=doc_a.id,
        document_b_id=doc_b.id,
        similarities=json.dumps(ai_data.get("similarities", [])),
        differences=json.dumps(ai_data.get("differences", [])),
        changed_dates=json.dumps(ai_data.get("changed_dates") or det["changed_dates"]),
        changed_financial_values=json.dumps(ai_data.get("changed_financial_values") or det["changed_financial_values"]),
        added_sections=json.dumps(ai_data.get("added_sections") or det["added_sections"]),
        removed_sections=json.dumps(ai_data.get("removed_sections") or det["removed_sections"]),
        summary_of_changes=ai_data.get("summary_of_changes") or ai_result.get("message", ""),
        similarity_score=det["similarity_score"],
        ai_provider=ai_result.get("provider_used"),
    )
    db.add(comparison)
    db.commit()
    db.refresh(comparison)

    comparison.deterministic = det  # type: ignore[attr-defined]
    comparison.ai_success = ai_result.get("success", False)  # type: ignore[attr-defined]
    comparison.ai_message = ai_result.get("message", "")  # type: ignore[attr-defined]
    comparison.changed_obligations = ai_data.get("changed_obligations", [])  # type: ignore[attr-defined]
    return comparison
