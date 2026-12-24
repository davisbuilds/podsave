from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from podsave.errors import TranscriptCacheError, TranscriptNotFoundError
from podsave.models import VideoMeta
from podsave.storage import paths, transcripts


def _meta(video_id: str = "abc123") -> VideoMeta:
    return VideoMeta(
        video_id=video_id,
        url=f"https://youtu.be/{video_id}",
        title="Test Episode",
        channel="Test Channel",
        published=date(2026, 1, 1),
        duration_sec=2400,
    )


def test_has_returns_false_when_missing(podsave_home: Path) -> None:
    assert transcripts.has("abc123") is False


def test_save_then_load_round_trip(podsave_home: Path) -> None:
    raw = {"text": "hello world", "utterances": [{"speaker": "A", "text": "hi"}]}
    meta = _meta()
    transcripts.save(meta.video_id, raw, meta)

    assert transcripts.has(meta.video_id) is True
    loaded_raw, loaded_meta = transcripts.load(meta.video_id)
    assert loaded_raw == raw
    assert loaded_meta == meta


def test_load_missing_raises(podsave_home: Path) -> None:
    with pytest.raises(TranscriptNotFoundError) as ei:
        transcripts.load("does-not-exist")
    assert "does-not-exist" in str(ei.value)


@pytest.mark.parametrize(
    ("target", "content"),
    [("transcript", '{"text": "trunc'), ("meta", '{"video_id": "abc123"}')],
)
def test_load_unreadable_cache_raises_cache_error(
    podsave_home: Path, target: str, content: str
) -> None:
    meta = _meta()
    tp, mp = transcripts.save(meta.video_id, {"text": "hello"}, meta)
    (tp if target == "transcript" else mp).write_text(content)

    with pytest.raises(TranscriptCacheError) as ei:
        transcripts.load(meta.video_id)
    message = str(ei.value)
    assert f"video_id={meta.video_id}" in message
    assert str(tp) in message
    assert str(mp) in message
    assert "AssemblyAI cost" in message
    assert isinstance(ei.value.__cause__, ValueError)


def test_save_os_error_raises_cache_error(podsave_home: Path) -> None:
    podsave_home.mkdir(parents=True, exist_ok=True)
    paths.transcripts_dir().write_text("not a directory")
    meta = _meta()

    with pytest.raises(TranscriptCacheError) as ei:
        transcripts.save(meta.video_id, {"text": "hello"}, meta)
    message = str(ei.value)
    assert f"video_id={meta.video_id}" in message
    assert str(paths.transcripts_dir()) in message
    assert "free disk space" in message
    assert isinstance(ei.value.__cause__, OSError)
