"""Extract attendee names and companies from a calendar event."""

from __future__ import annotations

from typing import Any

GENERIC_EMAIL_DOMAINS: frozenset[str] = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "outlook.com",
        "hotmail.com",
        "live.com",
        "yahoo.com",
        "ymail.com",
        "icloud.com",
        "me.com",
        "mac.com",
        "aol.com",
        "proton.me",
        "protonmail.com",
        "msn.com",
        "gmx.com",
        "zoho.com"
    }
)

_RESOURCE_DOMAIN_MARKERS: tuple[str, ...] = (
    "resource.calendar.google.com",
    "group.calendar.google.com",
)

UNKNOWN_COMPANY: str = "Unknown"

def _name_from_email(local_part: str) -> str:
    """Turn an email local-part into a best-guess display name."""
    cleaned = local_part.replace("."," ").replace("_"," ").replace("-"," ")

    cleaned = "".join(ch if not ch.isdigit() else " " for ch in cleaned)
    words = [w for w in cleaned.split() if w]
    if not words:
        return local_part
    return " ".join(word.capitalize() for word in words)

def _company_from_domain(domain: str) -> str:
    """Guess a company name from an email domain.

    e.g. "shopify.com" -> "Shopify", "mail.acme.co.uk" -> "Acme".

    Args:
        domain: The portion of the email address after the "@".

    Returns:
        str: A title-cased company guess, or "Unknown" for personal providers.
    """
    domain = domain.lower().strip()
    if domain in GENERIC_EMAIL_DOMAINS:
        return UNKNOWN_COMPANY
    
    labels = domain.split(".")
    second_level_tlds = {"co", "com", "org", "net", "ac", "gov"}
    if len(labels) >= 3 and labels[-2] in second_level_tlds:
        company = labels[-3]
    elif len(labels) >= 2:
        company = labels[-2]
    else:
        company = labels[0]
    return company.capitalize() if company else UNKNOWN_COMPANY

def _is_resource_email(email: str) -> bool:
    """Return True if the email is a Google meeting room or resource, not a person."""
    return any(marker in email.lower() for marker in _RESOURCE_DOMAIN_MARKERS)

def extract_attendees(event: dict[str, Any]) -> list[dict[str, str]]:
    """Extract attendees as ``[{"name", "company","email"}, ...]`` from an event.
    Names are inferred from the email local-part and companies from the email
    domain. Meeting-room "resource" addresses are skipped and duplicate emails
    are removed (case-insensitive)."""

    attendees: list[dict[str, str]] = []
    seen: set[str] = set()

    for email in event.get("attendee_emails", []):
        email = (email or "").strip()
        if "@" not in email or _is_resource_email(email):
            continue

        key = email.lower()
        if key in seen:
            continue
        seen.add(key)

        local_part, _, domain = email.partition("@")
        attendees.append(
            {
                "name": _name_from_email(local_part),
                "company": _company_from_domain(domain),
                "email": email,
            }
        )
    return attendees