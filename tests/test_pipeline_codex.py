from __future__ import annotations

import itertools
import json
import tempfile
from pathlib import Path

import pytest
from codex_stub import SIGNED_IN, SIGNED_OUT, CodexStub, answer, events

from podsave.pipeline import codex

_SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}}


def _complete() -> codex.CodexReply:
    return codex.complete("the transcript", system="the rules", schema=_SCHEMA, model="gpt-test")


def test_signed_in_with_chatgpt_is_usable(codex_stub: CodexStub) -> None:
    codex_stub.script(login=SIGNED_IN)
    assert codex.sign_in_problem() is None


@pytest.mark.parametrize(
    ("login", "expected"),
    [
        (SIGNED_OUT, "not signed in"),
        ({"stderr": "Logged in using an API key - sk-***\n"}, "not with ChatGPT"),
        ({"sleep": 5}, "timed out"),
    ],
)
def test_unusable_sign_in_is_explained(
    login: dict, expected: str, codex_stub: CodexStub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(codex, "SIGN_IN_TIMEOUT_SEC", 1)
    codex_stub.script(login=login)
    problem = codex.sign_in_problem()
    assert problem is not None
    assert expected in problem


def test_codex_too_old_for_the_contained_call_is_unusable(codex_stub: CodexStub) -> None:
    codex_stub.script(login=SIGNED_IN, help={"stdout": "--ephemeral --ignore-user-config"})
    problem = codex.sign_in_problem() or ""
    assert "too old" in problem
    assert "--output-schema, --web-search" in problem


def test_missing_codex_is_explained(codex_stub: CodexStub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(codex_stub.directory / "nowhere"))
    assert "not installed" in (codex.sign_in_problem() or "")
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
