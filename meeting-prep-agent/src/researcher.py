"""Research an attendee and their company via DuckDuckGo web search."""
from __future__ import annotations

import time
from typing import Any

from duckduckgo_search import DDGS
from duckduckgo_search.exceptions import DuckDuckGoSearchException

from . import config

# Pause between consecutive searches to respect DuckDuckGo's rate limit.
SEARCH_DELAY_SECONDS: float = 1.0
# How many times to retry a single search before giving up on it.
MAX_RETRIES: int = 2
# How long to wait after a failed attempt before retrying.
RETRY_BACKOFF_SECONDS: float = 1.0


def _build_queries(name: str, company: str) -> list[str]:
    """Build the three search queries for an attendee.

    Args:
        name: Attendee's full name.
        company: Attendee's company (may be "Unknown").

    Returns:
        list[str]: Ordered queries — LinkedIn, recent news, company "about".
    """
    return [
        f"{name} {company} LinkedIn",
        f"{company} news past month",
        f"{company} about",
    ]


def _search_once(query: str) -> list[str]:
    """Run one DuckDuckGo text search, retrying on transient API errors.

    Retries up to ``MAX_RETRIES`` times on :class:`DuckDuckGoSearchException`
    (which covers rate limits and timeouts), sleeping between attempts. Returns
    an empty list if every attempt fails, so research can degrade gracefully
    instead of raising.

    Args:
        query: The search query string.

    Returns:
        list[str]: Snippet texts (the "body" of each hit); empty on failure.
    """
    for attempt in range(MAX_RETRIES + 1):
        try:
            results: list[dict[str, Any]] = DDGS().text(
                query, max_results=config.MAX_SEARCH_RESULTS
            )
            return [hit["body"] for hit in results if hit.get("body")]
        except DuckDuckGoSearchException:
            if attempt == MAX_RETRIES:
                return []  # out of retries — let the caller continue without this query
            time.sleep(RETRY_BACKOFF_SECONDS)
    return []  # unreachable, but keeps the type checker and future readers happy


def research_attendee(name: str, company: str) -> str:
    """Gather public web context on an attendee and their company.

    Runs three searches, pausing ``SEARCH_DELAY_SECONDS`` between calls to
    respect rate limits, and concatenates the resulting snippets.

    Args:
        name: Attendee's full name.
        company: Attendee's company (may be "Unknown").

    Returns:
        str: Newline-separated snippets, or "" if nothing was found. An empty
        string signals downstream code to flag "Limited research available."
    """
    snippets: list[str] = []

    for index, query in enumerate(_build_queries(name, company)):
        if index > 0:
            time.sleep(SEARCH_DELAY_SECONDS)  # delay *between* calls, not before the first
        snippets.extend(_search_once(query))

    return "\n".join(snippets)