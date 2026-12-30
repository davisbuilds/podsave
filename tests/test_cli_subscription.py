from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from codex_stub import SIGNED_IN, CodexStub, answer
from typer.testing import CliRunner

from podsave.cli import app
from podsave.models import VideoMeta
from podsave.pipeline import download
from podsave.pipeline import extract as extract_mod
from podsave.storage import log as log_store
from podsave.storage import paths
from podsave.storage import transcripts as transcript_store

runner = CliRunner()

_ITEM = {
    "kind": "insight",
    "text": "A thing.",
    "speaker": None,
    "start_ms": None,
    "context": None,
    "rank": 1,
}
_REPLY = answer(json.dumps({"items": [_ITEM], "speakers": []}))


@pytest.fixture
def vault(podsave_home: Path, tmp_path: Path) -> Path:
    runner.invoke(app, ["init", "--no-prompt"])
    target = tmp_path / "vault"
    target.mkdir()
    _write_config(target)
    return target


def _write_config(vault: Path, *, openai: str = "REPLACE_ME", auth: str = "auto") -> None:
    paths.config_path().write_text(
        f'[api_keys]\nopenai = "{openai}"\nassemblyai = "aai-test"\n'
        f'[paths]\nvault = "{vault}"\n[extraction]\nauth = "{auth}"\n'
    )


def _cached_video() -> VideoMeta:
    meta = VideoMeta(
        video_id="cccccccccc3",
        url="https://youtu.be/cccccccccc3",
        title="T",
        channel="C",
        duration_sec=1800,
    )
    transcript_store.save(meta.video_id, {"text": "cached"}, meta)
    return meta


def test_retry_on_a_subscription_writes_a_note_without_an_api_key(
    vault: Path, codex_stub: CodexStub
) -> None:
    codex_stub.script(login=SIGNED_IN, exec=_REPLY)
    meta = _cached_video()
    result = runner.invoke(app, ["retry", meta.video_id])
    assert result.exit_code == 0, result.output
    assert "ChatGPT subscription" in result.stdout
    (record,) = log_store.read_all()
    assert record.cost_usd == {"stt": 0.0, "extract": 0.0}
    details = record.cost_details["extract"]
    assert details.status == "subscription"
    assert (details.model, details.input_tokens) == ("gpt-6.1-terra", 900)
    (note,) = vault.glob("*.md")
    assert "cost_estimate_partial" not in note.read_text()


def test_failed_subscription_extraction_is_not_recorded_as_api_spend(
    vault: Path, codex_stub: CodexStub
) -> None:
    codex_stub.script(login=SIGNED_IN, exec=answer("not json"))
    result = runner.invoke(app, ["retry", _cached_video().video_id])
    assert result.exit_code == 1
    (record,) = log_store.read_all()
    assert record.status == "failed"
    assert record.cost_details["extract"].status == "subscription"
    assert record.cost_details["extract"].input_tokens == 900


def test_paid_fallback_is_announced(vault: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_config(vault, openai="sk-test")
    used: list[Any] = []

    def fail(*args: Any, access: Any, **kwargs: Any) -> None:
        used.append(access)
        raise extract_mod.ExtractionError("stop here")

    monkeypatch.setattr(extract_mod, "extract", fail)
    result = runner.invoke(app, ["retry", _cached_video().video_id])
    assert [access.api_key for access in used] == ["sk-test"]
    output = " ".join(result.stdout.split())
    assert "using the OpenAI API key" in output
    assert "not signed in" in output


def test_save_without_usable_access_stops_before_paid_transcription(
    vault: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    meta = VideoMeta(
        video_id="ddddddddddd",
        url="https://youtu.be/ddddddddddd",
        title="T",
        channel="C",
        duration_sec=1800,
    )
    monkeypatch.setattr(download, "probe", lambda url: meta)

    def refuse(*args: Any) -> None:
        raise AssertionError("downloaded before access was checked")

    monkeypatch.setattr(download, "download_audio", refuse)
    result = runner.invoke(app, ["save", meta.url])
    assert result.exit_code == 1
    assert "codex login" in result.stderr
    assert not transcript_store.has(meta.video_id)


def test_dry_run_shows_the_subscription_instead_of_a_price(
    vault: Path, codex_stub: CodexStub, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex_stub.script(login=SIGNED_IN)
    meta = _cached_video()
    monkeypatch.setattr(download, "probe", lambda url: meta)
    result = runner.invoke(app, ["save", "--dry-run", meta.url])
    assert result.exit_code == 0, result.output
    assert "subscription" in result.stdout
    assert "gpt-6.1-terra" in result.stdout
    assert codex_stub.calls("exec") == []


def test_dry_run_prices_a_forced_api_run_that_has_no_key_yet(
    vault: Path, codex_stub: CodexStub, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex_stub.script(login=SIGNED_IN)
    _write_config(vault, auth="api_key")
    meta = _cached_video()
    monkeypatch.setattr(download, "probe", lambda url: meta)
    result = runner.invoke(app, ["save", "--dry-run", meta.url])
    assert result.exit_code == 0, result.output
    assert "subscription" not in result.stdout
    assert "$0.01" in result.stdout


def test_dry_run_never_prices_a_forced_subscription_as_an_api_call(
    vault: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_config(vault, auth="subscription")
    meta = _cached_video()
    monkeypatch.setattr(download, "probe", lambda url: meta)
    result = runner.invoke(app, ["save", "--dry-run", meta.url])
    assert result.exit_code == 0, result.output
    output = " ".join(result.stdout.split())
    assert "extract subscription" in output
    assert "$0.01" not in output
    assert "not signed in" in output
    assert "[extraction] auth" in output


def test_doctor_reports_missing_extraction_access(vault: Path, codex_stub: CodexStub) -> None:
    broken = runner.invoke(app, ["doctor"])
    assert "not signed in" in " ".join(broken.stdout.split())
    codex_stub.script(login=SIGNED_IN)
    assert "all clear" in runner.invoke(app, ["doctor"]).stdout
