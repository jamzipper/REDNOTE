"""Data models for REDNOTE (Xiaohongshu) API responses."""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class NoteImage:
    url: str
    width: int = 0
    height: int = 0


@dataclass
class NoteAuthor:
    user_id: str
    nickname: str
    avatar: str = ""
    profile_url: str = ""


@dataclass
class NoteStats:
    likes: int = 0
    collects: int = 0
    comments: int = 0
    shares: int = 0


@dataclass
class Note:
    note_id: str
    title: str
    description: str
    note_type: str          # "normal" (image) or "video"
    author: NoteAuthor
    images: list[NoteImage] = field(default_factory=list)
    video_url: str = ""
    tags: list[str] = field(default_factory=list)
    stats: NoteStats = field(default_factory=NoteStats)
    created_at: str = ""
    url: str = ""

    @classmethod
    def from_api_item(cls, item: dict) -> "Note":
        """Build a Note from a raw API search/feed item dict."""
        note_card = item.get("note_card", item)

        # Author
        author_raw = note_card.get("user", {})
        author = NoteAuthor(
            user_id=author_raw.get("user_id", ""),
            nickname=author_raw.get("nickname", ""),
            avatar=author_raw.get("avatar", ""),
        )

        # Images
        images = [
            NoteImage(
                url=img.get("url", img.get("url_default", "")),
                width=img.get("width", 0),
                height=img.get("height", 0),
            )
            for img in note_card.get("image_list", [])
        ]

        # Tags / topics
        tags = [
            tag.get("name", "")
            for tag in note_card.get("tag_list", [])
            if tag.get("name")
        ]

        # Stats
        interact = note_card.get("interact_info", {})
        stats = NoteStats(
            likes=_to_int(interact.get("liked_count", 0)),
            collects=_to_int(interact.get("collected_count", 0)),
            comments=_to_int(interact.get("comment_count", 0)),
            shares=_to_int(interact.get("share_count", 0)),
        )

        note_id = item.get("id", note_card.get("note_id", ""))

        return cls(
            note_id=note_id,
            title=note_card.get("title", ""),
            description=note_card.get("desc", ""),
            note_type=note_card.get("type", "normal"),
            author=author,
            images=images,
            video_url=note_card.get("video", {}).get("url", ""),
            tags=tags,
            stats=stats,
            created_at=note_card.get("time", ""),
            url=f"https://www.xiaohongshu.com/explore/{note_id}",
        )


@dataclass
class SearchResult:
    notes: list[Note]
    cursor_score: str = ""
    has_more: bool = False


@dataclass
class UserProfile:
    user_id: str
    nickname: str
    avatar: str = ""
    description: str = ""
    followers: int = 0
    following: int = 0
    notes_count: int = 0


def _to_int(value) -> int:
    """Safely convert a possibly-string number (e.g. '1.2k') to int."""
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        value = value.strip().lower()
        if value.endswith("k"):
            return int(float(value[:-1]) * 1_000)
        if value.endswith("w"):          # Chinese 万
            return int(float(value[:-1]) * 10_000)
        try:
            return int(value)
        except ValueError:
            return 0
    return 0
