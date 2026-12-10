"""API keys for the assistant, one per provider, kept in the operating system's keychain (``keyring``),
never in a file. A provider's environment variable works too (ANTHROPIC_API_KEY, OPENAI_API_KEY,
GEMINI_API_KEY, ...); for Anthropic, so does a sign-in made with ``ant auth login``.
"""

from __future__ import annotations

from typing import Any

from antenna_studio.core.errors import NotAvailableYetError

SERVICE = "antenna-studio"


def _account(provider: str) -> str:
    return f"{provider}-api-key"


def _keyring() -> Any:
    try:
        import keyring
    except ImportError:
        raise NotAvailableYetError(
            'the assistant needs the optional "ai" extra: pip install "antenna-studio[ai]"'
        ) from None
    return keyring


def saved_key(provider: str) -> str | None:
    try:
        value = _keyring().get_password(SERVICE, _account(provider))
    except Exception:  # no usable keychain on this machine: environment variables still work
        return None
    return value or None


def save_key(provider: str, key: str) -> None:
    _keyring().set_password(SERVICE, _account(provider), key.strip())


def forget_key(provider: str) -> bool:
    kr = _keyring()
    if kr.get_password(SERVICE, _account(provider)) is None:
        return False
    kr.delete_password(SERVICE, _account(provider))
    return True
