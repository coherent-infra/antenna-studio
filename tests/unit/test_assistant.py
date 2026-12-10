"""The design assistant with stand-in clients for every provider: no network, no cost."""

from __future__ import annotations

import json
from importlib.resources import files
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from antenna_studio.assistant import keys, providers
from antenna_studio.assistant.chat import AssistantError, DesignChat, check, extract_spec
from antenna_studio.assistant.prompt import SPEC_FENCE, system_prompt
from antenna_studio.assistant.providers import (
    FALLBACK_BETA,
    PROVIDERS,
    AnthropicBackend,
    GeminiBackend,
    OpenAICompatibleBackend,
    make_backend,
)
from antenna_studio.core.errors import DesignInputError

EXAMPLE = (files("antenna_studio.custom") / "examples" / "inset_patch.json").read_text(encoding="utf-8")


def fenced(spec_text: str) -> str:
    return f"Here is the design.\n```{SPEC_FENCE}\n{spec_text}\n```\nThe patch length is tuned."


def broken_example() -> str:
    data = json.loads(EXAMPLE)
    data["variables"]["iy"]["min"] = 12  # min > value: the checker refuses it
    return json.dumps(data)


# ------------------------------------------------------------------ stand-ins
class FakeAnthropic:
    """``beta.messages.stream`` answering with scripted replies (text, stop_reason)."""

    def __init__(self, *replies: tuple[str, str]) -> None:
        self.replies = list(replies)
        self.requests: list[dict[str, Any]] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    def _stream(self, **kwargs: Any) -> Any:
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        text, stop = self.replies.pop(0)
        thinking = SimpleNamespace(type="thinking", thinking="", signature="s")
        message = SimpleNamespace(
            content=[thinking, SimpleNamespace(type="text", text=text)],
            stop_reason=stop,
            stop_details=SimpleNamespace(explanation="outside the usage policy") if stop == "refusal" else None,
        )

        class Stream:
            text_stream = iter([text])

            def __enter__(self) -> Any:
                return self

            def __exit__(self, *exc: object) -> None:
                return None

            def get_final_message(self) -> Any:
                return message

        return Stream()


class FakeOpenAI:
    """``chat.completions.create(stream=True)`` answering with scripted replies, in chunks."""

    def __init__(self, *replies: tuple[str, str]) -> None:
        self.replies = list(replies)
        self.requests: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs: Any) -> Any:
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        text, finish = self.replies.pop(0)
        half = len(text) // 2

        def chunk(content: str | None, reason: str | None) -> Any:
            delta = SimpleNamespace(content=content)
            return SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason=reason)])

        usage_only = SimpleNamespace(choices=[])
        return iter(
            [chunk("", None), chunk(text[:half], None), chunk(text[half:], None), chunk(None, finish), usage_only]
        )


class FakeGemini:
    """``models.generate_content_stream`` answering with scripted replies as real google.genai parts:
    a thought part, then the text in two chunks, the last carrying a thought signature."""

    def __init__(self, *replies: tuple[str, str], blocked: str | None = None) -> None:
        self.replies = list(replies)
        self.blocked = blocked
        self.requests: list[dict[str, Any]] = []
        self.models = SimpleNamespace(generate_content_stream=self._stream)

    def _stream(self, *, model: str, contents: list[Any], config: Any) -> Any:
        from google.genai import types

        self.requests.append({"model": model, "contents": list(contents), "config": config})
        if self.blocked:
            fb = types.GenerateContentResponsePromptFeedback(block_reason=self.blocked)
            return iter([SimpleNamespace(prompt_feedback=fb, candidates=None)])
        text, finish = self.replies.pop(0)
        half = len(text) // 2

        def chunk(parts: list[Any], reason: str | None = None) -> Any:
            cand = types.Candidate(content=types.Content(role="model", parts=parts), finish_reason=reason)
            return SimpleNamespace(prompt_feedback=None, candidates=[cand])

        return iter(
            [
                chunk([types.Part(text="thinking about the patch", thought=True)]),
                chunk([types.Part(text=text[:half])]),
                chunk([types.Part(text=text[half:], thought_signature=b"sig-123")], finish),
            ]
        )


def openai_backend(key: str, *replies: tuple[str, str]) -> tuple[OpenAICompatibleBackend, FakeOpenAI]:
    client = FakeOpenAI(*replies)
    return OpenAICompatibleBackend(client, PROVIDERS[key], PROVIDERS[key].default_model or "local-model"), client


# ------------------------------------------------------------------ the conversation, any provider
@pytest.mark.parametrize("kind", ["anthropic", "openai", "gemini"])
def test_a_broken_spec_is_sent_back_and_repaired_with_any_provider(kind: str) -> None:
    stop = "end_turn" if kind == "anthropic" else "stop"
    replies = [(fenced(broken_example()), stop), (fenced(EXAMPLE), stop)]
    client: Any
    backend: Any
    if kind == "anthropic":
        client = FakeAnthropic(*replies)
        backend = AnthropicBackend(client, "claude-opus-5-5")
    elif kind == "gemini":
        pytest.importorskip("google.genai")
        client = FakeGemini(*((t, "STOP") for t, _ in replies))
        backend = GeminiBackend(client, "gemini-4-hydrogen")
    else:
        backend, client = openai_backend(kind, *replies)
    seen: list[str] = []
    repairs: list[list[str]] = []
    turn = DesignChat(backend).send("Build it", on_text=seen.append, on_repair=repairs.append)
    assert turn.spec is not None and turn.spec["f0"] == 2.45 and turn.repairs == 1 and not turn.problems
    assert "min < value < max" in repairs[0][0]
    assert "".join(seen).endswith("The patch length is tuned.")  # streamed as it arrived
    if kind == "gemini":
        second = client.requests[1]["contents"][-1]
        assert second.role == "user" and "found these problems" in second.parts[0].text
        assert [c.role for c in backend.messages] == ["user", "model", "user", "model"]  # append-only
        return
    second = client.requests[1]["messages"][-1]
    assert second["role"] == "user" and "found these problems" in second["content"]
    assert [m["role"] for m in backend.messages] == ["user", "assistant", "user", "assistant"]  # append-only


def test_anthropic_request() -> None:
    client = FakeAnthropic(("Which band?", "end_turn"))
    backend = AnthropicBackend(client, "claude-opus-5-5")
    DesignChat(backend).send("A patch for Wi-Fi")
    req = client.requests[0]
    assert req["model"] == "claude-opus-5-5" and req["output_config"] == {"effort": "high"}
    assert req["betas"] == [FALLBACK_BETA] and req["fallbacks"] == "default" and "thinking" not in req
    assert req["system"][0]["cache_control"] == {"type": "ephemeral"} and req["system"][0]["text"] == system_prompt()
    assert backend.messages[-1]["content"][0].type == "thinking"  # replies go back unchanged


@pytest.mark.parametrize(("kind", "role"), [("openai", "developer")])
def test_openai_style_requests(kind: str, role: str) -> None:
    backend, client = openai_backend(kind, ("Which band?", "stop"))
    DesignChat(backend).send("A patch for Wi-Fi")
    req = client.requests[0]
    assert req["stream"] is True and req["reasoning_effort"] == "high"
    assert req["messages"][0] == {"role": role, "content": system_prompt()}
    assert req["messages"][1:] == [{"role": "user", "content": "A patch for Wi-Fi"}]
    assert backend.messages[-1] == {"role": "assistant", "content": "Which band?"}


def test_a_generic_endpoint_sends_no_reasoning_effort() -> None:
    backend, client = openai_backend("openai-compatible", ("Hello", "stop"))
    DesignChat(backend).send("hi")
    assert "reasoning_effort" not in client.requests[0]


@pytest.mark.parametrize(
    ("make", "match"),
    [
        (lambda: AnthropicBackend(FakeAnthropic(("", "refusal")), "m"), r"declined.*outside the usage policy"),
        (lambda: AnthropicBackend(FakeAnthropic(("```antenna_spec\n{", "max_tokens")), "m"), "cut off"),
        (lambda: openai_backend("openai", ("", "content_filter"))[0], r"declined.*content filter"),
        (lambda: openai_backend("openai", ("partial", "length"))[0], "cut off"),
    ],
)
def test_refusals_and_truncation_from_every_provider(make: Any, match: str) -> None:
    with pytest.raises(AssistantError, match=match):
        DesignChat(make()).send("...")


def test_repairs_stop_after_the_limit() -> None:
    backend, client = openai_backend("openai", *((fenced(broken_example()), "stop") for _ in range(3)))
    turn = DesignChat(backend, max_repairs=2).send("Build it")
    assert turn.spec is None and turn.repairs == 2 and turn.problems and len(client.requests) == 3


# ------------------------------------------------------------------ choosing a provider and its key
def test_make_backend_for_each_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("openai")
    pytest.importorskip("anthropic")
    pytest.importorskip("google.genai")
    monkeypatch.setattr(keys, "saved_key", lambda provider: None)
    for var in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_COMPATIBLE_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "g-test")
    g = make_backend("gemini")
    assert isinstance(g, GeminiBackend) and g.model == "gemini-4-hydrogen"
    with pytest.raises(DesignInputError, match=r"no API key\. Set OPENAI_API_KEY"):
        make_backend("openai")
    monkeypatch.setattr(keys, "saved_key", lambda provider: "from-keychain" if provider == "openai" else None)
    o = make_backend("openai", model="gpt-6.2-sol")
    assert isinstance(o, OpenAICompatibleBackend)
    assert o.client.api_key == "from-keychain" and o.model == "gpt-6.2-sol"
    with pytest.raises(DesignInputError, match="name the model"):
        make_backend("openai-compatible")
    with pytest.raises(DesignInputError, match="endpoint's URL"):
        make_backend("openai-compatible", model="llama")
    local = make_backend("openai-compatible", model="llama", base_url="http://localhost:11434/v1")
    assert isinstance(local, OpenAICompatibleBackend)
    assert str(local.client.base_url).startswith("http://localhost:11434/v1")  # no key needed locally
    assert isinstance(make_backend("anthropic", api_key="a-test"), AnthropicBackend)
    with pytest.raises(DesignInputError, match="unknown AI provider 'mistral'"):
        make_backend("mistral")


def test_extract_and_check() -> None:
    two = fenced('{"name": "old"}') + "\n" + fenced(EXAMPLE)
    assert json.loads(extract_spec(two) or "")["f0"] == 2.45  # the last block counts
    assert extract_spec("no block here") is None
    assert check("{not json")[1][0].startswith("the block is not valid JSON")
    assert check("[1, 2]")[1] == ["the block must be one JSON object"]
    assert check(EXAMPLE) == (json.loads(EXAMPLE), [])


def test_the_system_prompt_is_stable_and_lists_the_built_in_antennas() -> None:
    text = system_prompt()
    assert text is system_prompt()  # built once: the cached prefix never changes within a session
    for key in ("patch", "uslot_patch", "horn", "lpda"):
        assert f"(`{key}`)" in text
    assert "```antenna_spec" in text and "freq_scaling" in text


# ------------------------------------------------------------------ CLI
def test_the_cli_uses_the_chosen_provider_and_saves_a_checked_spec(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from typer.testing import CliRunner

    from antenna_studio.cli.main import app

    chosen: dict[str, Any] = {}

    def fake_make(key: str, **kw: Any) -> Any:
        chosen.update(key=key, **kw)
        return openai_backend("gemini", (fenced(EXAMPLE), "stop"))[0]

    monkeypatch.setattr(providers, "make_backend", fake_make)
    out = CliRunner().invoke(
        app, ["assistant", "--provider", "gemini", "--out", str(tmp_path)], input="Build the patch\nn\n/quit\n"
    )
    assert out.exit_code == 0, out.output
    assert chosen["key"] == "gemini"
    assert "Google Gemini, model gemini-4-hydrogen. What you type here is sent to Google Gemini." in out.output
    assert (tmp_path / "2_45_ghz_inset_fed_patch.json").exists() and "Specification checked and saved" in out.output


def test_cli_lists_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    from typer.testing import CliRunner

    from antenna_studio.cli.main import app

    monkeypatch.setattr(keys, "saved_key", lambda provider: "k" if provider == "gemini" else None)
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    out = CliRunner().invoke(app, ["assistant", "providers"])
    assert out.exit_code == 0, out.output
    rows = {line.split()[0]: line for line in out.output.splitlines()[2:6]}
    assert "keychain" in rows["gemini"] and "OPENAI_API_KEY" in rows["openai"]
    assert "anthropic *" in out.output and "(set --model)" in rows["openai-compatible"]


# ------------------------------------------------------------------ native Gemini
def test_gemini_request_and_signatures_are_kept() -> None:
    pytest.importorskip("google.genai")
    client = FakeGemini(("Which band?", "STOP"), ("Got it.", "STOP"))
    backend = GeminiBackend(client, "gemini-4-hydrogen")
    seen: list[str] = []
    chat = DesignChat(backend)
    chat.send("A patch for Wi-Fi", on_text=seen.append)
    assert "".join(seen) == "Which band?"  # the thought part is not shown
    req = client.requests[0]
    assert req["model"] == "gemini-4-hydrogen" and req["config"].system_instruction == system_prompt()
    assert req["config"].thinking_config.thinking_level.name == "HIGH"
    reply = backend.messages[-1]
    assert reply.role == "model" and len(reply.parts) == 3 and reply.parts[0].thought is True
    assert reply.parts[-1].thought_signature == b"sig-123"  # sent back unchanged on the next turn
    chat.send("2.4 GHz")
    assert client.requests[1]["contents"][1] is reply


@pytest.mark.parametrize(
    ("make", "match"),
    [
        (lambda: FakeGemini(blocked="SAFETY"), r"declined.*Gemini blocked the request \(safety\)"),
        (lambda: FakeGemini(("", "PROHIBITED_CONTENT")), r"declined.*prohibited_content"),
        (lambda: FakeGemini(("```antenna_spec\n{", "MAX_TOKENS")), "cut off"),
    ],
)
def test_gemini_refusals_and_truncation(make: Any, match: str) -> None:
    pytest.importorskip("google.genai")
    with pytest.raises(AssistantError, match=match):
        DesignChat(GeminiBackend(make(), "gemini-4-hydrogen")).send("...")
