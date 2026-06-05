"""Application configuration: loads environment variables and defines constants."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent

# Load environment variables from <project_root>/.env (no-op if the file is absent).
load_dotenv(PROJECT_ROOT / ".env")

# --- Secrets -------------------------------------------------------------------
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")

# --- Tunable constants ---------------------------------------------------------
CALENDAR_DAYS_AHEAD: int = 7
MAX_SEARCH_RESULTS: int = 3
GEMINI_MODEL: str = "gemini-2.0-flash"

# --- Google OAuth file locations & scopes -------------------------------------
CREDENTIALS_FILE: Path = PROJECT_ROOT / "credentials.json"
TOKEN_FILE: Path = PROJECT_ROOT / "token.json"
SCOPES: list[str] = ["https://www.googleapis.com/auth/calendar.readonly"]


def is_gemini_configured() -> bool:
    """Return ``True`` when a non-empty Gemini API key is available.

    Returns:
        bool: Whether ``GEMINI_API_KEY`` is set to a usable value.
    """
    return bool(GEMINI_API_KEY.strip())
