"""Exercise release notes from pull request text through to the release PR."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "release_notes.py"
REPO = "example/tool"
HEADING = "## [0.3.0](https://github.com/example/tool/compare/v0.2.0...v0.3.0) (2026-12-30)"
GENERATED = (
    f"{HEADING}\n\n\n### Bug Fixes\n\n* raw subject ([abc](https://github.com/x/commit/abc))"
)
OLDER = (
    "## [0.2.0](https://github.com/example/tool/releases/tag/v0.2.0) (2026-11-01)\n\n- Old entry."
)
FOOTER = (
    "This PR was generated with [Release Please](https://github.com/googleapis/release-please)."
)
PR_BODY = f":robot: I have created a release *beep* *boop*\n---\n\n\n{GENERATED}\n\n---\n{FOOTER}"


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.name", "Release test")
    _git(path, "config", "user.email", "test@example.invalid")
    _git(path, "config", "commit.gpgsign", "false")
    (path / "release-please-config.json").write_text(
        (ROOT / "release-please-config.json").read_text()
    )
    (path / ".release-please-manifest.json").write_text('{".": "0.2.0"}')
    _git(path, "add", ".")
    _git(path, "commit", "-q", "-m", "chore: release 0.2.0")
    _git(path, "tag", "v0.2.0")
    return path


@pytest.fixture
def pulls(tmp_path: Path) -> dict[str, list[dict]]:
    return {}


def _merge(repo: Path, pulls: dict, number: int, subjects: list[str], body: str) -> None:
    _git(repo, "checkout", "-q", "-b", f"pr-{number}")
    for subject in subjects:
        _git(repo, "commit", "-q", "--allow-empty", "-m", subject)
    _git(repo, "checkout", "-q", "main")
    _git(repo, "merge", "-q", "--no-ff", f"pr-{number}", "-m", f"Merge pull request #{number}")
    sha = _git(repo, "rev-parse", "HEAD")
    pulls[sha] = [_pull(number, body, sha)]


def _pull(number: int, body: str | None, sha: str, base: str = "main") -> dict:
    return {
        "number": number,
        "html_url": f"https://github.com/{REPO}/pull/{number}",
        "body": body,
        "merged_at": "2026-12-30T00:00:00Z",
        "merge_commit_sha": sha,
        "base": {"ref": base},
    }


def _note(*lines: str) -> str:
    return "\n".join(
        ["## Why", "", "- Not a note.", "", "## Release note", "", *lines, "", "## Flags", ""]
    )


def _check(repo: Path, subjects: list[str], body: str) -> subprocess.CompletedProcess[str]:
    base = _git(repo, "rev-parse", "HEAD")
    for subject in subjects:
        _git(repo, "commit", "-q", "--allow-empty", "-m", subject)
    body_file = repo.parent / "body.md"
    body_file.write_text(body)
    return subprocess.run(
        [sys.executable, str(SCRIPT), "check", "--body-file", str(body_file), base],
        cwd=repo,
        text=True,
        capture_output=True,
    )


def _build(repo: Path, pulls: dict, pr_body: str = PR_BODY) -> tuple[str, str]:
    work = repo.parent
    (work / "pulls.json").write_text(json.dumps(pulls))
    fake = work / "bin" / "gh"
    fake.parent.mkdir(exist_ok=True)
    fake.write_text(
        f"#!{sys.executable}\nimport json, sys\n"
        f"pulls = json.load(open({str(work / 'pulls.json')!r}))\n"
        "sha = sys.argv[2].split('/')[-2]\nprint(json.dumps(pulls.get(sha, [])))\n"
    )
    fake.chmod(0o755)
    (work / "CHANGELOG.md").write_text(f"# Changelog\n\n{GENERATED}\n\n{OLDER}\n")
    (work / "pr.md").write_text(pr_body)
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "build",
            "--repo",
            REPO,
            "--changelog",
            str(work / "CHANGELOG.md"),
            "--pr-body",
            str(work / "pr.md"),
        ],
        cwd=repo,
        text=True,
        capture_output=True,
        env={**os.environ, "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}"},
    )
    assert result.returncode == 0, result.stderr
    return (work / "CHANGELOG.md").read_text(), (work / "pr.md").read_text()


def _published(pr_body: str) -> str:
    lines = pr_body.split("\n")
    last = len(lines) - 1 - lines[::-1].index("---")
    return "\n".join(lines[lines.index("---") + 1 : last]).strip()


@pytest.mark.parametrize("subject", ["feat: add export", "fix(search): keep order", "perf: cache"])
def test_check_requires_a_note_for_changes_that_release(repo: Path, subject: str):
    result = _check(repo, ["docs: explain", subject], "## Why\n\nBecause.\n")
    assert result.returncode == 1
    assert "Release note" in result.stderr


def test_check_rejects_an_unfilled_template(repo: Path):
    body = _note("<!-- One bullet per change.", "- Example bullet. -->")
    assert _check(repo, ["fix: repair output"], body).returncode == 1


@pytest.mark.parametrize(
    "subjects, lines",
    [
        (["fix: repair output"], ["- Output is complete", "  for long files."]),
        (["fix: repair output"], ["None: fixes a change that has not been released."]),
        (["fix: repair output"], ["<!-- Template text", "- example -->", "- Output is complete."]),
        (["docs: explain"], ["None"]),
        (["feat!: rename flag"], ["- **Breaking:** `--old` is now `--new`."]),
    ],
)
def test_check_accepts_notes_that_match_the_commits(
    repo: Path, subjects: list[str], lines: list[str]
):
    result = _check(repo, subjects, _note(*lines))
    assert result.returncode == 0, result.stderr


def test_check_does_not_ask_maintenance_changes_for_a_note(repo: Path):
    assert _check(repo, ["chore(deps): bump"], "Bumps a package.").returncode == 0


@pytest.mark.parametrize(
    "subjects, lines, reason",
    [
        (["fix: repair output"], ["None"], "reason"),
        (["fix: repair output"], ["Output is complete."], "bullet"),
        (["fix: repair output"], ["- Fixed.", "<details>hidden</details>"], "bullet"),
        (["fix: repair output"], ["- See <details>.</details>"], "details"),
        (["feat!: rename flag"], ["- The flag has a new name."], "Breaking"),
        (["feat!: rename flag"], ["None: small change."], "Breaking"),
        (["fix: repair output"], ["- **Breaking:** old files fail."], "Breaking"),
        (["docs: explain"], ["- Search is faster."], "commit"),
    ],
)
def test_check_rejects_notes_that_do_not_fit(
    repo: Path, subjects: list[str], lines: list[str], reason: str
):
    result = _check(repo, subjects, _note(*lines))
    assert result.returncode == 1
    assert reason in result.stderr


def test_breaking_footer_counts_as_breaking(repo: Path):
    subject = "fix: change format\n\nBREAKING CHANGE: notes need a rebuild"
    assert _check(repo, [subject], _note("- The format changed.")).returncode == 1


def test_build_writes_one_linked_entry_per_change(repo: Path, pulls: dict):
    _merge(
        repo,
        pulls,
        1,
        ["fix: first", "fix: review", "test: cover"],
        _note("- Search keeps", "  its order."),
    )
    _merge(repo, pulls, 2, ["feat: export", "fix: tidy export"], _note("- Notes can be exported."))
    _merge(repo, pulls, 3, ["chore(deps): bump"], "Bumps a package.")
    changelog, pr_body = _build(repo, pulls)
    expected = (
        f"{HEADING}\n\n### Features\n\n"
        "- Notes can be exported. ([#2](https://github.com/example/tool/pull/2))\n\n"
        "### Bug Fixes\n\n"
        "- Search keeps\n  its order. ([#1](https://github.com/example/tool/pull/1))"
    )
    assert changelog == f"# Changelog\n\n{expected}\n\n{OLDER}\n"
    assert _published(pr_body) == expected
    assert pr_body.endswith(FOOTER)
    assert "raw subject" not in changelog + pr_body


def test_build_puts_breaking_entries_first(repo: Path, pulls: dict):
    body = _note("- Alerts say when they worsen.", "- **Breaking:** Old stores are refused.")
    _merge(repo, pulls, 1, ["feat!: alert on worsening"], body)
    changelog, _ = _build(repo, pulls)
    breaking = changelog.index("### ⚠ BREAKING CHANGES\n\n- Old stores are refused.")
    assert breaking < changelog.index("### Features\n\n- Alerts say when they worsen.")


def test_build_reports_missing_notes_without_publishing_the_warning(repo: Path, pulls: dict):
    _merge(repo, pulls, 1, ["fix(search): keep order"], "No section here.")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "fix: direct repair")
    _merge(repo, pulls, 2, ["fix: repair new code"], _note("None: the code is unreleased."))
    changelog, pr_body = _build(repo, pulls)
    header = pr_body.split("\n---\n")[0]
    assert "#1" in header and "Direct repair" in header
    assert "#2" in header and "the code is unreleased" in header
    assert "- Keep order. ([#1]" in changelog
    assert "- Direct repair. ([" in changelog
    assert "#2" not in changelog
    assert "unreleased" not in _published(pr_body)


@pytest.mark.parametrize(
    "message",
    ["refactor!: change storage", "refactor: change storage\n\nBREAKING CHANGE: migrate notes"],
)
def test_build_falls_back_to_the_breaking_commit(repo: Path, pulls: dict, message: str):
    _merge(repo, pulls, 1, ["fix: tidy output", message], "No section here.")
    changelog, pr_body = _build(repo, pulls)
    assert "### ⚠ BREAKING CHANGES\n\n- Change storage. ([#1]" in changelog
    assert "Change storage" in pr_body.split("\n---\n")[0]


def test_build_says_so_when_nothing_is_visible(repo: Path, pulls: dict):
    _merge(repo, pulls, 1, ["fix: internal"], _note("None: internal only."))
    changelog, pr_body = _build(repo, pulls)
    assert f"{HEADING}\n\nNo user-visible changes.\n\n{OLDER}" in changelog
    assert _published(pr_body) == f"{HEADING}\n\nNo user-visible changes."


def test_build_reads_rebased_and_stacked_pull_requests_once(repo: Path, pulls: dict):
    for subject in ("fix: one", "fix: two"):
        _git(repo, "commit", "-q", "--allow-empty", "-m", subject)
        sha = _git(repo, "rev-parse", "HEAD")
        pulls[sha] = [
            _pull(9, _note("- Child note."), sha, base="parent"),
            _pull(4, _note("- Both repairs apply."), "f" * 40),
        ]
    changelog, _ = _build(repo, pulls)
    assert changelog.count("Both repairs apply.") == 1
    assert "Child note" not in changelog


def test_build_prefers_the_pull_request_that_merged_the_commit(repo: Path, pulls: dict):
    _merge(repo, pulls, 4, ["fix: repair output"], _note("- Output is complete."))
    sha = _git(repo, "rev-parse", "HEAD")
    pulls[sha].insert(0, _pull(8, _note("- Unrelated."), "f" * 40))
    changelog, _ = _build(repo, pulls)
    assert "Output is complete. ([#4]" in changelog
    assert "Unrelated" not in changelog


def test_build_keeps_every_entry_of_a_breaking_maintenance_change(repo: Path, pulls: dict):
    body = _note("- **Breaking:** Old notes are refused.", "- Notes are smaller.")
    _merge(repo, pulls, 1, ["refactor!: change storage"], body)
    changelog, pr_body = _build(repo, pulls)
    assert "Old notes are refused." in changelog and "Notes are smaller." in changelog
    assert "Check before merging" not in pr_body


def test_build_is_repeatable(repo: Path, pulls: dict):
    _merge(repo, pulls, 1, ["fix: first"], "No section.")
    _, once = _build(repo, pulls)
    _, twice = _build(repo, pulls, once)
    assert twice == once


def test_build_refuses_a_body_without_a_version_heading(repo: Path, pulls: dict):
    with pytest.raises(AssertionError, match="version heading"):
        _build(repo, pulls, f"intro\n---\n\nnothing\n\n---\n{FOOTER}")
