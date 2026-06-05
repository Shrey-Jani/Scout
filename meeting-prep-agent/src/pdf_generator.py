"""Render a one-page PDF meeting brief with fpdf2 (in-memory, no temp files)."""
from __future__ import annotations

from typing import Any

from fpdf import FPDF
from fpdf.enums import XPos, YPos

# Layout constants (millimetres / points) — named so the layout reads clearly.
_PAGE_MARGIN_MM: int = 15
_TITLE_FONT_SIZE: int = 18
_HEADING_FONT_SIZE: int = 12
_BODY_FONT_SIZE: int = 11
_LINE_HEIGHT_MM: int = 6
_FONT_FAMILY: str = "Helvetica"

# Map smart punctuation to ASCII so fpdf2's latin-1 core font never chokes.
_PUNCTUATION_REPLACEMENTS: dict[str, str] = {
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "–": "-", "—": "-", "…": "...", "•": "-",
}


def _latin1_safe(text: str) -> str:
    """Make text safe for fpdf2's built-in latin-1 fonts.

    Replaces common smart punctuation, then drops any remaining non-latin-1
    character so :meth:`FPDF.multi_cell` never raises on real-world LLM output.

    Args:
        text: Arbitrary text, possibly containing Unicode punctuation/emoji.

    Returns:
        str: A latin-1-encodable version of the text.
    """
    for unicode_char, ascii_char in _PUNCTUATION_REPLACEMENTS.items():
        text = text.replace(unicode_char, ascii_char)
    return text.encode("latin-1", "replace").decode("latin-1")


def _write_line(pdf: FPDF, text: str, size: int, style: str = "") -> None:
    """Write one full-width block of text, returning the cursor to the left margin.

    Passing ``new_x=LMARGIN, new_y=NEXT`` is the key to reliable fpdf2 layout —
    without it the cursor drifts to the right edge and the next call gets zero
    horizontal space.

    Args:
        pdf: The document being built.
        text: The text to write (will be sanitized).
        size: Font size in points.
        style: Font style, e.g. "B" for bold ("" for regular).
    """
    pdf.set_font(_FONT_FAMILY, style, size)
    pdf.multi_cell(
        0, _LINE_HEIGHT_MM, _latin1_safe(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT
    )


def _add_section(pdf: FPDF, heading: str, body: str) -> None:
    """Render a bold heading, then a body paragraph, then a small gap."""
    _write_line(pdf, heading, _HEADING_FONT_SIZE, style="B")
    _write_line(pdf, body, _BODY_FONT_SIZE)
    pdf.ln(2)


def _add_bullets(pdf: FPDF, heading: str, items: list[str]) -> None:
    """Render a bold heading, then a bulleted list, then a small gap."""
    _write_line(pdf, heading, _HEADING_FONT_SIZE, style="B")
    for item in items:
        _write_line(pdf, f"- {item}", _BODY_FONT_SIZE)
    pdf.ln(2)


def create_brief_pdf(
    brief_data: dict[str, Any], event_title: str, meeting_date: str
) -> bytes:
    """Render a one-page meeting brief to PDF and return it as bytes.

    fpdf2 builds the document in memory and returns a byte buffer, so the result
    can be handed straight to Streamlit's download button — no temp files.

    Args:
        brief_data: Structured brief from
            :func:`src.brief_generator.generate_brief`.
        event_title: The meeting/event title.
        meeting_date: Human-readable meeting date/time.

    Returns:
        bytes: The generated single-page PDF.
    """
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=_PAGE_MARGIN_MM)
    pdf.set_margins(_PAGE_MARGIN_MM, _PAGE_MARGIN_MM, _PAGE_MARGIN_MM)
    pdf.add_page()

    _write_line(pdf, "Meeting Brief", _TITLE_FONT_SIZE, style="B")
    pdf.ln(2)

    _add_section(pdf, "Meeting Info", f"{event_title}\n{meeting_date}")
    _add_section(pdf, "Attendee Background", brief_data.get("attendee_summary", ""))
    _add_section(pdf, "Company Context", brief_data.get("company_context", ""))
    _add_section(pdf, "Recent News", brief_data.get("recent_news", ""))
    _add_bullets(
        pdf, "Conversation Starters", brief_data.get("conversation_starters", [])
    )
    _add_section(pdf, "Recommended Angle", brief_data.get("my_angle", ""))

    return bytes(pdf.output())
