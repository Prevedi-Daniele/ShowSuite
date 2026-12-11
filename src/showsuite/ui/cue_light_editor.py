"""Editor dei comandi del Light cue: una riga per comando (sintassi QLab, vedi cue/lightlang.py) con controllo in tempo reale."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QVBoxLayout, QWidget

from ..cue.lightlang import problems
from ..cue.model import Cue

HELP = ("Una riga per comando:  10 = 53   ·   Par 1.Red = 100   ·   1 - 3 = 50   ·   10, 12 = 75   ·   Fronte.Dimmer = 80\n"
        "10 = pass (non toccare)   ·   10 = home (riposo)   ·   10 = cue A (valore preso dal cue A, anche  cue A * .5)")


class LightCommandsEditor(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.cue: Cue | None = None
        self._loading = False
        layout = QVBoxLayout(self)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Es.  1 - 3 = 50")
        self.text.textChanged.connect(self._text_changed)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        help_label = QLabel(HELP)
        help_label.setWordWrap(True)
        help_label.setStyleSheet("color: #888;")
        layout.addWidget(self.text, 1)
        layout.addWidget(self.status)
        layout.addWidget(help_label)

    def lines(self) -> list:
        return [line.strip() for line in self.text.toPlainText().splitlines() if line.strip() != ""]

    def load(self, cue: Cue | None) -> None:
        self._loading = True
        self.cue = cue
        self.text.setPlainText("\n".join(cue.params.get("commands", [])) if cue is not None else "")
        self._loading = False
        self._validate()

    def _validate(self) -> None:
        found = problems(self.lines())
        self.status.setText("" if len(found) == 0 else "Comandi non validi (il cue risulta rotto):\n" + "\n".join(found))
        self.status.setStyleSheet("color: #e66;")

    def _text_changed(self) -> None:
        self._validate()
        if self._loading == False and self.cue is not None:
            self.cue.params["commands"] = self.lines()
            self.changed.emit()
