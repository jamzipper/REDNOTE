"""Main REDNOTE (Xiaohongshu) client for accessing notes."""

from __future__ import annotations

import json
import time
from typing import Iterator, Optional

import requests

from .auth import default_headers, load_session_from_env
from .models import Note, NoteAuthor, NoteStats, SearchResult, UserProfile

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

BASE_API = "https://edith.xiaohongshu.com"
BASE_WEB = "https://www.xiaohongshu.com"

_ENDPOINTS = {
    "search_notes":  "/api/sns/web/v1/search/notes",
    "note_detail":   "/api/sns/web/v2/note/detail",
    "homefeed":      "/api/sns/web/v1/homefeed",
    "user_notes":    "/api/sns/web/v1/user_posted",
    "user_profile":  "/api/sns/web/v1/user/otherinfo",
}


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------

class REDNOTEClient:
    """HTTP client for the REDNOTE (Xiaohongshu) web API.

    Parameters
    ----------
    web_session:
        Value of the ``web_session`` cookie from a logged-in browser session.
        If *None*, the value is read from the ``REDNOTE_WEB_SESSION``
        environment variable.
    request_delay:
        Seconds to sleep between consecutive API calls to avoid rate limiting.
    """

    def __init__(
        self,
        web_session: Optional[str] = None,
        request_delay: float = 1.0,
    ) -> None:
        self._session_cookie = web_session or load_session_from_env()
        self._delay = request_delay
        self._http = requests.Session()
        self._last_call: float = 0.0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def search_notes(
        self,
        keyword: str,
        *,
        page: int = 1,
        page_size: int = 20,
        sort: str = "general",    # "general" | "time_descending" | "popularity_descending"
        note_type: int = 0,       # 0 = all, 1 = video, 2 = image
    ) -> SearchResult:
        """Search notes by keyword.

        Parameters
        ----------
        keyword:    Search query string.
        page:       Page number (1-based).
        page_size:  Results per page (max 20 for the REDNOTE API).
        sort:       Sorting strategy.
        note_type:  Filter by note type (0 = all, 1 = video, 2 = image).

        Returns
        -------
        :class:`SearchResult` with a list of :class:`Note` objects.
        """
        path = _ENDPOINTS["search_notes"]
        payload = {
            "keyword": keyword,
            "page": page,
            "page_size": page_size,
            "search_id": self._new_search_id(),
            "sort": sort,
            "note_type": note_type,
        }
        data = self._post(path, payload)
        items = data.get("data", {}).get("items", [])
        notes = [Note.from_api_item(item) for item in items if item.get("id")]
        return SearchResult(
            notes=notes,
            cursor_score=data.get("data", {}).get("cursor_score", ""),
            has_more=bool(data.get("data", {}).get("has_more", False)),
        )

    def iter_search(
        self,
        keyword: str,
        *,
        max_pages: int = 5,
        **kwargs,
    ) -> Iterator[Note]:
        """Iterate over search results across multiple pages.

        Yields individual :class:`Note` objects, fetching the next page
        automatically until *max_pages* is reached or no more results exist.
        """
        for page in range(1, max_pages + 1):
            result = self.search_notes(keyword, page=page, **kwargs)
            yield from result.notes
            if not result.has_more:
                break

    def get_note(self, note_id: str) -> Note:
        """Fetch the full detail of a single note by its ID.

        Parameters
        ----------
        note_id:
            The note identifier (last segment of the note URL, e.g.
            ``https://www.xiaohongshu.com/explore/<note_id>``).
        """
        path = _ENDPOINTS["note_detail"]
        payload = {"note_id": note_id, "xsec_source": "pc_search", "xsec_token": ""}
        data = self._post(path, payload)
        item = data.get("data", {})
        return Note.from_api_item(item)

    def get_user_notes(
        self,
        user_id: str,
        *,
        cursor: str = "",
        page_size: int = 30,
    ) -> tuple[list[Note], str]:
        """Fetch the public notes posted by a user.

        Parameters
        ----------
        user_id:    REDNOTE user ID (visible in the profile URL).
        cursor:     Pagination cursor from a previous call (empty for first page).
        page_size:  Number of notes to return per call.

        Returns
        -------
        ``(notes, next_cursor)`` — pass *next_cursor* back to get the next page.
        An empty *next_cursor* means there are no more pages.
        """
        path = _ENDPOINTS["user_notes"]
        payload = {
            "user_id": user_id,
            "cursor": cursor,
            "num": page_size,
            "image_formats": ["jpg", "webp", "avif"],
        }
        data = self._post(path, payload)
        body = data.get("data", {})
        notes = [
            Note.from_api_item(item)
            for item in body.get("notes", [])
            if item.get("note_id")
        ]
        next_cursor = body.get("cursor", "")
        return notes, next_cursor

    def iter_user_notes(self, user_id: str, *, max_pages: int = 10) -> Iterator[Note]:
        """Iterate over all public notes of a user (up to *max_pages* pages)."""
        cursor = ""
        for _ in range(max_pages):
            notes, cursor = self.get_user_notes(user_id, cursor=cursor)
            yield from notes
            if not cursor:
                break

    def get_homefeed(self, *, page_size: int = 20) -> list[Note]:
        """Return notes from the authenticated user's personalised home feed."""
        path = _ENDPOINTS["homefeed"]
        payload = {
            "category": "homefeed_recommend",
            "num": page_size,
            "cursor_score": "",
            "need_filter_image": False,
        }
        data = self._post(path, payload)
        items = data.get("data", {}).get("items", [])
        return [Note.from_api_item(item) for item in items if item.get("id")]

    def get_user_profile(self, user_id: str) -> UserProfile:
        """Fetch basic profile information for a user."""
        path = _ENDPOINTS["user_profile"]
        payload = {"target_user_id": user_id}
        data = self._post(path, payload)
        info = data.get("data", {}).get("basic_info", {})
        interactions = data.get("data", {}).get("interactions", [])

        def _stat(name: str) -> int:
            for item in interactions:
                if item.get("type") == name:
                    return int(item.get("count", 0))
            return 0

        return UserProfile(
            user_id=user_id,
            nickname=info.get("nickname", ""),
            avatar=info.get("imageb", info.get("images", "")),
            description=info.get("desc", ""),
            followers=_stat("fans"),
            following=_stat("follows"),
            notes_count=_stat("notes"),
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _post(self, path: str, payload: dict) -> dict:
        """Send a signed POST request and return the parsed JSON body."""
        self._throttle()
        url = BASE_API + path
        body = json.dumps(payload, ensure_ascii=False)
        headers = default_headers(self._session_cookie, path=path, payload=body)
        response = self._http.post(url, data=body, headers=headers, timeout=15)
        response.raise_for_status()
        result = response.json()
        if result.get("success") is False:
            code = result.get("code", "unknown")
            msg = result.get("msg", "API error")
            raise REDNOTEAPIError(f"[{code}] {msg}", code=code, response=result)
        return result

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_call
        if elapsed < self._delay:
            time.sleep(self._delay - elapsed)
        self._last_call = time.monotonic()

    @staticmethod
    def _new_search_id() -> str:
        """Generate a pseudo-random search session ID."""
        import random
        return "".join(random.choices("0123456789abcdef", k=16))


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class REDNOTEError(Exception):
    """Base exception for this library."""


class REDNOTEAPIError(REDNOTEError):
    """Raised when the REDNOTE API returns a non-success response."""

    def __init__(self, message: str, *, code=None, response: dict | None = None):
        super().__init__(message)
        self.code = code
        self.response = response
