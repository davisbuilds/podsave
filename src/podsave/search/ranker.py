"""Rank matches by score and recency, collapsing exact repeats across source notes."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from podsave.search.index import Note
from podsave.search.matcher import Match
from podsave.utils.youtube import is_video_id


def rank(
    pairs: list[tuple[Match, Note]],
    *,
    limit: int | None = None,
) -> list[tuple[Match, Note]]:
    """Keep the highest-ranked note for each exact video excerpt, then apply the limit."""
    ranked = sorted(
        pairs,
        key=lambda pair: (pair[0].score, _processed_key(pair[1])),
        reverse=True,
    )
    first_note_by_excerpt: dict[tuple[str, str, str, str | None, str | None, int | None], Path] = {}
    results: list[tuple[Match, Note]] = []
    for match, note in ranked:
        if is_video_id(note.video_id):
            callout = match.callout
            excerpt = (
                note.video_id,
                callout.kind,
                callout.text,
                callout.context,
                callout.speaker,
                callout.start_ms,
            )
            if first_note_by_excerpt.setdefault(excerpt, note.path) != note.path:
                continue
        results.append((match, note))
        if limit and len(results) == limit:
            break
    return results


def _processed_key(note: Note) -> datetime:
    return note.processed or datetime.min
