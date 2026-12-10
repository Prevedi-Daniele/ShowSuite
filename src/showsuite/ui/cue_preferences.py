"""Finestra Preferenze dell'applicazione (valgono per tutti i workspace)."""
from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLineEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from ..cue.preferences import BLOCK_SIZES, DEBUG_LEVELS, STARTUP_ACTIONS, load_preferences, save_preferences

STARTUP_LABELS = {"last": "Riapri l'ultimo workspace", "launcher": "Mostra il Launcher", "new": "Nuovo workspace",
                  "nothing": "Non fare nulla"}


class PreferencesDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Preferenze")
        self.resize(520, 360)
        values = load_preferences()
        form = QFormLayout()
        self.collaborator_name = QLineEdit(values["collaborator_name"])
        self.startup_action = QComboBox()
        for key in STARTUP_ACTIONS:
            self.startup_action.addItem(STARTUP_LABELS[key], key)
        self.startup_action.setCurrentIndex(STARTUP_ACTIONS.index(values["startup_action"]) if values["startup_action"] in STARTUP_ACTIONS else 0)
        self.autosave_seconds = QSpinBox()
        self.autosave_seconds.setRange(0, 600)
        self.autosave_seconds.setSpecialValueText("come nel workspace")
        self.autosave_seconds.setValue(int(values["autosave_seconds"]))
        self.media_log_path = QLineEdit(values["media_log_path"])
        self.media_log_path.setPlaceholderText("vuoto = nessun registro")
        browse = QPushButton("Scegli…")
        browse.clicked.connect(self._browse_log)
        log_row = QWidget()
        log_layout = QHBoxLayout(log_row)
        log_layout.setContentsMargins(0, 0, 0, 0)
        log_layout.addWidget(self.media_log_path, 1)
        log_layout.addWidget(browse)
        self.prevent_sleep = QCheckBox("Impedisci la sospensione del computer in Show mode")
        self.prevent_sleep.setChecked(values["prevent_sleep"])
        self.osc_duplicate_seconds = QDoubleSpinBox()
        self.osc_duplicate_seconds.setRange(0.0, 5.0)
        self.osc_duplicate_seconds.setDecimals(2)
        self.osc_duplicate_seconds.setSingleStep(0.05)
        self.osc_duplicate_seconds.setSpecialValueText("disattivato")
        self.osc_duplicate_seconds.setValue(float(values["osc_duplicate_seconds"]))
        self.audio_block_size = QComboBox()
        for size in BLOCK_SIZES:
            self.audio_block_size.addItem(str(size) + " campioni", size)
        if values["audio_block_size"] in BLOCK_SIZES:
            self.audio_block_size.setCurrentIndex(BLOCK_SIZES.index(values["audio_block_size"]))
        self.debug_level = QComboBox()
        self.debug_level.addItems(DEBUG_LEVELS)
        self.debug_level.setCurrentText(values["debug_level"])
        form.addRow("Nome collaboratore", self.collaborator_name)
        form.addRow("All'avvio", self.startup_action)
        form.addRow("Autosave (secondi)", self.autosave_seconds)
        form.addRow("Registro media (CSV)", log_row)
        form.addRow("", self.prevent_sleep)
        form.addRow("Ignora OSC duplicati (s)", self.osc_duplicate_seconds)
        form.addRow("Buffer audio", self.audio_block_size)
        form.addRow("Livello di debug", self.debug_level)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _browse_log(self) -> None:
        path, selected = QFileDialog.getSaveFileName(self, "Registro dei media", self.media_log_path.text(), "CSV (*.csv)")
        if path != "":
            self.media_log_path.setText(path)

    def values(self) -> dict:
        return {"collaborator_name": self.collaborator_name.text().strip(),
                "startup_action": self.startup_action.currentData(),
                "autosave_seconds": self.autosave_seconds.value(), "media_log_path": self.media_log_path.text().strip(),
                "prevent_sleep": self.prevent_sleep.isChecked(),
                "osc_duplicate_seconds": float(self.osc_duplicate_seconds.value()),
                "audio_block_size": int(self.audio_block_size.currentData()),
                "debug_level": self.debug_level.currentText()}

    def accept(self) -> None:
        save_preferences(self.values())
        parent = self.parent()
        if parent is not None and hasattr(parent, "apply_preferences") == True:
            parent.apply_preferences()
        super().accept()
