"""Extraction on a ChatGPT plan: one contained `codex exec` call through the signed-in CLI.

The official tool makes the request; podsave never reads its credentials. Transcripts are
untrusted text, so each call runs in an empty private directory with user config, project
instructions, skills, tools that reach the machine, web search and session history off,
and with an environment that leaves out provider API keys. Codex still adds the global
`AGENTS.md` from its home directory; it has no switch for that.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from podsave.errors import PodsaveError

SIGN_IN_TIMEOUT_SEC = 15
REPLY_TIMEOUT_SEC = 600
# WHY: Codex loads the full instructions of any installed skill a prompt names as `$skill`, and has
# no switch for it. An invisible joiner after the `$` keeps the text readable and unmatched.
_JOINER = "\u2060"
_NOT_INSTALLED = "Codex CLI is not installed or not on PATH"
_ENV_NAMES = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR")
_STOP_SIGNALS = (signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)
_CONFIG = (
    "project_doc_max_bytes=0",
    "skills.include_instructions=false",
    'history.persistence="none"',
    'approval_policy="never"',
)
# WHY: the call ignores user config, so it reads the login from Codex's default file store, and
# the sign-in check must read the same one. "auto" is unsafe: saving a refreshed login to the
# keyring deletes the file the user's own Codex reads.
_LOGIN_STORE = ("-c", 'cli_auth_credentials_store="file"')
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
_FEATURES_OFF = tuple(arg for name in _DISABLED_FEATURES for arg in ("--disable", name))


class CodexError(PodsaveError):
    pass


@dataclass(frozen=True)
class CodexReply:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None


def access_problem(model: str) -> str | None:
    """Return why a ChatGPT plan can't be used here, or None when it can. Sends no content."""
    try:
        with _private_directory() as cwd:
            args = ["login", "status", *_LOGIN_STORE, *_FEATURES_OFF]
            status = _run(args, cwd, timeout=SIGN_IN_TIMEOUT_SEC)
            usage = _run(["exec", "--help"], cwd, timeout=SIGN_IN_TIMEOUT_SEC)
            catalog = _run(["debug", "models", *_LOGIN_STORE], cwd, timeout=SIGN_IN_TIMEOUT_SEC)
            call_args = _call_args(cwd, system="", schema={}, model="")
    except CodexError as exc:
        return str(exc)
    report = f"{status.stdout}\n{status.stderr}".strip()
    if "not logged in" in report.lower():
        return "Codex CLI is not signed in"
    if status.returncode != 0:
        return f"Codex CLI could not report its sign-in: {report or status.returncode}"
    if "logged in using chatgpt" not in report.lower():
        return "Codex CLI is signed in, but not with ChatGPT"
    supported = set(re.findall(r"--[\w-]+", usage.stdout))
    missing = [arg for arg in call_args if arg.startswith("--") and arg not in supported]
    if missing:
        return f"this Codex CLI version does not support {', '.join(dict.fromkeys(missing))}"
    offered = _offered_models(catalog)
    if offered and model not in offered:
        return f"Codex CLI does not offer {model!r} on this plan"
    return None


def _offered_models(catalog: subprocess.CompletedProcess[str]) -> set[str]:
    """Models this account can use, or an empty set when Codex can't say."""
    try:
        models = json.loads(catalog.stdout)["models"]
        return {model["slug"] for model in models} if catalog.returncode == 0 else set()
    except ValueError, KeyError, TypeError:
        return set()


def complete(prompt: str, *, system: str, schema: dict[str, Any], model: str) -> CodexReply:
    """Return the model's reply, shaped by `schema`, or raise CodexError."""
    # WHY: transcription can take long enough for the login chosen before it to change, and a call
    # on an API-key login would be paid. forced_login_method would sign the user out instead.
    if problem := access_problem(model):
        raise CodexError(problem)
    with _private_directory() as cwd:
        args = _call_args(cwd, system=system, schema=schema, model=model)
        text = re.sub(r"\$(?=[\w:-])", f"${_JOINER}", prompt)
        result = _run(args, cwd, stdin=text, timeout=REPLY_TIMEOUT_SEC)
    return _parse_reply(result)


@contextlib.contextmanager
def _private_directory() -> Iterator[Path]:
    try:
        with tempfile.TemporaryDirectory(prefix="podsave-codex-") as directory:
            yield Path(directory)
    except OSError as exc:
        raise CodexError(f"could not use a temporary directory for Codex: {exc}") from exc


def _call_args(cwd: Path, *, system: str, schema: dict[str, Any], model: str) -> list[str]:
    instructions = cwd / "instructions.md"
    instructions.write_text(system, encoding="utf-8")
    schema_file = cwd / "schema.json"
    schema_file.write_text(json.dumps(schema), encoding="utf-8")
    args = ["exec", "--json", "--ephemeral", "--ignore-user-config", "--ignore-rules"]
    args += ["--skip-git-repo-check", "--sandbox", "read-only", "--web-search", "disabled"]
    args += ["--no-subagents", "--color", "never", "-C", str(cwd), "-m", model]
    args += ["--output-schema", str(schema_file)]
    for setting in (f"model_instructions_file={json.dumps(str(instructions))}", *_CONFIG):
        args += ["-c", setting]
    return [*args, *_LOGIN_STORE, *_FEATURES_OFF, "-"]


def _environment() -> dict[str, str]:
    env = {name: os.environ[name] for name in _ENV_NAMES if name in os.environ}
    if home := os.environ.get("CODEX_HOME"):
        env["CODEX_HOME"] = str(Path(home).absolute())
    return env


@contextlib.contextmanager
def _exit_on_stop_signals() -> Iterator[None]:
    """Turn a signal that would end this process at once into an exit that cleans up first."""

    def leave(signum: int, _frame: object) -> None:
        raise SystemExit(128 + signum)

    # WHY: a signal set to be ignored (nohup) or handled elsewhere keeps that meaning, and Python
    # allows signal handlers only on the main thread.
    on_main_thread = threading.current_thread() is threading.main_thread()
    signals = [
        signum
        for signum in _STOP_SIGNALS
        if on_main_thread and signal.getsignal(signum) is signal.SIG_DFL
    ]
    for signum in signals:
        signal.signal(signum, leave)
    try:
        yield
    finally:
        for signum in signals:
            signal.signal(signum, signal.SIG_DFL)


def _run(
    args: list[str], cwd: Path, *, timeout: float, stdin: str = ""
) -> subprocess.CompletedProcess[str]:
    executable = shutil.which("codex")
    if executable is None:
        raise CodexError(_NOT_INSTALLED)
    command = [str(Path(executable).absolute()), *args]
    with _exit_on_stop_signals():
        return _run_group(command, cwd, timeout=timeout, stdin=stdin)


def _run_group(
    command: list[str], cwd: Path, *, timeout: float, stdin: str
) -> subprocess.CompletedProcess[str]:
    try:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=_environment(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            start_new_session=True,
        )
    except OSError as exc:
        raise CodexError(f"could not start Codex CLI: {exc.strerror}") from exc
    with process:
        try:
            stdout, stderr = process.communicate(stdin, timeout=timeout)
        except BaseException as exc:
            # WHY: `codex` can be a launcher script; stop the CLI it started as well. macOS
            # reports a permission error for a group whose last process has just exited.
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(process.pid, signal.SIGKILL)
            if isinstance(exc, subprocess.TimeoutExpired):
                raise CodexError(f"Codex CLI timed out after {timeout:g}s") from exc
            raise
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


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
    text = text.replace(_JOINER, "").replace("\\u2060", "")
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
