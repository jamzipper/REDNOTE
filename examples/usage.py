"""Example usage of the REDNOTE client.

Before running, export your session cookie:

    export REDNOTE_WEB_SESSION='<your-web_session-cookie>'

Steps to get the cookie:
  1. Open https://www.xiaohongshu.com in Chrome / Firefox.
  2. Log in to your account.
  3. Open DevTools (F12) → Application → Cookies → www.xiaohongshu.com.
  4. Copy the value of the 'web_session' cookie.
"""

import os
import sys

# Allow running from the repo root without installing the package.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from rednote import REDNOTEClient, REDNOTEAPIError


def print_note(note, index: int | None = None) -> None:
    prefix = f"[{index}] " if index is not None else ""
    print(f"{prefix}{note.title or '(no title)'}")
    print(f"    Author : {note.author.nickname} ({note.author.user_id})")
    print(f"    Likes  : {note.stats.likes}  |  Collects: {note.stats.collects}")
    print(f"    Tags   : {', '.join(note.tags) or '-'}")
    print(f"    URL    : {note.url}")
    print()


def example_search(client: REDNOTEClient) -> None:
    print("=" * 60)
    print("SEARCH: 'travel'")
    print("=" * 60)
    result = client.search_notes("travel", page=1, page_size=5)
    for i, note in enumerate(result.notes, 1):
        print_note(note, i)
    print(f"Has more pages: {result.has_more}\n")


def example_iter_search(client: REDNOTEClient) -> None:
    print("=" * 60)
    print("ITER SEARCH: 'food recipe' (up to 2 pages)")
    print("=" * 60)
    for i, note in enumerate(client.iter_search("food recipe", max_pages=2), 1):
        print_note(note, i)
        if i >= 10:         # cap output for readability
            print("  ... (truncated)")
            break


def example_note_detail(client: REDNOTEClient, note_id: str) -> None:
    print("=" * 60)
    print(f"NOTE DETAIL: {note_id}")
    print("=" * 60)
    note = client.get_note(note_id)
    print_note(note)
    print(f"Description:\n{note.description}\n")


def example_user_notes(client: REDNOTEClient, user_id: str) -> None:
    print("=" * 60)
    print(f"USER NOTES: {user_id}")
    print("=" * 60)
    notes, next_cursor = client.get_user_notes(user_id)
    for i, note in enumerate(notes[:5], 1):
        print_note(note, i)
    print(f"Next cursor: {next_cursor or '(end of list)'}\n")


def example_homefeed(client: REDNOTEClient) -> None:
    print("=" * 60)
    print("HOME FEED (personalised)")
    print("=" * 60)
    notes = client.get_homefeed(page_size=5)
    for i, note in enumerate(notes, 1):
        print_note(note, i)


def main() -> None:
    client = REDNOTEClient(request_delay=1.5)

    try:
        # --- 1. Search notes by keyword ---
        example_search(client)

        # --- 2. Iterate search across pages ---
        example_iter_search(client)

        # --- 3. Fetch single note detail ---
        # Replace with a real note ID, e.g. from a search result.
        # example_note_detail(client, "6627e3a2000000001e03b8a5")

        # --- 4. User's posted notes ---
        # Replace with a real user ID visible in a profile URL.
        # example_user_notes(client, "5b8f7e0b11be1050b8278f0c")

        # --- 5. Personalised home feed ---
        example_homefeed(client)

    except REDNOTEAPIError as exc:
        print(f"API error: {exc}")
        sys.exit(1)
    except EnvironmentError as exc:
        print(exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
