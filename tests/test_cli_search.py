from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from podsave.cli import app
from podsave.models import ExtractionResult, Insight, VideoMeta
from podsave.pipeline import render
from podsave.storage import paths

runner = CliRunner()


def _seed_config(vault: Path) -> None:
    paths.config_path().write_text(
        '[api_keys]\nopenai = "sk-test"\nassemblyai = "aai-test"\n'
        f'[paths]\nvault = "{vault}"\n'
        '[extraction]\nmodel = "gpt-5.4-mini"\n'
    )


def _meta(video_id: str = "QVJcdfkRpH8", channel: str = "Anthropic") -> VideoMeta:
    return VideoMeta(
        video_id=video_id,
        url=f"https://www.youtube.com/watch?v={video_id}",
        title="Test Title",
        channel=channel,
        published=date(2026, 4, 17),
        duration_sec=1180,
    )


def _seed_note(
    vault: Path,
    *,
    text: str,
    kind: str = "insight",
    speaker: str | None = None,
    start_ms: int | None = None,
    channel: str = "Anthropic",
    filename: str | None = None,
    focus: str | None = None,
    video_id: str = "QVJcdfkRpH8",
    processed_at: datetime = datetime(2026, 4, 23, 12, 0, 0),
    version: int = 1,
    rank: int = 1,
) -> Path:
    vault.mkdir(parents=True, exist_ok=True)
    extraction = ExtractionResult(
        items=[
            Insight(
                kind=kind,  # type: ignore[arg-type]
                text=text,
                rank=rank,
                speaker=speaker,
                start_ms=start_ms,
            )
        ],
        model="gpt-5.4-mini",
        prompt_version="v2",
        speakers={speaker: "Real Name"} if speaker else {},
        focus=focus,
    )
    body = render.render_note(
        _meta(video_id=video_id, channel=channel),
        extraction,
        version=version,
        processed_at=processed_at,
        cost_usd={"stt": 0.0, "extract": 0.0},
    )
    name = filename or f"{channel} — {text[:30]}.md"
    path = vault / name
    path.write_text(body)
    return path


def test_search_basic_invocation(podsave_home: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    _seed_note(vault, text="Reasoning is the new bottleneck.", filename="a.md")
    _seed_note(vault, text="Hallucination rates are dropping.", filename="b.md")

    result = runner.invoke(app, ["search", "reasoning"])
    assert result.exit_code == 0, (result.stdout or "") + (result.stderr or "")
    assert "Reasoning" in result.stdout
    assert "Hallucination" not in result.stdout


@pytest.mark.parametrize(
    "frontmatter",
    [
        pytest.param(b"title: \xff", id="invalid-utf8"),
        pytest.param(b"- podsave", id="frontmatter-sequence"),
        pytest.param(b"tags: 42", id="numeric-tags"),
        pytest.param(b"tags: {podsave: true}", id="mapping-tags"),
    ],
)
def test_search_skips_malformed_vault_note(
    podsave_home: Path, tmp_path: Path, frontmatter: bytes
) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    source = _seed_note(vault, text="Reasoning is the new bottleneck.", filename="source.md")
    unrelated = vault / "malformed.md"
    malformed = b"---\n" + frontmatter + b"\n---\n\n> [!note] 1. Insight\n> Unrelated reasoning.\n"
    unrelated.write_bytes(malformed)

    result = runner.invoke(app, ["search", "reasoning", "--write"])

    assert result.exit_code == 0, result.exception
    assert "1 callout(s) across 1 note(s)" in result.stdout
    assert "Reasoning is the new bottleneck." in result.stdout
    assert "Unrelated reasoning." not in result.stdout
    (written,) = (vault / "Callouts").glob("*.md")
    text = written.read_text()
    assert f"[[{source.stem}]]" in text
    assert "notes_searched: 1\n" in text
    assert unrelated.read_bytes() == malformed


def test_search_accepts_podsave_tag_alongside_non_string_values(
    podsave_home: Path, tmp_path: Path
) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    vault.mkdir()
    (vault / "source.md").write_text(
        "---\ntags: [podsave, 42]\n---\n\n"
        "> [!note] 1. Insight\n> Reasoning is the new bottleneck.\n"
    )

    result = runner.invoke(app, ["search", "reasoning"])

    assert result.exit_code == 0, result.exception
    assert "Reasoning is the new bottleneck." in result.stdout


def test_search_no_matches_exits_zero_with_message(podsave_home: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    _seed_note(vault, text="content here", filename="a.md")

    result = runner.invoke(app, ["search", "xyzzy"])
    assert result.exit_code == 0
    assert "no callouts matched" in result.stdout.lower()


def test_search_with_write_drops_results_note(podsave_home: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    _seed_note(vault, text="Reasoning is the new bottleneck.", filename="a.md")

    result = runner.invoke(app, ["search", "reasoning", "--write"])
    assert result.exit_code == 0, (result.stdout or "") + (result.stderr or "")
    written = list((vault / "Callouts").glob("*.md"))
    assert len(written) == 1
    text = written[0].read_text()
    assert "podsave/search" in text
    assert "[[a]]" in text


def test_search_skips_earlier_results_notes(podsave_home: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    _seed_note(
        vault,
        text="Working memory is the bottleneck.",
        kind="quote",
        speaker="Alice",
        start_ms=83_000,
        filename="a.md",
    )

    first = runner.invoke(app, ["search", "memory", "--write"])
    assert first.exit_code == 0, (first.stdout or "") + (first.stderr or "")

    second = runner.invoke(app, ["search", "memory"])
    assert second.exit_code == 0, (second.stdout or "") + (second.stderr or "")
    assert "1 callout(s) across 1 note(s)" in second.stdout
    assert second.stdout.count("Working memory is the bottleneck.") == 1


def test_search_filters_pass_through(podsave_home: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    _seed_note(
        vault,
        text="Quote about agency.",
        kind="quote",
        speaker="A",
        start_ms=1000,
        channel="Anthropic",
        filename="anthropic-q.md",
    )
    _seed_note(
        vault,
        text="Insight about agency.",
        kind="insight",
        channel="Anthropic",
        filename="anthropic-i.md",
    )
    _seed_note(
        vault,
        text="Quote about agency.",
        kind="quote",
        speaker="A",
        start_ms=1000,
        channel="Other",
        filename="other-q.md",
    )

    result = runner.invoke(app, ["search", "agency", "--kind", "quote", "--channel", "anthropic"])
    assert result.exit_code == 0, (result.stdout or "") + (result.stderr or "")
    assert "anthropic-q" in result.stdout
    assert "anthropic-i" not in result.stdout
    assert "other-q" not in result.stdout


def test_search_limit_caps_results(podsave_home: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    for i in range(5):
        _seed_note(vault, text=f"Insight number {i} about agency.", filename=f"n{i}.md")

    result = runner.invoke(app, ["search", "agency", "--limit", "2"])
    assert result.exit_code == 0
    assert "2 callout" in result.stdout


def test_search_collapses_exact_retry_matches_before_limit(
    podsave_home: Path, tmp_path: Path
) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    excerpt = {"text": "Build with agency.", "kind": "quote", "speaker": "A", "start_ms": 17_000}
    focused = _seed_note(
        vault,
        filename="Episode (focus: agency).md",
        focus="agency",
        processed_at=datetime(2026, 4, 23, 12, 1),
        **excerpt,
    )
    retry = _seed_note(
        vault,
        filename="Episode (v2).md",
        processed_at=datetime(2026, 4, 23, 12, 2),
        version=2,
        rank=2,
        **excerpt,
    )
    other_video = _seed_note(vault, filename="Other video.md", video_id="Z0123456789", **excerpt)
    originals = {path: path.read_bytes() for path in (focused, retry, other_video)}

    result = runner.invoke(app, ["search", "agency", "--limit", "2", "--write"])
    assert result.exit_code == 0, result.output
    assert retry.stem in result.stdout
    assert other_video.stem in result.stdout
    assert focused.stem not in result.stdout
    assert "2 callout(s) across 2 note(s)" in result.stdout
    (written,) = (vault / "Callouts").glob("*.md")
    body = written.read_text()
    assert f"[[{retry.stem}]]" in body
    assert f"[[{other_video.stem}]]" in body
    assert f"[[{focused.stem}]]" not in body
    assert "matches: 2\n" in body
    assert {path: path.read_bytes() for path in originals} == originals

    focused_result = runner.invoke(app, ["search", "agency", "--focus", "Agency"])
    assert focused_result.exit_code == 0, focused_result.output
    assert focused.stem in focused_result.stdout
    assert "1 callout(s) across 1 note(s)" in focused_result.stdout


def test_search_unlimited_preserves_distinct_timestamps(podsave_home: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    for name, start_ms in [("original", 17_000), ("repeat", 17_000), ("later", 42_000)]:
        _seed_note(
            vault,
            text="Build with agency.",
            kind="quote",
            speaker="A",
            start_ms=start_ms,
            filename=f"{name}.md",
        )

    result = runner.invoke(app, ["search", "agency", "--limit", "0"])
    assert result.exit_code == 0, result.output
    assert "2 callout(s) across 2 note(s)" in result.stdout
    assert "t=17s" in result.stdout
    assert "t=42s" in result.stdout


def test_search_errors_on_invalid_since(podsave_home: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    _seed_note(vault, text="x", filename="a.md")

    result = runner.invoke(app, ["search", "x", "--since", "notarealdate"])
    assert result.exit_code == 1
    assert "since" in (result.stdout + result.stderr).lower()


def test_search_empty_query_with_filter_lists_all_matching(
    podsave_home: Path, tmp_path: Path
) -> None:
    runner.invoke(app, ["init", "--no-prompt"])
    vault = tmp_path / "vault"
    _seed_config(vault)
    _seed_note(vault, text="alpha", channel="Anthropic", filename="anthropic.md")
    _seed_note(vault, text="beta", channel="Other", filename="other.md")

    result = runner.invoke(app, ["search", "", "--channel", "anthropic"])
    assert result.exit_code == 0
    assert "alpha" in result.stdout
    assert "beta" not in result.stdout
