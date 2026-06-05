"""Manual smoke test: authenticate and print the next 5 calendar events.

Run from the meeting-prep-agent/ directory:

    python test_calendar.py

On first run this opens a browser for Google OAuth consent and writes
``token.json``. Requires ``credentials.json`` (a Desktop-app OAuth client) in
this directory. See the setup notes for details.
"""
from __future__ import annotations

from src.calendar_fetcher import get_upcoming_events
from src.google_auth import get_calendar_service


def main() -> None:
    """Authenticate, fetch upcoming events, and print the first five."""
    print("Authenticating with Google Calendar (a browser may open)...")
    service = get_calendar_service()
    print("Authenticated. Fetching upcoming events...\n")

    events = get_upcoming_events(service, days=7)
    if not events:
        print("No upcoming events found in the next 7 days.")
        return

    print(f"Found {len(events)} event(s) in the next 7 days. Showing up to 5:\n")
    for i, event in enumerate(events[:5], start=1):
        attendees = ", ".join(event["attendee_emails"]) or "(none)"
        print(f"{i}. {event['summary']}")
        print(f"   When:      {event['start_time']}")
        print(f"   Organizer: {event['organizer'] or '(unknown)'}")
        print(f"   Attendees: {attendees}")
        print()


if __name__ == "__main__":
    main()
