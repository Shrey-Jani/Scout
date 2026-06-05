"""Streamlit UI for the Meeting Prep Agent.

Run from the project root:  streamlit run app.py
"""
from __future__ import annotations

from typing import Any

import streamlit as st

from src import config
from src.attendee_extractor import extract_attendees
from src.brief_generator import generate_brief
from src.calendar_fetcher import get_upcoming_events
from src.google_auth import get_calendar_service
from src.pdf_generator import create_brief_pdf
from src.researcher import research_attendee

BRIEF_TONES: tuple[str, ...] = ("Professional", "Friendly", "Concise")


def _init_session_state() -> None:
    """Seed the session_state keys this app relies on (idempotent)."""
    st.session_state.setdefault("service", None)
    st.session_state.setdefault("events", [])
    st.session_state.setdefault("briefs", {})  # cache: cache_key -> brief dict


def _connect_calendar(days_ahead: int) -> None:
    """Authenticate, fetch events, and store them in session_state.

    Args:
        days_ahead: How many days of upcoming events to fetch.
    """
    try:
        service = get_calendar_service()
        st.session_state.service = service
        st.session_state.events = get_upcoming_events(service, days=days_ahead)
        st.session_state.briefs = {}  # clear stale cache on reconnect
    except FileNotFoundError as exc:
        st.session_state.service = None
        st.error(str(exc))
    except Exception as exc:  # noqa: BLE001 - surface any auth/API failure to the user
        st.session_state.service = None
        st.error(f"Could not connect to Google Calendar: {exc}")


def _render_sidebar() -> str:
    """Render sidebar controls (settings + connect button).

    Returns:
        str: The chosen brief tone.
    """
    with st.sidebar:
        st.header("Settings")
        days_ahead = st.slider("Days ahead", 1, 30, config.CALENDAR_DAYS_AHEAD)
        tone = st.selectbox("Brief tone", BRIEF_TONES)
        st.divider()
        if st.button(
            "Connect Google Calendar", type="primary", use_container_width=True
        ):
            with st.spinner("Authenticating (a browser window may open)..."):
                _connect_calendar(days_ahead)
        if st.session_state.service is not None:
            st.success("Calendar connected")
    return tone


def _event_label(event: dict[str, Any]) -> str:
    """Format an event for the selectbox, e.g. '2026-06-10 14:00  -  Intro call'."""
    when = event.get("start_time", "")[:16].replace("T", " ")
    return f"{when}  -  {event.get('summary', '(No title)')}"


def _cache_key(event: dict[str, Any], email: str) -> str:
    """Build a stable cache key for one (event, attendee) pair."""
    return f"{event.get('summary', '')}|{event.get('start_time', '')}|{email}"


def _ensure_briefs(
    event: dict[str, Any], attendees: list[dict[str, str]], tone: str
) -> list[tuple[dict[str, str], dict[str, Any]]]:
    """Return (attendee, brief) pairs, generating only the ones not yet cached.

    The agent pipeline (research -> Gemini) runs inside an ``st.status`` block,
    and only for attendees missing from the cache — so re-selecting an event or
    clicking a download button never re-runs the expensive work.

    Args:
        event: The selected event.
        attendees: Extracted attendees for that event.
        tone: Desired brief tone.

    Returns:
        list[tuple[dict, dict]]: One (attendee, brief) pair per attendee, or an
        empty list if generation failed (e.g. missing API key).
    """
    pending = [
        a
        for a in attendees
        if _cache_key(event, a["email"]) not in st.session_state.briefs
    ]
    if pending:
        with st.status("Running agent pipeline...", expanded=True) as status:
            st.write(f"Found {len(attendees)} attendee(s) to brief.")
            try:
                for attendee in pending:
                    st.write(
                        f"Researching {attendee['name']} ({attendee['company']})..."
                    )
                    research_text = research_attendee(
                        attendee["name"], attendee["company"]
                    )
                    st.write(f"Writing brief for {attendee['name']}...")
                    brief = generate_brief(
                        attendee["name"], attendee["company"], "", research_text, tone
                    )
                    st.session_state.briefs[
                        _cache_key(event, attendee["email"])
                    ] = brief
                status.update(label="Brief ready", state="complete")
            except RuntimeError as exc:  # e.g. GEMINI_API_KEY missing
                status.update(label="Setup needed", state="error")
                st.error(str(exc))
                return []
            except Exception as exc:  # noqa: BLE001 - never show a raw traceback
                status.update(label="Pipeline error", state="error")
                st.error(f"Could not generate brief: {exc}")
                return []
    return [
        (a, st.session_state.briefs[_cache_key(event, a["email"])])
        for a in attendees
        if _cache_key(event, a["email"]) in st.session_state.briefs
    ]


def _render_brief_card(
    event: dict[str, Any], attendee: dict[str, str], brief: dict[str, Any]
) -> None:
    """Render one attendee's brief as a card with a PDF download button."""
    with st.container(border=True):
        st.subheader(f"{attendee['name']} - {attendee['company']}")
        st.markdown(f"**Background**\n\n{brief['attendee_summary']}")
        st.markdown(f"**Company context**\n\n{brief['company_context']}")
        st.markdown(f"**Recent news**\n\n{brief['recent_news']}")
        st.markdown("**Conversation starters**")
        for starter in brief["conversation_starters"]:
            st.markdown(f"- {starter}")
        st.markdown(f"**My angle**\n\n{brief['my_angle']}")

        pdf_bytes = create_brief_pdf(
            brief, event.get("summary", ""), event.get("start_time", "")
        )
        safe_name = attendee["name"].replace(" ", "_") or "attendee"
        st.download_button(
            "Download PDF brief",
            data=pdf_bytes,
            file_name=f"brief_{safe_name}.pdf",
            mime="application/pdf",
            key=f"dl_{_cache_key(event, attendee['email'])}",
        )


def _render_instructions() -> None:
    """Show getting-started instructions when not yet connected."""
    st.info("Connect your Google Calendar from the sidebar to begin.")
    st.markdown(
        "**Setup checklist**\n"
        "1. Place `credentials.json` (Google Cloud OAuth desktop client) in the project root.\n"
        "2. Add your `GEMINI_API_KEY` to `.env`.\n"
        "3. Click **Connect Google Calendar** in the sidebar."
    )


def main() -> None:
    """Application entrypoint: wire sidebar, event selection, and the pipeline."""
    st.set_page_config(page_title="Meeting Prep Agent", layout="centered")
    _init_session_state()
    st.title("Meeting Prep Agent")

    tone = _render_sidebar()

    if st.session_state.service is None:
        _render_instructions()
        return

    events: list[dict[str, Any]] = st.session_state.events
    if not events:
        st.warning("No upcoming events found in the selected window.")
        return

    indices = list(range(len(events)))
    selected = st.selectbox(
        "Choose a meeting",
        indices,
        format_func=lambda i: _event_label(events[i]),
        key="selected_event_index",
    )
    event = events[selected]

    attendees = extract_attendees(event)
    if not attendees:
        st.warning("This event has no attendee emails to research.")
        return

    for attendee, brief in _ensure_briefs(event, attendees, tone):
        _render_brief_card(event, attendee, brief)


if __name__ == "__main__":
    main()
