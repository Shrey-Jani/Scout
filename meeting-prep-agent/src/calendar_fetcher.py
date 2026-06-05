"""Fetch upcoming events from the user's primary Google Calendar."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from googleapiclient.discovery import Resource

from . import config


def get_upcoming_events(
    service: Resource, days: int = config.CALENDAR_DAYS_AHEAD
) -> list[dict[str, Any]]:
    """Return normalized events from the primary calendar for the next ``days``.

    Args:
        service: An authorized Calendar API service object, as returned by
            :func:`src.google_auth.get_calendar_service`.
        days: Number of days ahead to look. Defaults to
            :data:`src.config.CALENDAR_DAYS_AHEAD`.

    Returns:
        list[dict[str, Any]]: One dict per event with keys ``summary``,
        ``start_time``, ``attendee_emails``, ``description`` and ``organizer``.
        Events are ordered by start time; the list is empty if none are found.

    Raises:
        googleapiclient.errors.HttpError: If the Calendar API request fails. The
            caller (e.g. the Streamlit app) is responsible for surfacing this.
    """
    now = datetime.now(timezone.utc)
    time_min = now.isoformat()
    time_max = (now + timedelta(days=days)).isoformat()

    events_result = (
        service.events()
        .list(
            calendarId="primary",
            timeMin=time_min,
            timeMax=time_max,
            singleEvents=True,
            orderBy="startTime",
            maxResults=50,
        )
        .execute()
    )

    events: list[dict[str, Any]] = []
    for item in events_result.get("items", []):
        start = item.get("start", {})
        # Timed events use "dateTime"; all-day events use "date".
        start_time = start.get("dateTime", start.get("date", ""))

        attendees = item.get("attendees") or []
        attendee_emails = [a["email"] for a in attendees if a.get("email")]

        events.append(
            {
                "summary": item.get("summary", "(No title)"),
                "start_time": start_time,
                "attendee_emails": attendee_emails,
                "description": item.get("description", ""),
                "organizer": item.get("organizer", {}).get("email", ""),
            }
        )

    return events

def _normalize_event(raw_event: dict[str, Any]) -> dict[str, Any]:
    """Reduce one raw Google event to the five fields the app uses.

    Pure function (no I/O), so it can be unit-tested with a hand-written dict.

    Args:
        raw_event: A single item from the Calendar API ``events().list`` response.

    Returns:
        dict[str, Any]: Keys ``summary``, ``start_time``, ``attendee_emails``,
        ``description`` and ``organizer``.
    """
    start = raw_event.get("start", {})
    attendees = raw_event.get("attendees") or []
    return {
        "summary": raw_event.get("summary", "(No title)"),
        "start_time": start.get("dateTime", start.get("date", "")),
        "attendee_emails": [a["email"] for a in attendees if a.get("email")],
        "description": raw_event.get("description", ""),
        "organizer": raw_event.get("organizer", {}).get("email", ""),
    }