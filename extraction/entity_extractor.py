"""
Deterministic (regex/heuristic) entity extraction.

This runs BEFORE any AI call and never fabricates data - every value here
is something that literally appears in the extracted text. AI-derived
entities (see analysis_service) are stored separately and clearly labeled
with source="ai" so the UI can distinguish "Raw Extraction" from
"AI Interpretation" per spec section 26.
"""
from __future__ import annotations

import re

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
PHONE_RE = re.compile(
    r"(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)[\s.-]?)?\d{3,4}[\s.-]?\d{3,4}(?:[\s.-]?\d{2,4})?"
)
URL_RE = re.compile(r"https?://[^\s)\]}\"'<>]+")
DATE_RE = re.compile(
    r"\b(?:"
    r"\d{1,2}(?:st|nd|rd|th)?[\s/-]+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*[\s/-]+\d{2,4}"
    r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{2,4}"
    r"|\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}/\d{1,2}/\d{2,4}"
    r"|\d{1,2}\.\d{1,2}\.\d{2,4}"
    r")\b",
    re.IGNORECASE,
)
CURRENCY_RE = re.compile(
    r"(?:[£$€]|\bGBP\b|\bUSD\b|\bEUR\b)\s?\d{1,3}(?:[,.\s]\d{3})*(?:\.\d{2})?"
    r"|\d{1,3}(?:[,.\s]\d{3})*(?:\.\d{2})?\s?(?:GBP|USD|EUR|£|\$|€)"
)
INVOICE_REF_RE = re.compile(
    # Keyword is matched case-insensitively (scoped inline flag), but the
    # captured reference code itself must be an uppercase/digit token
    # containing at least one digit - this deliberately avoids matching
    # ordinary lowercase prose words that merely follow a keyword like
    # "quote" or "reference" (e.g. "please quote the invoice number").
    r"\b(?i:INV|INVOICE|REF|REFERENCE|ORDER NO|ORDER|PO|CONTRACT)[\s#:_-]{0,3}"
    r"(?=[A-Z0-9-]*\d)[A-Z0-9][A-Z0-9-]{2,}\b"
)
# Very light heuristic for capitalized multi-word sequences that look like
# proper names or organizations (Title Case runs of 2-4 words). Intentionally
# conservative and always low-confidence - AI supplements this.
PROPER_NAME_RE = re.compile(r"\b(?:[A-Z][a-zA-Z'.-]+(?:\s+|$)){2,4}")

ORG_SUFFIXES = (
    "Ltd", "Ltd.", "LLC", "Inc", "Inc.", "Corp", "Corp.", "PLC", "GmbH",
    "Co.", "Company", "Group", "Limited", "Partners", "LLP",
)

# Common business/document header words that would otherwise be mistaken for
# a person's name by the Title Case heuristic (e.g. table headers like
# "Qty Unit Price Line Total").
_NAME_STOPWORDS = {
    "qty", "unit", "price", "total", "line", "description", "date", "due",
    "invoice", "receipt", "subtotal", "tax", "amount", "balance", "number",
    "customer", "supplier", "vendor", "merchant", "payment", "terms",
    "signature", "reference", "order", "quantity", "item", "items", "page",
    "summary", "report", "policy", "agreement", "contract", "section",
    "table", "of", "contents", "dear", "sincerely", "regards", "to", "from",
    "cc", "re", "subject", "attention", "attn",
}


def _dedupe_keep_order(values: list[str]) -> list[str]:
    seen = set()
    out = []
    for v in values:
        key = v.strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(v.strip())
    return out


def extract_entities(text: str) -> dict[str, list[str]]:
    if not text:
        return {
            "people": [], "organizations": [], "locations": [], "dates": [],
            "emails": [], "phone_numbers": [], "urls": [], "amounts": [],
            "references": [],
        }

    emails = _dedupe_keep_order(EMAIL_RE.findall(text))[:50]
    urls = _dedupe_keep_order(URL_RE.findall(text))[:50]
    dates = _dedupe_keep_order(DATE_RE.findall(text))[:50]
    amounts = _dedupe_keep_order(CURRENCY_RE.findall(text))[:50]
    references = _dedupe_keep_order(INVOICE_REF_RE.findall(text))[:50]

    # Phone numbers: filter out short numeric noise and anything that
    # overlaps with an already-matched date/reference/invoice-number (a
    # common false-positive source, e.g. "INV-2026-0142").
    phone_candidates = PHONE_RE.findall(text)
    phones = []
    for p in phone_candidates:
        p = p.strip()
        digits = re.sub(r"\D", "", p)
        has_separator = bool(re.search(r"[\s.\-()]", p)) or p.startswith("+")
        overlaps_other_entity = any(p in ref or ref in p for ref in references) or p in dates
        if 7 <= len(digits) <= 15 and has_separator and not overlaps_other_entity:
            phones.append(p)
    phones = _dedupe_keep_order(phones)[:30]

    # Organizations: proper-name runs immediately followed by a known suffix.
    organizations = []
    for m in re.finditer(r"\b([A-Z][\w&.,' -]{1,60}?\s(?:%s))\b" % "|".join(re.escape(s) for s in ORG_SUFFIXES), text):
        organizations.append(m.group(1).strip())
    organizations = _dedupe_keep_order(organizations)[:30]

    # People: proper-name runs that are NOT organizations and don't look
    # like addresses/headers (very conservative, low-confidence heuristic).
    people_candidates = PROPER_NAME_RE.findall(text)
    people = []
    for cand in people_candidates:
        cand = cand.strip()
        words = cand.split()
        if not (2 <= len(words) <= 4):
            continue
        if any(cand.startswith(o[:10]) for o in organizations):
            continue
        if any(w.isupper() and len(w) > 1 for w in words):  # skip ALLCAPS headers
            continue
        if any(w.strip(".,:;").lower() in _NAME_STOPWORDS for w in words):
            continue
        people.append(cand)
    people = _dedupe_keep_order(people)[:20]

    return {
        "people": people,
        "organizations": organizations,
        "locations": [],  # left empty for deterministic pass; AI may populate
        "dates": dates,
        "emails": emails,
        "phone_numbers": phones,
        "urls": urls,
        "amounts": amounts,
        "references": references,
    }
