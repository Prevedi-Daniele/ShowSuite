"""Pannello di modifica multipla: con piu' cue selezionati cambia le proprieta' comuni su tutti."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QLabel, QLineEdit, QPushButton, QWidget

from ..cue.model import COLORS
from ..cue.timeutil import parse_time

CONTINUE_LABELS = ["—", "Auto-continue", "Auto-follow"]


class BatchPanel(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.cues: list = []
        self.form = QFormLayout(self)
        self.summary = QLabel("")
        self.color = QComboBox()
        self.color.addItem("(non cambiare)", None)
        for name in COLORS:
            self.color.addItem(name, name)
        self.continue_mode = QComboBox()
        self.continue_mode.addItem("(non cambiare)", None)
        for index, name in enumerate(CONTINUE_LABELS):
            self.continue_mode.addItem(name, index)
        self.armed = QComboBox()
        self.armed.addItem("(non cambiare)", None)
        self.armed.addItem("Armati", True)
        self.armed.addItem("Disarmati", False)
        self.flagged = QComboBox()
        self.flagged.addItem("(non cambiare)", None)
        self.flagged.addItem("Con flag", True)
        self.flagged.addItem("Senza flag", False)
        self.pre_wait = QLineEdit()
        self.pre_wait.setPlaceholderText("(non cambiare)")
        self.post_wait = QLineEdit()
        self.post_wait.setPlaceholderText("(non cambiare)")
        self.apply_button = QPushButton("Applica a tutti")
        self.apply_button.clicked.connect(self.apply)
        self.error = QLabel("")
        self.error.setStyleSheet("color: #e66;")
        for label, widget in (("", self.summary), ("Colore", self.color), ("Continue", self.continue_mode),
                              ("Armato", self.armed), ("Flag", self.flagged), ("Pre-wait", self.pre_wait),
                              ("Post-wait", self.post_wait)):
            self.form.addRow(label, widget)
        self.form.addRow(self.apply_button)
        self.form.addRow(self.error)

    def load(self, cues: list) -> None:
        self.cues = list(cues)
        self.summary.setText("%d cue selezionati: le modifiche valgono per tutti." % len(cues))
        self.error.setText("")
        for combo in (self.color, self.continue_mode, self.armed, self.flagged):
            combo.setCurrentIndex(0)
        self.pre_wait.clear()
        self.post_wait.clear()

    def apply(self) -> None:
        """Applica solo i campi cambiati; un tempo non valido blocca tutta l'operazione."""
        times = {}
        for key, field in (("pre_wait", self.pre_wait), ("post_wait", self.post_wait)):
            if field.text().strip() != "":
                try:
                    times[key] = parse_time(field.text())
                except ValueError:
                    self.error.setText("Tempo non valido: " + field.text())
                    return
        self.error.setText("")
        values = dict(times)
        for key, combo in (("color", self.color), ("continue_mode", self.continue_mode), ("armed", self.armed),
                           ("flagged", self.flagged)):
            if combo.currentData() is not None:
                values[key] = combo.currentData()
        if len(values) == 0:
            return
        for cue in self.cues:
            for key, value in values.items():
                setattr(cue, key, value)
        self.changed.emit()
