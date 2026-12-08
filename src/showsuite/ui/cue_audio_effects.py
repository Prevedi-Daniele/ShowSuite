"""Effetti audio del cue: filtri (peak, shelf, passa-alto/basso), delay, effetti integrati di Pedalboard e plugin VST3.
Elenco ordinato con casella "abilitato", aggiungi/rimuovi/sposta e tabella dei parametri. Per builtin e plugin i parametri
si scrivono come JSON (es. {"room_size": 0.5}). I plugin richiedono l'extra `plugins` (non provato, vedi cue/audioplugins.py)."""
from __future__ import annotations

import json

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from ..cue.audioplugins import BUILTIN_NAMES
from ..cue.model import Cue

FILTER_KINDS = ("peak", "lowshelf", "highshelf", "lowpass", "highpass")
DEFAULT_PARAMETERS = {"delay": {"time": 0.25, "feedback": 0.3, "mix": 0.5}}
for kind in FILTER_KINDS:
    DEFAULT_PARAMETERS[kind] = {"frequency": 1000.0, "gain": 0.0, "q": 0.707}
KIND_LABELS = {"peak": "EQ peak", "lowshelf": "EQ low shelf", "highshelf": "EQ high shelf", "lowpass": "Passa-basso",
               "highpass": "Passa-alto", "delay": "Delay", "builtin": "Effetto integrato (Pedalboard)",
               "plugin": "Plugin VST3"}


def new_effect(kind: str) -> dict:
    if kind == "builtin":
        return {"type": "builtin", "name": BUILTIN_NAMES[0], "parameters": {}, "enabled": True}
    if kind == "plugin":
        return {"type": "plugin", "path": "", "parameters": {}, "enabled": True}
    effect = {"type": kind, "enabled": True}
    effect.update(DEFAULT_PARAMETERS[kind])
    return effect


def parameter_rows(effect: dict) -> list:
    """Righe (chiave, testo) mostrate nella tabella."""
    kind = effect.get("type", "")
    if kind == "builtin":
        return [("name", str(effect.get("name", ""))), ("parameters", json.dumps(effect.get("parameters", {})))]
    if kind == "plugin":
        return [("path", str(effect.get("path", ""))), ("parameters", json.dumps(effect.get("parameters", {})))]
    return [(key, str(effect.get(key, default))) for key, default in DEFAULT_PARAMETERS.get(kind, {}).items()]


def set_parameter(effect: dict, key: str, text: str) -> None:
    """Scrive un valore dal testo; ValueError se non valido."""
    if key == "parameters":
        value = json.loads(text)
        if isinstance(value, dict) == False:
            raise ValueError("servono parametri nella forma {nome: valore}")
        effect["parameters"] = value
    elif key in ("name", "path"):
        if key == "name" and text not in BUILTIN_NAMES:
            raise ValueError("effetto sconosciuto")
        effect[key] = text
    else:
        effect[key] = float(text.replace(",", "."))


class AudioEffectsEditor(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.cue: Cue | None = None
        self._loading = False
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.kind_box = QComboBox()
        for kind, label in KIND_LABELS.items():
            self.kind_box.addItem(label, kind)
        self.add_button = QPushButton("Aggiungi")
        self.add_button.clicked.connect(self.add_effect)
        top.addWidget(self.kind_box, 1)
        top.addWidget(self.add_button)
        layout.addLayout(top)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._show_parameters)
        self.list.itemChanged.connect(self._item_changed)
        layout.addWidget(self.list)
        buttons = QHBoxLayout()
        for label, action in (("Rimuovi", self.remove_effect), ("Su", lambda: self.move_effect(-1)),
                              ("Giù", lambda: self.move_effect(1))):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, function=action: function())
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Parametro", "Valore"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemChanged.connect(self._parameter_changed)
        layout.addWidget(self.table)

    def effects(self) -> list:
        return self.cue.params.setdefault("audio_fx", []) if self.cue is not None else []

    def load(self, cue: Cue | None) -> None:
        self.cue = cue
        self._fill_list(0)

    def _fill_list(self, row: int) -> None:
        self._loading = True
        self.list.clear()
        for effect in self.effects():
            title = KIND_LABELS.get(effect.get("type", ""), effect.get("type", ""))
            if effect.get("type") == "builtin":
                title = "%s (%s)" % (title, effect.get("name", ""))
            item = QListWidgetItem(title)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if effect.get("enabled", True) == True else Qt.Unchecked)
            self.list.addItem(item)
        if self.list.count() > 0:
            self.list.setCurrentRow(min(row, self.list.count() - 1))
        self._loading = False
        self._show_parameters(self.list.currentRow())

    def _show_parameters(self, row: int) -> None:
        was_loading = self._loading
        self._loading = True
        self.table.setRowCount(0)
        effects = self.effects()
        if 0 <= row < len(effects):
            for key, text in parameter_rows(effects[row]):
                index = self.table.rowCount()
                self.table.insertRow(index)
                key_item = QTableWidgetItem(key)
                key_item.setFlags(key_item.flags() & ~Qt.ItemIsEditable)
                self.table.setItem(index, 0, key_item)
                self.table.setItem(index, 1, QTableWidgetItem(text))
        self._loading = was_loading

    def add_effect(self) -> None:
        if self.cue is None:
            return
        self.effects().append(new_effect(self.kind_box.currentData()))
        self._fill_list(len(self.effects()) - 1)
        self.changed.emit()

    def remove_effect(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.effects()):
            del self.effects()[row]
            self._fill_list(row)
            self.changed.emit()

    def move_effect(self, step: int) -> None:
        row = self.list.currentRow()
        target = row + step
        effects = self.effects()
        if 0 <= row < len(effects) and 0 <= target < len(effects):
            effects.insert(target, effects.pop(row))
            self._fill_list(target)
            self.changed.emit()

    def _item_changed(self, item) -> None:
        if self._loading == True:
            return
        row = self.list.row(item)
        if 0 <= row < len(self.effects()):
            self.effects()[row]["enabled"] = item.checkState() == Qt.Checked
            self.changed.emit()

    def _parameter_changed(self, item) -> None:
        if self._loading == True or item.column() != 1:
            return
        row = self.list.currentRow()
        effects = self.effects()
        if not 0 <= row < len(effects):
            return
        try:
            set_parameter(effects[row], self.table.item(item.row(), 0).text(), item.text())
        except ValueError:
            self._show_parameters(row)
            return
        self._fill_list(row) if effects[row].get("type") == "builtin" else None
        self.changed.emit()
