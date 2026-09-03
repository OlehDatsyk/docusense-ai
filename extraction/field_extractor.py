"""
Document-type-specific key field extraction (deterministic / regex pass).

This is the "Raw Extraction" layer (spec section 26): every value here is
pulled directly from a label-value pattern found in the text. When no
pattern matches, the field is returned as None ("null / unavailable") -
values are never invented (spec section 55). The AI layer later adds its
own interpretation, stored separately with source="ai".
"""
from __future__ import annotations

import re

from extraction.entity_extractor import CURRENCY_RE, DATE_RE, EMAIL_RE, PHONE_RE


def _find_after_label(text: str, labels: list[str], stop_at_newline: bool = True) -> str | None:
    for label in labels:
        pattern = re.compile(rf"{re.escape(label)}\s*[:\-]?\s*(.+)", re.IGNORECASE)
        m = pattern.search(text)
        if m:
            value = m.group(1)
            if stop_at_newline:
                value = value.split("\n")[0]
            value = value.strip(" \t.,;")
            if value:
                return value[:200]
    return None


def _first_currency_after_label(text: str, labels: list[str]) -> str | None:
    for label in labels:
        pattern = re.compile(rf"{re.escape(label)}.{{0,40}}", re.IGNORECASE)
        m = pattern.search(text)
        if m:
            cur = CURRENCY_RE.search(m.group(0)[len(label):] if len(m.group(0)) > len(label) else m.group(0))
            if cur:
                return cur.group(0).strip()
    return None


def _first_date_after_label(text: str, labels: list[str]) -> str | None:
    for label in labels:
        pattern = re.compile(rf"{re.escape(label)}.{{0,40}}", re.IGNORECASE)
        m = pattern.search(text)
        if m:
            d = DATE_RE.search(m.group(0))
            if d:
                return d.group(0).strip()
    return None


def extract_invoice_fields(text: str) -> dict:
    return {
        "invoice_number": _find_after_label(text, ["Invoice Number", "Invoice No", "Invoice #", "INV#", "Invoice ID"]),
        "supplier": _find_after_label(text, ["Supplier", "From", "Vendor", "Seller", "Bill From"]),
        "customer": _find_after_label(text, ["Customer", "Bill To", "Client", "Sold To"]),
        "invoice_date": _first_date_after_label(text, ["Invoice Date", "Date Issued", "Date"]),
        "due_date": _first_date_after_label(text, ["Due Date", "Payment Due", "Due"]),
        "subtotal": _first_currency_after_label(text, ["Subtotal", "Sub-total", "Sub Total"]),
        "tax": _first_currency_after_label(text, ["Tax", "VAT", "GST", "Sales Tax"]),
        "total": _first_currency_after_label(text, ["Total Due", "Total Amount", "Grand Total", "Amount Due", "Total"]),
        "currency": _detect_currency(text),
    }


def extract_receipt_fields(text: str) -> dict:
    return {
        "merchant": _find_after_label(text, ["Merchant", "Store", "Vendor"]) or (text.split("\n")[0].strip()[:100] if text else None),
        "date": _first_date_after_label(text, ["Date", "Transaction Date"]),
        "subtotal": _first_currency_after_label(text, ["Subtotal", "Sub-total"]),
        "tax": _first_currency_after_label(text, ["Tax", "VAT", "GST"]),
        "total": _first_currency_after_label(text, ["Total", "Amount Paid", "Grand Total"]),
        "currency": _detect_currency(text),
    }


def extract_cv_fields(text: str) -> dict:
    email = EMAIL_RE.search(text)
    phone = PHONE_RE.search(text)
    name = None
    for line in (text.split("\n") if text else []):
        line = line.strip()
        if line and len(line.split()) <= 4 and line[0].isupper() and not line.lower().startswith(("curriculum", "resume", "cv")):
            name = line
            break
    skills_section = _extract_section(text, ["Skills", "Technical Skills", "Key Skills"])
    education_section = _extract_section(text, ["Education", "Academic Background"])
    experience_section = _extract_section(text, ["Experience", "Work Experience", "Employment History"])
    certifications_section = _extract_section(text, ["Certifications", "Certificates"])
    return {
        "name": name,
        "email": email.group(0) if email else None,
        "phone": phone.group(0).strip() if phone else None,
        "skills": skills_section,
        "education": education_section,
        "experience": experience_section,
        "certifications": certifications_section,
    }


def extract_contract_fields(text: str) -> dict:
    return {
        "parties": _find_after_label(text, ["Between", "Parties"]),
        "effective_date": _first_date_after_label(text, ["Effective Date", "Commencement Date", "Start Date"]),
        "expiry_date": _first_date_after_label(text, ["Expiry Date", "Expiration Date", "End Date", "Termination Date"]),
        "key_obligations": _extract_section(text, ["Obligations", "Duties"]),
        "payment_terms": _extract_section(text, ["Payment Terms", "Payment"]),
        "termination_clauses": _extract_section(text, ["Termination"]),
    }


def extract_report_fields(text: str) -> dict:
    return {
        "title": text.split("\n")[0].strip()[:150] if text else None,
        "author": _find_after_label(text, ["Author", "Prepared By", "Written By"]),
        "date": _first_date_after_label(text, ["Date", "Report Date"]),
        "executive_summary": _extract_section(text, ["Executive Summary", "Summary"]),
        "key_findings": _extract_section(text, ["Findings", "Key Findings"]),
        "recommendations": _extract_section(text, ["Recommendations"]),
    }


def _extract_section(text: str, headings: list[str], max_chars: int = 600) -> str | None:
    if not text:
        return None
    for heading in headings:
        pattern = re.compile(rf"{re.escape(heading)}\s*[:\-]?\s*\n?(.+?)(?:\n\s*\n|\Z)", re.IGNORECASE | re.DOTALL)
        m = pattern.search(text)
        if m:
            value = m.group(1).strip()
            if value:
                return value[:max_chars]
    return None


def _detect_currency(text: str) -> str | None:
    if not text:
        return None
    if "£" in text or re.search(r"\bGBP\b", text):
        return "GBP"
    if "€" in text or re.search(r"\bEUR\b", text):
        return "EUR"
    if "$" in text or re.search(r"\bUSD\b", text):
        return "USD"
    return None


EXTRACTORS = {
    "invoice": extract_invoice_fields,
    "receipt": extract_receipt_fields,
    "cv_resume": extract_cv_fields,
    "contract": extract_contract_fields,
    "report": extract_report_fields,
}


def extract_fields_for_type(document_type: str, text: str) -> dict:
    fn = EXTRACTORS.get(document_type)
    if not fn:
        return {}
    return fn(text or "")
