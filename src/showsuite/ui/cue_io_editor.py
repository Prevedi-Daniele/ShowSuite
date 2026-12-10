"""Scheda I/O dei cue Audio, Mic, Video e Camera: patch di uscita/ingresso, canali d'ingresso, clock e traccia audio, hold at end."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QLabel, QSpinBox

from ..cue.model import TYPE_AUDIO, TYPE_CAMERA, TYPE_MIC, TYPE_VIDEO
from .cue_message_editors import BoundEditor


class IoEditor(BoundEditor):
    def __init__(self, workspace_getter):
        super().__init__()
        self.workspace_getter = workspace_getter
        self.form = QFormLayout(self)
        self.output_patch = self.bind(QComboBox(), "audio_output_patch", "data")
        self.input_patch = self.bind(QComboBox(), "audio_input_patch", "data")
        self.video_input_patch = self.bind(QComboBox(), "video_input_patch", "data")
        self.stage = self.bind(QSpinBox(), "stage", "int")
        self.stage.setRange(1, 64)
        self.first_input = self.bind(QSpinBox(), "first_input", "int")
        self.first_input.setRange(1, 128)
        self.channels = self.bind(QSpinBox(), "channels", "int")
        self.channels.setRange(1, 128)
        self.clock = self.bind(QComboBox(), "clock", "data")
        self.clock.addItem("Video", "video")
        self.clock.addItem("Audio", "audio")
        self.audio_track = self.bind(QSpinBox(), "audio_track", "int")
        self.audio_track.setRange(0, 32)
        self.audio_track.setSpecialValueText("prima traccia")
        self.hold_last_frame = self.bind(QCheckBox("Mantieni l'ultimo fotogramma a fine video"), "hold_last_frame", "bool")
        self.info = QLabel("")
        self.info.setWordWrap(True)
        self.rows = {}
        for key, label, widget in (("audio_output_patch", "Patch audio di uscita", self.output_patch),
                                   ("audio_input_patch", "Patch audio d'ingresso", self.input_patch),
                                   ("first_input", "Primo canale d'ingresso", self.first_input),
                                   ("channels", "Canali", self.channels),
                                   ("video_input_patch", "Ingresso video", self.video_input_patch),
                                   ("stage", "Stage video", self.stage),
                                   ("clock", "Clock", self.clock),
                                   ("audio_track", "Traccia audio", self.audio_track),
                                   ("hold_last_frame", "", self.hold_last_frame)):
            self.form.addRow(label, widget)
            self.rows[key] = (label, widget)
        self.form.addRow(self.info)

    @staticmethod
    def _fill(combo: QComboBox, patches: list, empty_label: str) -> None:
        combo.blockSignals(True)
        combo.clear()
        count = max(1, len(patches))
        for number in range(1, count + 1):
            name = patches[number - 1].get("name", "") if number <= len(patches) else ""
            combo.addItem("%d  %s" % (number, name if name != "" else empty_label), number)
        combo.blockSignals(False)

    def load(self, cue) -> None:
        workspace = self.workspace_getter()
        self._fill(self.output_patch, workspace.patches.get("audio", []), "(non definita)")
        self._fill(self.input_patch, workspace.patches.get("audio_input", []), "(non definito)")
        self._fill(self.video_input_patch, workspace.patches.get("video_input", []), "(non definito)")
        super().load(cue)
        visible = set()
        if cue is not None:
            kind = cue.cue_type
            if kind in (TYPE_AUDIO, TYPE_VIDEO, TYPE_MIC):
                visible.add("audio_output_patch")
            if kind in (TYPE_MIC, TYPE_CAMERA):
                visible.update(("audio_input_patch", "first_input", "channels"))
            if kind == TYPE_CAMERA:
                visible.add("video_input_patch")
            if kind in (TYPE_VIDEO, TYPE_CAMERA):
                visible.add("stage")
            if kind == TYPE_VIDEO:
                visible.update(("clock", "audio_track", "hold_last_frame"))
        for key, (label, widget) in self.rows.items():
            widget.setVisible(key in visible)
            row_label = self.form.labelForField(widget)
            if row_label is not None:
                row_label.setVisible(key in visible)
        if cue is not None:
            patch_count = len(workspace.patches.get("audio", []))
            if cue.cue_type in (TYPE_AUDIO, TYPE_VIDEO, TYPE_MIC) and patch_count == 0:
                self.info.setText("Nessuna patch audio definita (File > Patch): il cue usa la patch 1 predefinita.")
            else:
                self.info.setText("")
