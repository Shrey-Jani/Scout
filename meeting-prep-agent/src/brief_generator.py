"""Generate a structured meeting brief from research text using Gemini."""
from __future__ import annotations

import json
from typing import Any

import google.generativeai as genai

from . import config

# The exact JSON keys a brief must contain (also the order the UI renders them).
BRIEF_KEYS: tuple[str, ...] = (
    "attendee_summary",
    "company_context",
    "recent_news",
    "conversation_starters",
    "my_angle",
)
NUM_CONVERSATION_STARTERS: int = 3
LIMITED_RESEARCH_NOTICE: str = "Limited research available."


def _build_prompt(
    attendee_name: str, company: str, role_hint: str, research_text: str, tone: str
) -> str:
    """Assemble the Gemini prompt that instructs strict-JSON output.

    Args:
        attendee_name: Attendee's full name.
        company: Attendee's company.
        role_hint: Optional hint about the attendee's role ("" if unknown).
        research_text: Raw research snippets (may be empty).
        tone: Desired writing tone (e.g. "Professional").

    Returns:
        str: The fully-formed prompt.
    """
    role_clause = f" (role: {role_hint})" if role_hint.strip() else ""
    research_block = research_text.strip() or "(no research found)"
    return (
        f"You are a meeting-prep assistant. Write a concise pre-meeting brief about "
        f"{attendee_name}{role_clause} at {company}. Use a {tone.lower()} tone.\n\n"
        "Return ONLY valid JSON (no markdown, no commentary) with EXACTLY these keys:\n"
        '- "attendee_summary": 2-3 sentences on who they are.\n'
        '- "company_context": 1-2 sentences on what the company does.\n'
        '- "recent_news": 1 sentence on recent company news, or "No recent news".\n'
        '- "conversation_starters": an array of exactly 3 short strings.\n'
        '- "my_angle": 1 sentence on how I can add value.\n\n'
        f"If the research is thin, still produce the brief and begin "
        f'"attendee_summary" with "{LIMITED_RESEARCH_NOTICE}".\n\n'
        f'Research:\n"""\n{research_block}\n"""'
    )


def _coerce_brief(raw: dict[str, Any], limited_research: bool) -> dict[str, Any]:
    """Normalize the model's JSON into a guaranteed, complete brief shape.

    Fills missing keys, forces exactly ``NUM_CONVERSATION_STARTERS`` starters,
    and ensures the limited-research notice appears exactly once when applicable.

    Args:
        raw: The parsed JSON object returned by Gemini.
        limited_research: Whether the input research was empty.

    Returns:
        dict[str, Any]: A brief with every key in :data:`BRIEF_KEYS` present.
    """
    starters = raw.get("conversation_starters", [])
    if not isinstance(starters, list):
        starters = [str(starters)]
    starters = [str(item) for item in starters][:NUM_CONVERSATION_STARTERS]
    while len(starters) < NUM_CONVERSATION_STARTERS:
        starters.append("(No suggestion)")

    summary = str(raw.get("attendee_summary", "")).strip() or "No summary available."
    if limited_research and not summary.startswith(LIMITED_RESEARCH_NOTICE):
        summary = f"{LIMITED_RESEARCH_NOTICE} {summary}"

    return {
        "attendee_summary": summary,
        "company_context": str(raw.get("company_context", "")).strip()
        or "No company context available.",
        "recent_news": str(raw.get("recent_news", "")).strip() or "No recent news",
        "conversation_starters": starters,
        "my_angle": str(raw.get("my_angle", "")).strip() or "No angle suggested.",
    }


def _fallback_brief(attendee_name: str, company: str, reason: str) -> dict[str, Any]:
    """Build a safe, render-ready brief when generation or parsing fails.

    Args:
        attendee_name: Attendee's full name.
        company: Attendee's company.
        reason: Short reason, surfaced for debugging.

    Returns:
        dict[str, Any]: A complete brief with every required key.
    """
    return {
        "attendee_summary": (
            f"{LIMITED_RESEARCH_NOTICE} Could not generate a full brief for "
            f"{attendee_name} ({reason})."
        ),
        "company_context": f"{company}: details unavailable.",
        "recent_news": "No recent news",
        "conversation_starters": [
            f"Ask {attendee_name} about their current priorities at {company}.",
            f"Ask what a typical week looks like at {company}.",
            "Ask what prompted this meeting.",
        ],
        "my_angle": "Listen first, then identify one concrete way to help.",
    }


def generate_brief(
    attendee_name: str,
    company: str,
    role_hint: str,
    research_text: str,
    tone: str = "Professional",
) -> dict[str, Any]:
    """Generate a structured meeting brief via Gemini, always returning a dict.

    Args:
        attendee_name: Attendee's full name.
        company: Attendee's company.
        role_hint: Optional role hint ("" if unknown).
        research_text: Raw research snippets; empty input triggers the
            limited-research notice.
        tone: Desired writing tone (default "Professional").

    Returns:
        dict[str, Any]: A brief containing every key in :data:`BRIEF_KEYS`.

    Raises:
        RuntimeError: If no Gemini API key is configured — a setup error the UI
            surfaces so the user can fix their ``.env``.
    """
    if not config.is_gemini_configured():
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Add it to your .env file "
            "(free key at https://aistudio.google.com/app/apikey)."
        )

    limited_research = not research_text.strip()
    prompt = _build_prompt(attendee_name, company, role_hint, research_text, tone)

    try:
        genai.configure(api_key=config.GEMINI_API_KEY)
        model = genai.GenerativeModel(config.GEMINI_MODEL)
        response = model.generate_content(
            prompt,
            generation_config={"response_mime_type": "application/json"},
        )
        raw = json.loads(response.text)
        if not isinstance(raw, dict):
            raise ValueError("model returned a non-object JSON value")
    except (json.JSONDecodeError, ValueError) as exc:
        return _fallback_brief(attendee_name, company, f"invalid JSON: {exc}")
    except Exception as exc:  # noqa: BLE001 - network/API failure -> degrade gracefully
        return _fallback_brief(attendee_name, company, f"API error: {exc}")

    return _coerce_brief(raw, limited_research)
