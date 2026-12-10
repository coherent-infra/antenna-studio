"""A design conversation that ends in a checked custom-antenna specification, with any provider.

Each turn streams the model's reply. When the reply holds a specification, Antenna Studio checks it
with the same checker as ``antenna-studio spec check``; any problems go back to the model, which
answers with a corrected specification, at most ``max_repairs`` times. The provider backend keeps the
conversation (see :mod:`antenna_studio.assistant.providers`).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from antenna_studio.assistant.prompt import SPEC_FENCE, system_prompt
from antenna_studio.assistant.providers import Backend, Reply, TextSink
from antenna_studio.core.errors import AntennaStudioError, DesignInputError

_FENCED = re.compile(rf"```{SPEC_FENCE}[ \t]*\n(.*?)```", re.DOTALL)


class AssistantError(AntennaStudioError):
    """The assistant could not answer (declined, or cut off)."""


@dataclass
class Turn:
    """What one message to the assistant produced."""

    text: str  # the last reply, as shown
    spec: dict[str, Any] | None = None  # the last specification written, once it passes the check
    problems: list[str] = field(default_factory=list)  # what is still wrong with it, if it never passed
    repairs: int = 0  # automatic corrections made this turn


def extract_spec(text: str) -> str | None:
    """The last ```antenna_spec block in ``text``, or None."""
    blocks = _FENCED.findall(text)
    return blocks[-1].strip() if blocks else None


def check(raw: str) -> tuple[dict[str, Any] | None, list[str]]:
    """Parse and check a specification; returns (data, []) when it is good, else (None, problems)."""
    from antenna_studio.custom.build import SpecError, load

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        return None, [f"the block is not valid JSON: {e.msg} (line {e.lineno}, column {e.colno})"]
    if not isinstance(data, dict):
        return None, ["the block must be one JSON object"]
    try:
        load(data)
    except SpecError as e:
        return None, e.problems
    except DesignInputError as e:
        return None, [str(e)]
    return data, []


def repair_request(problems: list[str]) -> str:
    lines = "\n".join(f"- {p}" for p in problems)
    return (
        "[Antenna Studio checked the specification and found these problems]\n"
        f"{lines}\n"
        "Reply with the corrected complete specification in one antenna_spec block, and one line on what you changed."
    )


class DesignChat:
    """One design conversation over ``backend`` (see :func:`~antenna_studio.assistant.providers.make_backend`)."""

    def __init__(self, backend: Backend, *, max_repairs: int = 2) -> None:
        self.backend = backend
        self.max_repairs = max_repairs

    def _ask(self, text: str, on_text: TextSink | None) -> Reply:
        self.backend.add_user(text)
        r = self.backend.reply(system_prompt(), on_text)
        if r.stop == "refusal":
            why = r.detail or "no reason given"
            raise AssistantError(f"the model declined this request ({why}). Rephrase it, or start a new conversation.")
        if r.stop == "length":
            raise AssistantError("the reply was cut off at its length limit; ask for a shorter answer")
        return r

    def send(
        self, user_text: str, on_text: TextSink | None = None, on_repair: Callable[[list[str]], None] | None = None
    ) -> Turn:
        """Send ``user_text``; check any specification in the reply and let the model repair it."""
        turn = Turn(self._ask(user_text, on_text).text)
        raw = extract_spec(turn.text)
        while raw is not None:
            data, problems = check(raw)
            if not problems:
                turn.spec, turn.problems = data, []
                break
            turn.problems = problems
            if turn.repairs >= self.max_repairs:
                break
            turn.repairs += 1
            if on_repair is not None:
                on_repair(problems)
            turn.text = self._ask(repair_request(problems), on_text).text
            raw = extract_spec(turn.text)
            if raw is None:
                turn.problems = ["the corrected reply held no specification block"]
        return turn
