"""Assistant: talk through a design with an AI model; a checked specification goes to the Custom page.

Requests run on a worker thread, so the window stays responsive while the model replies; the reply
streams into the conversation as it is written.
"""

from __future__ import annotations

import html
import json
import re
from typing import Any

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from antenna_studio.config.settings import load_settings
from antenna_studio.gui import theme
from antenna_studio.gui.widgets import Badge, Card, field, fill, label, page_header, row, table

_WAITING = '<span style="color:#8a949e">...</span>'
_FENCE = re.compile(r"```antenna_spec[ \t]*\n(.*?)(```|$)", re.DOTALL)


class _Worker(QObject):
    """Runs one message through the design conversation off the GUI thread."""

    text = Signal(str)
    repair = Signal(object)  # list[str]
    finished = Signal(object)  # chat.Turn
    failed = Signal(str)

    def __init__(self, chat: Any, message: str) -> None:
        super().__init__()
        self.chat, self.message = chat, message

    @Slot()
    def run(self) -> None:
        try:
            turn = self.chat.send(self.message, on_text=self.text.emit, on_repair=self.repair.emit)
        except Exception as e:  # any provider's error, shown in the conversation instead of crashing
            self.failed.emit(str(e) or type(e).__name__)
        else:
            self.finished.emit(turn)


class AssistantPage(QWidget):
    spec_ready = Signal(str)  # the checked specification as JSON text, for the Custom page

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("page")
        self.chat: Any = None
        self.messages: list[tuple[str, str]] = []  # (role, text): "you", "assistant", "note"
        self.spec: dict[str, Any] | None = None
        self._thread: QThread | None = None
        self._worker: _Worker | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 24, 28, 24)
        outer.setSpacing(14)
        outer.addWidget(
            page_header(
                "Assistant",
                "Talk through a design with an AI model. When the design is "
                "agreed it writes a specification, which Antenna Studio checks.",
            )
        )
        bar = Card()
        self.provider = QComboBox()
        self.model = QLineEdit()
        self.key_state = label("", "hint", wrap=False)
        key_btn = QPushButton("Save key")
        key_btn.clicked.connect(self._set_key)
        self.new_btn = QPushButton("New conversation")
        self.new_btn.clicked.connect(self.reset)
        bar.body.addWidget(row(field("Provider", self.provider), field("Model", self.model), stretch_last=True))
        bar.body.addWidget(row(key_btn, self.new_btn, self.key_state))
        self.notice = label("", "note")
        bar.body.addWidget(self.notice)
        outer.addWidget(bar)

        cols = QHBoxLayout()
        cols.setSpacing(16)
        outer.addLayout(cols, 1)
        talk = Card("Conversation")
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(False)
        self.view.setStyleSheet(
            f"QTextBrowser {{ border: 1px solid {theme.RULE}; border-radius: 6px; background: #ffffff; padding: 8px; }}"
        )
        talk.body.addWidget(self.view, 1)
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Describe the antenna you need (Ctrl+Enter to send)")
        self.input.setFixedHeight(84)
        talk.body.addWidget(self.input)
        self.status = Badge()
        self.send_btn = QPushButton("Send")
        self.send_btn.setObjectName("primary")
        self.send_btn.setMinimumWidth(92)
        self.send_btn.clicked.connect(self.send)
        shortcut = QShortcut(QKeySequence("Ctrl+Return"), self.input)
        shortcut.activated.connect(self.send)
        talk.body.addWidget(row(self.send_btn, self.status))
        cols.addWidget(talk, 3)

        side = Card("Specification")
        side.setFixedWidth(340)
        self.spec_state = Badge("None yet", "neutral")
        side.body.addWidget(row(self.spec_state))
        self.spec_info = label("When the assistant writes a specification, it is checked here.", "hint")
        side.body.addWidget(self.spec_info)
        self.spec_vars = table(["Tuned", "Role", "Range"])
        self.spec_vars.setProperty("fit_rows", True)
        self.spec_vars.setVisible(False)
        side.body.addWidget(self.spec_vars)
        self.spec_problems = label("", "error")
        side.body.addWidget(self.spec_problems)
        side.body.addStretch(1)
        self.open_btn = QPushButton("Open in Custom")
        self.open_btn.setObjectName("primary")
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self._open_in_custom)
        side.body.addWidget(row(self.open_btn))
        cols.addWidget(side)

        self._load_providers()
        self.provider.currentIndexChanged.connect(self._provider_changed)
        self.model.editingFinished.connect(self.reset_if_changed)
        self._render()

    # ------------------------------------------------------------------ provider and key
    def _load_providers(self) -> None:
        from antenna_studio.assistant.providers import PROVIDERS

        a = load_settings().assistant
        self.provider.blockSignals(True)
        for k, p in PROVIDERS.items():
            self.provider.addItem(p.label, k)
        self.provider.setCurrentIndex(max(0, self.provider.findData(a.provider)))
        self.provider.blockSignals(False)
        self.model.setText(a.model or "")
        self._provider_changed(initial=True)

    def _provider(self) -> Any:
        from antenna_studio.assistant.providers import PROVIDERS

        return PROVIDERS[self.provider.currentData()]

    def _provider_changed(self, *_: Any, initial: bool = False) -> None:
        import os

        from antenna_studio.assistant.keys import saved_key

        p = self._provider()
        self.model.setPlaceholderText(p.default_model or "name the model")
        if not initial:
            self.model.setText("")
        if saved_key(p.key):
            self.key_state.setText("Key saved in the system keychain.")
        elif p.env_key and os.environ.get(p.env_key):
            self.key_state.setText(f"Using {p.env_key} from the environment.")
        elif p.key == "anthropic":
            self.key_state.setText("No key saved; `ant auth login` also works.")
        else:
            self.key_state.setText("No key saved." if p.key_required else "No key needed for a local server.")
        self.notice.setText(f"What you type here is sent to {p.label}. Nothing is sent until you press Send.")
        if not initial:
            self.reset()

    def reset_if_changed(self) -> None:
        if self.chat is not None and self.model.text().strip() not in ("", getattr(self.chat.backend, "model", "")):
            self.reset()

    def _set_key(self) -> None:
        from antenna_studio.assistant.keys import save_key

        p = self._provider()
        text, ok = QInputDialog.getText(self, "API key", f"{p.label} API key", QLineEdit.EchoMode.Password)
        if ok and text.strip():
            try:
                save_key(p.key, text.strip())
            except Exception as e:  # no keychain, or the "ai" extra missing
                self.key_state.setText(f"Could not save the key: {e}")
                return
            self._provider_changed(initial=True)

    # ------------------------------------------------------------------ conversation
    def reset(self) -> None:
        if self.busy:
            return
        self.chat = None
        self.messages = []
        self.status.set("")
        self._render()

    @property
    def busy(self) -> bool:
        return self._thread is not None

    def _backend(self) -> Any:
        from antenna_studio.assistant import providers

        a = load_settings().assistant
        key = self.provider.currentData()
        base_url = a.base_url if key == a.provider else None
        return providers.make_backend(key, model=self.model.text().strip() or None, base_url=base_url)

    def send(self) -> None:
        from antenna_studio.assistant.chat import DesignChat
        from antenna_studio.core.errors import AntennaStudioError

        text = self.input.toPlainText().strip()
        if not text or self.busy:
            return
        if self.chat is None:
            try:
                self.chat = DesignChat(self._backend())
            except AntennaStudioError as e:
                self.status.set("Not sent", "failed")
                self.messages.append(("note", str(e)))
                self._render()
                return
        self.input.clear()
        self.messages += [("you", text), ("assistant", "")]
        self.status.set("Writing...", "running")
        self.send_btn.setEnabled(False)
        self.provider.setEnabled(False)
        self._render()
        self._thread = QThread(self)
        self._worker = _Worker(self.chat, text)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.text.connect(self._on_text)
        self._worker.repair.connect(self._on_repair)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._thread.start()

    def _on_text(self, piece: str) -> None:
        role, current = self.messages[-1]
        if role != "assistant":
            self.messages.append(("assistant", ""))
            current = ""
        self.messages[-1] = ("assistant", current + piece)
        self._render()

    def _on_repair(self, problems: list[str]) -> None:
        n = len(problems)
        found = f"{n} problem{'s' if n != 1 else ''}"
        back = "it" if n == 1 else "them"
        self.messages.append(
            ("note", f"Antenna Studio found {found} in the specification and sent {back} back to fix.")
        )
        self.messages.append(("assistant", ""))
        self.status.set("Fixing the specification...", "running")
        self._render()

    def _on_finished(self, turn: Any) -> None:
        self._done()
        self.status.set("")
        if turn.spec is not None:
            self._show_spec(turn.spec, [])
        elif turn.problems:
            self._show_spec(None, turn.problems)
        self._render()

    def _on_failed(self, message: str) -> None:
        self._done()
        self.status.set("Not answered", "failed")
        if self.messages and self.messages[-1] == ("assistant", ""):
            self.messages.pop()
        self.messages.append(("note", message))
        self._render()

    def _done(self) -> None:
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(5000)
        self._thread = None
        self._worker = None
        self.send_btn.setEnabled(True)
        self.provider.setEnabled(True)

    # ------------------------------------------------------------------ the specification
    def _show_spec(self, spec: dict[str, Any] | None, problems: list[str]) -> None:
        self.spec = spec
        if spec is None:
            self.spec_state.set("Still has problems", "not_met")
            self.spec_info.setText("The specification was not accepted after the automatic corrections.")
            self.spec_problems.setText("\n".join(f"• {p}" for p in problems))
            self.spec_vars.setVisible(False)
            self.open_btn.setEnabled(False)
            return
        self.spec_state.set("Checked", "met")
        band = spec.get("band")
        band_text = f", band {band[0]:g}–{band[1]:g} GHz" if band else ""
        self.spec_info.setText(f"{spec.get('name', 'design')} · {spec.get('f0', 0):g} GHz{band_text}")
        self.spec_problems.setText("")
        tuned = [(k, v) for k, v in (spec.get("variables") or {}).items() if isinstance(v, dict) and v.get("tune")]
        fill(
            self.spec_vars,
            [
                [k, "frequency" if v.get("freq_scaling") else "shape", f"{v.get('min', 0):g} – {v.get('max', 0):g}"]
                for k, v in tuned
            ],
        )
        self.spec_vars.setVisible(bool(tuned))
        self.open_btn.setEnabled(True)

    def _open_in_custom(self) -> None:
        if self.spec is not None:
            self.spec_ready.emit(json.dumps(self.spec, indent=2, ensure_ascii=False) + "\n")

    # ------------------------------------------------------------------ rendering
    def _render(self) -> None:
        if not self.messages:
            self.view.setHtml(
                f'<p style="color:{theme.MUTED}">Describe the antenna you need: band, gain, size, board, feed. '
                "The assistant asks about what matters, says what is realistic, and writes a specification "
                "when the design is agreed.</p>"
            )
            return
        blocks = []
        for role, text in self.messages:
            if role == "note":
                style = f"color:{theme.MUTED}; font-size:11.5px; margin:6px 0"
                blocks.append(f'<p style="{style}">{html.escape(text)}</p>')
                continue
            who = "You" if role == "you" else self._provider().label
            colour = theme.ACCENT if role == "you" else theme.INK
            head = f'<p style="margin:12px 0 2px 0; font-size:11.5px; color:{colour}; font-weight:600">'
            body = _format(text) or _WAITING
            blocks.append(f"{head}{html.escape(who)}</p><div>{body}</div>")
        self.view.setHtml("".join(blocks))
        QTimer.singleShot(30, self._scroll_to_end)  # after the new text is laid out

    def _scroll_to_end(self) -> None:
        bar = self.view.verticalScrollBar()
        bar.setValue(bar.maximum())


def _format(text: str) -> str:
    """Plain text, with each specification block shown as a compact chip: the checked version is in the
    side panel and opens in the Custom page."""
    out, last = [], 0
    for m in _FENCE.finditer(text):
        out.append(_para(text[last : m.start()]))
        lines = m.group(1).strip().count("\n") + 1
        chip = f"background:{theme.ACCENT_SOFT}; color:{theme.ACCENT}; padding:3px 10px"
        what = f"Specification ({lines} line{'s' if lines != 1 else ''})"
        out.append(f'<p style="margin:6px 0"><span style="{chip}">{what}</span></p>')
        last = m.end()
    out.append(_para(text[last:]))
    return "".join(out)


def _para(text: str) -> str:
    text = text.strip("\n")
    if not text.strip():
        return ""
    return '<p style="margin:2px 0">' + html.escape(text).replace("\n", "<br>") + "</p>"


__all__ = ["AssistantPage"]
