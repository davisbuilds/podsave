from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest

from podsave.search import ranker
from podsave.search.callout import Callout
from podsave.search.index import Note
from podsave.search.matcher import Match


def _note(processed: datetime) -> Note:
    return Note(
        path=Path("/tmp/x.md"),
        title="T",
        channel="Ch",
        video_id="Z0123456789",
        url="https://x",
        published=date(2026, 1, 1),
        processed=processed,
        callouts=[],
    )


def _match(text: str, score: int) -> tuple[Match, Note]:
    callout = Callout(kind="insight", rank=1, text=text)
    note = _note(datetime(2026, 1, 1))
    return Match(callout=callout, score=score, matched_terms=["x"]), note


def test_rank_more_matches_first() -> None:
    a = _match("low", 1)
    b = _match("high", 5)
    ranked = ranker.rank([a, b])
    assert [m.callout.text for m, _ in ranked] == ["high", "low"]


def test_rank_recency_breaks_ties() -> None:
    older_note = _note(datetime(2024, 1, 1))
    newer_note = _note(datetime(2026, 1, 1))
    older = (
        Match(
            callout=Callout(kind="insight", rank=1, text="older"),
            score=3,
            matched_terms=["x"],
        ),
        older_note,
    )
    newer = (
        Match(
            callout=Callout(kind="insight", rank=1, text="newer"),
            score=3,
            matched_terms=["x"],
        ),
        newer_note,
    )
    ranked = ranker.rank([older, newer])
    assert [m.callout.text for m, _ in ranked] == ["newer", "older"]


def test_rank_truncates_to_limit() -> None:
    matches = [_match(f"m{i}", 1) for i in range(10)]
    ranked = ranker.rank(matches, limit=3)
    assert len(ranked) == 3


def test_rank_limit_zero_returns_all() -> None:
    matches = [_match(f"m{i}", 1) for i in range(7)]
    ranked = ranker.rank(matches, limit=0)
    assert len(ranked) == 7


def test_rank_keeps_repeats_within_the_winning_note() -> None:
    match, note = _match("agency", 1)
    earlier = note.model_copy(
        update={"path": Path("earlier.md"), "processed": datetime(2025, 1, 1)}
    )
    second = match.model_copy(update={"callout": match.callout.model_copy(update={"rank": 2})})

    ranked = ranker.rank([(match, earlier), (match, note), (second, note)])

    assert ranked == [(match, note), (second, note)]


@pytest.mark.parametrize(
    "difference",
    [{"kind": "quote"}, {"text": "Agency"}, {"context": "On planning"}, {"speaker": "Host"}],
)
def test_rank_keeps_callouts_with_different_content(difference: dict[str, str]) -> None:
    match, note = _match("agency", 1)
    variant = match.model_copy(update={"callout": match.callout.model_copy(update=difference)})
    other = note.model_copy(update={"path": Path("other.md")})
    pairs = [(match, note), (variant, other)]

    assert ranker.rank(pairs) == pairs


@pytest.mark.parametrize("video_id", ["", "unknown"])
def test_rank_keeps_repeats_from_notes_without_a_video_id(video_id: str) -> None:
    match, note = _match("agency", 1)
    note = note.model_copy(update={"video_id": video_id})
    other = note.model_copy(update={"path": Path("other.md")})
    pairs = [(match, note), (match, other)]

    assert ranker.rank(pairs) == pairs
