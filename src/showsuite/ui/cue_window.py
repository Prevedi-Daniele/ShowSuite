"""Finestra principale della sezione Cue (stile QLab 5): lista cue, Inspector, cart, impostazioni workspace."""
from __future__ import annotations

import json
import os
import sys

from PySide6.QtCore import QEvent, QMimeData, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QBrush, QColor, QKeySequence
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDockWidget,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QGridLayout, QHBoxLayout, QHeaderView,
                               QInputDialog, QKeySequenceEdit, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                               QPlainTextEdit, QPushButton, QSpinBox, QTabBar, QTabWidget, QTableWidget, QTableWidgetItem, QToolBar, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget, QAbstractItemView, QStackedWidget)

from ..cue.engine import ManualClock, Runtime, SystemClock
from ..cue.model import (CONTINUE_AUTO_CONTINUE, CONTINUE_AUTO_FOLLOW, CONTINUE_NONE, COLORS, CUE_TYPES,
                         DuplicateNumberError, GROUP_TIMELINE, InvalidNumberError, TYPE_CART, TYPE_GROUP, Cue, Workspace)
from ..cue.playback import INFINITE
from ..cue.services import Services
from ..cue.media import probe_media
from ..cue.timeutil import format_time, parse_time
from .cue_files import CueTree, FileTargetBar, cue_type_for_path, expand_paths

CONTINUE_LABELS = ["—", "Auto-continue", "Auto-follow"]
CONTINUE_SYMBOLS = ["", "↧", "⤓"]
TYPE_LABELS = {"audio": "Audio", "mic": "Mic", "video": "Video", "camera": "Camera", "text": "Text", "light": "Light",
               "fade": "Fade", "network": "Network", "midi": "MIDI", "midi file": "MIDI File",
               "timecode": "Timecode", "group": "Group", "start": "Start", "stop": "Stop", "pause": "Pause",
               "load": "Load", "reset": "Reset", "devamp": "Devamp", "goto": "GoTo", "target": "Target",
               "arm": "Arm", "disarm": "Disarm", "wait": "Wait", "memo": "Memo", "script": "Script",
               "list": "Lista", "cart": "Cart"}
GROUP_MODE_LABELS = ["Cue List", "Start first and enter", "Start first", "Timeline", "Start random", "Cart",
                     "Playlist"]
COLOR_RGB = {"none": None, "red": "#7a2a2a", "orange": "#8a5a1f", "green": "#2c6a3a", "blue": "#2a4c7a",
             "purple": "#5a3a7a"}
SECOND_TRIGGER_LABELS = ["Nessuna", "Panic", "Stop", "Hard stop", "Hard stop e riavvia", "Devamp",
                         "Playlist: successivo", "Playlist: precedente"]

STATE_COLORS = {"running": "#1f6f3a", "pre_wait": "#8a6d1f", "paused": "#6b5a1f", "broken": "#7a2a2a",
                "playhead": "#2a4a7a"}


class ParamEditor(QWidget):
    """Editor generico dei parametri specifici del tipo: bool/int/float/str con widget dedicati, resto in JSON."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.cue: Cue | None = None
        self.form = QFormLayout(self)
        self.widgets: dict = {}
        self._loading = False

    def load(self, cue: Cue | None) -> None:
        self._loading = True
        self.cue = cue
        while self.form.rowCount() > 0:
            self.form.removeRow(0)
        self.widgets = {}
        if cue is not None:
            for key in sorted(cue.params.keys()):
                value = cue.params[key]
                widget = self._make_widget(key, value)
                self.widgets[key] = widget
                self.form.addRow(key.replace("_", " "), widget)
        self._loading = False

    def _make_widget(self, key: str, value):
        if isinstance(value, bool):
            widget = QCheckBox()
            widget.setChecked(value)
            widget.toggled.connect(lambda state, name=key: self._set(name, bool(state)))
        elif isinstance(value, int):
            widget = QSpinBox()
            widget.setRange(-1000000, 1000000)
            widget.setValue(value)
            widget.valueChanged.connect(lambda state, name=key: self._set(name, int(state)))
        elif isinstance(value, float):
            widget = QDoubleSpinBox()
            widget.setDecimals(3)
            widget.setRange(-1000000.0, 1000000.0)
            widget.setValue(value)
            widget.valueChanged.connect(lambda state, name=key: self._set(name, float(state)))
        elif isinstance(value, str):
            widget = QLineEdit(value)
            widget.editingFinished.connect(lambda name=key, field=widget: self._set(name, field.text()))
        else:
            widget = QLineEdit(json.dumps(value, ensure_ascii=False))
            widget.editingFinished.connect(lambda name=key, field=widget: self._set_json(name, field))
        return widget

    def _set(self, key: str, value) -> None:
        if self._loading == True or self.cue is None:
            return
        self.cue.params[key] = value
        self.changed.emit()

    def _set_json(self, key: str, field: QLineEdit) -> None:
        if self._loading == True or self.cue is None:
            return
        try:
            self.cue.params[key] = json.loads(field.text())
            field.setStyleSheet("")
        except ValueError:
            field.setStyleSheet("border: 1px solid #c33;")
            return
        self.changed.emit()


class Inspector(QWidget):
    changed = Signal()

    def __init__(self, workspace: Workspace):
        super().__init__()
        self.workspace = workspace
        self.cue: Cue | None = None
        self._loading = False
        self.tabs = QTabWidget()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        self.title = QLabel("Nessun cue selezionato")
        self.title.setStyleSheet("font-weight: bold;")
        layout.addWidget(self.title)
        layout.addWidget(self.tabs)
        from .cue_batch import BatchPanel
        self.batch_panel = BatchPanel()
        self.batch_panel.changed.connect(self._touch)
        self.batch_panel.setVisible(False)
        layout.addWidget(self.batch_panel)
        self._build_basics()
        self._build_triggers()
        self.params_editor = ParamEditor()
        self.params_editor.changed.connect(self.changed.emit)
        self.tabs.addTab(self.params_editor, "Parametri")
        from .cue_audio_effects import AudioEffectsEditor
        from .cue_editors import EnvelopeEditor, LevelsEditor, ObjectsEditor, SliceEditor, VideoEffectsEditor, VideoGeometryEditor
        from .cue_io_editor import IoEditor
        self.media_editors = {"Livelli": LevelsEditor(workspace), "Slice": SliceEditor(),
                              "Envelope": EnvelopeEditor(), "Oggetti": ObjectsEditor(workspace),
                              "Effetti audio": AudioEffectsEditor()}
        from .cue_light_editor import LightCommandsEditor
        self.light_editor = LightCommandsEditor()
        self.light_editor.changed.connect(self._touch)
        self.io_editor = IoEditor(lambda: self.workspace)
        self.io_editor.changed.connect(self._touch)
        # schede audio per tipo di cue (nell'ordine mostrato): Mic e Video hanno audio, Camera solo ingresso/geometria
        self.audio_tabs = {"audio": ["Livelli", "Slice", "Envelope", "Oggetti", "Effetti audio"],
                           "video": ["Livelli", "Slice", "Envelope", "Effetti audio"],
                           "mic": ["Livelli", "Effetti audio"], "camera": []}
        from .cue_message_editors import FadeEditor, MidiEditor, NetworkEditor
        self.type_editors = {"network": {"Network": NetworkEditor()}, "midi": {"MIDI": MidiEditor()},
                             "fade": {"Fade": FadeEditor()},
                             "video": {"Geometry": VideoGeometryEditor(), "Effetti video": VideoEffectsEditor()},
                             "camera": {"Geometry": VideoGeometryEditor(), "Effetti video": VideoEffectsEditor()},
                             "text": {"Geometry": VideoGeometryEditor(), "Effetti video": VideoEffectsEditor()}}
        from .cue_timeline import TimelineEditor
        self.timeline_editor = TimelineEditor()
        self.timeline_editor.changed.connect(self._touch)
        for editor in self.media_editors.values():
            editor.changed.connect(self._touch)
        for group in self.type_editors.values():
            for editor in group.values():
                if hasattr(editor, "changed") and isinstance(editor, VideoGeometryEditor):
                    editor.changed.connect(self._touch)
        for group in self.type_editors.values():
            for editor in group.values():
                editor.changed.connect(self._touch)

    @staticmethod
    def _top_aligned(page: QWidget) -> QWidget:
        holder = QWidget()
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(page)
        layout.addStretch(1)
        return holder

    # --- Basics ---
    def _build_basics(self) -> None:
        page = QWidget()
        form = QFormLayout(page)
        self.number = QLineEdit()
        self.number.editingFinished.connect(self._set_number)
        self.number_error = QLabel("")
        self.number_error.setStyleSheet("color: #e66;")
        self.number_error.setFixedHeight(16)
        self.name = QLineEdit()
        self.name.editingFinished.connect(lambda: self._set_attr("name", self.name.text()))
        self.notes = QPlainTextEdit()
        self.notes.setFixedHeight(60)
        self.notes.textChanged.connect(lambda: self._set_attr("notes", self.notes.toPlainText()))
        self.target = QLineEdit()
        self.target.setPlaceholderText("numero o id del cue target")
        self.target.editingFinished.connect(self._set_target)
        self.pre_wait = QLineEdit()
        self.pre_wait.editingFinished.connect(lambda: self._set_time("pre_wait", self.pre_wait))
        self.duration = QLineEdit()
        self.duration.editingFinished.connect(lambda: self._set_time("duration", self.duration))
        self.post_wait = QLineEdit()
        self.post_wait.editingFinished.connect(lambda: self._set_time("post_wait", self.post_wait))
        self.continue_mode = QComboBox()
        self.continue_mode.addItems(CONTINUE_LABELS)
        self.continue_mode.currentIndexChanged.connect(lambda index: self._set_attr("continue_mode", index))
        self.color = QComboBox()
        self.color.addItems(COLORS)
        self.color.currentTextChanged.connect(lambda text: self._set_attr("color", text))
        self.color_condition = QComboBox()
        self.color_condition.addItems(["always", "before_action", "after_action"])
        self.color_condition.currentTextChanged.connect(lambda text: self._set_attr("color_condition", text))
        self.armed = QCheckBox("Armato")
        self.armed.toggled.connect(lambda state: self._set_attr("armed", bool(state)))
        self.flagged = QCheckBox("Flag")
        self.flagged.toggled.connect(lambda state: self._set_attr("flagged", bool(state)))
        self.auto_load = QCheckBox("Auto-load")
        self.auto_load.toggled.connect(lambda state: self._set_attr("auto_load", bool(state)))
        self.group_mode = QComboBox()
        self.group_mode.addItems(GROUP_MODE_LABELS)
        self.group_mode.currentIndexChanged.connect(self._set_group_mode)
        self.file_bar = FileTargetBar()
        self.file_bar.chosen.connect(self._set_file)
        form.addRow("Numero", self.number)
        form.addRow("", self.number_error)
        form.addRow("Nome", self.name)
        form.addRow("Modo Group", self.group_mode)
        form.addRow("File", self.file_bar)
        form.addRow("Target", self.target)
        form.addRow("Pre-wait", self.pre_wait)
        form.addRow("Durata", self.duration)
        form.addRow("Post-wait", self.post_wait)
        form.addRow("Continue", self.continue_mode)
        flags = QHBoxLayout()
        flags.addWidget(self.armed)
        flags.addWidget(self.flagged)
        flags.addWidget(self.auto_load)
        form.addRow(flags)
        form.addRow("Colore", self.color)
        form.addRow("Condizione colore", self.color_condition)
        form.addRow("Note", self.notes)
        self.tabs.addTab(self._top_aligned(page), "Basics")

    def _build_triggers(self) -> None:
        page = QWidget()
        form = QFormLayout(page)
        self.hotkey = QKeySequenceEdit()
        self.hotkey.editingFinished.connect(self._set_hotkey)
        self.midi_trigger = QLineEdit()
        self.midi_trigger.setPlaceholderText("note_on canale(0=ws,-1=any) byte1 byte2  es: note_on 0 60 any")
        self.midi_trigger.editingFinished.connect(self._set_midi_trigger)
        self.wall_clock = QLineEdit()
        self.wall_clock.setPlaceholderText("hh:mm:ss  [giorni 0-6 separati da virgola]")
        self.wall_clock.editingFinished.connect(self._set_wall_clock)
        self.timecode = QLineEdit()
        self.timecode.setPlaceholderText("h:m:s:f  (richiede sync timecode sulla lista)")
        self.timecode.editingFinished.connect(self._set_timecode)
        self.second_trigger = QComboBox()
        self.second_trigger.addItems(SECOND_TRIGGER_LABELS)
        self.second_trigger.currentIndexChanged.connect(lambda index: self._set_attr("second_trigger_action", index))
        self.on_release = QCheckBox("Il rilascio vale come secondo trigger")
        self.on_release.toggled.connect(lambda state: self._set_attr("second_trigger_on_release", bool(state)))
        self.fade_stop_mode = QComboBox()
        self.fade_stop_mode.addItems(["Off", "Peers", "Lista/Cart", "Tutti"])
        self.fade_stop_mode.currentIndexChanged.connect(lambda index: self._set_dict("fade_and_stop_others", "mode", index))
        self.fade_stop_time = QDoubleSpinBox()
        self.fade_stop_time.setRange(0, 3600)
        self.fade_stop_time.valueChanged.connect(lambda value: self._set_dict("fade_and_stop_others", "time", value))
        self.duck_enabled = QCheckBox("Duck/boost altri cue")
        self.duck_enabled.toggled.connect(lambda state: self._set_dict("duck_others", "enabled", bool(state)))
        self.duck_level = QDoubleSpinBox()
        self.duck_level.setRange(-120, 12)
        self.duck_level.valueChanged.connect(lambda value: self._set_dict("duck_others", "level", value))
        form.addRow("Hotkey", self.hotkey)
        form.addRow("MIDI", self.midi_trigger)
        form.addRow("Wall clock", self.wall_clock)
        form.addRow("Timecode", self.timecode)
        form.addRow("Secondo trigger", self.second_trigger)
        form.addRow(self.on_release)
        form.addRow("Fade & stop altri", self.fade_stop_mode)
        form.addRow("Tempo fade & stop", self.fade_stop_time)
        form.addRow(self.duck_enabled)
        form.addRow("Livello duck (dB)", self.duck_level)
        self.tabs.addTab(self._top_aligned(page), "Triggers")

    # --- caricamento ---
    def load_many(self, cues: list) -> None:
        """Piu' cue selezionati: mostra il pannello di modifica multipla al posto delle schede."""
        self.cue = None
        self.title.setText("%d cue selezionati" % len(cues))
        self.tabs.setVisible(False)
        self.batch_panel.setVisible(True)
        self.batch_panel.load(cues)

    def load(self, cue: Cue | None) -> None:
        self.tabs.setVisible(True)
        self.batch_panel.setVisible(False)
        self._loading = True
        self.cue = cue
        if cue is None:
            self.title.setText("Nessun cue selezionato")
            self.params_editor.load(None)
            while self.tabs.count() > 3:
                self.tabs.removeTab(3)
            self._loading = False
            return
        self.title.setText("%s — %s" % (TYPE_LABELS.get(cue.cue_type, cue.cue_type), cue.display_name(self.workspace)))
        self.number.setText(cue.number)
        self.number_error.setText("")
        self.name.setText(cue.name)
        self.name.setPlaceholderText(cue.default_name(self.workspace))
        self.notes.setPlainText(cue.notes)
        target = self.workspace.find_target(cue)
        self.target.setText(cue.target_number if cue.target_number != "" else (target.number if target else ""))
        self.target.setEnabled(cue.has_cue_target())
        self.file_bar.load(cue, probe_media(cue.params.get("file_target", ""), cue.cue_type) if cue.has_file_target() else None)
        self.pre_wait.setText(format_time(cue.pre_wait))
        self.duration.setText(format_time(cue.duration))
        self.duration.setEnabled(cue.allows_editing_duration())
        self.post_wait.setText(format_time(cue.post_wait))
        self.continue_mode.setCurrentIndex(cue.continue_mode)
        self.color.setCurrentText(cue.color)
        self.color_condition.setCurrentText(cue.color_condition)
        self.armed.setChecked(cue.armed)
        self.flagged.setChecked(cue.flagged)
        self.auto_load.setChecked(cue.auto_load)
        self.group_mode.setEnabled(cue.cue_type == TYPE_GROUP)
        if cue.cue_type == TYPE_GROUP:
            self.group_mode.setCurrentIndex(cue.group_mode())
        triggers = cue.triggers
        self.hotkey.setKeySequence(QKeySequence(triggers.get("hotkey") or ""))
        midi = triggers.get("midi")
        self.midi_trigger.setText("" if not midi else "%s %s %s %s" % (midi.get("status", "note_on"),
                                  midi.get("channel", 0), midi.get("byte1", "any"), midi.get("byte2", "any")))
        wall = triggers.get("wall_clock")
        self.wall_clock.setText("" if not wall else wall.get("time", "") + (
            "  " + ",".join(str(day) for day in wall.get("days", [])) if wall.get("days") else ""))
        timecode = triggers.get("timecode")
        self.timecode.setText("" if not timecode else str(timecode.get("time", "")))
        self.second_trigger.setCurrentIndex(cue.second_trigger_action)
        self.on_release.setChecked(cue.second_trigger_on_release)
        self.fade_stop_mode.setCurrentIndex(int(cue.fade_and_stop_others.get("mode", 0)))
        self.fade_stop_time.setValue(float(cue.fade_and_stop_others.get("time", 0.0)))
        self.duck_enabled.setChecked(bool(cue.duck_others.get("enabled", False)))
        self.duck_level.setValue(float(cue.duck_others.get("level", -12.0)))
        self.params_editor.load(cue)
        self._show_media_editors(cue)
        self._loading = False

    def _show_media_editors(self, cue: Cue) -> None:
        while self.tabs.count() > 3:
            self.tabs.removeTab(3)
        if cue.cue_type == "light":
            self.light_editor.load(cue)
            self.tabs.addTab(self.light_editor, "Comandi")
        if cue.cue_type in self.audio_tabs:
            self.io_editor.load(cue)
            self.tabs.addTab(self._top_aligned(self.io_editor), "I/O")
            for title in self.audio_tabs[cue.cue_type]:
                editor = self.media_editors[title]
                editor.load(cue)
                self.tabs.addTab(editor, title)
        if cue.cue_type == "group" and cue.group_mode() == GROUP_TIMELINE:
            self.timeline_editor.load(cue)
            self.tabs.addTab(self.timeline_editor, "Timeline")
        for title, editor in self.type_editors.get(cue.cue_type, {}).items():
            editor.load(cue)
            self.tabs.addTab(self._top_aligned(editor) if title not in ("Fade", "Effetti video") else editor, title)

    def _set_file(self, path: str) -> None:
        """Imposta il file target scelto con il selettore (la durata si rilegge dal file)."""
        if self.cue is None or self._loading == True:
            return
        self.workspace.push_undo()
        self.cue.params["file_target"] = path
        self.cue.params["media_duration"] = None
        self._touch()
        self.load(self.cue)

    # --- scrittura ---
    def _touch(self) -> None:
        self.workspace.modified = True
        self.changed.emit()

    def _set_attr(self, name: str, value) -> None:
        if self._loading == True or self.cue is None:
            return
        setattr(self.cue, name, value)
        self._touch()

    def _set_dict(self, attribute: str, key: str, value) -> None:
        if self._loading == True or self.cue is None:
            return
        getattr(self.cue, attribute)[key] = value
        self._touch()

    def _set_number(self) -> None:
        if self._loading == True or self.cue is None:
            return
        try:
            self.workspace.set_number(self.cue, self.number.text())
            self.number_error.setText("")
        except (DuplicateNumberError, InvalidNumberError) as problem:
            self.number_error.setText(str(problem))
            return
        self._touch()

    def _set_time(self, name: str, field: QLineEdit) -> None:
        if self._loading == True or self.cue is None:
            return
        try:
            setattr(self.cue, name, max(0.0, parse_time(field.text())))
        except ValueError:
            field.setStyleSheet("border: 1px solid #c33;")
            return
        field.setStyleSheet("")
        field.setText(format_time(getattr(self.cue, name)))
        self._touch()

    def _set_target(self) -> None:
        if self._loading == True or self.cue is None:
            return
        text = self.target.text().strip()
        found = self.workspace.find_by_number(text) or self.workspace.find_by_id(text)
        if found is None and text != "":
            self.target.setStyleSheet("border: 1px solid #c33;")
            return
        self.target.setStyleSheet("")
        self.cue.target_id = found.unique_id if found is not None else ""
        self.cue.target_number = ""
        self._touch()

    def _set_group_mode(self, index: int) -> None:
        if self._loading == True or self.cue is None or self.cue.cue_type != TYPE_GROUP:
            return
        self.cue.params["group_mode"] = index
        self._touch()

    def _set_hotkey(self) -> None:
        if self._loading == True or self.cue is None:
            return
        text = self.hotkey.keySequence().toString()
        self.cue.triggers["hotkey"] = text if text != "" else None
        self._touch()

    def _set_midi_trigger(self) -> None:
        if self._loading == True or self.cue is None:
            return
        parts = self.midi_trigger.text().split()
        if len(parts) == 0:
            self.cue.triggers["midi"] = None
        elif len(parts) == 4:
            self.cue.triggers["midi"] = {"status": parts[0], "channel": int(parts[1]), "byte1": parts[2],
                                         "byte2": parts[3]}
        else:
            self.midi_trigger.setStyleSheet("border: 1px solid #c33;")
            return
        self.midi_trigger.setStyleSheet("")
        self._touch()

    def _set_wall_clock(self) -> None:
        if self._loading == True or self.cue is None:
            return
        parts = self.wall_clock.text().split()
        if len(parts) == 0:
            self.cue.triggers["wall_clock"] = None
        else:
            days = [int(day) for day in parts[1].split(",")] if len(parts) > 1 else []
            self.cue.triggers["wall_clock"] = {"time": parts[0], "days": days}
        self._touch()

    def _set_timecode(self) -> None:
        if self._loading == True or self.cue is None:
            return
        text = self.timecode.text().strip()
        self.cue.triggers["timecode"] = {"time": text} if text != "" else None
        self._touch()


class CartView(QWidget):
    """Griglia di pulsanti per un Cart: un clic avvia il cue (senza playhead)."""
    cue_clicked = Signal(object)

    def __init__(self, runtime: Runtime):
        super().__init__()
        self.runtime = runtime
        self.cart: Cue | None = None
        self.grid = QGridLayout(self)
        self.buttons: dict = {}

    def load(self, cart: Cue) -> None:
        self.cart = cart
        while self.grid.count() > 0:
            item = self.grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.buttons = {}
        rows = int(cart.params["rows"])
        columns = int(cart.params["columns"])
        for child in cart.children:
            button = QPushButton("%s\n%s" % (child.number, child.display_name(self.runtime.workspace)))
            button.setMinimumHeight(54)
            button.clicked.connect(lambda checked=False, cue=child: self.cue_clicked.emit(cue))
            self.grid.addWidget(button, child.cart_row - 1, child.cart_column - 1)
            self.buttons[child.unique_id] = button
        for row in range(rows):
            self.grid.setRowStretch(row, 1)
        for column in range(columns):
            self.grid.setColumnStretch(column, 1)

    def refresh(self) -> None:
        for identifier, button in self.buttons.items():
            cue = self.runtime.workspace.find_by_id(identifier)
            if cue is None:
                continue
            running = self.runtime.is_active(cue)
            button.setStyleSheet("background: %s;" % (STATE_COLORS["running"] if running else "#33363b"))


KEYBOARD_LABELS = {"go": "GO", "preview": "Preview", "load": "Load", "panic": "Panic", "pause": "Pause",
                   "pause_all": "Pause All", "resume_all": "Resume All", "panic_all": "Panic All",
                   "edit_number": "Modifica numero", "edit_name": "Modifica nome", "edit_notes": "Modifica note",
                   "edit_target": "Modifica target", "edit_pre_wait": "Modifica pre-wait",
                   "edit_duration": "Modifica durata", "edit_post_wait": "Modifica post-wait",
                   "edit_continue": "Modifica continue", "flag": "Flag"}
WORKSPACE_CONTROLS = [("go", "GO"), ("preview", "Preview"), ("load", "Load"), ("panic", "Panic"), ("pause", "Pause"),
                      ("pause_all", "Pause All"), ("resume_all", "Resume All"), ("panic_all", "Panic All")]
AUDITION_CATEGORIES = [("audio", "Audio"), ("video", "Video"), ("midi", "MIDI"), ("mtc", "Timecode (MTC)"),
                       ("ltc", "Timecode (LTC)"), ("network", "Rete"), ("light", "Luci")]


class SettingsDialog(QDialog):
    """Impostazioni del workspace (General, OSC, MIDI/MSC, Audition/Override): editor generico dei campi."""

    midi_captured = Signal(int, object)
    osc_captured = Signal(int, str)

    def __init__(self, workspace: Workspace, parent=None, triggers=None):
        super().__init__(parent)
        self.triggers = triggers
        self.capturing: tuple | None = None
        self.setWindowTitle("Impostazioni workspace")
        self.workspace = workspace
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        groups = {"Generali": ["min_go_time", "key_up", "panic_duration", "auto_number", "auto_number_increment",
                               "auto_load_default", "lock_playhead_to_selection", "start_cue_on_open",
                               "prompt_cue_on_close", "copy_media", "autosave_seconds", "backup_auto", "backup_before_save",
                               "backup_rotate", "open_cue_number", "close_cue_number", "always_audition",
                               "max_volume", "min_volume", "display_size", "active_cues_sort"],
                  "OSC": ["osc_access", "osc_port", "osc_reply_port", "osc_plain_port"],
                  "MIDI / MSC": ["midi_channel", "use_msc", "msc_device_id", "use_musical_midi"]}
        self.editors: dict = {}
        for title, keys in groups.items():
            page = QWidget()
            form = QFormLayout(page)
            for key in keys:
                value = workspace.settings[key]
                editor = self._editor_for(value, key)
                self.editors[key] = editor
                form.addRow(key.replace("_", " "), editor)
            tabs.addTab(page, title)
        audition_page = QWidget()
        audition_form = QFormLayout(audition_page)
        self.audition_editors: dict = {}
        for category, label in AUDITION_CATEGORIES:
            row = QHBoxLayout()
            mode = QComboBox()
            mode.addItem("Lascia invariato", "unchanged")
            mode.addItem("Nessuna uscita", "none")
            mode.addItem("Patch alternativa", "patch")
            if category == "video":
                mode.addItem("Finestra Audition", "window")
            if category == "light":
                mode.addItem("Scheda Audition", "window")
            number = QSpinBox()
            number.setRange(1, 999)
            current = str(workspace.settings.get("audition", {}).get(category, "unchanged"))
            if current.startswith("patch:"):
                mode.setCurrentIndex(mode.findData("patch"))
                number.setValue(int(current.split(":", 1)[1]))
            else:
                mode.setCurrentIndex(max(0, mode.findData(current)))
            row.addWidget(mode)
            row.addWidget(QLabel("n."))
            row.addWidget(number)
            self.audition_editors[category] = (mode, number)
            audition_form.addRow(label, row)
        tabs.addTab(audition_page, "Audition")
        keyboard_page = QWidget()
        keyboard_form = QFormLayout(keyboard_page)
        self.keyboard_editors: dict = {}
        stored_keys = workspace.settings.get("keyboard_controls", {})
        for command, label in KEYBOARD_LABELS.items():
            editor = QKeySequenceEdit(QKeySequence(stored_keys.get(command, "")))
            editor.setMaximumSequenceLength(1)
            self.keyboard_editors[command] = editor
            keyboard_form.addRow(label, editor)
        tabs.addTab(keyboard_page, "Tastiera")
        controls_page = QWidget()
        controls_layout = QVBoxLayout(controls_page)
        self.controls_table = QTableWidget(len(WORKSPACE_CONTROLS), 7)
        self.controls_table.setHorizontalHeaderLabels(["Controllo", "MIDI", "Byte 1", "Byte 2", "Indirizzo OSC", "Capture MIDI", "Capture OSC"])
        midi_map = workspace.settings.get("musical_midi_controls", {})
        osc_map = workspace.settings.get("osc_controls", {})
        for row, (command, label) in enumerate(WORKSPACE_CONTROLS):
            name_item = QTableWidgetItem(label)
            name_item.setData(Qt.UserRole, command)
            name_item.setFlags(Qt.ItemIsEnabled)
            self.controls_table.setItem(row, 0, name_item)
            mapping = midi_map.get(command, {})
            status = QComboBox()
            status.addItem("-", "")
            for status_name in ("note_on", "note_off", "program_change", "control_change"):
                status.addItem(status_name, status_name)
            status.setCurrentIndex(max(0, status.findData(mapping.get("status", ""))))
            self.controls_table.setCellWidget(row, 1, status)
            self.controls_table.setItem(row, 2, QTableWidgetItem(str(mapping.get("byte1", "any"))))
            self.controls_table.setItem(row, 3, QTableWidgetItem(str(mapping.get("byte2", "any"))))
            self.controls_table.setItem(row, 4, QTableWidgetItem(str(osc_map.get(command, ""))))
            midi_button = QPushButton("Capture…")
            midi_button.clicked.connect(lambda checked=False, chosen=row: self.toggle_capture("midi", chosen))
            self.controls_table.setCellWidget(row, 5, midi_button)
            osc_button = QPushButton("Capture…")
            osc_button.clicked.connect(lambda checked=False, chosen=row: self.toggle_capture("osc", chosen))
            self.controls_table.setCellWidget(row, 6, osc_button)
        self.midi_captured.connect(self.finish_midi_capture)
        self.osc_captured.connect(self.finish_osc_capture)
        controls_layout.addWidget(self.controls_table)
        tabs.addTab(controls_page, "Controlli")
        broadcast_page = QWidget()
        broadcast_layout = QVBoxLayout(broadcast_page)
        broadcast = workspace.settings.get("msc_broadcast", {"enabled": False, "destinations": []})
        self.msc_broadcast_enabled = QCheckBox("Abilita MSC broadcast")
        self.msc_broadcast_enabled.setChecked(broadcast.get("enabled", False) == True)
        broadcast_layout.addWidget(self.msc_broadcast_enabled)
        self.msc_broadcast_table = QTableWidget(0, 3)
        self.msc_broadcast_table.setHorizontalHeaderLabels(["Patch MIDI", "Formato comando", "Device ID"])
        for destination in broadcast.get("destinations", []):
            self._add_broadcast_row(destination)
        broadcast_layout.addWidget(self.msc_broadcast_table)
        add_button = QPushButton("Nuova destinazione")
        add_button.clicked.connect(lambda: self._add_broadcast_row({"patch": 1, "command_format": 1, "device_id": 127}))
        remove_button = QPushButton("Rimuovi selezionata")
        remove_button.clicked.connect(lambda: self.msc_broadcast_table.removeRow(self.msc_broadcast_table.currentRow()))
        broadcast_layout.addWidget(add_button)
        broadcast_layout.addWidget(remove_button)
        tabs.addTab(broadcast_page, "MSC Broadcast")
        self._build_collaboration(tabs, workspace)
        passcodes = QWidget()
        self.passcode_edit = QPlainTextEdit(json.dumps(workspace.settings["passcodes"], indent=1))
        QVBoxLayout(passcodes).addWidget(self.passcode_edit)
        tabs.addTab(passcodes, "Passcode OSC")
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        import_button = buttons.addButton("Importa…", QDialogButtonBox.ActionRole)
        import_button.clicked.connect(self.ask_import)
        export_button = buttons.addButton("Esporta…", QDialogButtonBox.ActionRole)
        export_button.clicked.connect(self.ask_export)
        layout.addWidget(buttons)

    def _build_collaboration(self, tabs, workspace) -> None:
        settings = workspace.settings["collaboration"]
        page = QWidget()
        layout = QVBoxLayout(page)
        self.collab_allow = QCheckBox("Consenti connessioni di collaborazione")
        self.collab_allow.setChecked(settings.get("allow", False) == True)
        self.collab_ask = QCheckBox("Chiedi prima di accettare un nuovo collaboratore")
        self.collab_ask.setChecked(settings.get("ask_before_allowing", True) == True)
        self.collab_port = QSpinBox()
        self.collab_port.setRange(1024, 65535)
        self.collab_port.setValue(int(settings.get("port", 53100)))
        port_row = QHBoxLayout()
        port_row.addWidget(QLabel("Porta"))
        port_row.addWidget(self.collab_port)
        port_row.addStretch(1)
        self.collab_default = {}
        default_row = QHBoxLayout()
        default_row.addWidget(QLabel("Permessi predefiniti"))
        for key, label in (("view", "Vedi"), ("edit", "Modifica"), ("control", "Controlla")):
            box = QCheckBox(label)
            box.setChecked(key in settings.get("default_permissions", ["view"]))
            self.collab_default[key] = box
            default_row.addWidget(box)
        default_row.addStretch(1)
        self.collab_table = QTableWidget(0, 6)
        self.collab_table.setHorizontalHeaderLabels(["Nome", "ID macchina", "Indirizzo", "Vedi", "Modifica", "Controlla"])
        for entry in settings.get("collaborators", []):
            row = self.collab_table.rowCount()
            self.collab_table.insertRow(row)
            for column, key in enumerate(("name", "machine_id", "address")):
                item = QTableWidgetItem(str(entry.get(key, "")))
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.collab_table.setItem(row, column, item)
            for column, key in enumerate(("view", "edit", "control")):
                check = QTableWidgetItem("")
                check.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
                check.setCheckState(Qt.Checked if entry.get(key, False) == True else Qt.Unchecked)
                self.collab_table.setItem(row, 3 + column, check)
        remove = QPushButton("Rimuovi collaboratore")
        remove.clicked.connect(lambda: self.collab_table.removeRow(self.collab_table.currentRow()))
        for widget in (self.collab_allow, self.collab_ask):
            layout.addWidget(widget)
        layout.addLayout(port_row)
        layout.addLayout(default_row)
        layout.addWidget(self.collab_table)
        layout.addWidget(remove)
        tabs.addTab(page, "Collaborazione")

    def collaboration_values(self) -> dict:
        existing = self.workspace.settings["collaboration"]
        collaborators = []
        for row in range(self.collab_table.rowCount()):
            collaborators.append({"name": self.collab_table.item(row, 0).text(), "machine_id": self.collab_table.item(row, 1).text(),
                                  "address": self.collab_table.item(row, 2).text(),
                                  "view": self.collab_table.item(row, 3).checkState() == Qt.Checked,
                                  "edit": self.collab_table.item(row, 4).checkState() == Qt.Checked,
                                  "control": self.collab_table.item(row, 5).checkState() == Qt.Checked})
        values = dict(existing)
        values.update({"allow": self.collab_allow.isChecked(), "ask_before_allowing": self.collab_ask.isChecked(),
                       "port": int(self.collab_port.value()),
                       "default_permissions": [key for key, box in self.collab_default.items() if box.isChecked() == True],
                       "collaborators": collaborators})
        return values

    def toggle_capture(self, kind: str, row: int) -> None:
        """Capture: il prossimo messaggio compatibile viene assegnato al controllo; un secondo clic annulla."""
        if self.triggers is None:
            return
        if self.capturing is not None:
            previous_kind, previous_row = self.capturing
            self.cancel_capture()
            if (previous_kind, previous_row) == (kind, row):
                return
        self.capturing = (kind, row)
        if kind == "midi":
            self.controls_table.item(row, 2).setText("Waiting...")
            self.controls_table.item(row, 3).setText("Waiting...")
            self.triggers.midi_capture = lambda data, chosen=row: self.midi_captured.emit(chosen, data)
        else:
            self.controls_table.item(row, 4).setText("Waiting...")
            self.triggers.osc_capture = lambda address, chosen=row: self.osc_captured.emit(chosen, address)

    def cancel_capture(self) -> None:
        if self.capturing is None:
            return
        kind, row = self.capturing
        self.capturing = None
        if self.triggers is not None:
            self.triggers.midi_capture = None
            self.triggers.osc_capture = None
        if kind == "midi":
            self.controls_table.item(row, 2).setText("any")
            self.controls_table.item(row, 3).setText("any")
        else:
            self.controls_table.item(row, 4).setText("")

    def finish_midi_capture(self, row: int, data) -> None:
        names = {0x80: "note_off", 0x90: "note_on", 0xB0: "control_change", 0xC0: "program_change"}
        status_widget = self.controls_table.cellWidget(row, 1)
        status_widget.setCurrentIndex(max(0, status_widget.findData(names.get(data[0] & 0xF0, ""))))
        self.controls_table.item(row, 2).setText(str(data[1]))
        self.controls_table.item(row, 3).setText(str(data[2]) if len(data) > 2 else "any")
        self.capturing = None

    def finish_osc_capture(self, row: int, address: str) -> None:
        self.controls_table.item(row, 4).setText(address)
        self.capturing = None

    def done(self, result: int) -> None:
        self.cancel_capture()
        super().done(result)

    def keyboard_conflicts(self) -> list:
        """Comandi con la stessa scorciatoia (la scorciatoia vuota non conta)."""
        seen: dict = {}
        conflicts = []
        for command, editor in self.keyboard_editors.items():
            text = editor.keySequence().toString()
            if text == "":
                continue
            if text in seen:
                conflicts.append((seen[text], command, text))
            else:
                seen[text] = command
        return conflicts

    def accept(self) -> None:
        conflicts = self.keyboard_conflicts()
        if len(conflicts) > 0:
            first, second, text = conflicts[0]
            QMessageBox.warning(self, "Tastiera", "La scorciatoia %s è assegnata sia a %s sia a %s." %
                                (text, KEYBOARD_LABELS[first], KEYBOARD_LABELS[second]))
            return
        super().accept()

    def ask_sections(self, title: str) -> list | None:
        from ..cue.settings_io import SECTIONS
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        column = QVBoxLayout(dialog)
        boxes = {}
        for name in SECTIONS:
            box = QCheckBox(name)
            box.setChecked(True)
            boxes[name] = box
            column.addWidget(box)
        all_button = QPushButton("Tutte / nessuna")
        all_button.clicked.connect(lambda: [box.setChecked(any(item.isChecked() == False for item in boxes.values()))
                                            for box in boxes.values()])
        column.addWidget(all_button)
        answer = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        answer.accepted.connect(dialog.accept)
        answer.rejected.connect(dialog.reject)
        column.addWidget(answer)
        if dialog.exec() != QDialog.Accepted:
            return None
        return [name for name, box in boxes.items() if box.isChecked() == True]

    def ask_export(self) -> None:
        from ..cue.settings_io import save_settings_file
        sections = self.ask_sections("Esporta impostazioni")
        if sections is None or len(sections) == 0:
            return
        path, selected = QFileDialog.getSaveFileName(self, "Esporta impostazioni", "", "Impostazioni ShowSuite (*.showsettings)")
        if path != "":
            save_settings_file(self.workspace, path, sections)

    def ask_import(self) -> None:
        from ..cue.settings_io import default_settings_file, import_settings, load_settings_file
        answer = QMessageBox.question(self, "Importa impostazioni", "Importare dalle impostazioni predefinite? (No = da file)",
                                      QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
        if answer == QMessageBox.Cancel:
            return
        if answer == QMessageBox.Yes:
            data = default_settings_file()
        else:
            path, selected = QFileDialog.getOpenFileName(self, "Importa impostazioni", "", "Impostazioni ShowSuite (*.showsettings)")
            if path == "":
                return
            try:
                data = load_settings_file(path)
            except (OSError, ValueError):
                QMessageBox.warning(self, "Importa impostazioni", "File non valido.")
                return
        sections = self.ask_sections("Importa impostazioni")
        if sections is None or len(sections) == 0:
            return
        try:
            import_settings(self.workspace, data, sections)
        except ValueError:
            QMessageBox.warning(self, "Importa impostazioni", "Il file non è un file di impostazioni ShowSuite.")
            return
        QMessageBox.information(self, "Importa impostazioni", "Impostazioni importate. Riapri la finestra per vederle.")
        self.reject()

    def _add_broadcast_row(self, destination: dict) -> None:
        row = self.msc_broadcast_table.rowCount()
        self.msc_broadcast_table.insertRow(row)
        self.msc_broadcast_table.setItem(row, 0, QTableWidgetItem(str(destination.get("patch", 1))))
        self.msc_broadcast_table.setItem(row, 1, QTableWidgetItem(str(destination.get("command_format", 1))))
        self.msc_broadcast_table.setItem(row, 2, QTableWidgetItem(str(destination.get("device_id", 127))))

    def _editor_for(self, value, key: str = ""):
        if key == "active_cues_sort":
            widget = QComboBox()
            widget.addItem("Il più recente in fondo", "newest_last")
            widget.addItem("Il più recente in cima", "newest_first")
            widget.setCurrentIndex(max(0, widget.findData(value)))
            return widget
        if isinstance(value, bool):
            widget = QCheckBox()
            widget.setChecked(value)
        elif isinstance(value, int):
            widget = QSpinBox()
            widget.setRange(-1000000, 1000000)
            widget.setValue(value)
        elif isinstance(value, float):
            widget = QDoubleSpinBox()
            widget.setRange(-1000.0, 100000.0)
            widget.setValue(value)
        else:
            widget = QLineEdit(str(value))
        return widget

    def apply(self) -> None:
        audition = self.workspace.settings.setdefault("audition", {})
        for category, (mode, number) in self.audition_editors.items():
            choice = mode.currentData()
            audition[category] = "patch:%d" % number.value() if choice == "patch" else choice
        keyboard = self.workspace.settings.setdefault("keyboard_controls", {})
        for command, editor in self.keyboard_editors.items():
            keyboard[command] = editor.keySequence().toString()
        midi_map = {}
        osc_map = {}
        for row in range(self.controls_table.rowCount()):
            command = self.controls_table.item(row, 0).data(Qt.UserRole)
            status = self.controls_table.cellWidget(row, 1).currentData()
            if status != "":
                midi_map[command] = {"status": status, "byte1": self.controls_table.item(row, 2).text().strip() or "any",
                                     "byte2": self.controls_table.item(row, 3).text().strip() or "any"}
            address = self.controls_table.item(row, 4).text().strip()
            if address != "":
                osc_map[command] = address
        destinations = []
        for row in range(self.msc_broadcast_table.rowCount()):
            try:
                destinations.append({"patch": int(self.msc_broadcast_table.item(row, 0).text()),
                                     "command_format": int(self.msc_broadcast_table.item(row, 1).text()),
                                     "device_id": int(self.msc_broadcast_table.item(row, 2).text())})
            except ValueError:
                continue
        self.workspace.settings["msc_broadcast"] = {"enabled": self.msc_broadcast_enabled.isChecked(),
                                                    "destinations": destinations}
        self.workspace.settings["musical_midi_controls"] = midi_map
        self.workspace.settings["osc_controls"] = osc_map
        for key, editor in self.editors.items():
            if isinstance(editor, QComboBox):
                self.workspace.settings[key] = editor.currentData()
            elif isinstance(editor, QCheckBox):
                self.workspace.settings[key] = editor.isChecked()
            elif isinstance(editor, (QSpinBox, QDoubleSpinBox)):
                self.workspace.settings[key] = editor.value()
            else:
                self.workspace.settings[key] = editor.text()
        self.workspace.settings["collaboration"] = self.collaboration_values()
        try:
            self.workspace.settings["passcodes"] = json.loads(self.passcode_edit.toPlainText())
        except ValueError:
            pass
        self.workspace.modified = True


class CueWindow(QMainWindow):
    audition_window_needed = Signal(int)
    collaborator_requested = Signal(object)

    def __init__(self, workspace: Workspace | None = None, runtime: Runtime | None = None, services_options: dict | None = None):
        super().__init__()
        self.workspace = workspace if workspace is not None else Workspace()
        self.runtime = runtime if runtime is not None else Runtime(self.workspace, SystemClock(), check_files=True)
        self.tool_windows: dict = {}
        self.services_options = services_options if services_options is not None else {}
        self.services = Services(self.runtime, **self.services_options)
        self.audition_window_needed.connect(lambda number: self.open_monitor("audition", number))
        self.collaborator_requested.connect(self._on_collaborator_request)
        self.runtime.listeners.append(self._audition_listener)
        self.setWindowTitle("ShowSuite Cue")
        self.resize(1280, 760)
        self._items: dict = {}
        self._building = False
        self.list_tabs = QTabBar()
        self.list_tabs.currentChanged.connect(self._list_tab_changed)
        self.list_tabs.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list_tabs.customContextMenuRequested.connect(self._tab_menu)
        self.tree = CueTree()
        self.tree.setAcceptDrops(True)
        self.tree.files_dropped.connect(self._files_dropped)
        self._collapsed_ids: set = set()
        self.tree.itemCollapsed.connect(lambda item: self._remember_collapse(item, True))
        self.tree.itemExpanded.connect(lambda item: self._remember_collapse(item, False))
        self.tree.setColumnCount(9)
        self.tree.setHeaderLabels(["", "N.", "Nome", "Target", "Pre-wait", "Durata", "Post-wait", "Cont.", "Trigger"])
        header = self.tree.header()
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        for column in (0, 1, 3, 4, 5, 6, 7, 8):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setDragDropMode(QAbstractItemView.InternalMove)
        self.tree.setAlternatingRowColors(True)
        self.tree.itemSelectionChanged.connect(self._selection_changed)
        self.tree.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tree.itemDoubleClicked.connect(self._item_double_clicked)
        self.tree.itemClicked.connect(self._item_clicked)
        self.tree.itemChanged.connect(self._item_edited)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self._editing_cue_id = ""
        self.ask_save_on_close = False
        from .cue_video_output import ScreenOutputs
        self.screen_outputs = ScreenOutputs()
        self.tree.model().rowsMoved.connect(self._rows_moved)
        self.cart_view = CartView(self.runtime)
        self.cart_view.cue_clicked.connect(lambda cue: self.runtime.start_cue(cue, origin="trigger"))
        self.stack = QStackedWidget()
        self.stack.addWidget(self.tree)
        self.stack.addWidget(self.cart_view)
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        masthead = QWidget()
        masthead_layout = QHBoxLayout(masthead)
        masthead_layout.setContentsMargins(4, 4, 4, 0)
        self.big_go_button = QPushButton("GO")
        self.big_go_button.setMinimumSize(110, 48)
        self.big_go_button.setStyleSheet("font-size: 22px; font-weight: bold; color: white; background: #1f7a3a; "
                                         "border: 2px solid #2fa352; border-radius: 6px;")
        self.big_go_button.clicked.connect(lambda: self.runtime.go(audition=self.workspace.settings.get("always_audition", False) == True))
        self.standby_label = QLabel("—")
        self.standby_label.setStyleSheet("font-size: 16px;")
        standby_caption = QLabel("Standby")
        standby_caption.setStyleSheet("color: #888;")
        standby_box = QVBoxLayout()
        standby_box.addWidget(standby_caption)
        standby_box.addWidget(self.standby_label)
        masthead_layout.addWidget(self.big_go_button)
        masthead_layout.addLayout(standby_box, 1)
        layout.addWidget(masthead)
        layout.addWidget(self.list_tabs)
        layout.addWidget(self.stack)
        self.status_label = QLabel("")
        layout.addWidget(self.status_label)
        self.setCentralWidget(central)
        self.inspector = Inspector(self.workspace)
        self.inspector.changed.connect(self.refresh_tree)
        dock = QDockWidget("Inspector", self)
        dock.setWidget(self.inspector)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self._build_toolbar()
        self._build_menu()
        from .cue_tools_menu import ToolsMenu
        self.tools_menu = ToolsMenu(self)
        from ..cue.housekeeping import AutoSaver
        self.autosaver = AutoSaver(self.workspace)
        self.apply_preferences()
        self._held_keys: set = set()
        self.apply_display_size()
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._tick)
        self.refresh_tabs()
        self.refresh_tree()

    # --- barra e menu ---
    def _build_toolbar(self) -> None:
        bar = QToolBar("Principale")
        bar.setMovable(False)
        self.addToolBar(bar)
        self.go_action = QAction("GO", self)
        self.go_action.triggered.connect(lambda: self.runtime.go(audition=self.workspace.settings.get("always_audition", False) == True))
        self.preview_action = QAction("Preview", self)
        self.preview_action.triggered.connect(lambda: self.runtime.preview(audition=self.workspace.settings.get("always_audition", False) == True))
        self.pause_action = QAction("Pause all", self)
        self.pause_action.triggered.connect(self.runtime.pause_all)
        self.resume_action = QAction("Resume all", self)
        self.resume_action.triggered.connect(self.runtime.resume_all)
        self.panic_action = QAction("Panic", self)
        self.panic_action.triggered.connect(self.runtime.panic_all)
        self.reset_action = QAction("Reset", self)
        self.reset_action.triggered.connect(self._reset)
        for action in (self.go_action, self.preview_action, self.pause_action, self.resume_action,
                       self.panic_action, self.reset_action):
            bar.addAction(action)
        bar.addSeparator()
        add_button = QPushButton("+ Nuovo cue")
        menu = QMenu(add_button)
        for cue_type in CUE_TYPES:
            action = menu.addAction(TYPE_LABELS.get(cue_type, cue_type))
            action.triggered.connect(lambda checked=False, kind=cue_type: self.add_cue(kind))
        add_button.setMenu(menu)
        bar.addWidget(add_button)
        delete_action = QAction("Elimina", self)
        delete_action.triggered.connect(self.delete_selected)
        bar.addAction(delete_action)
        group_action = QAction("Raggruppa", self)
        group_action.triggered.connect(self.group_selected)
        bar.addAction(group_action)
        bar.addSeparator()
        self.show_mode_action = QAction("Show mode", self)
        self.show_mode_action.setCheckable(True)
        self.show_mode_action.toggled.connect(self.set_show_mode)
        bar.addAction(self.show_mode_action)

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("File")
        file_menu.addAction("Nuovo", self.new_workspace, QKeySequence("Ctrl+N"))
        file_menu.addAction("Nuovo da template…", self.new_from_template, QKeySequence("Ctrl+Shift+N"))
        file_menu.addAction("Apri…", self.open_workspace, QKeySequence("Ctrl+O"))
        self.recent_menu = file_menu.addMenu("Apri recente")
        self.recent_menu.aboutToShow.connect(self.fill_recent_menu)
        file_menu.addAction("Salva come template…", self.save_as_template)
        file_menu.addAction("Gestisci template…", self.manage_templates)
        file_menu.addAction("Connetti a workspace…", self.connect_to_workspace, QKeySequence("Shift+Ctrl+K"))
        file_menu.addAction("Launcher", self.show_launcher)
        file_menu.addAction("Salva", self.save_workspace, QKeySequence("Ctrl+S"))
        file_menu.addAction("Salva con nome…", lambda: self.save_workspace(ask=True), QKeySequence("Shift+Ctrl+S"))
        file_menu.addAction("Impostazioni workspace…", self.open_settings, QKeySequence("Ctrl+,"))
        file_menu.addAction("Preferenze…", self.open_preferences)
        file_menu.addAction("Patch…", self.open_patches)
        file_menu.addAction("Audio Map Editor…", self.open_audio_map_editor)
        file_menu.addAction("Video Stage Editor…", self.open_video_stage_editor)
        view_menu = self.menuBar().addMenu("Vista")
        view_menu.addAction("Active Cues", lambda: self._show_tool("active"))
        view_menu.addAction("Avvisi", lambda: self._show_tool("warnings"))
        view_menu.addAction("Light Dashboard", self.open_light_dashboard)
        view_menu.addAction("Workspace Status", self.open_status, QKeySequence("Ctrl+Shift+W"))
        view_menu.addAction("Override Controls", lambda: self._show_simple_tool("override"), QKeySequence("Ctrl+Shift+O"))
        view_menu.addAction("Timecode Status", lambda: self._show_simple_tool("timecode"))
        self.monitor_menu = view_menu.addMenu("Monitor")
        self.monitor_menu.aboutToShow.connect(self.fill_monitor_menu)
        view_menu.addAction("Comprimi tutti i Group", self.collapse_all_groups, QKeySequence("<"))
        view_menu.addAction("Espandi tutti i Group", self.expand_all_groups, QKeySequence(">"))
        edit_find = self.menuBar().addMenu("Cerca")
        edit_find.addAction("Find…", self.open_find, QKeySequence("Ctrl+F"))
        edit_menu = self.menuBar().addMenu("Modifica")
        edit_menu.addAction("Annulla", self.undo, QKeySequence("Ctrl+Z"))
        edit_menu.addAction("Ripeti", self.redo, QKeySequence("Shift+Ctrl+Z"))
        edit_menu.addAction("Taglia", self.cut_selected, QKeySequence("Ctrl+X"))
        edit_menu.addAction("Copia", self.copy_selected, QKeySequence("Ctrl+C"))
        edit_menu.addAction("Incolla", self.paste_cues, QKeySequence("Ctrl+V"))
        edit_menu.addAction("Seleziona tutto", self.select_all_cues, QKeySequence("Ctrl+A"))
        edit_menu.addAction("Duplica", self.duplicate_selected, QKeySequence("Ctrl+D"))
        edit_menu.addAction("Rinumera selezionati…", self.renumber_selected)
        edit_menu.addAction("Copia proprietà", self.copy_properties, QKeySequence("Ctrl+Alt+C"))
        edit_menu.addAction("Incolla proprietà…", self.paste_properties, QKeySequence("Ctrl+Alt+V"))
        edit_menu.addAction("Usa come template per questo tipo", self.set_cue_template_from_selection)
        edit_menu.addAction("Rimuovi template di questo tipo", self.clear_cue_template_of_selection)
        edit_menu.addAction("Nuova lista", lambda: self.add_list(False))
        edit_menu.addAction("Rinomina lista…", self.rename_active_list)
        edit_menu.addAction("Elimina lista", self.delete_active_list)
        edit_menu.addAction("Nuovo cart", lambda: self.add_list(True))

    # --- elenco ---
    def refresh_tabs(self) -> None:
        self._building = True
        while self.list_tabs.count() > 0:
            self.list_tabs.removeTab(0)
        for container in self.workspace.lists:
            self.list_tabs.addTab(("▦ " if container.cue_type == TYPE_CART else "") + container.display_name())
        active = self.workspace.lists.index(self.workspace.active_list())
        self.list_tabs.setCurrentIndex(active)
        self._building = False

    def _list_tab_changed(self, index: int) -> None:
        if self._building == True or index < 0:
            return
        self.workspace.active_list_id = self.workspace.lists[index].unique_id
        self.refresh_tree()

    def _cue_of(self, item: QTreeWidgetItem) -> Cue | None:
        return self.workspace.find_by_id(item.data(0, Qt.UserRole))

    def refresh_tree(self) -> None:
        self._building = True
        selected = [cue.unique_id for cue in self.selected_cues()]
        container = self.workspace.active_list()
        self.tree.clear()
        self._items = {}
        if container.cue_type == TYPE_CART:
            self.cart_view.load(container)
            self.stack.setCurrentWidget(self.cart_view)
        else:
            self.stack.setCurrentWidget(self.tree)
            self._add_items(self.tree.invisibleRootItem(), container)
            self.tree.expandAll()
            for identifier in self._collapsed_ids:
                collapsed_item = self._items.get(identifier)
                if collapsed_item is not None:
                    collapsed_item.setExpanded(False)
        for identifier in selected:
            item = self._items.get(identifier)
            if item is not None:
                item.setSelected(True)
        self._building = False
        self.update_status()

    def _remember_collapse(self, item, collapsed: bool) -> None:
        if self._building == True:
            return
        identifier = item.data(0, Qt.UserRole)
        if collapsed == True:
            self._collapsed_ids.add(identifier)
        else:
            self._collapsed_ids.discard(identifier)

    def collapse_all_groups(self) -> None:
        for identifier, item in self._items.items():
            if item.childCount() > 0:
                item.setExpanded(False)

    def expand_all_groups(self) -> None:
        for identifier, item in self._items.items():
            if item.childCount() > 0:
                item.setExpanded(True)

    def _add_items(self, parent_item, parent_cue: Cue) -> None:
        for cue in parent_cue.children:
            item = QTreeWidgetItem(parent_item)
            item.setData(0, Qt.UserRole, cue.unique_id)
            self._items[cue.unique_id] = item
            self._fill_item(item, cue)
            self._add_items(item, cue)

    def _fill_item(self, item: QTreeWidgetItem, cue: Cue) -> None:
        workspace = self.workspace
        target = self.runtime.resolve_target(cue)
        marks = ("⚑" if cue.flagged else "") + ("" if cue.armed else "∅")
        item.setText(0, marks)
        item.setText(1, cue.number)
        label = ("▸ " if cue.cue_type == TYPE_GROUP else "") + cue.display_name(workspace)
        item.setText(2, "[%s] %s" % (TYPE_LABELS.get(cue.cue_type, cue.cue_type), label))
        item.setText(3, target.display_name(workspace) if target is not None else "")
        item.setText(4, format_time(cue.pre_wait) if cue.pre_wait > 0 else "")
        item.setText(5, format_time(cue.duration) if cue.allows_editing_duration() else "")
        item.setText(6, format_time(cue.post_wait) if cue.post_wait > 0 else "")
        item.setText(7, CONTINUE_SYMBOLS[cue.continue_mode])
        triggers = [name for name, value in cue.triggers.items() if value]
        item.setText(8, ", ".join(triggers))
        base = COLOR_RGB.get(self.runtime.current_color(cue))
        item.setBackground(2, QBrush(QColor(base)) if base is not None else QBrush())
        font = item.font(2)
        font.setItalic(cue.armed == False)
        item.setFont(2, font)
        broken = self.runtime.broken_reason(cue)
        item.setToolTip(2, broken)

    def selected_cues(self) -> list[Cue]:
        cues = []
        for item in self.tree.selectedItems():
            cue = self._cue_of(item)
            if cue is not None:
                cues.append(cue)
        return cues

    def _selection_changed(self) -> None:
        if self._building == True:
            return
        cues = self.selected_cues()
        self.runtime.set_selection(cues)
        if len(cues) > 1:
            self.inspector.load_many(cues)
        else:
            self.inspector.load(cues[0] if len(cues) == 1 else None)

    # --- aggiornamento periodico ---
    def _tick(self) -> None:
        self.runtime.update()
        self.autosaver.tick(self.runtime.clock.now())
        self.services.tick()
        self.update_screen_outputs()
        self.paint_states()
        if self.inspector.timeline_editor.isVisible() == True:
            self.inspector.timeline_editor.refresh_playhead(self.runtime)

    def update_screen_outputs(self) -> None:
        """Aggiorna le finestre a schermo intero delle route con output `screen:N`."""
        compositor = self.services.compositor
        if compositor is None:
            return
        routes = self.workspace.patches.get("video_route", [])
        if len(self.screen_outputs.windows) == 0 and any(str(route.get("output", "")).startswith("screen") for route in routes) == False:
            return
        self.screen_outputs.update(routes, compositor.last_route_frames)

    def start_updates(self) -> None:
        self.services.start()
        self.timer.start()

    def run_open_cue(self) -> bool:
        """Avvia il cue "quando il workspace si apre" se impostato."""
        settings = self.workspace.settings
        cue = self.workspace.find_by_number(settings.get("open_cue_number", ""))
        if settings.get("start_cue_on_open", False) == True and cue is not None:
            self.runtime.start_cue(cue, origin="go")
            return True
        return False

    def confirm_close_cue(self) -> bool:
        """Prima della chiusura: chiede se avviare il cue impostato. Ritorna False se l'utente annulla la chiusura."""
        settings = self.workspace.settings
        cue = self.workspace.find_by_number(settings.get("close_cue_number", ""))
        if settings.get("prompt_cue_on_close", False) == False or cue is None:
            return True
        answer = QMessageBox.question(self, "Chiusura", "Avviare il cue %s prima di chiudere?" % cue.number,
                                      QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
        if answer == QMessageBox.Cancel:
            return False
        if answer == QMessageBox.Yes:
            self.runtime.start_cue(cue, origin="go")
        return True

    def apply_display_size(self) -> None:
        sizes = {"small": 9, "medium": 11, "large": 16}
        font = self.tree.font()
        font.setPointSize(sizes.get(self.workspace.settings.get("display_size", "medium"), 11))
        self.tree.setFont(font)

    def confirm_save_on_close(self) -> bool:
        """Se ci sono modifiche non salvate chiede Salva / Non salvare / Annulla. False = chiusura annullata."""
        if self.ask_save_on_close == False or self.workspace.modified == False:
            return True
        answer = QMessageBox.question(self, "Modifiche non salvate", "Salvare le modifiche a \"%s\" prima di chiudere?" % self.workspace.name,
                                      QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if answer == QMessageBox.Cancel:
            return False
        if answer == QMessageBox.Save:
            self.save_workspace()
            return self.workspace.modified == False
        return True

    def closeEvent(self, event) -> None:
        if self.confirm_save_on_close() == False or self.confirm_close_cue() == False:
            event.ignore()
            return
        self.screen_outputs.close_all()
        if hasattr(self, "timer") == True:
            self.timer.stop()
        if hasattr(self, "services") == True:
            self.services.stop()
        self.release_monitors()
        super().closeEvent(event)

    def event(self, event) -> bool:
        if event.type() == QEvent.ShortcutOverride:
            from .cue_keys import control_for_key, text_input_has_focus
            sequence = QKeySequence(event.keyCombination()).toString()
            if text_input_has_focus(self) == False and control_for_key(self.workspace, sequence) is not None:
                event.accept()
                return True
        return super().event(event)

    def keyPressEvent(self, event) -> None:
        sequence = QKeySequence(event.keyCombination()).toString()
        from .cue_keys import control_for_key, run_control, text_input_has_focus
        command = control_for_key(self.workspace, sequence) if text_input_has_focus(self) == False else None
        if command is not None:
            if event.isAutoRepeat() == True:
                event.accept()
                return
            if command == "go" and self.workspace.settings.get("key_up", False) == True:
                # "Require key up before re-arming GO": un secondo GO senza rilascio del tasto è ignorato.
                if sequence in self._held_keys:
                    event.accept()
                    return
                self._held_keys.add(sequence)
            run_control(self, command)
            event.accept()
            return
        if event.isAutoRepeat() == False and self.services.triggers.key_event(sequence, True):
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if event.isAutoRepeat() == False:
            self._held_keys.discard(QKeySequence(event.keyCombination()).toString())
            self.services.triggers.key_event(QKeySequence(event.keyCombination()).toString(), False)
        super().keyReleaseEvent(event)

    def paint_states(self) -> None:
        playhead = self.runtime.playhead()
        for identifier, item in self._items.items():
            cue = self.workspace.find_by_id(identifier)
            if cue is None:
                continue
            status = self.runtime.status(cue)
            color = None
            if status["broken"] == True:
                color = STATE_COLORS["broken"]
            if status["paused"] == True:
                color = STATE_COLORS["paused"]
            elif status["pre_wait_running"] == True:
                color = STATE_COLORS["pre_wait"]
            elif status["running"] == True:
                color = STATE_COLORS["running"]
            elif playhead is not None and playhead.unique_id == identifier:
                color = STATE_COLORS["playhead"]
            brush = QBrush(QColor(color)) if color is not None else QBrush()
            item.setBackground(0, brush)
            item.setBackground(1, brush)
            progress = ""
            if status["pre_wait_running"] == True:
                progress = "pre " + format_time(status["pre_wait_elapsed"])
            elif status["running"] == True:
                total = status["action_duration"]
                progress = format_time(status["action_elapsed"]) + (
                    "" if total == INFINITE or total == 0 else " / " + format_time(total))
            item.setText(5, progress if progress != "" else (
                format_time(cue.duration) if cue.allows_editing_duration() else ""))
        self.cart_view.refresh()
        self.update_status()

    def update_status(self) -> None:
        playhead = self.runtime.playhead()
        running = len(self.runtime.active_cues())
        text = "Playhead: " + (playhead.standby_display(self.workspace) if playhead is not None else "—")
        text = text + "   In esecuzione: %d" % running
        if self.workspace.settings.get("show_mode", False) == True:
            text = text + "   [SHOW MODE]"
        self.status_label.setText(text)
        title = "%s — %s%s" % (self.workspace.name, self.workspace.active_list().display_name(),
                               " •" if self.workspace.modified == True else "")
        if self.windowTitle() != title:
            self.setWindowTitle(title)
        standby = playhead.standby_display(self.workspace) if playhead is not None else "—"
        if self.standby_label.text() != standby:
            self.standby_label.setText(standby)

    # --- operazioni sul documento ---
    def _mutate(self) -> None:
        self.workspace.push_undo()

    def add_cue(self, cue_type: str) -> None:
        if self.workspace.settings.get("show_mode", False) == True:
            return
        self._mutate()
        container = self.workspace.active_list()
        parent = container
        index = None
        selected = self.selected_cues()
        if len(selected) > 0:
            anchor = selected[-1]
            if anchor.cue_type == TYPE_GROUP and cue_type != TYPE_GROUP and container.cue_type != TYPE_CART:
                parent = anchor
            else:
                parent = anchor.parent
                index = parent.children.index(anchor) + 1
        if container.cue_type == TYPE_CART and cue_type == TYPE_GROUP:
            return
        cue = self.workspace.new_cue(cue_type, parent=parent, index=index)
        if cue.has_cue_target() == True and len(selected) == 1 and selected[0] is not cue:
            cue.target_id = selected[0].unique_id
        if self.runtime.playhead(container) is None and container.cue_type == "list":
            self.runtime.set_playhead(cue, container)
        self.refresh_tree()
        item = self._items.get(cue.unique_id)
        if item is not None:
            self.tree.clearSelection()
            item.setSelected(True)

    def delete_selected(self) -> None:
        if self.workspace.settings.get("show_mode", False) == True:
            return
        cues = self.selected_cues()
        if len(cues) == 0:
            return
        self._mutate()
        for cue in cues:
            if cue.parent is not None and self.workspace.find_by_id(cue.unique_id) is not None:
                self.runtime.stop_cue(cue, hard=True)
                self.workspace.delete_cue(cue)
        self.runtime.ensure_playheads()
        self.refresh_tree()
        self.inspector.load(None)

    def group_selected(self) -> None:
        cues = self.selected_cues()
        if len(cues) < 1 or self.workspace.settings.get("show_mode", False) == True:
            return
        try:
            self._mutate()
            self.workspace.make_group(cues)
        except ValueError as problem:
            QMessageBox.warning(self, "Raggruppa", str(problem))
            return
        self.refresh_tree()

    def duplicate_selected(self) -> None:
        cues = self.selected_cues()
        if len(cues) == 0:
            return
        self._mutate()
        for cue in cues:
            self.workspace.duplicate_cue(cue)
        self.refresh_tree()

    def renumber_selected(self) -> None:
        cues = self.selected_cues()
        if len(cues) == 0:
            return
        start, accepted = QInputDialog.getDouble(self, "Rinumera", "Primo numero:", 1.0, 0.0, 100000.0, 2)
        if accepted == False:
            return
        increment, accepted = QInputDialog.getDouble(self, "Rinumera", "Incremento:", 1.0, 0.01, 100000.0, 2)
        if accepted == False:
            return
        prefix, accepted = QInputDialog.getText(self, "Rinumera", "Prefisso (facoltativo):")
        if accepted == False:
            return
        suffix, accepted = QInputDialog.getText(self, "Rinumera", "Suffisso (facoltativo):")
        if accepted == False:
            return
        self._mutate()
        self.workspace.renumber(cues, start, increment, prefix, suffix)
        self.refresh_tree()

    def add_list(self, cart: bool) -> None:
        self._mutate()
        container = self.workspace.new_list("Cue Cart" if cart else "Lista %d" % (len(self.workspace.lists) + 1), cart)
        self.runtime.ensure_playheads()
        self.workspace.active_list_id = container.unique_id
        self.refresh_tabs()
        self.refresh_tree()

    def _rows_moved(self, *arguments) -> None:
        if self._building == True:
            return
        QTimer.singleShot(0, self._sync_order_from_tree)

    def _sync_order_from_tree(self) -> None:
        """Dopo un drag & drop ricostruisce la gerarchia dei cue dallo stato dell'albero."""
        container = self.workspace.active_list()
        self._mutate()

        def rebuild(parent_item, parent_cue: Cue) -> None:
            ordered = []
            for index in range(parent_item.childCount()):
                child_item = parent_item.child(index)
                cue = self.workspace.find_by_id(child_item.data(0, Qt.UserRole))
                if cue is not None:
                    ordered.append((cue, child_item))
            parent_cue.children = [cue for cue, item in ordered]
            for cue, item in ordered:
                cue.parent = parent_cue
                rebuild(item, cue)

        rebuild(self.tree.invisibleRootItem(), container)
        self.workspace.modified = True
        self.refresh_tree()

    # --- appunti, modifica in linea, trascinamento file, menu contestuali ---
    def _clipboard_payload(self, cues: list) -> None:
        self._cue_clipboard = self.workspace.copy_cues_data(cues)
        mime = QMimeData()
        mime.setData("application/x-showsuite-cues", json.dumps(self._cue_clipboard).encode("utf-8"))
        mime.setText("\n".join(cue.display_name(self.workspace) for cue in cues))
        QApplication.clipboard().setMimeData(mime)

    def copy_selected(self) -> None:
        cues = self.selected_cues()
        if len(cues) > 0:
            self._clipboard_payload(cues)

    def cut_selected(self) -> None:
        if self.workspace.settings.get("show_mode", False) == True:
            return
        cues = self.selected_cues()
        if len(cues) > 0:
            self._clipboard_payload(cues)
            self.delete_selected()

    def paste_cues(self) -> None:
        """Incolla i cue copiati dopo il cue selezionato (o dentro il Group selezionato)."""
        if self.workspace.settings.get("show_mode", False) == True:
            return
        mime = QApplication.clipboard().mimeData()
        data_list = []
        if mime is not None and mime.hasFormat("application/x-showsuite-cues"):
            try:
                data_list = json.loads(bytes(mime.data("application/x-showsuite-cues")).decode("utf-8"))
            except ValueError:
                data_list = []
        if len(data_list) == 0:
            data_list = getattr(self, "_cue_clipboard", [])
        if len(data_list) == 0:
            return
        container = self.workspace.active_list()
        parent = container
        index = None
        selected = self.selected_cues()
        if len(selected) > 0:
            anchor = selected[-1]
            if anchor.cue_type == TYPE_GROUP and container.cue_type != TYPE_CART:
                parent = anchor
            else:
                parent = anchor.parent
                index = parent.children.index(anchor) + 1
        self._mutate()
        created = self.workspace.paste_cues_data(data_list, parent, index)
        self.runtime.ensure_playheads()
        self.refresh_tree()
        self.tree.clearSelection()
        for cue in created:
            item = self._items.get(cue.unique_id)
            if item is not None:
                item.setSelected(True)

    def select_all_cues(self) -> None:
        self.tree.selectAll()

    def _item_clicked(self, item, column: int) -> None:
        if column == 0:
            cue = self._cue_of(item)
            if cue is not None and cue.is_container() == False:
                self.runtime.set_playhead(cue)

    def _item_double_clicked(self, item, column: int) -> None:
        cue = self._cue_of(item)
        if cue is None or self.workspace.settings.get("show_mode", False) == True:
            return
        if column == 3 and cue.has_file_target() == True:
            from .cue_files import choose_file
            path = choose_file(self, cue)
            if path != "":
                self._mutate()
                cue.params["file_target"] = path
                cue.params["media_duration"] = None
                self.workspace.modified = True
                self.refresh_tree()
                self.inspector.load(cue)
            return
        editable = {1: cue.number, 2: cue.name, 4: format_time(cue.pre_wait), 6: format_time(cue.post_wait)}
        if cue.allows_editing_duration() == True:
            editable[5] = format_time(cue.duration)
        if column not in editable:
            self.runtime.start_cue(cue)
            return
        self._building = True
        self._editing_cue_id = cue.unique_id
        item.setFlags(item.flags() | Qt.ItemIsEditable)
        item.setText(column, editable[column])
        self._building = False
        self.tree.editItem(item, column)

    def _item_edited(self, item, column: int) -> None:
        if self._building == True or self._editing_cue_id == "":
            return
        cue = self._cue_of(item)
        identifier = self._editing_cue_id
        self._editing_cue_id = ""
        if cue is None or cue.unique_id != identifier:
            return
        text = item.text(column).strip()
        try:
            if column == 1:
                self._mutate()
                self.workspace.set_number(cue, text)
            elif column == 2:
                self._mutate()
                cue.name = text
            elif column in (4, 5, 6):
                value = parse_time(text)
                self._mutate()
                setattr(cue, {4: "pre_wait", 5: "duration", 6: "post_wait"}[column], value)
        except (ValueError, DuplicateNumberError, InvalidNumberError) as problem:
            QMessageBox.warning(self, "Modifica", str(problem))
        self.workspace.modified = True
        self.refresh_tree()
        if cue is not None:
            self.inspector.load(cue)

    def _files_dropped(self, paths: list, item) -> None:
        """File o cartelle trascinati: su un cue con file target ne cambiano il file, altrimenti creano un cue per file."""
        if self.workspace.settings.get("show_mode", False) == True:
            return
        files = expand_paths(paths)
        if len(files) == 0:
            return
        self._mutate()
        container = self.workspace.active_list()
        target_cue = self._cue_of(item) if item is not None else None
        if target_cue is not None and target_cue.has_file_target() and len(files) == 1 \
                and cue_type_for_path(files[0]) == target_cue.cue_type:
            target_cue.params["file_target"] = files[0]
            target_cue.params["media_duration"] = None
            self.workspace.modified = True
            self.refresh_tree()
            self.inspector.load(target_cue)
            return
        parent = container
        index = None
        if target_cue is not None:
            if target_cue.cue_type == TYPE_GROUP and container.cue_type != TYPE_CART:
                parent = target_cue
            else:
                parent = target_cue.parent
                index = parent.children.index(target_cue) + 1
        created = []
        for path in files:
            cue = self.workspace.new_cue(cue_type_for_path(path), parent=parent, index=index)
            cue.params["file_target"] = path
            created.append(cue)
            if index is not None:
                index = index + 1
        self.runtime.ensure_playheads()
        self.refresh_tree()
        self.tree.clearSelection()
        for cue in created:
            created_item = self._items.get(cue.unique_id)
            if created_item is not None:
                created_item.setSelected(True)

    def _tree_menu(self, position) -> None:
        menu = QMenu(self)
        menu.addAction("Taglia", self.cut_selected)
        menu.addAction("Copia", self.copy_selected)
        menu.addAction("Incolla", self.paste_cues)
        menu.addAction("Duplica", self.duplicate_selected)
        menu.addAction("Elimina", self.delete_selected)
        menu.addSeparator()
        menu.addAction("Raggruppa", self.group_selected)
        menu.addAction("Rinumera…", self.renumber_selected)
        menu.addAction("Copia proprietà", self.copy_properties)
        menu.addAction("Incolla proprietà…", self.paste_properties)
        menu.exec(self.tree.viewport().mapToGlobal(position))

    def _tab_menu(self, position) -> None:
        index = self.list_tabs.tabAt(position)
        if index < 0:
            return
        menu = QMenu(self)
        menu.addAction("Rinomina lista…", self.rename_active_list)
        menu.addAction("Elimina lista", self.delete_active_list)
        menu.exec(self.list_tabs.mapToGlobal(position))

    def rename_active_list(self) -> None:
        container = self.workspace.active_list()
        name, accepted = QInputDialog.getText(self, "Rinomina lista", "Nome:", text=container.name)
        if accepted == True and name.strip() != "":
            self._mutate()
            self.workspace.rename_list(container, name.strip())
            self.refresh_tabs()

    def delete_active_list(self) -> None:
        container = self.workspace.active_list()
        if len(self.workspace.lists) <= 1:
            QMessageBox.warning(self, "Elimina lista", "Deve esistere almeno una lista.")
            return
        if QMessageBox.question(self, "Elimina lista", "Eliminare \"%s\" e tutti i suoi cue?" % container.display_name()) != QMessageBox.Yes:
            return
        self._mutate()
        for cue in list(container.walk()):
            self.runtime.stop_cue(cue, hard=True)
        self.workspace.delete_list(container)
        self.runtime.ensure_playheads()
        self.refresh_tabs()
        self.refresh_tree()

    def apply_preferences(self) -> None:
        """Applica le preferenze dell'applicazione (autosave, registro media, sospensione)."""
        from ..cue.preferences import MediaLogger, SleepInhibitor, load_preferences
        values = load_preferences()
        self.autosaver.override_seconds = float(values["autosave_seconds"])
        if getattr(self, "media_logger", None) is not None:
            self.media_logger.close()
            self.media_logger = None
        if values["media_log_path"] != "":
            self.media_logger = MediaLogger(self.runtime, values["media_log_path"])
        if getattr(self, "sleep_inhibitor", None) is None:
            self.sleep_inhibitor = SleepInhibitor()
        if values["prevent_sleep"] == True and self.workspace.settings.get("show_mode", False) == True:
            self.sleep_inhibitor.enable()
        else:
            self.sleep_inhibitor.disable()

    def open_preferences(self) -> None:
        from .cue_preferences import PreferencesDialog
        PreferencesDialog(self).exec()

    def undo(self) -> None:
        if self.workspace.undo() == True:
            self.runtime.reset_workspace(load=False)
            self.refresh_tabs()
            self.refresh_tree()

    def redo(self) -> None:
        if self.workspace.redo() == True:
            self.runtime.reset_workspace(load=False)
            self.refresh_tabs()
            self.refresh_tree()

    def _reset(self) -> None:
        self.runtime.reset_workspace()
        self.refresh_tree()

    def set_show_mode(self, enabled: bool) -> None:
        self.workspace.settings["show_mode"] = bool(enabled)
        self.inspector.setEnabled(enabled == False)
        if hasattr(self, "autosaver") == True:
            self.apply_preferences()
        self.tree.setDragDropMode(QAbstractItemView.NoDragDrop if enabled else QAbstractItemView.InternalMove)
        self.update_status()

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.workspace, self, self.services.triggers)
        if dialog.exec() == QDialog.Accepted:
            dialog.apply()
            self.apply_display_size()
            self.services.stop_collaboration()
            self.services.start_collaboration(ask=self.ask_collaborator)
            if self.services.osc_from_workspace == True:
                self.services.restart_osc()
                for message in self.services.errors:
                    self.status_label.setText(message)

    def connect_to_workspace(self) -> None:
        from .cue_remote import connect_dialog_and_open
        window = connect_dialog_and_open(self)
        if window is not None:
            self.tool_windows["remote"] = window

    def ask_collaborator(self, name: str, machine_id: str, address: str):
        """Chiamata dal thread di rete: passa la richiesta al thread dell'interfaccia e aspetta la risposta (30 s)."""
        import threading
        request = {"name": name, "machine_id": machine_id, "address": address, "event": threading.Event(), "answer": None}
        self.collaborator_requested.emit(request)
        request["event"].wait(30.0)
        return request["answer"]

    def _on_collaborator_request(self, request: dict) -> None:
        try:
            request["answer"] = self._prompt_collaborator(request["name"], request["machine_id"], request["address"])
        finally:
            request["event"].set()

    def _prompt_collaborator(self, name: str, machine_id: str, address: str):
        box = QMessageBox(self)
        box.setWindowTitle("Richiesta di collaborazione")
        box.setText("%s (%s) vuole collaborare a questo workspace." % (name, address))
        view = box.addButton("Solo vedere", QMessageBox.AcceptRole)
        edit = box.addButton("Vedere e modificare", QMessageBox.AcceptRole)
        everything = box.addButton("Tutto", QMessageBox.AcceptRole)
        box.addButton("Rifiuta", QMessageBox.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is view:
            return {"view"}
        if clicked is edit:
            return {"view", "edit"}
        if clicked is everything:
            return {"view", "edit", "control"}
        return None

    def _show_tool(self, kind: str) -> None:
        from .cue_active import ActiveCuesWindow, WarningsWindow
        window_class = ActiveCuesWindow if kind == "active" else WarningsWindow
        existing = self.tool_windows.get(kind)
        if existing is None or existing.runtime is not self.runtime:
            existing = window_class(self.runtime)
            if kind == "warnings":
                existing.inspect_requested.connect(self.select_cue_by_id)
            self.tool_windows[kind] = existing
        existing.show()
        existing.raise_()

    def open_light_dashboard(self) -> None:
        bridge = self.runtime.light_bridge
        if bridge is None:
            self.status_label.setText("Light non collegato: avvia Cue con un progetto Light (--light) o un bridge OSC")
            return
        from .cue_light_dashboard import LightDashboardWindow
        existing = self.tool_windows.get("light")
        if existing is None or existing.bridge is not bridge:
            existing = LightDashboardWindow(bridge)
            self.tool_windows["light"] = existing
        existing.show()
        existing.raise_()

    def open_status(self) -> None:
        from .cue_status import WorkspaceStatusWindow
        existing = self.tool_windows.get("status")
        if existing is None or existing.runtime is not self.runtime:
            existing = WorkspaceStatusWindow(self.runtime)
            existing.metrics_provider = lambda: self.services.compositor.metrics if self.services.compositor is not None else {}
            existing.triggers.cue_chosen.connect(self.select_cue_by_id)
            self.tool_windows["status"] = existing
        existing.refresh_all()
        existing.show()
        existing.raise_()

    def copy_properties(self) -> None:
        from ..cue.properties import copy_properties
        cues = self.selected_cues()
        if len(cues) != 1:
            self.status_label.setText("Seleziona un solo cue da cui copiare le proprietà")
            return
        self.property_clipboard = copy_properties(cues[0])
        self.status_label.setText("Proprietà copiate")

    def paste_properties(self) -> None:
        from ..cue.properties import paste_properties
        from .cue_tools import PastePropertiesDialog
        if getattr(self, "property_clipboard", None) is None:
            self.status_label.setText("Niente da incollare: copia prima le proprietà di un cue")
            return
        targets = self.selected_cues()
        if len(targets) == 0:
            return
        dialog = PastePropertiesDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        self._mutate()
        changed = paste_properties(self.property_clipboard, targets, dialog.chosen_groups())
        self.workspace.modified = True
        self.refresh_tree()
        self.status_label.setText("Proprietà incollate su %d cue" % changed)

    def _show_simple_tool(self, kind: str) -> None:
        from .cue_tools import OverrideControlsWindow, TimecodeStatusWindow
        existing = self.tool_windows.get(kind)
        if existing is None or getattr(existing, "workspace", self.workspace) is not self.workspace:
            if kind == "override":
                existing = OverrideControlsWindow(self.workspace)
            else:
                existing = TimecodeStatusWindow(self.runtime, self.services.triggers)
            self.tool_windows[kind] = existing
        existing.show()
        existing.raise_()

    def open_find(self) -> None:
        from .cue_find import FindWindow
        existing = self.tool_windows.get("find")
        if existing is None or existing.workspace is not self.workspace:
            existing = FindWindow(self.workspace)
            existing.cue_chosen.connect(self.select_cue_by_id)
            existing.cues_chosen.connect(self.select_cues_by_ids)
            self.tool_windows["find"] = existing
        existing.search()
        existing.show()
        existing.raise_()
        existing.query.setFocus()

    def select_cues_by_ids(self, identifiers: list) -> None:
        self.tree.clearSelection()
        for identifier in identifiers:
            item = self._items.get(identifier)
            if item is not None:
                item.setSelected(True)

    def select_cue_by_id(self, unique_id: str) -> None:
        item = self._items.get(unique_id)
        if item is None:
            return
        self.tree.clearSelection()
        item.setSelected(True)
        self.tree.setCurrentItem(item)
        self.tree.scrollToItem(item)

    def open_audio_map_editor(self) -> None:
        from .cue_audiomap_editor import AudioMapEditor
        existing = self.tool_windows.get("audiomap")
        if existing is None or existing.workspace is not self.workspace:
            existing = AudioMapEditor(self.workspace)
            self.tool_windows["audiomap"] = existing
        existing.reload()
        existing.show()
        existing.raise_()

    def open_video_stage_editor(self) -> None:
        from .cue_video_stage_editor import VideoStageEditor
        existing = self.tool_windows.get("videostage")
        if existing is None or existing.workspace is not self.workspace:
            existing = VideoStageEditor(self.workspace)
            self.tool_windows["videostage"] = existing
        existing.reload()
        existing.show()
        existing.raise_()

    def _audition_listener(self, name: str, cue, data: dict) -> None:
        """Se un cue video in audition deve andare alla finestra audition, la apre (segnale: può arrivare da altri thread)."""
        if name == "start" and cue is not None and data.get("audition", False) == True \
                and self.runtime.audition_setting(cue, "video") == "window":
            self.audition_window_needed.emit(int(self.runtime.get_param(cue, "stage", 1)))

    # --- monitor windows (manuale 3.5) ---
    def stage_frame(self, stage_number: int):
        compositor = self.services.compositor
        if compositor is None:
            return None
        return compositor.render_stage(stage_number)

    def audition_frame(self, stage_number: int):
        compositor = self.services.compositor
        if compositor is None:
            return None
        return compositor.render_stage(stage_number, audition_window=True)

    def input_frame(self, patch_number: int):
        """Frame RGBA di una patch di ingresso video (webcam via OpenCV); None se il dispositivo non si apre."""
        captures = self.__dict__.setdefault("_input_captures", {})
        try:
            import cv2
            if patch_number not in captures:
                captures[patch_number] = cv2.VideoCapture(patch_number - 1)
            capture = captures[patch_number]
            if capture.isOpened() == False:
                return None
            success, frame = capture.read()
            if success == False:
                return None
            return cv2.cvtColor(frame, cv2.COLOR_BGR2RGBA)
        except Exception:
            return None

    def release_monitors(self) -> None:
        for capture in self.__dict__.get("_input_captures", {}).values():
            try:
                capture.release()
            except Exception:
                pass
        self.__dict__["_input_captures"] = {}
        for key in [name for name in self.tool_windows if name.startswith("monitor:")]:
            self.tool_windows[key].close()

    def open_monitor(self, kind: str, number: int = 1, reference: str = ""):
        from .cue_monitors import MapMonitor, VideoInputMonitor, VideoOutputMonitor
        key = "monitor:%s:%s" % (kind, reference if kind == "map" else number)
        existing = self.tool_windows.get(key)
        if existing is not None:
            existing.show()
            existing.raise_()
            return existing
        if kind == "output":
            window = VideoOutputMonitor(self.stage_frame, number)
        elif kind == "audition":
            window = VideoOutputMonitor(self.audition_frame, number, "Audition")
        elif kind == "input":
            window = VideoInputMonitor(self.input_frame, number)
        else:
            window = MapMonitor(self.workspace, self.runtime, reference)
        self.tool_windows[key] = window
        window.show()
        return window

    def open_audition_windows(self) -> None:
        for number in range(1, max(1, len(self.workspace.patches["video_stage"])) + 1):
            self.open_monitor("audition", number)

    def fill_monitor_menu(self) -> None:
        self.monitor_menu.clear()
        for number in range(1, max(1, len(self.workspace.patches["video_stage"])) + 1):
            self.monitor_menu.addAction("Uscita video - Stage %d" % number,
                                        lambda checked=False, chosen=number: self.open_monitor("output", chosen))
        for number in range(1, max(1, len(self.workspace.patches.get("video_input", []))) + 1):
            self.monitor_menu.addAction("Ingresso video - Patch %d" % number,
                                        lambda checked=False, chosen=number: self.open_monitor("input", chosen))
        for audio_map in self.workspace.patches.get("audio_map", []):
            self.monitor_menu.addAction("Mappa audio - %s" % audio_map["name"],
                                        lambda checked=False, chosen=audio_map["unique_id"]: self.open_monitor("map", 1, chosen))
        self.monitor_menu.addSeparator()
        self.monitor_menu.addAction("Apri finestre Audition", self.open_audition_windows)

    def open_patches(self) -> None:
        from .cue_patch_dialog import PatchDialog
        dialog = PatchDialog(self.workspace, self)
        if dialog.exec() == QDialog.Accepted:
            dialog.apply()

    # --- file ---
    def set_cue_template_from_selection(self) -> None:
        cues = self.selected_cues()
        if len(cues) > 0:
            self.workspace.set_cue_template(cues[0])

    def clear_cue_template_of_selection(self) -> None:
        cues = self.selected_cues()
        if len(cues) > 0:
            self.workspace.clear_cue_template(cues[0].cue_type)

    def new_workspace(self) -> None:
        from ..cue.templates import new_default_workspace
        self._replace_workspace(new_default_workspace())

    def open_workspace(self) -> None:
        path, selected = QFileDialog.getOpenFileName(self, "Apri workspace", "", "ShowSuite Cue (*.showcue)")
        if path != "":
            self.open_path(path)

    def open_path(self, path: str) -> None:
        from ..cue.templates import add_recent
        self._replace_workspace(Workspace.load(path))
        add_recent(path)

    def fill_recent_menu(self) -> None:
        from ..cue.templates import clear_recent, list_recent
        self.recent_menu.clear()
        for path in list_recent():
            self.recent_menu.addAction(os.path.basename(path), lambda checked=False, chosen=path: self.open_path(chosen))
        if len(self.recent_menu.actions()) > 0:
            self.recent_menu.addSeparator()
        self.recent_menu.addAction("Cancella menu", clear_recent)

    def new_from_template(self) -> None:
        from ..cue.templates import list_templates, new_from_template
        names = [item["name"] for item in list_templates() if item["valid"] == True]
        if len(names) == 0:
            QMessageBox.information(self, "Nuovo da template", "Non ci sono template salvati.")
            return
        name, accepted = QInputDialog.getItem(self, "Nuovo da template", "Template:", names, 0, False)
        if accepted == True:
            self._replace_workspace(new_from_template(name))

    def save_as_template(self) -> None:
        from ..cue.templates import list_templates, save_template
        name, accepted = QInputDialog.getText(self, "Salva come template", "Nome del template:")
        if accepted == False or name.strip() == "":
            return
        existing = [item["name"] for item in list_templates()]
        if name.strip() in existing:
            answer = QMessageBox.question(self, "Salva come template", "Esiste già un template con questo nome. Sostituirlo?")
            if answer != QMessageBox.Yes:
                return
        save_template(self.workspace, name, replace=True)

    def manage_templates(self) -> None:
        from .cue_launcher import TemplateManager
        TemplateManager(None, self).exec()

    def show_launcher(self) -> None:
        from .cue_launcher import LauncherWindow
        launcher = self.tool_windows.get("launcher")
        if launcher is None:
            launcher = LauncherWindow()
            launcher.browse_requested.connect(self.open_workspace)
            launcher.new_requested.connect(self.new_workspace)
            launcher.open_requested.connect(self.open_path)
            launcher.template_requested.connect(lambda name: self.open_template_named(name))
            self.tool_windows["launcher"] = launcher
        launcher.refresh()
        launcher.show()
        launcher.raise_()

    def open_template_named(self, name: str) -> None:
        from ..cue.templates import new_from_template
        self._replace_workspace(new_from_template(name))

    def save_workspace(self, ask: bool = False) -> None:
        path = self.workspace.path
        if path == "" or ask == True:
            path, selected = QFileDialog.getSaveFileName(self, "Salva workspace", "", "ShowSuite Cue (*.showcue)")
            if path == "":
                return
            if path.endswith(".showcue") == False:
                path = path + ".showcue"
        from ..cue import housekeeping
        settings = self.workspace.settings
        if settings.get("backup_before_save", True) == True:
            housekeeping.backup_existing_file(path)
        if settings.get("copy_media", False) == True:
            self.workspace.path = path
            housekeeping.copy_media_files(self.workspace)
        self.workspace.save(path)
        from ..cue.templates import add_recent
        add_recent(path)
        if settings.get("backup_rotate", True) == True:
            housekeeping.rotate_backups(path)
        self.autosaver.dirty_since = None

    def _replace_workspace(self, workspace: Workspace) -> None:
        self.runtime.hard_stop_all()
        self.workspace = workspace
        self.services.stop()
        self.runtime = Runtime(workspace, self.runtime.clock, check_files=self.runtime.check_files)
        self.services = Services(self.runtime, **self.services_options)
        self.runtime.listeners.append(self._audition_listener)
        self.services.start()
        self.cart_view.runtime = self.runtime
        self.inspector.workspace = workspace
        self.inspector.load(None)
        from ..cue.housekeeping import AutoSaver
        self.autosaver = AutoSaver(workspace)
        self.apply_preferences()
        self.apply_display_size()
        self.refresh_tabs()
        self.refresh_tree()


def _real_midi_backend():
    try:
        from ..cue.outputs import MidoBackend
        return MidoBackend()
    except ImportError:
        return None


def _local_light_bridge(project_path: str):
    # Carica un progetto Light nello stesso processo e lo espone ai cue Light e alla dashboard.
    from ..cue.lightbridge import LocalLightBridge
    from ..light.control.actions import ActionRunner
    from ..light.engine import LightEngine
    from ..light.project import load
    engine = LightEngine(load(project_path))
    return LocalLightBridge(ActionRunner(engine))


def main() -> int:
    application = QApplication(sys.argv)
    options = {"osc_from_workspace": True, "announce": True, "use_audio_device": True, "live_network": True,
               "midi_backend": _real_midi_backend()}
    if "--light" in sys.argv:
        light_index = sys.argv.index("--light")
        if light_index + 1 < len(sys.argv):
            options["light_bridge"] = _local_light_bridge(sys.argv[light_index + 1])
    window = CueWindow(services_options=options)
    window.ask_save_on_close = True
    window.apply_preferences()
    from ..cue.preferences import load_preferences
    from ..cue.templates import list_recent
    startup = load_preferences()["startup_action"]
    if startup == "last" and len(list_recent()) > 0 and os.path.isfile(list_recent()[0]):
        window.open_path(list_recent()[0])
    elif startup == "launcher":
        window.show_launcher()
    window.start_updates()
    window.run_open_cue()
    window.services.start_collaboration(ask=window.ask_collaborator)
    for message in window.services.errors:
        window.status_label.setText(message)
    window.show()
    return application.exec()


if __name__ == "__main__":
    sys.exit(main())
