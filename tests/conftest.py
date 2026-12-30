from __future__ import annotations

import os
from pathlib import Path

import pytest
from codex_stub import CodexStub

from podsave.storage import paths


@pytest.fixture(autouse=True)
def _disable_rich_color(monkeypatch: pytest.MonkeyPatch) -> None:
    """Render Rich output as plain text so CLI assertions are env-independent.

    A developer shell exporting FORCE_COLOR/CLICOLOR_FORCE makes Rich force ANSI
    styling even under CliRunner's non-tty capture, splitting asserted substrings
    (e.g. "succeeded: 1") across style codes. Clearing those vars lets Rich fall
    back to non-terminal output (no color, no bold), matching CI.
    """
    for var in ("FORCE_COLOR", "CLICOLOR_FORCE", "PY_COLORS"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("NO_COLOR", "1")


@pytest.fixture(autouse=True)
def codex_stub(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> CodexStub:
    """Put a signed-out `codex` first on PATH so no test reaches the installed one."""
    stub = CodexStub(tmp_path_factory.mktemp("codex") / "bin")
    monkeypatch.setenv("PATH", f"{stub.directory}{os.pathsep}{os.environ['PATH']}")
    return stub


@pytest.fixture(autouse=True)
def podsave_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate podsave state to a temp dir for the duration of the test."""
    home = tmp_path / ".podsave"
    for name in [name for name in os.environ if name.startswith("PODSAVE_")]:
        if not name.startswith("PODSAVE_INTEGRATION"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("PODSAVE_HOME", str(home))
    monkeypatch.setattr(paths, "DEFAULT_VAULT", str(tmp_path / "default-vault"))
    return home
