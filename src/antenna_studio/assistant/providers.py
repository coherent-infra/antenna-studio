"""AI providers for the design assistant.

Each provider is a backend that keeps its own conversation history and streams one reply at a time:

- ``anthropic`` (Claude), through Anthropic's official SDK;
- ``openai``, ``gemini`` and ``openai-compatible`` (OpenRouter, Mistral, DeepSeek, Groq, a local
  Ollama or LM Studio server, ...), through the OpenAI SDK's Chat Completions API. Google documents
  an OpenAI-compatible endpoint for Gemini, so one adapter covers all of them.

The design conversation itself (system prompt, specification check, repair loop) is the same for
every provider; see :mod:`antenna_studio.assistant.chat`.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from antenna_studio.core.errors import DesignInputError, NotAvailableYetError

TextSink = Callable[[str], None]
Stop = Literal["end", "refusal", "length"]
_EXTRA = 'the assistant needs the optional "ai" extra: pip install "antenna-studio[ai]"'


@dataclass(frozen=True)
class Reply:
    text: str
    stop: Stop = "end"
    detail: str = ""  # why it stopped early, when the provider says


class Backend(Protocol):
    provider: str
    model: str

    def add_user(self, text: str) -> None: ...

    def reply(self, system: str, on_text: TextSink | None) -> Reply:
        """Stream the next reply to ``on_text``, add it to the history, and return it."""
        ...


@dataclass(frozen=True)
class Provider:
    key: str
    label: str
    default_model: str | None  # None: the user names the model
    env_key: str | None  # environment variable holding the API key
    base_url: str | None = None  # None: the SDK's default (or the user's, for openai-compatible)
    system_role: str = "system"
    reasoning_effort: str | None = None
    key_required: bool = True


PROVIDERS: dict[str, Provider] = {
    p.key: p
    for p in (
        Provider("anthropic", "Anthropic (Claude)", "claude-opus-5-5", "ANTHROPIC_API_KEY"),
        Provider(
            "openai", "OpenAI", "gpt-6.2-astra", "OPENAI_API_KEY", system_role="developer", reasoning_effort="high"
        ),
        Provider(
            "gemini",
            "Google Gemini",
            "gemini-4-hydrogen",
            "GEMINI_API_KEY",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            reasoning_effort="high",
        ),
        Provider(
            "openai-compatible",
            "Other (OpenAI-compatible endpoint)",
            None,
            "OPENAI_COMPATIBLE_API_KEY",
            key_required=False,
        ),
    )
}


def provider(key: str) -> Provider:
    try:
        return PROVIDERS[key]
    except KeyError:
        raise DesignInputError(f"unknown AI provider {key!r}; choose one of {', '.join(PROVIDERS)}") from None


# ------------------------------------------------------------------ Anthropic (Claude)
ANTHROPIC_EFFORT = "high"  # writing consistent geometry is reasoning-heavy
ANTHROPIC_MAX_TOKENS = 64000
FALLBACK_BETA = "server-side-fallback-2026-07-01"  # if a request is declined, the API retries it on a suitable model


class AnthropicBackend:
    """Claude through Anthropic's SDK: streamed, adaptive thinking (the model's default), the system prompt
    cached. Replies go back into the history unchanged, thinking blocks included, as the API requires."""

    provider = "anthropic"

    def __init__(self, client: Any, model: str, effort: str = ANTHROPIC_EFFORT) -> None:
        self.client, self.model, self.effort = client, model, effort
        self.messages: list[dict[str, Any]] = []

    def add_user(self, text: str) -> None:
        self.messages.append({"role": "user", "content": text})

    def reply(self, system: str, on_text: TextSink | None) -> Reply:
        with self.client.beta.messages.stream(
            model=self.model,
            max_tokens=ANTHROPIC_MAX_TOKENS,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=self.messages,
            output_config={"effort": self.effort},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        ) as stream:
            for text in stream.text_stream:
                if on_text is not None:
                    on_text(text)
            message = stream.get_final_message()
        self.messages.append({"role": "assistant", "content": message.content})
        text = "".join(b.text for b in message.content if getattr(b, "type", None) == "text")
        if message.stop_reason == "refusal":
            details = getattr(message, "stop_details", None)
            return Reply(text, "refusal", getattr(details, "explanation", None) or "")
        if message.stop_reason == "max_tokens":
            return Reply(text, "length")
        return Reply(text)


# ------------------------------------------------------------------ OpenAI-compatible (OpenAI, Gemini, others)
class OpenAICompatibleBackend:
    """Chat Completions, streamed. The history is plain text turns; the system prompt is sent first on
    every request (providers cache a repeated prefix themselves)."""

    def __init__(self, client: Any, p: Provider, model: str) -> None:
        self.client, self.spec, self.model = client, p, model
        self.provider = p.key
        self.messages: list[dict[str, str]] = []

    def add_user(self, text: str) -> None:
        self.messages.append({"role": "user", "content": text})

    def reply(self, system: str, on_text: TextSink | None) -> Reply:
        extra: dict[str, Any] = {}
        if self.spec.reasoning_effort:
            extra["reasoning_effort"] = self.spec.reasoning_effort
        stream = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": self.spec.system_role, "content": system}, *self.messages],
            stream=True,
            **extra,
        )
        parts: list[str] = []
        finish: str | None = None
        for chunk in stream:
            if not chunk.choices:  # a usage-only chunk
                continue
            choice = chunk.choices[0]
            piece = getattr(choice.delta, "content", None)
            if piece:
                parts.append(piece)
                if on_text is not None:
                    on_text(piece)
            finish = choice.finish_reason or finish
        text = "".join(parts)
        self.messages.append({"role": "assistant", "content": text})
        if finish == "content_filter":
            return Reply(text, "refusal", "the provider's content filter stopped the reply")
        if finish == "length":
            return Reply(text, "length")
        return Reply(text)


# ------------------------------------------------------------------ construction
def make_backend(
    key: str, *, model: str | None = None, base_url: str | None = None, api_key: str | None = None
) -> Backend:
    """A backend for provider ``key``. ``api_key`` overrides the keychain and environment lookups."""
    from antenna_studio.assistant.keys import saved_key

    p = provider(key)
    chosen = model or p.default_model
    if not chosen:
        raise DesignInputError(f"{p.label}: name the model (--model, or [assistant] model in config.toml)")
    secret = api_key or saved_key(key) or (os.environ.get(p.env_key) if p.env_key else None)
    if key == "anthropic":
        try:
            import anthropic
        except ImportError:
            raise NotAvailableYetError(_EXTRA) from None
        # without a key, the SDK finds its own credentials (ANTHROPIC_API_KEY, or `ant auth login`)
        client = anthropic.Anthropic(api_key=secret) if secret else anthropic.Anthropic()
        return AnthropicBackend(client, chosen)
    try:
        import openai
    except ImportError:
        raise NotAvailableYetError(_EXTRA) from None
    url = base_url or p.base_url
    if key == "openai-compatible" and not url:
        raise DesignInputError(
            f"{p.label}: give the endpoint's URL (--base-url, or [assistant] base_url in config.toml)"
        )
    if p.key_required and not secret:
        raise DesignInputError(
            f"{p.label}: no API key. Set {p.env_key}, or save one with "
            f"`antenna-studio assistant set-key --provider {key}`."
        )
    oa = openai.OpenAI(api_key=secret or "not-needed", base_url=url)  # local servers accept any key
    return OpenAICompatibleBackend(oa, p, chosen)
