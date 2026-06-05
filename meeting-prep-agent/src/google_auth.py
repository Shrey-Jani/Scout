"""Google OAuth (desktop-app flow) for read-only Google Calendar access.

The module is intentionally layered so each concern can be swapped or mocked:

    AuthConfig             -- immutable settings (paths, scopes, port)
    TokenPayload           -- storage-agnostic snapshot of a credential
    TokenRepository        -- persistence interface (JsonTokenRepository impl)
    OAuthClient            -- consent-flow interface (DesktopOAuthClient impl)
    CredentialManager      -- state machine that guarantees valid credentials
    CalendarServiceFactory -- builds the Calendar API service from credentials

:func:`get_calendar_service` is the public entry point used by the app and test
harness; it wires the default implementations together.
"""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum, auto
from pathlib import Path
from typing import NamedTuple, Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import Resource, build

from . import config


@dataclass(frozen=True)
class AuthConfig:
    """Immutable configuration for the Google OAuth flow."""

    credentials_file: Path
    token_file: Path
    scopes: tuple[str, ...] = ("https://www.googleapis.com/auth/calendar.readonly",)
    port: int = 0


class AuthState(Enum):
    """Lifecycle states for a set of credentials."""

    VALID = auto()
    EXPIRED = auto()
    MISSING = auto()
    INVALID = auto()


class TokenPayload(NamedTuple):
    """Storage-agnostic snapshot of a credential (decouples disk from google-auth)."""

    token: str
    refresh_token: Optional[str]
    token_uri: str
    client_id: str
    client_secret: str
    scopes: list[str]
    expiry: Optional[str]


class TokenRepository(ABC):
    """Persistence interface for credential payloads (easily mocked in tests)."""

    @abstractmethod
    def load(self) -> Optional[TokenPayload]:
        """Return the stored payload, or ``None`` if nothing is persisted."""

    @abstractmethod
    def save(self, payload: TokenPayload) -> None:
        """Persist the given payload."""

    @abstractmethod
    def exists(self) -> bool:
        """Return ``True`` if a payload is currently stored."""


class OAuthClient(ABC):
    """Interface for the interactive consent-flow mechanism."""

    @abstractmethod
    def run_consent_flow(self, auth_config: AuthConfig) -> Credentials:
        """Run interactive consent and return fresh credentials."""


class JsonTokenRepository(TokenRepository):
    """Stores a :class:`TokenPayload` as JSON (compatible with google-auth's keys)."""

    def __init__(self, token_file: Path) -> None:
        self._path = token_file

    def load(self) -> Optional[TokenPayload]:
        """Read and parse the token file, or return ``None`` if it is absent."""
        if not self._path.exists():
            return None
        data = json.loads(self._path.read_text())
        return TokenPayload(
            token=data.get("token", ""),
            refresh_token=data.get("refresh_token"),
            token_uri=data.get("token_uri", "https://oauth2.googleapis.com/token"),
            client_id=data.get("client_id", ""),
            client_secret=data.get("client_secret", ""),
            scopes=data.get("scopes", []),
            expiry=data.get("expiry"),
        )

    def save(self, payload: TokenPayload) -> None:
        """Write the payload to disk as indented JSON."""
        self._path.write_text(
            json.dumps(
                {
                    "token": payload.token,
                    "refresh_token": payload.refresh_token,
                    "token_uri": payload.token_uri,
                    "client_id": payload.client_id,
                    "client_secret": payload.client_secret,
                    "scopes": payload.scopes,
                    "expiry": payload.expiry,
                },
                indent=2,
            )
        )

    def exists(self) -> bool:
        """Return ``True`` if the token file is present."""
        return self._path.exists()


class DesktopOAuthClient(OAuthClient):
    """Desktop-app consent flow using a transient local redirect server."""

    def run_consent_flow(self, auth_config: AuthConfig) -> Credentials:
        """Open the browser consent flow and return the resulting credentials.

        Raises:
            FileNotFoundError: If the OAuth client secrets file is missing.
        """
        if not auth_config.credentials_file.exists():
            raise FileNotFoundError(
                f"Missing OAuth client secrets at '{auth_config.credentials_file}'. "
                "In Google Cloud Console create an OAuth client ID of type "
                "'Desktop app', download the JSON, and save it as 'credentials.json' "
                "in the project root."
            )
        flow = InstalledAppFlow.from_client_secrets_file(
            str(auth_config.credentials_file), list(auth_config.scopes)
        )
        return flow.run_local_server(port=auth_config.port)


class CredentialManager:
    """Resolves valid credentials via an explicit state machine.

    Transitions:
        VALID   -> return as-is
        EXPIRED -> refresh -> save -> return
        MISSING -> consent -> save -> return
        INVALID -> consent -> save -> return
    """

    def __init__(
        self,
        auth_config: AuthConfig,
        repository: TokenRepository,
        oauth_client: OAuthClient,
    ) -> None:
        self._config = auth_config
        self._repository = repository
        self._oauth_client = oauth_client

    @staticmethod
    def _parse_expiry(value: str) -> datetime:
        """Parse a stored ISO expiry into the naive-UTC datetime google-auth wants.

        google-auth compares ``expiry`` against a naive UTC ``utcnow()``; handing
        it a timezone-aware datetime raises a TypeError, so we normalize here.
        """
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
        return parsed

    def _deserialize(self, payload: TokenPayload) -> Credentials:
        """Reconstruct google-auth :class:`Credentials` from a stored payload."""
        creds = Credentials(
            token=payload.token or None,
            refresh_token=payload.refresh_token,
            token_uri=payload.token_uri,
            client_id=payload.client_id,
            client_secret=payload.client_secret,
            scopes=payload.scopes,
        )
        if payload.expiry:
            creds.expiry = self._parse_expiry(payload.expiry)
        return creds

    def _serialize(self, creds: Credentials) -> TokenPayload:
        """Convert :class:`Credentials` into a storage-agnostic payload."""
        return TokenPayload(
            token=creds.token or "",
            refresh_token=creds.refresh_token,
            token_uri=creds.token_uri,
            client_id=creds.client_id,
            client_secret=creds.client_secret,
            scopes=list(creds.scopes) if creds.scopes else [],
            expiry=creds.expiry.isoformat() if creds.expiry else None,
        )

    def _resolve_state(self, creds: Optional[Credentials]) -> AuthState:
        """Classify the given credentials into an :class:`AuthState`."""
        if creds is None:
            return AuthState.MISSING
        if creds.valid:
            return AuthState.VALID
        if creds.expired and creds.refresh_token:
            return AuthState.EXPIRED
        return AuthState.INVALID

    def get_credentials(self) -> Credentials:
        """Return valid credentials, refreshing or running consent as needed."""
        payload = self._repository.load()
        creds = self._deserialize(payload) if payload else None
        state = self._resolve_state(creds)

        if state is AuthState.VALID:
            return creds

        if state is AuthState.EXPIRED:
            creds.refresh(Request())
            self._repository.save(self._serialize(creds))
            return creds

        # MISSING or INVALID -> interactive consent, then persist.
        creds = self._oauth_client.run_consent_flow(self._config)
        self._repository.save(self._serialize(creds))
        return creds

    def is_authenticated(self) -> bool:
        """Return ``True`` if a token is already persisted (may still need refresh)."""
        return self._repository.exists()


class CalendarServiceFactory:
    """Builds an authorized Google Calendar API service from a CredentialManager."""

    def __init__(self, credential_manager: CredentialManager) -> None:
        self._manager = credential_manager

    def create(self) -> Resource:
        """Return a ready-to-use Calendar API (v3) service object."""
        creds = self._manager.get_credentials()
        return build("calendar", "v3", credentials=creds, cache_discovery=False)


def _build_default_manager(
    credentials_file: Optional[Path] = None,
    token_file: Optional[Path] = None,
) -> CredentialManager:
    """Wire the default implementations together (the single composition root)."""
    auth_config = AuthConfig(
        credentials_file=credentials_file or config.CREDENTIALS_FILE,
        token_file=token_file or config.TOKEN_FILE,
        scopes=tuple(config.SCOPES),
    )
    repository = JsonTokenRepository(auth_config.token_file)
    oauth_client = DesktopOAuthClient()
    return CredentialManager(auth_config, repository, oauth_client)


def get_calendar_service() -> Resource:
    """Build and return an authorized Google Calendar API (v3) service object.

    The public entry point used by the app and the test harness. Runs the consent
    flow only when no valid or refreshable token exists.

    Returns:
        Resource: A ready-to-use Calendar API client.

    Raises:
        FileNotFoundError: If consent is required but 'credentials.json' is absent.
    """
    return CalendarServiceFactory(_build_default_manager()).create()


def is_authenticated() -> bool:
    """Return ``True`` if a cached token already exists on disk."""
    return _build_default_manager().is_authenticated()


def create_default_calendar_service(
    credentials_file: Optional[Path] = None,
    token_file: Optional[Path] = None,
) -> Resource:
    """Explicit-wiring entry point; :func:`get_calendar_service` is preferred."""
    return CalendarServiceFactory(
        _build_default_manager(credentials_file, token_file)
    ).create()


if __name__ == "__main__":
    service = get_calendar_service()
    upcoming = service.events().list(calendarId="primary", maxResults=10).execute()
    print(f"Found {len(upcoming.get('items', []))} events")
