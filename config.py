"""
DocuSense AI - Configuration
-----------------------------
Centralised, environment-driven configuration. Nothing in this file is a
secret; actual API keys / DSNs are read from the environment (populated by
python-dotenv from a local .env file in development, or by the hosting
platform's environment variable panel in production).

No default ever contains a real credential.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env if present. In production (Render) real env vars are injected
# by the platform and this call is a harmless no-op if no .env exists.
load_dotenv()

BASE_DIR = Path(__file__).resolve().parent


def _bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    val = os.getenv(name)
    try:
        return int(val) if val else default
    except ValueError:
        return default


class Settings:
    # --- General -----------------------------------------------------
    APP_NAME: str = "DocuSense AI"
    APP_SUBTITLE: str = "AI-Powered Document Understanding, Extraction & Analysis"
    AUTHOR: str = "Oleh Datsyk"
    VERSION: str = "1.0.0"
    ENV: str = os.getenv("ENV", "development")

    # --- Storage -------------------------------------------------------
    UPLOAD_DIR: Path = BASE_DIR / os.getenv("UPLOAD_DIR", "data/uploads")
    MAX_UPLOAD_MB: int = _int("MAX_UPLOAD_MB", 10)
    MAX_UPLOAD_BYTES: int = MAX_UPLOAD_MB * 1024 * 1024

    ALLOWED_EXTENSIONS: set[str] = {
        ".pdf", ".docx", ".txt", ".md", ".markdown", ".csv", ".json",
        ".png", ".jpg", ".jpeg",
    }

    ALLOWED_MIME_TYPES: set[str] = {
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "text/plain",
        "text/markdown",
        "text/csv",
        "application/json",
        "image/png",
        "image/jpeg",
        # Some browsers/OSes send generic octet-stream for csv/md/json; we
        # fall back to extension-based validation in that case (see
        # document_processor.validate_upload).
        "application/octet-stream",
    }

    # --- Database --------------------------------------------------------
    DATABASE_URL: str = os.getenv("DATABASE_URL") or f"sqlite:///{BASE_DIR / 'data' / 'docusense.db'}"

    # --- OCR ---------------------------------------------------------------
    OCR_ENABLED: bool = _bool("OCR_ENABLED", True)

    # --- AI Providers --------------------------------------------------
    OPENAI_API_KEY: str | None = os.getenv("OPENAI_API_KEY") or None
    ANTHROPIC_API_KEY: str | None = os.getenv("ANTHROPIC_API_KEY") or None
    GEMINI_API_KEY: str | None = os.getenv("GEMINI_API_KEY") or None

    OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    ANTHROPIC_MODEL: str = os.getenv("ANTHROPIC_MODEL", "claude-3-5-haiku-20241022")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")

    PRIMARY_AI_PROVIDER: str = os.getenv("PRIMARY_AI_PROVIDER", "openai").lower()

    AI_TIMEOUT_SECONDS: int = _int("AI_TIMEOUT_SECONDS", 45)
    AI_MAX_CONTEXT_CHARS: int = _int("AI_MAX_CONTEXT_CHARS", 12000)

    # Fallback order. PRIMARY provider (if valid) goes first, then the
    # remaining two in a fixed, predictable order.
    @property
    def FALLBACK_CHAIN(self) -> list[str]:
        base_order = ["openai", "anthropic", "gemini"]
        if self.PRIMARY_AI_PROVIDER in base_order:
            chain = [self.PRIMARY_AI_PROVIDER] + [p for p in base_order if p != self.PRIMARY_AI_PROVIDER]
        else:
            chain = base_order
        return chain

    def provider_configured(self, name: str) -> bool:
        return bool(
            {
                "openai": self.OPENAI_API_KEY,
                "anthropic": self.ANTHROPIC_API_KEY,
                "gemini": self.GEMINI_API_KEY,
            }.get(name)
        )


settings = Settings()

# Ensure runtime directories exist (safe on every platform incl. Render's
# ephemeral filesystem - directories are recreated each boot if needed).
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
(BASE_DIR / "data").mkdir(parents=True, exist_ok=True)
