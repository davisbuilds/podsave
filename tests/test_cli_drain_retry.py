from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import assemblyai as aai
import httpx
import pytest
from typer.testing import CliRunner, Result

from podsave.cli import app
from podsave.errors import DownloadError
from podsave.models import ExtractionResult, Insight, VideoMeta
from podsave.pipeline import download, transcribe
from podsave.pipeline import extract as extract_mod
from podsave.storage import log as log_store
from podsave.storage import paths
from podsave.storage import queue as queue_store
from podsave.storage import transcripts as transcript_store

runner = CliRunner()


@pytest.fixture(params=[pytest.param([], id="human"), pytest.param(["--json"], id="json")])
def drain_flags(request: pytest.FixtureRequest) -> list[str]:
    return request.param


def _seed_config(vault: Path) -> None:
    paths.config_path().write_text(
        '[api_keys]\nopenai = "sk-test"\nassemblyai = "aai-test"\n'
        f'[paths]\nvault = "{vault}"\n'
        '[extraction]\nmodel = "gpt-5.4-mini"\n'
    )


def _meta(video_id: str, *, duration_sec: int = 1800) -> VideoMeta:
    return VideoMeta(
        video_id=video_id,
        url=f"https://youtu.be/{video_id}",
        title=f"Title {video_id}",
        channel="Chan",
        published=date(2026, 4, 17),
        duration_sec=duration_sec,
    )


def _fake_extraction() -> ExtractionResult:
    return ExtractionResult(
        items=[Insight(kind="insight", text="something", rank=1)],
        model="gpt-5.4-mini",
        prompt_version="v1",
        input_tokens=100,
        output_tokens=50,
    )


def _assert_drain_counts(
    result: Result, drain_flags: list[str], *, succeeded: int, failed: int
) -> None:
    if "--json" in drain_flags:
        summary = json.loads(result.stdout)
        assert summary == {"succeeded": succeeded, "failed": failed}
        assert all(type(count) is int for count in summary.values())
    elif succeeded or failed:
        assert f"succeeded: {succeeded}" in result.stdout
        assert f"failed:   {failed}" in result.stdout
    else:
        assert result.stdout == "(queue empty)\n"


def test_drain_empty_queue_prints_message(podsave_home: Path, drain_flags: list[str]) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    result = runner.invoke(app, ["drain", *drain_flags])
    assert result.exit_code == 0
    _assert_drain_counts(result, drain_flags, succeeded=0, failed=0)
    assert result.stderr == ""
    assert log_store.read_all() == []


def test_drain_success_removes_entry(
    podsave_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, drain_flags: list[str]
) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)

    m = _meta("aaaaaaaaaaa")
    queue_store.add(m.url)
    transcript_store.save(m.video_id, {"text": "cached"}, m)

    monkeypatch.setattr(download, "probe", lambda url: m)
    monkeypatch.setattr(extract_mod, "extract", lambda *a, **kw: _fake_extraction())

    result = runner.invoke(app, ["drain", *drain_flags])
    assert result.exit_code == 0, result.output
    _assert_drain_counts(result, drain_flags, succeeded=1, failed=0)
    progress = result.stderr if "--json" in drain_flags else result.stdout
    assert m.url in progress
    assert "note written" in progress
    assert queue_store.list_all() == []
    assert len(list(vault.glob("*.md"))) == 1
    assert [(record.url, record.status) for record in log_store.read_all()] == [(m.url, "complete")]


def test_drain_failure_leaves_entry_and_continues(
    podsave_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, drain_flags: list[str]
) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)

    good = _meta("gggggggggg1")
    bad = _meta("bbbbbbbbbb2")
    queue_store.add(bad.url)
    queue_store.add(good.url)
    transcript_store.save(good.video_id, {"text": "cached"}, good)

    def _probe(url: str) -> VideoMeta:
        if url == bad.url:
            raise DownloadError("yt-dlp blew up")
        return good

    monkeypatch.setattr(download, "probe", _probe)
    monkeypatch.setattr(extract_mod, "extract", lambda *a, **kw: _fake_extraction())

    result = runner.invoke(app, ["drain", *drain_flags])
    assert result.exit_code == 0, result.output
    _assert_drain_counts(result, drain_flags, succeeded=1, failed=1)
    progress = result.stderr if "--json" in drain_flags else result.stdout
    assert "yt-dlp blew up" in progress
    assert queue_store.list_all() == [bad.url]
    failed_record, completed_record = log_store.read_all()
    assert (failed_record.url, failed_record.status, failed_record.error) == (
        bad.url,
        "failed",
        "yt-dlp blew up",
    )
    assert (completed_record.url, completed_record.status) == (good.url, "complete")


def _flat(text: str) -> str:
    return " ".join(text.split())


def _run_bad_then_good_drain(
    bad: VideoMeta,
    good: VideoMeta,
    vault: Path,
    monkeypatch: pytest.MonkeyPatch,
    drain_flags: list[str],
) -> tuple[str, str]:
    queue_store.add(bad.url)
    queue_store.add(good.url)
    by_url = {bad.url: bad, good.url: good}
    monkeypatch.setattr(download, "probe", lambda url: by_url[url])
    monkeypatch.setattr(extract_mod, "extract", lambda *a, **kw: _fake_extraction())

    result = runner.invoke(app, ["drain", *drain_flags])
    assert result.exit_code == 0, result.output
    _assert_drain_counts(result, drain_flags, succeeded=1, failed=1)
    assert queue_store.list_all() == [bad.url]
    assert len(list(vault.glob("*.md"))) == 1
    failed_record, completed_record = log_store.read_all()
    assert (failed_record.url, failed_record.status) == (bad.url, "failed")
    assert (completed_record.url, completed_record.status) == (good.url, "complete")
    assert failed_record.error is not None
    progress = result.stderr if "--json" in drain_flags else result.stdout
    return _flat(progress), failed_record.error


def test_drain_transcription_transport_error_continues_queue(
    podsave_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, drain_flags: list[str]
) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    bad = _meta("bbbbbbbbbb2")
    good = _meta("gggggggggg1")
    transcript_store.save(good.video_id, {"text": "cached"}, good)
    audio = tmp_path / "audio.m4a"
    audio.write_bytes(b"fake")
    monkeypatch.setattr(download, "download_audio", lambda *args: audio)

    class _UnreachableTranscriber:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def transcribe(self, audio_path: str) -> Any:
            raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(aai, "Transcriber", _UnreachableTranscriber)

    progress, error = _run_bad_then_good_drain(bad, good, vault, monkeypatch, drain_flags)
    assert error.startswith("AssemblyAI request failed: connection refused\n")
    assert "AssemblyAI request failed: connection refused" in progress
    assert "Check network connectivity" in progress
    assert "`podsave drain`" in progress
    assert not audio.exists()
    assert not transcript_store.has(bad.video_id)


def test_drain_corrupt_cached_transcript_continues_queue(
    podsave_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, drain_flags: list[str]
) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    bad = _meta("bbbbbbbbbb2")
    good = _meta("gggggggggg1")
    transcript_store.save(good.video_id, {"text": "cached"}, good)
    bad_transcript, bad_meta = transcript_store.save(bad.video_id, {"text": "cached"}, bad)
    bad_transcript.write_text('{"text": "trunc')

    progress, error = _run_bad_then_good_drain(bad, good, vault, monkeypatch, drain_flags)
    assert str(bad_transcript) in error
    assert str(bad_meta) in error
    assert f"cached transcript for video_id={bad.video_id} is unreadable" in progress
    assert "re-transcribes" in progress
    assert "AssemblyAI cost" in progress


def test_drain_all_failed_exits_one_and_records_each_failure_once(
    podsave_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, drain_flags: list[str]
) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)

    empty = _meta("eeeeeeeeee1")
    bad = _meta("bbbbbbbbbb2")
    queue_store.add(empty.url)
    queue_store.add(bad.url)
    transcript_store.save(empty.video_id, {"text": "cached"}, empty)

    def _probe(url: str) -> VideoMeta:
        if url == bad.url:
            raise DownloadError("yt-dlp blew up")
        return empty

    extraction = _fake_extraction().model_copy(update={"items": []})
    monkeypatch.setattr(download, "probe", _probe)
    monkeypatch.setattr(extract_mod, "extract", lambda *a, **kw: extraction)

    result = runner.invoke(app, ["drain", *drain_flags])
    assert result.exit_code == 1, result.output
    _assert_drain_counts(result, drain_flags, succeeded=0, failed=2)
    progress = result.stderr if "--json" in drain_flags else result.stdout
    assert "extraction returned zero items" in progress
    assert "yt-dlp blew up" in progress
    assert queue_store.list_all() == [empty.url, bad.url]
    assert list(vault.glob("*.md")) == []

    empty_record, probe_record = log_store.read_all()
    assert (empty_record.url, empty_record.status) == (empty.url, "failed")
    assert empty_record.error == f"extraction returned zero items for {empty.title}"
    assert empty_record.cost_usd["extract"] > 0
    assert (probe_record.url, probe_record.status) == (bad.url, "failed")


def test_retry_missing_cache_errors_cleanly(podsave_home: Path) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    result = runner.invoke(app, ["retry", "zzzzzzzzzz"])
    assert result.exit_code == 1
    assert "no cached transcript" in result.stderr.lower()


def test_retry_reuses_cache_and_bumps_version(
    podsave_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)

    m = _meta("cccccccccc3")
    transcript_store.save(m.video_id, {"text": "cached"}, m)

    def _no_download(*a: Any, **kw: Any) -> Any:
        raise AssertionError("download should not run during retry")

    monkeypatch.setattr(download, "download_audio", _no_download)
    monkeypatch.setattr(extract_mod, "extract", lambda *a, **kw: _fake_extraction())

    r1 = runner.invoke(app, ["retry", m.video_id])
    assert r1.exit_code == 0, r1.stdout
    r2 = runner.invoke(app, ["retry", m.video_id])
    assert r2.exit_code == 0, r2.stdout

    notes = sorted(p.name for p in vault.glob("*.md"))
    assert len(notes) == 2
    assert any("(v2)" in n for n in notes)

    records = log_store.read_all()
    assert len(records) == 2
    for rec in records:
        assert rec.cost_usd["stt"] == 0.0


@pytest.mark.parametrize("command", ["save", "drain"])
def test_failed_extraction_retains_fresh_stt_estimate_and_retry_uses_cache(
    command: str, podsave_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    meta = _meta("failed-video", duration_sec=3600)
    queue_store.add(meta.url)
    audio = tmp_path / "audio.mp3"
    audio.touch()
    monkeypatch.setattr(download, "probe", lambda url: meta)
    monkeypatch.setattr(download, "download_audio", lambda *args: audio)
    monkeypatch.setattr(transcribe, "transcribe", lambda *args, **kwargs: {"text": "fresh"})

    def fail_extraction(*args: Any, **kwargs: Any) -> ExtractionResult:
        raise extract_mod.ExtractionError("provider unavailable")

    monkeypatch.setattr(extract_mod, "extract", fail_extraction)
    args = ["save", meta.url] if command == "save" else ["drain", "--json"]
    failed = runner.invoke(app, args)
    assert failed.exit_code == 1, failed.output
    assert "provider unavailable" in failed.output
    assert queue_store.list_all() == [meta.url]
    assert list(vault.glob("*.md")) == []
    (record,) = log_store.read_all()
    assert record.status == "failed"
    assert record.cost_usd == {"stt": 0.21}
    assert record.cost_details["stt"].status == "estimated"
    assert record.cost_details["stt"].rate_as_of.isoformat() == "2026-02-03"
    assert record.cost_details["extract"].status == "unknown_usage"
    assert record.cost_details["extract"].requested_model == "gpt-5.4-mini"

    extraction = _fake_extraction().model_copy(
        update={"model": "gpt-5.4-2026-03-05", "input_tokens": 20_000, "output_tokens": 500}
    )
    monkeypatch.setattr(extract_mod, "extract", lambda *args, **kwargs: extraction)
    retry = runner.invoke(app, ["retry", meta.video_id])
    assert retry.exit_code == 0, retry.output
    failed_run, retry_run = log_store.read_all()
    assert failed_run == record
    assert retry_run.cost_usd == {"stt": 0.0, "extract": 0.0575}
    assert retry_run.cost_details["stt"].status == "cached"
    assert retry_run.cost_details["extract"].model == extraction.model
    assert retry_run.cost_details["extract"].rates_usd == {
        "input_per_million": 2.50,
        "output_per_million": 15.00,
    }
    stats = runner.invoke(app, ["stats"])
    assert stats.exit_code == 0, stats.output
    assert "Recorded estimate" in stats.stdout
    assert "$0.27" in stats.stdout
    assert "Unestimated stages" in stats.stdout


@pytest.mark.parametrize(
    ("model", "input_tokens", "expected"),
    [("unlisted-model", 200, "unknown_pricing"), ("gpt-5.4-mini", None, "unknown_usage")],
)
def test_retry_leaves_unknown_extraction_cost_unestimated(
    model: str,
    input_tokens: int | None,
    expected: str,
    podsave_home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    meta = _meta("cccccccccc3")
    transcript_store.save(meta.video_id, {"text": "cached"}, meta)
    extraction = _fake_extraction().model_copy(
        update={"model": model, "input_tokens": input_tokens}
    )
    monkeypatch.setattr(extract_mod, "extract", lambda *args, **kwargs: extraction)

    result = runner.invoke(app, ["retry", meta.video_id])
    assert result.exit_code == 0, result.output
    (record,) = log_store.read_all()
    assert record.cost_usd == {"stt": 0.0}
    details = record.cost_details["extract"]
    assert details.status == expected
    assert details.model == model
    assert details.input_tokens == input_tokens
    assert details.output_tokens == 50
    (note,) = vault.glob("*.md")
    assert "cost_estimate_partial: true" in note.read_text()


def test_dry_run_prices_configured_model_without_credentials(
    podsave_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    monkeypatch.setenv("PODSAVE_EXTRACTION_MODEL", "unlisted-model")
    meta = _meta("cccccccccc3")
    monkeypatch.setattr(download, "probe", lambda url: meta)
    result = runner.invoke(app, ["save", "--dry-run", meta.url])
    assert result.exit_code == 0, result.output
    assert "unlisted-model" in result.stdout
    assert "unknown price" in result.stdout
    assert "Known subtotal" in result.stdout
    assert log_store.read_all() == []


@pytest.mark.parametrize("finish_reason", ["stop", "length", "content_filter"])
def test_paid_sdk_response_without_insights_retains_reported_usage(
    finish_reason: str, podsave_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import httpx
    from openai import OpenAI

    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    meta = _meta("cccccccccc3")
    transcript_store.save(meta.video_id, {"text": "cached"}, meta)

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        assert json.loads(request.content)["model"] == "gpt-5.4-mini"
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 1,
                "model": "gpt-5.4-2026-03-05",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": finish_reason,
                        "message": {"role": "assistant", "refusal": "No response"},
                    }
                ],
                "usage": {
                    "prompt_tokens": 20_000,
                    "completion_tokens": 500,
                    "total_tokens": 20_500,
                },
            },
        )

    with OpenAI(
        api_key="test", http_client=httpx.Client(transport=httpx.MockTransport(respond))
    ) as client:
        monkeypatch.setattr(extract_mod, "OpenAI", lambda **kwargs: client)
        result = runner.invoke(app, ["retry", meta.video_id])
    assert result.exit_code == 1, result.output
    assert list(vault.glob("*.md")) == []
    (record,) = log_store.read_all()
    assert record.status == "failed"
    assert record.cost_usd == {"stt": 0.0, "extract": 0.0575}
    assert record.cost_details["extract"].model == "gpt-5.4-2026-03-05"
    assert record.cost_details["extract"].requested_model == "gpt-5.4-mini"
    assert record.cost_details["extract"].input_tokens == 20_000


def test_note_write_failure_still_records_extraction_cost(
    podsave_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    vault.touch()
    _seed_config(vault)
    meta = _meta("cccccccccc3")
    transcript_store.save(meta.video_id, {"text": "cached"}, meta)
    monkeypatch.setattr(extract_mod, "extract", lambda *args, **kwargs: _fake_extraction())

    result = runner.invoke(app, ["retry", meta.video_id])
    assert result.exit_code == 1, result.output
    assert isinstance(result.exception, SystemExit)
    stderr = _flat(result.stderr)
    assert "error: could not write note to" in stderr
    assert "Check [paths] vault in ~/.podsave/config.toml (or PODSAVE_VAULT_PATH)" in stderr
    (record,) = log_store.read_all()
    assert record.status == "failed"
    assert record.error is not None
    assert record.error.startswith(f"could not write note to {vault}: ")
    assert record.cost_usd == {"stt": 0.0, "extract": 0.0003}
    assert record.note_path is None


def test_note_file_write_failure_surfaces_as_note_write_error(
    podsave_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    meta = _meta("cccccccccc3")
    transcript_store.save(meta.video_id, {"text": "cached"}, meta)
    monkeypatch.setattr(extract_mod, "extract", lambda *args, **kwargs: _fake_extraction())
    real_write_text = Path.write_text

    def _write_text(self: Path, *args: Any, **kwargs: Any) -> int:
        if self.parent == vault:
            raise PermissionError(13, "Permission denied", str(self))
        return real_write_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", _write_text)

    result = runner.invoke(app, ["retry", meta.video_id])
    assert result.exit_code == 1, result.output
    assert isinstance(result.exception, SystemExit)
    assert list(vault.glob("*.md")) == []
    (record,) = log_store.read_all()
    assert record.status == "failed"
    assert record.note_path is None
    assert record.error is not None
    assert record.error.startswith(f"could not write note to {vault}/")
    assert "Permission denied" in record.error
    assert "Check [paths] vault" in _flat(result.stderr)
