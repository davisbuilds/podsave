"""Extraction on a ChatGPT plan: one contained `codex exec` call through the signed-in CLI.

The official tool makes the request; podsave never reads its credentials. Transcripts are
untrusted text, so each call runs in an empty private directory with user config, project
instructions, tools, web search and session history off, and with an environment that
leaves out provider API keys.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from podsave.errors import PodsaveError

SIGN_IN_TIMEOUT_SEC = 15
REPLY_TIMEOUT_SEC = 600
_REQUIRED_FLAGS = ("--ephemeral", "--ignore-user-config", "--output-schema", "--web-search")
_NOT_INSTALLED = "Codex CLI is not installed or not on PATH"
_ENV_NAMES = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR")
_CONFIG = ("project_doc_max_bytes=0", 'history.persistence="none"', 'approval_policy="never"')
_DISABLED_FEATURES = (
    "shell_tool",
    "unified_exec",
    "apps",
    "hooks",
    "memories",
    "plugins",
    "multi_agent",
    "image_generation",
    "view_image",
    "browser_use",
    "computer_use",
    "goals",
)


class CodexError(PodsaveError):
    pass


@dataclass(frozen=True)
class CodexReply:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None


def sign_in_problem() -> str | None:
    """Return why a ChatGPT plan can't be used here, or None when it can. Sends no content."""
    try:
        with tempfile.TemporaryDirectory(prefix="podsave-codex-") as directory:
            cwd = Path(directory)
            status = _run(["login", "status"], cwd, timeout=SIGN_IN_TIMEOUT_SEC)
            usage = _run(["exec", "--help"], cwd, timeout=SIGN_IN_TIMEOUT_SEC)
    except CodexError as exc:
        return str(exc)
    if status.returncode != 0:
        return "Codex CLI is not signed in"
    if "chatgpt" not in f"{status.stdout}\n{status.stderr}".lower():
        return "Codex CLI is signed in, but not with ChatGPT"
    missing = [flag for flag in _REQUIRED_FLAGS if flag not in usage.stdout]
    if missing:
        return f"Codex CLI is too old: it does not support {', '.join(missing)}"
    return None


def complete(prompt: str, *, system: str, schema: dict[str, Any], model: str) -> CodexReply:
    """Return the model's reply, shaped by `schema`, or raise CodexError."""
    with tempfile.TemporaryDirectory(prefix="podsave-codex-") as directory:
        cwd = Path(directory)
        instructions = cwd / "instructions.md"
        instructions.write_text(system, encoding="utf-8")
        schema_file = cwd / "schema.json"
        schema_file.write_text(json.dumps(schema), encoding="utf-8")
        args = ["exec", "--json", "--ephemeral", "--ignore-user-config", "--ignore-rules"]
        args += ["--skip-git-repo-check", "--sandbox", "read-only", "--web-search", "disabled"]
        args += ["--color", "never", "-C", str(cwd), "-m", model]
        args += ["--output-schema", str(schema_file)]
        for setting in (f"model_instructions_file={json.dumps(str(instructions))}", *_CONFIG):
            args += ["-c", setting]
        for feature in _DISABLED_FEATURES:
            args += ["--disable", feature]
        result = _run([*args, "-"], cwd, stdin=prompt, timeout=REPLY_TIMEOUT_SEC)
    return _parse_reply(result)


def _run(
    args: list[str], cwd: Path, *, timeout: float, stdin: str = ""
) -> subprocess.CompletedProcess[str]:
    executable = shutil.which("codex")
    if executable is None:
        raise CodexError(_NOT_INSTALLED)
    env = {name: os.environ[name] for name in (*_ENV_NAMES, "CODEX_HOME") if name in os.environ}
    try:
        return subprocess.run(
            [executable, *args],
            input=stdin,
            cwd=cwd,
            env=env,
            timeout=timeout,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise CodexError(f"Codex CLI timed out after {timeout:g}s") from exc
    except OSError as exc:
        raise CodexError(f"could not start Codex CLI: {exc.strerror}") from exc


def _parse_reply(result: subprocess.CompletedProcess[str]) -> CodexReply:
    text: str | None = None
    failure: str | None = None
    completed: dict[str, Any] | None = None
    for event in _events(result.stdout):
        match event:
            case {"type": "item.completed", "item": {"type": "agent_message", "text": str(body)}}:
                text = body
            case {"type": "turn.completed"}:
                completed = event
            case {"type": "turn.failed", "error": {"message": str(message)}}:
                failure = message
            case {"type": "error", "message": str(message)}:
                failure = message
    if result.returncode != 0:
        raise CodexError(failure or f"Codex CLI exited with status {result.returncode}")
    if completed is None or not text:
        raise CodexError(failure or "Codex CLI returned no reply")
    usage = completed.get("usage") or {}
    return CodexReply(text, usage.get("input_tokens"), usage.get("output_tokens"))


def _events(stdout: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events
