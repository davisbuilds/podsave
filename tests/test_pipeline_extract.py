from __future__ import annotations

import json
from datetime import date
from typing import Any

import pytest
from codex_stub import SIGNED_IN, CodexStub, answer, events

from podsave.errors import ConfigInvalidError
from podsave.models import ExtractionSettings, Insight, VideoMeta
from podsave.pipeline import extract

_API = extract.ExtractionAccess(api_key="k")


def _meta() -> VideoMeta:
    return VideoMeta(
        video_id="QVJcdfkRpH8",
        url="https://youtu.be/QVJcdfkRpH8",
        title="Test",
        channel="Ch",
        published=date(2026, 4, 17),
        duration_sec=1180,
    )


def test_format_utterances_speaker_and_seconds() -> None:
    raw = {
        "utterances": [
            {"speaker": "A", "start": 400, "end": 1000, "text": "Hello there."},
            {"speaker": "B", "start": 12_500, "end": 14_000, "text": "General Kenobi."},
        ]
    }
    text = extract._format_utterances(raw)
    assert "[A @ 0s] Hello there." in text
    assert "[B @ 12s] General Kenobi." in text


def test_format_utterances_falls_back_to_plain_text() -> None:
    raw = {"text": "No utterances here."}
    text = extract._format_utterances(raw)
    assert text == "[A @ 0s] No utterances here."


def test_format_utterances_empty() -> None:
    assert extract._format_utterances({}) == ""


@pytest.mark.parametrize("has_usage", [True, False])
def test_extract_parses_openai_response(monkeypatch: pytest.MonkeyPatch, has_usage: bool) -> None:
    raw_transcript = {
        "utterances": [
            {"speaker": "A", "start": 0, "end": 500, "text": "Hello."},
        ]
    }

    class _Usage:
        prompt_tokens = 1234
        completion_tokens = 56

    class _Message:
        parsed = extract._ExtractionPayload(
            items=[
                extract._ExtractedItem(
                    kind="insight", text="A thing.", rank=1, context="Matters because."
                ),
                extract._ExtractedItem(
                    kind="quote",
                    text="Exact words.",
                    speaker="A",
                    start_ms=500,
                    rank=2,
                ),
            ]
        )

    class _Choice:
        message = _Message()

    class _Completion:
        model = "gpt-5.4-mini-2026-03-17"
        choices = [_Choice()]
        usage = _Usage() if has_usage else None

    class _FakeParseEndpoint:
        def parse(self, *args: Any, **kwargs: Any) -> _Completion:
            return _Completion()

    class _FakeCompletions:
        parse = _FakeParseEndpoint().parse

    class _FakeChat:
        completions = _FakeCompletions()

    class _FakeClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.chat = _FakeChat()

    monkeypatch.setattr(extract, "OpenAI", _FakeClient)

    result = extract.extract(
        raw_transcript,
        _meta(),
        access=extract.ExtractionAccess(api_key="sk-test"),
        model="gpt-5.4-mini",
    )

    assert len(result.items) == 2
    assert result.items[0].rank == 1
    assert result.items[0].kind == "insight"
    assert result.items[1].kind == "quote"
    assert result.items[1].start_ms == 500
    assert result.model == "gpt-5.4-mini-2026-03-17"
    assert result.prompt_version == "v2"
    assert result.input_tokens == (1234 if has_usage else None)
    assert result.output_tokens == (56 if has_usage else None)


def test_extract_raises_on_empty_transcript() -> None:
    with pytest.raises(extract.ExtractionError):
        extract.extract({}, _meta(), access=_API, model="gpt-5.4-mini")


def test_refine_quote_timestamps_snaps_to_word_start() -> None:
    words = [
        {"text": "The", "start": 10_000},
        {"text": "world", "start": 10_200},
        {"text": "is", "start": 10_400},
        {"text": "a", "start": 10_500},
        {"text": "dynamic", "start": 10_600},
        {"text": "mess.", "start": 10_800},
        {"text": "Later", "start": 450_000},
        {"text": "on,", "start": 450_400},
        {"text": "he", "start": 450_800},
        {"text": "said", "start": 451_000},
        {"text": "something", "start": 451_200},
        {"text": "quotable", "start": 451_500},
        {"text": "here.", "start": 451_800},
    ]
    items = [
        Insight(kind="insight", text="not a quote", start_ms=0, rank=1),
        Insight(
            kind="quote",
            text="The world is a dynamic mess.",
            speaker="A",
            start_ms=0,
            rank=2,
        ),
        Insight(
            kind="quote",
            text="he said something quotable here",
            speaker="A",
            start_ms=450_000,
            rank=3,
        ),
    ]
    extract._refine_quote_timestamps(items, words)
    assert items[0].start_ms == 0
    assert items[1].start_ms == 10_000
    assert items[2].start_ms == 450_800


def test_refine_quote_timestamps_maps_contraction_tokens_to_original_words() -> None:
    words = [
        {"text": "Warm-up", "start": 599_000},
        {"text": "I", "start": 600_200},
        {"text": "don't", "start": 600_400},
        {"text": "...", "start": 600_500},
        {"text": "think", "start": 600_600},
        {"text": "scaling", "start": 600_800},
        {"text": "works", "start": 601_000},
        {"text": "like", "start": 601_200},
        {"text": "that.", "start": 601_400},
    ]
    item = Insight(
        kind="quote", text="I don't think scaling works like that.", start_ms=590_000, rank=1
    )
    extract._refine_quote_timestamps([item], words)
    assert item.start_ms == 600_200


@pytest.mark.parametrize(
    ("text", "start_ms", "occurrences", "expected"),
    [
        (
            "we need better tools for everyone today now",
            3_000_000,
            [
                (10_300, "we need better tools already exist"),
                (3_000_200, "we need better tools already exist"),
            ],
            3_000_200,
        ),
        (
            "we need better tools for everyone today now",
            3_000_000,
            [(10_300, "we need better tools already exist")],
            3_000_000,
        ),
        (
            "we need better tools for everyone today now",
            3_000_000,
            [
                (10_300, "we need better tools for everyone today now"),
                (3_000_200, "we need better tools for everyone today now"),
            ],
            3_000_200,
        ),
        (
            "we need better tools for everyone today now",
            3_000_000,
            [
                (10_300, "we need better tools for everyone today now"),
                (3_000_200, "we need better tools already exist"),
            ],
            10_300,
        ),
        (
            "we need better tools",
            3_000_000,
            [(3_000_200, "we need better tools"), (2_999_800, "we need better tools")],
            3_000_200,
        ),
        (
            "we need better tools for everyone today now",
            3_000_000,
            [
                (3_000_200, "we need better tools for everyone today now"),
                (2_999_800, "we need better tools for everyone today now"),
            ],
            3_000_200,
        ),
        (
            "we need better tools",
            0,
            [(100_000, "we need better tools"), (200, "we need better tools")],
            200,
        ),
        ("we need better tools", 0, [(450_800, "we need better tools")], 0),
        (
            "we need better tools",
            1_000_000,
            [(1_000_000.9, "we need better tools"), (999_999.9, "we need better tools")],
            999_999,
        ),
        (
            "we need better tools for everyone today now",
            1_000_000,
            [
                (1_000_000.9, "we need better tools for everyone today now"),
                (999_999.9, "we need better tools for everyone today now"),
            ],
            999_999,
        ),
        ("we need better tools", 1_000_000, [(1_300_000.9, "we need better tools")], 1_000_000),
        ("we need better tools", 1_000_000, [(699_999.9, "we need better tools")], 1_000_000),
        ("we need better tools", 900, [(0, "we need better tools")], 0),
        (
            "we need better tools",
            None,
            [(450_800, "we need better tools"), (200, "we need better tools")],
            450_800,
        ),
        (
            "we need better tools for everyone today now",
            None,
            [
                (200, "we need better tools already exist"),
                (450_800, "we need better tools for everyone today now"),
                (500_000, "we need better tools for everyone today now"),
            ],
            450_800,
        ),
    ],
    ids=[
        "nearby-fallback",
        "distant-fallback",
        "nearest-eight-tokens",
        "eight-tokens-before-nearer-fallback",
        "fallback-tie",
        "eight-token-tie",
        "zero-anchor",
        "zero-rejects-distant-fallback",
        "fractional-nearest-fallback",
        "fractional-nearest-eight-tokens",
        "fractional-positive-distance-limit",
        "fractional-negative-distance-limit",
        "zero-word-timestamp",
        "none-first-fallback",
        "none-prefers-first-eight-token-match",
    ],
)
def test_refine_quote_timestamps_selects_matching_occurrence(
    text: str,
    start_ms: int | None,
    occurrences: list[tuple[int | float, str]],
    expected: int,
) -> None:
    words = [
        {"text": word, "start": start} for start, phrase in occurrences for word in phrase.split()
    ]
    item = Insight(kind="quote", text=text, start_ms=start_ms, rank=1)
    extract._refine_quote_timestamps([item], words)
    assert item.start_ms == expected


@pytest.mark.parametrize(
    ("distance", "expected_fallback"),
    [(-300_001, 1_000_000), (-300_000, 700_000), (300_000, 1_300_000), (300_001, 1_000_000)],
)
def test_refine_quote_timestamps_limits_only_four_token_matches(
    distance: int,
    expected_fallback: int,
) -> None:
    words = [
        {"text": word, "start": 1_000_000 + distance}
        for word in ["we", "need", "better", "tools", "for", "everyone", "today", "now"]
    ]
    items = [
        Insight(kind="quote", text="we need better tools", start_ms=1_000_000, rank=1),
        Insight(
            kind="quote",
            text="we need better tools for everyone today now",
            start_ms=1_000_000,
            rank=2,
        ),
    ]
    extract._refine_quote_timestamps(items, words)
    assert items[0].start_ms == expected_fallback
    assert items[1].start_ms == 1_000_000 + distance


@pytest.mark.parametrize("invalid_start", [None, "unknown"])
@pytest.mark.parametrize("start_ms", [1_000_000, None])
@pytest.mark.parametrize("prefix_length", [4, 8])
def test_refine_quote_timestamps_handles_missing_match_timestamps(
    invalid_start: str | None,
    start_ms: int | None,
    prefix_length: int,
) -> None:
    text = "we need better tools for everyone today now"
    phrase = text.split()[:prefix_length]
    words = [
        {"text": word, "start": start} for start in (invalid_start, 1_000_200) for word in phrase
    ]
    item = Insight(kind="quote", text=text, start_ms=start_ms, rank=1)
    extract._refine_quote_timestamps([item], words)
    assert item.start_ms == (None if start_ms is None else 1_000_200)


def test_refine_quote_timestamps_uses_fallback_without_usable_eight_token_match() -> None:
    text = "we need better tools for everyone today now"
    words = [{"text": word} for word in text.split()]
    words += [
        {"text": word, "start": 1_000_200}
        for word in ["we", "need", "better", "tools", "already", "exist"]
    ]
    item = Insight(kind="quote", text=text, start_ms=1_000_000, rank=1)
    extract._refine_quote_timestamps([item], words)
    assert item.start_ms == 1_000_200


def test_refine_quote_timestamps_uses_original_word_start_inside_contraction() -> None:
    words = [
        {"text": "can't", "start": 1_000.9},
        {"text": "do", "start": 1_100},
        {"text": "this", "start": 1_200},
        {"text": "today", "start": 1_300},
    ]
    item = Insight(kind="quote", text="t do this today", start_ms=900, rank=1)
    extract._refine_quote_timestamps([item], words)
    assert item.start_ms == 1_000


@pytest.mark.parametrize("text", ["", "...", "we need better", "unmatched text stays unchanged"])
def test_refine_quote_timestamps_preserves_unmatched_or_short_quotes(text: str) -> None:
    words = [{"text": word, "start": 1_000} for word in ["we", "need", "better", "tools"]]
    item = Insight(kind="quote", text=text, start_ms=900, rank=1)
    extract._refine_quote_timestamps([item], words)
    assert item.start_ms == 900


@pytest.mark.parametrize("kind", ["insight", "spicy_take"])
def test_refine_quote_timestamps_preserves_matching_non_quotes(kind: str) -> None:
    text = "we need better tools"
    words = [{"text": word, "start": 1_000} for word in text.split()]
    item = Insight(kind=kind, text=text, start_ms=900, rank=1)
    extract._refine_quote_timestamps([item], words)
    assert item.start_ms == 900


def test_refine_quote_timestamps_leaves_start_when_no_match() -> None:
    words = [{"text": "unrelated", "start": 5_000}, {"text": "words", "start": 5_200}]
    items = [
        Insight(kind="quote", text="completely different content", start_ms=12_345, rank=1),
    ]
    extract._refine_quote_timestamps(items, words)
    assert items[0].start_ms == 12_345


def test_refine_quote_timestamps_no_words_is_noop() -> None:
    items = [Insight(kind="quote", text="anything", start_ms=999, rank=1)]
    extract._refine_quote_timestamps(items, [])
    assert items[0].start_ms == 999


def test_extract_returns_speaker_map(monkeypatch: pytest.MonkeyPatch) -> None:
    raw_transcript = {"utterances": [{"speaker": "A", "start": 0, "text": "Hi."}]}

    class _Usage:
        prompt_tokens = 1
        completion_tokens = 1

    class _Message:
        parsed = extract._ExtractionPayload(
            items=[extract._ExtractedItem(kind="insight", text="x", rank=1)],
            speakers=[
                extract._SpeakerLabel(label="A", name="Andrew Huberman", confidence="high"),
                extract._SpeakerLabel(label="B", name="Lex", confidence="low"),
                extract._SpeakerLabel(label="C", name=None, confidence=None),
            ],
        )

    class _Choice:
        message = _Message()

    class _Completion:
        model = "gpt-5.4-mini-2026-03-17"
        choices = [_Choice()]
        usage = _Usage()

    class _FakeClient:
        def __init__(self, *a: Any, **kw: Any) -> None:
            self.chat = type(
                "_C",
                (),
                {
                    "completions": type(
                        "_Comp",
                        (),
                        {"parse": staticmethod(lambda *a, **kw: _Completion())},
                    )
                },
            )()

    monkeypatch.setattr(extract, "OpenAI", _FakeClient)
    result = extract.extract(raw_transcript, _meta(), access=_API, model="m")

    assert result.speakers == {"A": "Andrew Huberman", "B": "Lex (?)"}
    assert "C" not in result.speakers
    assert result.prompt_version == "v2"


def _install_fake_openai(
    monkeypatch: pytest.MonkeyPatch,
    payload: extract._ExtractionPayload,
) -> dict[str, Any]:
    """Install a fake OpenAI client that records the kwargs of each parse() call."""
    captured: dict[str, Any] = {}

    class _Usage:
        prompt_tokens = 1
        completion_tokens = 1

    class _Message:
        parsed = payload

    class _Choice:
        message = _Message()

    class _Completion:
        model = "gpt-5.4-mini-2026-03-17"
        choices = [_Choice()]
        usage = _Usage()

    def _parse(*args: Any, **kwargs: Any) -> _Completion:
        captured.update(kwargs)
        return _Completion()

    class _FakeClient:
        def __init__(self, *a: Any, **kw: Any) -> None:
            self.chat = type(
                "_C",
                (),
                {"completions": type("_Comp", (), {"parse": staticmethod(_parse)})},
            )()

    monkeypatch.setattr(extract, "OpenAI", _FakeClient)
    return captured


def test_extract_appends_focus_addendum_to_system_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = extract._ExtractionPayload(
        items=[extract._ExtractedItem(kind="insight", text="x", rank=1)]
    )
    captured = _install_fake_openai(monkeypatch, payload)
    raw = {"utterances": [{"speaker": "A", "start": 0, "text": "Hi."}]}

    extract.extract(raw, _meta(), access=_API, model="m", focus="career advice")

    system_msg = captured["messages"][0]["content"]
    assert "career advice" in system_msg
    assert "focus this extraction on" in system_msg.lower()


def test_extract_omits_focus_addendum_when_none(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = extract._ExtractionPayload(
        items=[extract._ExtractedItem(kind="insight", text="x", rank=1)]
    )
    captured = _install_fake_openai(monkeypatch, payload)
    raw = {"utterances": [{"speaker": "A", "start": 0, "text": "Hi."}]}

    extract.extract(raw, _meta(), access=_API, model="m")

    system_msg = captured["messages"][0]["content"]
    assert "focus this extraction on" not in system_msg.lower()


def test_extract_records_focus_on_result(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = extract._ExtractionPayload(
        items=[extract._ExtractedItem(kind="insight", text="x", rank=1)]
    )
    _install_fake_openai(monkeypatch, payload)
    raw = {"utterances": [{"speaker": "A", "start": 0, "text": "Hi."}]}

    result = extract.extract(raw, _meta(), access=_API, model="m", focus="career advice")
    assert result.focus == "career advice"

    result_unfocused = extract.extract(raw, _meta(), access=_API, model="m")
    assert result_unfocused.focus is None


def test_extract_returns_empty_items_when_focus_unmatched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = extract._ExtractionPayload(items=[])
    _install_fake_openai(monkeypatch, payload)
    raw = {"utterances": [{"speaker": "A", "start": 0, "text": "Hi."}]}

    result = extract.extract(raw, _meta(), access=_API, model="m", focus="quantum biology")
    assert result.items == []
    assert result.focus == "quantum biology"


def test_extract_rejects_unknown_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    raw_transcript = {"utterances": [{"speaker": "A", "start": 0, "text": "x"}]}

    class _Parsed:
        parsed = extract._ExtractionPayload(
            items=[extract._ExtractedItem(kind="bogus", text="x", rank=1)]
        )

    class _Choice:
        message = _Parsed()

    class _Completion:
        model = "gpt-5.4-mini-2026-03-17"
        choices = [_Choice()]
        usage = None

    class _FakeClient:
        def __init__(self, *a: Any, **kw: Any) -> None:
            self.chat = type(
                "_C",
                (),
                {
                    "completions": type(
                        "_Comp",
                        (),
                        {"parse": staticmethod(lambda *a, **kw: _Completion())},
                    )
                },
            )()

    monkeypatch.setattr(extract, "OpenAI", _FakeClient)
    with pytest.raises(extract.ExtractionError):
        extract.extract(raw_transcript, _meta(), access=_API, model="m")


def _settings(auth: str, api_key: str | None) -> ExtractionSettings:
    return ExtractionSettings(
        openai_api_key=api_key, extraction_auth=auth, extraction_model="gpt-test"
    )


@pytest.mark.parametrize("api_key", ["sk-test", None])
@pytest.mark.parametrize("auth", ["auto", "subscription"])
def test_signed_in_codex_is_used_before_the_api_key(
    auth: str, api_key: str | None, codex_stub: CodexStub
) -> None:
    codex_stub.script(login=SIGNED_IN)
    access = extract.resolve_access(_settings(auth, api_key))
    assert access.api_key is None
    assert access.fallback_reason is None


def test_auto_falls_back_to_the_api_key_and_says_why(codex_stub: CodexStub) -> None:
    access = extract.resolve_access(_settings("auto", "sk-test"))
    assert access.api_key == "sk-test"
    assert "not signed in" in (access.fallback_reason or "")


def test_auto_uses_the_key_for_a_pinned_model_the_plan_does_not_offer(
    codex_stub: CodexStub,
) -> None:
    codex_stub.script()
    settings = _settings("auto", "sk-test")
    settings.extraction_model = "gpt-5.4-mini"
    access = extract.resolve_access(settings)
    assert access.api_key == "sk-test"
    assert "does not offer 'gpt-5.4-mini'" in (access.fallback_reason or "")

    settings.openai_api_key = None
    with pytest.raises(ConfigInvalidError, match=r"remove the \[extraction\] model line"):
        extract.resolve_access(settings)


def test_api_key_auth_never_consults_codex(codex_stub: CodexStub) -> None:
    codex_stub.script(login=SIGNED_IN)
    access = extract.resolve_access(_settings("api_key", "sk-test"))
    assert access == extract.ExtractionAccess(api_key="sk-test")
    assert codex_stub.calls("login") == []


@pytest.mark.parametrize(("auth", "api_key"), [("auto", None), ("subscription", "sk-test")])
def test_no_usable_access_names_the_ways_forward(
    auth: str, api_key: str | None, codex_stub: CodexStub
) -> None:
    with pytest.raises(ConfigInvalidError) as caught:
        extract.resolve_access(_settings(auth, api_key))
    message = str(caught.value)
    assert "not signed in" in message
    assert "codex login" in message
    assert "openai" in message


def test_extract_on_a_subscription_matches_the_api_result(codex_stub: CodexStub) -> None:
    payload = {
        "items": [
            {
                "kind": "quote",
                "text": "Exact words.",
                "speaker": "A",
                "start_ms": 500,
                "context": None,
                "rank": 2,
            },
            {
                "kind": "insight",
                "text": "A thing.",
                "speaker": None,
                "start_ms": None,
                "context": "Matters.",
                "rank": 1,
            },
        ],
        "speakers": [{"label": "A", "name": "Ada", "confidence": "low"}],
    }
    codex_stub.script(exec=answer(json.dumps(payload)))
    result = extract.extract(
        {"utterances": [{"speaker": "A", "start": 0, "text": "Hello."}]},
        _meta(),
        access=extract.ExtractionAccess(),
        model="gpt-test",
        focus="careers",
    )
    assert [item.kind for item in result.items] == ["insight", "quote"]
    assert result.speakers == {"A": "Ada (?)"}
    assert result.focus == "careers"
    assert (result.model, result.input_tokens, result.output_tokens) == ("gpt-test", 900, 80)

    (call,) = codex_stub.calls("exec")
    assert "[A @ 0s] Hello." in call["stdin"]
    assert "**careers**" in call["instructions"]
    schema = json.loads(call["schema"])
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["items", "speakers"]
    assert schema["$defs"]["_ExtractedItem"]["required"] == [
        "kind",
        "text",
        "speaker",
        "start_ms",
        "context",
        "rank",
    ]


def test_malformed_subscription_reply_keeps_its_usage(codex_stub: CodexStub) -> None:
    codex_stub.script(exec=answer('{"items": "none"}'))
    with pytest.raises(extract.ExtractionError, match="did not match") as caught:
        extract.extract(
            {"text": "Hello."}, _meta(), access=extract.ExtractionAccess(), model="gpt-test"
        )
    assert caught.value.usage is not None
    assert caught.value.usage.input_tokens == 900


def test_failed_subscription_call_explains_how_to_switch(codex_stub: CodexStub) -> None:
    failure = {"type": "turn.failed", "error": {"message": "model is not supported"}}
    codex_stub.script(exec=events(failure, code=1))
    with pytest.raises(extract.ExtractionError) as caught:
        extract.extract(
            {"text": "Hello."}, _meta(), access=extract.ExtractionAccess(), model="gpt-test"
        )
    message = str(caught.value)
    assert "model is not supported" in message
    assert "gpt-test" in message
    assert 'auth = "api_key"' in message
