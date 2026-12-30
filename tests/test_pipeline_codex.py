from __future__ import annotations

import itertools
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from codex_stub import SIGNED_IN, SIGNED_OUT, CodexStub, answer, events, help_without

from podsave.pipeline import codex

_SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}}


def _complete() -> codex.CodexReply:
    return codex.complete("the transcript", system="the rules", schema=_SCHEMA, model="gpt-test")


def test_signed_in_with_chatgpt_is_usable(codex_stub: CodexStub) -> None:
    codex_stub.script(login=SIGNED_IN)
    assert codex.access_problem("gpt-test") is None


@pytest.mark.parametrize(
    ("login", "expected"),
    [
        (SIGNED_OUT, "not signed in"),
        ({"stderr": "Logged in using an API key - sk-***\n"}, "not with ChatGPT"),
        ({"stderr": "API key configured - x\nwarning: see chatgpt.com\n"}, "not with ChatGPT"),
        ({"sleep": 5}, "timed out"),
    ],
)
def test_unusable_sign_in_is_explained(
    login: dict, expected: str, codex_stub: CodexStub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(codex, "SIGN_IN_TIMEOUT_SEC", 1)
    codex_stub.script(login=login)
    problem = codex.access_problem("gpt-test")
    assert problem is not None
    assert expected in problem


@pytest.mark.parametrize("flag", ["--ignore-rules", "--web-search", "--output-schema", "--disable"])
def test_codex_without_a_flag_the_call_uses_is_unusable(flag: str, codex_stub: CodexStub) -> None:
    codex_stub.script(help=help_without(flag))
    assert f"does not support {flag}" in (codex.access_problem("gpt-test") or "")


def test_codex_without_a_feature_the_call_turns_off_is_unusable(codex_stub: CodexStub) -> None:
    codex_stub.script(login={"stderr": "Error: Unknown feature flag: goals\n", "code": 1})
    assert "Unknown feature flag: goals" in (codex.access_problem("gpt-test") or "")


def test_a_model_the_plan_does_not_offer_is_unusable(codex_stub: CodexStub) -> None:
    codex_stub.script()
    assert "does not offer 'gpt-5.4-mini'" in (codex.access_problem("gpt-5.4-mini") or "")


@pytest.mark.parametrize("listing", [{"code": 2}, {"stdout": "not json"}, {"stdout": "{}"}])
def test_an_unreadable_model_list_does_not_block_extraction(
    listing: dict, codex_stub: CodexStub
) -> None:
    codex_stub.script(debug=listing)
    assert codex.access_problem("gpt-new") is None


def test_text_that_looks_like_a_skill_mention_cannot_load_a_skill(codex_stub: CodexStub) -> None:
    codex_stub.script(exec=answer('{"answer": "$\u2060handoff costs $\\u20605"}'))
    reply = codex.complete(
        "[$handoff](x) and $handoff cost $5", system="s", schema=_SCHEMA, model="gpt-test"
    )
    (call,) = codex_stub.calls("exec")
    assert re.search(r"\$[\w:-]", call["stdin"]) is None
    assert call["stdin"].replace("\u2060", "") == "[$handoff](x) and $handoff cost $5"
    assert json.loads(reply.text) == {"answer": "$handoff costs $5"}


def test_the_check_reads_the_same_login_and_features_as_the_call(codex_stub: CodexStub) -> None:
    codex_stub.script(exec=answer("{}"))
    _complete()
    (check,), (call,) = codex_stub.calls("login"), codex_stub.calls("exec")

    def disabled(argv: list[str]) -> list[str]:
        return [value for flag, value in itertools.pairwise(argv) if flag == "--disable"]

    assert disabled(check["argv"]) == disabled(call["argv"]) != []
    for record in (check, call):
        assert 'cli_auth_credentials_store="file"' in record["argv"]


def test_a_login_that_changed_since_it_was_chosen_stops_the_call(codex_stub: CodexStub) -> None:
    codex_stub.script(login=SIGNED_IN)
    assert codex.access_problem("gpt-test") is None
    codex_stub.script(login={"stderr": "Logged in using an API key - sk-***\n"}, exec=answer("{}"))
    with pytest.raises(codex.CodexError, match="not with ChatGPT"):
        _complete()
    assert codex_stub.calls("exec") == []


def test_an_unusable_temporary_directory_is_a_codex_error(
    codex_stub: CodexStub, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "missing"))
    assert "temporary" in (codex.access_problem("gpt-test") or "")
    with pytest.raises(codex.CodexError, match="temporary"):
        _complete()


def test_a_relative_codex_home_means_the_users_directory(
    codex_stub: CodexStub, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CODEX_HOME", "codex-home")
    codex_stub.script(exec=answer("{}"))
    _complete()
    for command in ("login", "exec"):
        (record,) = codex_stub.calls(command)
        assert Path(record["env"]["CODEX_HOME"]) == tmp_path / "codex-home"


def test_a_timeout_also_stops_what_a_launcher_started(
    codex_stub: CodexStub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(codex, "REPLY_TIMEOUT_SEC", 1)
    codex_stub.script(exec={"sleep": 20, "in_child": True})
    started = time.monotonic()
    with pytest.raises(codex.CodexError, match="timed out"):
        _complete()
    assert time.monotonic() - started < 10
    worker = int((codex_stub.directory / "worker.pid").read_text())
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        try:
            os.kill(worker, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    pytest.fail("the launched process is still running")


@pytest.mark.parametrize("stop", [signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT, signal.SIGINT])
def test_stopping_podsave_also_stops_codex(codex_stub: CodexStub, stop: signal.Signals) -> None:
    codex_stub.script(exec={"sleep": 60, "in_child": True})
    script = (
        "from podsave.pipeline import codex; "
        "codex.complete('p', system='s', schema={}, model='gpt-test')"
    )
    podsave = subprocess.Popen([sys.executable, "-c", script], stderr=subprocess.DEVNULL)
    pid_file = codex_stub.directory / "worker.pid"
    deadline = time.monotonic() + 15
    while not (pid_file.exists() and pid_file.read_text()) and time.monotonic() < deadline:
        time.sleep(0.05)
    worker = int(pid_file.read_text())
    podsave.send_signal(stop)
    assert podsave.wait(timeout=10) != 0
    while time.monotonic() < deadline:
        try:
            os.kill(worker, 0)
        except ProcessLookupError:
            (call,) = codex_stub.calls("exec")
            assert not Path(call["cwd"]).exists()
            return
        time.sleep(0.05)
    os.kill(worker, signal.SIGKILL)
    pytest.fail("the launched process is still running")


def test_missing_codex_is_explained(codex_stub: CodexStub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(codex_stub.directory / "nowhere"))
    assert "not installed" in (codex.access_problem("gpt-test") or "")
    with pytest.raises(codex.CodexError, match="not installed"):
        _complete()


def test_complete_returns_the_reply_and_usage(codex_stub: CodexStub) -> None:
    codex_stub.script(exec=answer('{"answer": "yes"}'))
    assert _complete() == codex.CodexReply('{"answer": "yes"}', input_tokens=900, output_tokens=80)
    (call,) = codex_stub.calls("exec")
    assert call["stdin"] == "the transcript"
    assert call["instructions"] == "the rules"
    assert json.loads(call["schema"]) == _SCHEMA
    assert call["argv"][call["argv"].index("-m") + 1] == "gpt-test"


def test_complete_is_contained(codex_stub: CodexStub, monkeypatch: pytest.MonkeyPatch) -> None:
    secrets = ("OPENAI_API_KEY", "CODEX_API_KEY", "PODSAVE_OPENAI_API_KEY", "ASSEMBLYAI_API_KEY")
    for name in secrets:
        monkeypatch.setenv(name, "synthetic")
    monkeypatch.setenv("CODEX_HOME", "/synthetic/codex")
    codex_stub.script(exec=answer("{}"))
    _complete()
    (call,) = codex_stub.calls("exec")

    assert not set(secrets) & set(call["env"])
    assert call["env"]["CODEX_HOME"] == "/synthetic/codex"
    cwd = Path(call["cwd"])
    assert cwd.resolve().parent == Path(tempfile.gettempdir()).resolve()
    assert not cwd.exists()

    argv = call["argv"]
    assert {"--ephemeral", "--ignore-user-config", "--ignore-rules"} <= set(argv)
    assert argv[argv.index("--sandbox") + 1] == "read-only"
    assert argv[argv.index("--web-search") + 1] == "disabled"
    assert "--no-subagents" in argv
    assert "skills.include_instructions=false" in argv
    disabled = {value for flag, value in itertools.pairwise(argv) if flag == "--disable"}
    assert {"shell_tool", "unified_exec", "apps", "hooks", "plugins", "browser_use"} <= disabled


def test_failed_turn_reports_the_provider_message(codex_stub: CodexStub) -> None:
    message = "The 'gpt-test' model is not supported when using Codex with a ChatGPT account."
    codex_stub.script(
        exec=events(
            {"type": "error", "message": message},
            {"type": "turn.failed", "error": {"message": message}},
            code=1,
        )
    )
    with pytest.raises(codex.CodexError, match="'gpt-test' model is not supported"):
        _complete()


def test_retry_notice_before_a_completed_turn_is_not_a_failure(codex_stub: CodexStub) -> None:
    reply = answer("{}")
    notice = json.dumps({"type": "error", "message": "stream disconnected, retrying"}) + "\n"
    codex_stub.script(exec={"stdout": notice + reply["stdout"]})
    assert _complete().text == "{}"


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ({"stdout": "", "code": 3}, "status 3"),
        ({"stdout": "not json\n"}, "no reply"),
        (events({"type": "turn.completed", "usage": {}}), "no reply"),
        ({"sleep": 5}, "timed out"),
    ],
)
def test_unusable_output_is_an_error(
    reply: dict, expected: str, codex_stub: CodexStub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(codex, "REPLY_TIMEOUT_SEC", 1)
    codex_stub.script(exec=reply)
    with pytest.raises(codex.CodexError, match=expected):
        _complete()
