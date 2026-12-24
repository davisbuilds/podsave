from __future__ import annotations

import json
from pathlib import Path

from podsave.errors import TranscriptCacheError, TranscriptNotFoundError
from podsave.models import VideoMeta
from podsave.storage import paths


def _transcript_path(video_id: str) -> Path:
    return paths.transcripts_dir() / f"{video_id}.json"


def _meta_path(video_id: str) -> Path:
    return paths.transcripts_dir() / f"{video_id}.meta.json"


def has(video_id: str) -> bool:
    """True iff both the transcript JSON and metadata sidecar exist."""
    return _transcript_path(video_id).exists() and _meta_path(video_id).exists()


def save(video_id: str, raw_transcript: dict, meta: VideoMeta) -> tuple[Path, Path]:
    """Persist the AssemblyAI raw response + a VideoMeta sidecar. Returns (transcript, meta)."""
    tp = _transcript_path(video_id)
    mp = _meta_path(video_id)
    try:
        paths.transcripts_dir().mkdir(parents=True, exist_ok=True)
        tp.write_text(json.dumps(raw_transcript, indent=2))
        mp.write_text(meta.model_dump_json(indent=2))
    except OSError as exc:
        raise TranscriptCacheError(
            f"could not write cached transcript for video_id={video_id}: {exc}\n"
            f"Check write permissions and free disk space in {paths.transcripts_dir()}."
        ) from exc
    return tp, mp


def load(video_id: str) -> tuple[dict, VideoMeta]:
    """Return (raw_transcript_dict, VideoMeta). Raises if missing or unreadable."""
    if not has(video_id):
        raise TranscriptNotFoundError(
            f"no cached transcript for video_id={video_id} in {paths.transcripts_dir()}"
        )
    tp = _transcript_path(video_id)
    mp = _meta_path(video_id)
    try:
        raw = json.loads(tp.read_text())
        meta = VideoMeta.model_validate_json(mp.read_text())
    except (OSError, ValueError) as exc:
        raise TranscriptCacheError(
            f"cached transcript for video_id={video_id} is unreadable: {exc}\n"
            f"Delete {tp} and {mp} so the next run re-transcribes "
            "(this incurs AssemblyAI cost again)."
        ) from exc
    return raw, meta
