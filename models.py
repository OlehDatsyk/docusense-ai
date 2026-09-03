"""
DocuSense AI - SQLAlchemy ORM models
--------------------------------------
Tables:
    documents            core record for every uploaded file
    document_pages       per-page extracted text (PDF/images/DOCX sections)
    document_entities     structured entity extraction results
    document_fields       document-type-specific key/value fields
    document_tables        extracted tables (CSV/DOCX/PDF)
    document_analyses      AI-generated summary / classification / risk output
    document_comparisons  results of A vs B comparisons
    ai_logs                 every AI provider call (no secrets, no full text)
    processing_jobs         background job / pipeline status tracking
"""
from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


def _uuid() -> str:
    return uuid.uuid4().hex


def _now() -> dt.datetime:
    return dt.datetime.utcnow()


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    original_filename: Mapped[str] = mapped_column(String(512))
    stored_filename: Mapped[str] = mapped_column(String(64))  # randomized, safe
    file_extension: Mapped[str] = mapped_column(String(16))
    mime_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0)

    page_count: Mapped[int] = mapped_column(Integer, default=0)
    character_count: Mapped[int] = mapped_column(Integer, default=0)
    word_count: Mapped[int] = mapped_column(Integer, default=0)

    extraction_method: Mapped[str | None] = mapped_column(String(64), nullable=True)
    extraction_status: Mapped[str] = mapped_column(String(32), default="pending")
    ocr_used: Mapped[bool] = mapped_column(Boolean, default=False)

    status: Mapped[str] = mapped_column(String(32), default="uploaded")
    # uploaded -> extracting -> ocr -> analyzing -> completed / failed
    status_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    document_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    classification_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    classification_evidence: Mapped[str | None] = mapped_column(Text, nullable=True)

    ai_provider_used: Mapped[str | None] = mapped_column(String(32), nullable=True)
    fallback_used: Mapped[bool] = mapped_column(Boolean, default=False)

    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    pages: Mapped[list["DocumentPage"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    entities: Mapped[list["DocumentEntity"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    fields: Mapped[list["DocumentField"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    tables: Mapped[list["DocumentTable"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    analyses: Mapped[list["DocumentAnalysis"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    jobs: Mapped[list["ProcessingJob"]] = relationship(back_populates="document", cascade="all, delete-orphan")


class DocumentPage(Base):
    __tablename__ = "document_pages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    document_id: Mapped[str] = mapped_column(String(32), ForeignKey("documents.id"))
    page_number: Mapped[int] = mapped_column(Integer)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    extraction_method: Mapped[str | None] = mapped_column(String(64), nullable=True)

    document: Mapped["Document"] = relationship(back_populates="pages")


class DocumentEntity(Base):
    __tablename__ = "document_entities"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    document_id: Mapped[str] = mapped_column(String(32), ForeignKey("documents.id"))
    entity_type: Mapped[str] = mapped_column(String(64))  # people, organizations, dates, ...
    value: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(16), default="regex")  # regex | ai
    confidence: Mapped[str | None] = mapped_column(String(16), nullable=True)  # high/medium/low

    document: Mapped["Document"] = relationship(back_populates="entities")


class DocumentField(Base):
    __tablename__ = "document_fields"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    document_id: Mapped[str] = mapped_column(String(32), ForeignKey("documents.id"))
    field_name: Mapped[str] = mapped_column(String(128))
    field_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[str | None] = mapped_column(String(16), nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="regex")

    document: Mapped["Document"] = relationship(back_populates="fields")


class DocumentTable(Base):
    __tablename__ = "document_tables"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    document_id: Mapped[str] = mapped_column(String(32), ForeignKey("documents.id"))
    table_number: Mapped[int] = mapped_column(Integer)
    rows: Mapped[int] = mapped_column(Integer, default=0)
    columns: Mapped[int] = mapped_column(Integer, default=0)
    headers: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list
    data: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list-of-lists
    extraction_method: Mapped[str | None] = mapped_column(String(64), nullable=True)

    document: Mapped["Document"] = relationship(back_populates="tables")


class DocumentAnalysis(Base):
    __tablename__ = "document_analyses"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    document_id: Mapped[str] = mapped_column(String(32), ForeignKey("documents.id"))
    analysis_type: Mapped[str] = mapped_column(String(32))  # summary | qa | risk | full
    short_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    detailed_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    key_points: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list
    action_items: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list
    deadlines: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list
    risks: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list
    open_questions: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list
    question: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    fallback_used: Mapped[bool] = mapped_column(Boolean, default=False)
    processing_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_now)

    document: Mapped["Document"] = relationship(back_populates="analyses")


class DocumentComparison(Base):
    __tablename__ = "document_comparisons"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    document_a_id: Mapped[str] = mapped_column(String(32), ForeignKey("documents.id"))
    document_b_id: Mapped[str] = mapped_column(String(32), ForeignKey("documents.id"))
    similarities: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    differences: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    changed_dates: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    changed_financial_values: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    added_sections: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    removed_sections: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    summary_of_changes: Mapped[str | None] = mapped_column(Text, nullable=True)
    similarity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_now)


class AILog(Base):
    __tablename__ = "ai_logs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    document_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    operation: Mapped[str] = mapped_column(String(64))  # classify | summarize | extract | qa | compare | test
    provider_requested: Mapped[str] = mapped_column(String(32))
    provider_used: Mapped[str | None] = mapped_column(String(32), nullable=True)
    fallback_used: Mapped[bool] = mapped_column(Boolean, default=False)
    success: Mapped[bool] = mapped_column(Boolean, default=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_now)


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    document_id: Mapped[str] = mapped_column(String(32), ForeignKey("documents.id"))
    stage: Mapped[str] = mapped_column(String(32))  # uploaded/extracting/ocr/analyzing/completed/failed
    message: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_now)

    document: Mapped["Document"] = relationship(back_populates="jobs")
