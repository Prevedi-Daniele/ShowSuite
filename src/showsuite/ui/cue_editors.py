"""Editor dedicati per i cue Audio/Video: matrice dei livelli, slice e envelope integrato."""
from __future__ import annotations

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QSpinBox,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..cue.model import Cue

MINUS_INFINITY = -200.0


def parse_decibel(text: str) -> float:
    cleaned = text.strip().lower().replace("db", "").strip()
    if cleaned in ("", "-inf", "inf", "off", "-∞"):
        return MINUS_INFINITY
    return float(cleaned.replace(",", "."))


def format_decibel(value: float) -> str:
    return "-inf" if value <= MINUS_INFINITY else ("%.1f" % value).rstrip("0").rstrip(".")


def output_count(cue: Cue, workspace=None) -> int:
    """Uscite cue mostrate: dalla patch del cue se nota, altrimenti 2 (o più se ci sono livelli espliciti)."""
    count = 2
    if workspace is not None:
        patches = workspace.patches.get("audio", [])
        number = int(cue.params.get("audio_output_patch", 1))
        if 1 <= number <= len(patches):
            count = int(patches[number - 1].get("cue_outputs", patches[number - 1].get("channels", 2)))
    for key in cue.params.get("levels", {}):
        if "/" in key:
            count = max(count, int(key.split("/")[1]))
    return count


class LevelsEditor(QWidget):
    """Matrice ingressi × uscite cue in dB, più main e trim. Le celle vuote seguono il default (diagonale 0 dB)."""
    changed = Signal()

    def __init__(self, workspace=None):
        super().__init__()
        self.workspace = workspace
        self.cue: Cue | None = None
        self._loading = False
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.main = QDoubleSpinBox()
        self.main.setRange(-200.0, 12.0)
        self.main.setSuffix(" dB")
        self.main.valueChanged.connect(self._set_main)
        self.trim = QDoubleSpinBox()
        self.trim.setRange(-60.0, 24.0)
        self.trim.setSuffix(" dB")
        self.trim.valueChanged.connect(self._set_trim)
        form.addRow("Main", self.main)
        form.addRow("Trim", self.trim)
        layout.addLayout(form)
        self.table = QTableWidget(0, 0)
        self.table.itemChanged.connect(self._cell_changed)
        layout.addWidget(self.table)
        reset = QPushButton("Ripristina matrice")
        reset.clicked.connect(self.reset_matrix)
        layout.addWidget(reset)
        buttons = QHBoxLayout()
        self.default_button = QPushButton("Livelli di default")
        self.default_button.clicked.connect(self.set_default_levels)
        self.silent_button = QPushButton("Tutto silenzio")
        self.silent_button.clicked.connect(self.set_all_silent)
        self.gang_button = QPushButton("Assegna gang")
        self.gang_button.setCheckable(True)
        self.gang_button.toggled.connect(self._toggle_gang_mode)
        for button in (self.default_button, self.silent_button, self.gang_button):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.trim_table = QTableWidget(1, 0)
        self.trim_table.setMaximumHeight(60)
        self.trim_table.verticalHeader().setVisible(False)
        self.trim_table.itemChanged.connect(self._trim_cell_changed)
        layout.addWidget(QLabel("Trim per uscita (dB, post-fader, non automatizzabile)"))
        layout.addWidget(self.trim_table)
        self.gang_mode = False

    def load(self, cue: Cue | None) -> None:
        self._loading = True
        self.cue = cue
        self.table.clear()
        if cue is None:
            self.table.setRowCount(0)
            self.table.setColumnCount(0)
            self._loading = False
            return
        levels = cue.params.get("levels", {})
        self.main.setValue(float(levels.get("main", 0.0)))
        self.trim.setValue(float(cue.params.get("trim", 0.0)))
        rows = max(1, int(cue.params.get("media_channels") or 2))
        columns = output_count(cue, self.workspace)
        self.table.setRowCount(rows)
        self.table.setColumnCount(columns)
        self.table.setHorizontalHeaderLabels(["Out %d" % (column + 1) for column in range(columns)])
        self.table.setVerticalHeaderLabels(["In %d" % (row + 1) for row in range(rows)])
        self._fill_cells()
        self.trim_table.clear()
        self.trim_table.setColumnCount(columns)
        self.trim_table.setHorizontalHeaderLabels(["Out %d" % (column + 1) for column in range(columns)])
        trims = cue.params.get("trim_outputs", {})
        for column in range(columns):
            self.trim_table.setItem(0, column, QTableWidgetItem(format_decibel(float(trims.get(str(column + 1), 0.0)))))
        self._loading = False

    def _fill_cells(self) -> None:
        gangs = self.cue.params.get("level_gangs", {}) if self.cue is not None else {}
        for row in range(self.table.rowCount()):
            for column in range(self.table.columnCount()):
                key = "%d/%d" % (row + 1, column + 1)
                if self.gang_mode == True:
                    text = gangs.get(key, "")
                else:
                    text = format_decibel(self.crosspoint(row, column))
                self.table.setItem(row, column, QTableWidgetItem(text))

    def _toggle_gang_mode(self, enabled: bool) -> None:
        self.gang_mode = enabled
        if self.cue is None:
            return
        self._loading = True
        self._fill_cells()
        self._loading = False

    def set_default_levels(self) -> None:
        if self.cue is not None:
            from ..cue import workflow
            workflow.set_default_levels(self.cue)
            self.load(self.cue)
            self.changed.emit()

    def set_all_silent(self) -> None:
        if self.cue is not None:
            from ..cue import workflow
            workflow.set_all_silent(self.cue, self.table.rowCount(), self.table.columnCount())
            self.load(self.cue)
            self.changed.emit()

    def _trim_cell_changed(self, item: QTableWidgetItem) -> None:
        if self._loading == True or self.cue is None:
            return
        try:
            value = parse_decibel(item.text())
        except ValueError:
            return
        self.cue.params.setdefault("trim_outputs", {})[str(item.column() + 1)] = value
        self.changed.emit()

    def crosspoint(self, row: int, column: int) -> float:
        levels = self.cue.params.get("levels", {})
        explicit = [key for key in levels if "/" in key]
        key = "%d/%d" % (row + 1, column + 1)
        if len(explicit) == 0:
            return 0.0 if row == column else MINUS_INFINITY
        return float(levels.get(key, MINUS_INFINITY))

    def set_crosspoint(self, row: int, column: int, decibel: float) -> None:
        levels = self.cue.params.setdefault("levels", {})
        if len([key for key in levels if "/" in key]) == 0:
            for diagonal in range(min(self.table.rowCount(), self.table.columnCount())):
                levels["%d/%d" % (diagonal + 1, diagonal + 1)] = 0.0
        levels["%d/%d" % (row + 1, column + 1)] = decibel
        self.changed.emit()

    def reset_matrix(self) -> None:
        if self.cue is None:
            return
        levels = self.cue.params.setdefault("levels", {})
        for key in [key for key in levels if "/" in key]:
            del levels[key]
        self.load(self.cue)
        self.changed.emit()

    def _cell_changed(self, item: QTableWidgetItem) -> None:
        if self._loading == True or self.cue is None:
            return
        if self.gang_mode == True:
            key = "%d/%d" % (item.row() + 1, item.column() + 1)
            gangs = self.cue.params.setdefault("level_gangs", {})
            if item.text().strip() == "":
                gangs.pop(key, None)
            else:
                gangs[key] = item.text().strip()
            self.changed.emit()
            return
        try:
            value = parse_decibel(item.text())
        except ValueError:
            self._loading = True
            item.setText(format_decibel(self.crosspoint(item.row(), item.column())))
            self._loading = False
            return
        key = "%d/%d" % (item.row() + 1, item.column() + 1)
        if key in self.cue.params.get("level_gangs", {}):
            from ..cue import workflow
            previous = self.crosspoint(item.row(), item.column())
            if len([name for name in self.cue.params.get("levels", {}) if "/" in name]) == 0:
                self.set_crosspoint(item.row(), item.column(), previous)
            workflow.gang_move(self.cue, key, value, previous)
            self.load(self.cue)
            self.changed.emit()
            return
        self.set_crosspoint(item.row(), item.column(), value)

    def _set_main(self, value: float) -> None:
        if self._loading == False and self.cue is not None:
            self.cue.params.setdefault("levels", {})["main"] = float(value)
            self.changed.emit()

    def _set_trim(self, value: float) -> None:
        if self._loading == False and self.cue is not None:
            self.cue.params["trim"] = float(value)
            self.changed.emit()


class SliceEditor(QWidget):
    """Tempo di inizio/fine e slice con play count (0 = infinito: salvato come "inf")."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.cue: Cue | None = None
        self._loading = False
        layout = QVBoxLayout(self)
        from .cue_waveform import WaveformView
        self.waveform = WaveformView()
        self.waveform.start_changed.connect(lambda seconds: self.start.setValue(seconds))
        self.waveform.end_changed.connect(lambda seconds: self.end.setValue(seconds))
        self.waveform.slice_moved.connect(self._slice_dragged)
        self.waveform.slice_added.connect(self._slice_added_on_waveform)
        self.waveform.slice_removed.connect(self._slice_removed_on_waveform)
        layout.addWidget(self.waveform)
        form = QFormLayout()
        self.start = QDoubleSpinBox()
        self.start.setRange(0.0, 100000.0)
        self.start.setSuffix(" s")
        self.start.valueChanged.connect(lambda value: self._set_param("start_time", float(value)))
        self.end = QDoubleSpinBox()
        self.end.setRange(0.0, 100000.0)
        self.end.setSuffix(" s")
        self.end.valueChanged.connect(lambda value: self._set_param("end_time", float(value)))
        self.rate = QDoubleSpinBox()
        self.rate.setRange(0.03, 33.0)
        self.rate.setDecimals(3)
        self.rate.valueChanged.connect(lambda value: self._set_param("rate", float(value)))
        self.loop = QCheckBox("Loop infinito del cue")
        self.loop.toggled.connect(lambda state: self._set_param("infinite_loop", bool(state)))
        form.addRow("Inizio", self.start)
        form.addRow("Fine", self.end)
        form.addRow("Velocità", self.rate)
        form.addRow(self.loop)
        layout.addLayout(form)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Marker (s)", "Play count (0 = salta, ∞ = infinito)"])
        self.table.itemChanged.connect(self._cell_changed)
        layout.addWidget(self.table)
        row = QHBoxLayout()
        add_button = QPushButton("Aggiungi slice")
        add_button.clicked.connect(self.add_slice)
        remove_button = QPushButton("Rimuovi")
        remove_button.clicked.connect(self.remove_selected)
        row.addWidget(add_button)
        row.addWidget(remove_button)
        layout.addLayout(row)

    def load(self, cue: Cue | None) -> None:
        self._loading = True
        self.cue = cue
        self.table.setRowCount(0)
        if cue is not None:
            self.start.setValue(float(cue.params.get("start_time", 0.0)))
            end_value = cue.params.get("end_time")
            self.end.setValue(float(end_value) if end_value is not None else float(cue.params.get("media_duration") or 0.0))
            self.rate.setValue(float(cue.params.get("rate", 1.0)))
            self.loop.setChecked(bool(cue.params.get("infinite_loop", False)))
            for item in cue.params.get("slices", []):
                self._append_row(float(item["time"]), item.get("play_count", 1))
            from ..cue.media import compute_peaks
            peaks = compute_peaks(cue.params.get("file_target", ""))
            self.waveform.set_audio(peaks[0] if peaks is not None else None, peaks[1] if peaks is not None else 0.0)
        self._loading = False
        self._refresh_waveform_markers()

    def _refresh_waveform_markers(self) -> None:
        times = []
        for row in range(self.table.rowCount()):
            try:
                times.append(float(self.table.item(row, 0).text().replace(",", ".")))
            except (ValueError, AttributeError):
                pass
        self.waveform.set_markers(self.start.value(), self.end.value(), times)

    def _slice_dragged(self, index: int, seconds: float) -> None:
        if 0 <= index < self.table.rowCount():
            self.table.item(index, 0).setText("%.3f" % seconds)

    def _slice_added_on_waveform(self, seconds: float) -> None:
        if self.cue is None:
            return
        self._loading = True
        self._append_row(seconds, 1)
        self._loading = False
        self._store()

    def _slice_removed_on_waveform(self, index: int) -> None:
        if 0 <= index < self.table.rowCount():
            self.table.removeRow(index)
            self._store()

    def _append_row(self, time_value: float, count) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        infinite = count in ("inf", "infinite") or (isinstance(count, str) and count.isalpha())
        self.table.setItem(row, 0, QTableWidgetItem("%g" % time_value))
        self.table.setItem(row, 1, QTableWidgetItem("∞" if infinite else str(int(count))))

    def collect(self) -> list:
        slices = []
        for row in range(self.table.rowCount()):
            try:
                time_value = float(self.table.item(row, 0).text().replace(",", "."))
                count_text = self.table.item(row, 1).text().strip()
                if count_text == "∞" or (count_text != "" and count_text.isalpha()):
                    count = "inf"
                else:
                    count = max(0, int(count_text))
            except (ValueError, AttributeError):
                continue
            slices.append({"time": max(0.0, time_value), "play_count": count})
        slices.sort(key=lambda item: item["time"])
        return slices

    def _store(self) -> None:
        if self._loading == False and self.cue is not None:
            self.cue.params["slices"] = self.collect()
            self.changed.emit()
        self._refresh_waveform_markers()

    def add_slice(self) -> None:
        if self.cue is None:
            return
        self._loading = True
        self._append_row(float(self.end.value()) / 2.0, 1)
        self._loading = False
        self._store()

    def remove_selected(self) -> None:
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)
            self._store()

    def _cell_changed(self, item) -> None:
        self._store()

    def _set_param(self, key: str, value) -> None:
        if self._loading == False and self.cue is not None:
            self.cue.params[key] = value
            self.changed.emit()
        if key in ("start_time", "end_time"):
            self._refresh_waveform_markers()


class EnvelopeCurve(QWidget):
    """Anteprima dell'envelope: punti [secondi, dB]."""

    def __init__(self):
        super().__init__()
        self.points: list = []
        self.setMinimumHeight(90)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#222"))
        painter.setPen(QPen(QColor("#555")))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        if len(self.points) < 2:
            return
        ordered = sorted(self.points, key=lambda item: item[0])
        end_time = max(ordered[-1][0], 0.001)
        low = min(-60.0, min(item[1] for item in ordered))
        high = max(12.0, max(item[1] for item in ordered))
        painter.setPen(QPen(QColor("#4fc3f7"), 2))
        previous = None
        for time_value, decibel in ordered:
            point = QPointF(self.width() * time_value / end_time,
                            self.height() * (1.0 - (max(decibel, low) - low) / (high - low)))
            if previous is not None:
                painter.drawLine(previous, point)
            previous = point


class EnvelopeEditor(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.cue: Cue | None = None
        self._loading = False
        layout = QVBoxLayout(self)
        self.enabled = QCheckBox("Usa envelope integrato")
        self.enabled.toggled.connect(self._toggle)
        layout.addWidget(self.enabled)
        self.curve = EnvelopeCurve()
        layout.addWidget(self.curve)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Tempo (s)", "Livello (dB)"])
        self.table.itemChanged.connect(lambda item: self._store())
        layout.addWidget(self.table)
        row = QHBoxLayout()
        add_button = QPushButton("Aggiungi punto")
        add_button.clicked.connect(self.add_point)
        remove_button = QPushButton("Rimuovi")
        remove_button.clicked.connect(self.remove_selected)
        row.addWidget(add_button)
        row.addWidget(remove_button)
        layout.addLayout(row)

    def load(self, cue: Cue | None) -> None:
        self._loading = True
        self.cue = cue
        self.table.setRowCount(0)
        if cue is not None:
            fade = cue.params.get("integrated_fade", {})
            self.enabled.setChecked(bool(fade.get("enabled", False)))
            for time_value, decibel in fade.get("points", []):
                self._append_row(float(time_value), float(decibel))
            self.curve.points = list(fade.get("points", []))
        self.curve.update()
        self._loading = False

    def _append_row(self, time_value: float, decibel: float) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem("%g" % time_value))
        self.table.setItem(row, 1, QTableWidgetItem(format_decibel(decibel)))

    def collect(self) -> list:
        points = []
        for row in range(self.table.rowCount()):
            try:
                points.append([max(0.0, float(self.table.item(row, 0).text().replace(",", "."))),
                               parse_decibel(self.table.item(row, 1).text())])
            except (ValueError, AttributeError):
                continue
        points.sort(key=lambda item: item[0])
        return points

    def _store(self) -> None:
        if self._loading == True or self.cue is None:
            return
        fade = self.cue.params.setdefault("integrated_fade", {"enabled": False, "curve": "custom",
                                                              "lock_to_cue": False, "points": []})
        fade["points"] = self.collect()
        self.curve.points = fade["points"]
        self.curve.update()
        self.changed.emit()

    def _toggle(self, state: bool) -> None:
        if self._loading == False and self.cue is not None:
            self.cue.params.setdefault("integrated_fade", {"points": []})["enabled"] = bool(state)
            self.changed.emit()

    def add_point(self) -> None:
        if self.cue is None:
            return
        last = self.collect()[-1][0] if self.table.rowCount() > 0 else 0.0
        self._loading = True
        self._append_row(last + 1.0, 0.0)
        self._loading = False
        self._store()

    def remove_selected(self) -> None:
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)
            self._store()


class ObjectsEditor(QWidget):
    """Object audio del cue: mappa scelta e un oggetto per riga (canale del file, nome, oggetto della mappa o x/y/spread)."""
    changed = Signal()
    COLUMNS = ["Canale file", "Nome", "Oggetto mappa", "X", "Y", "Spread"]

    def __init__(self, workspace=None):
        super().__init__()
        self.workspace = workspace
        self.cue: Cue | None = None
        self._loading = False
        layout = QVBoxLayout(self)
        form = QFormLayout()
        from PySide6.QtWidgets import QComboBox
        self.map_box = QComboBox()
        self.map_box.currentIndexChanged.connect(self._map_chosen)
        form.addRow("Mappa", self.map_box)
        layout.addLayout(form)
        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.itemChanged.connect(self._cell_changed)
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        self.add_button = QPushButton("+ Oggetto")
        self.add_button.clicked.connect(self.add_object)
        self.remove_button = QPushButton("- Oggetto")
        self.remove_button.clicked.connect(self.remove_object)
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.remove_button)
        layout.addLayout(buttons)

    def maps(self) -> list:
        return self.workspace.patches.get("audio_map", []) if self.workspace is not None else []

    def load(self, cue: Cue | None) -> None:
        self._loading = True
        self.cue = cue
        self.map_box.clear()
        self.map_box.addItem("(nessuna)", "")
        for audio_map in self.maps():
            self.map_box.addItem(audio_map["name"], audio_map["unique_id"])
        if cue is not None:
            from ..cue.audiomap import find_map
            found = find_map(self.maps(), str(cue.params.get("audio_map", "")))
            index = self.map_box.findData(found["unique_id"]) if found is not None else 0
            self.map_box.setCurrentIndex(max(0, index))
        self._fill_table()
        self._loading = False

    def _fill_table(self) -> None:
        self.table.blockSignals(True)
        objects = self.cue.params.get("objects", []) if self.cue is not None else []
        self.table.setRowCount(len(objects))
        for row, entry in enumerate(objects):
            values = [entry.get("channel", row + 1), entry.get("name", ""), entry.get("map_object", ""),
                      entry.get("x", 0.0), entry.get("y", 0.0), entry.get("spread", 0.0)]
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(str(value)))
        self.table.blockSignals(False)

    def _map_chosen(self) -> None:
        if self._loading == True or self.cue is None:
            return
        self.cue.params["audio_map"] = self.map_box.currentData() or ""
        self.changed.emit()

    def add_object(self) -> None:
        if self.cue is None:
            return
        objects = self.cue.params.setdefault("objects", [])
        number = len(objects) + 1
        objects.append({"channel": number, "name": "Obj " + str(number), "map_object": "", "x": 0.0, "y": 0.0,
                        "spread": 0.0})
        self._fill_table()
        self.changed.emit()

    def remove_object(self) -> None:
        if self.cue is None:
            return
        row = self.table.currentRow()
        objects = self.cue.params.get("objects", [])
        if 0 <= row < len(objects):
            del objects[row]
            self._fill_table()
            self.changed.emit()

    def _cell_changed(self, item: QTableWidgetItem) -> None:
        if self._loading == True or self.cue is None:
            return
        objects = self.cue.params.get("objects", [])
        if not 0 <= item.row() < len(objects):
            return
        entry = objects[item.row()]
        key = ("channel", "name", "map_object", "x", "y", "spread")[item.column()]
        try:
            if key == "channel":
                entry[key] = max(1, int(item.text()))
            elif key in ("x", "y", "spread"):
                entry[key] = float(item.text().replace(",", "."))
            else:
                entry[key] = item.text()
        except ValueError:
            self._fill_table()
            return
        self.changed.emit()


class VideoEffectsEditor(QWidget):
    """Effetti video del cue: elenco ordinato (casella = abilitato), aggiungi/rimuovi/sposta e tabella dei parametri."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.cue: Cue | None = None
        self._loading = False
        from PySide6.QtWidgets import QComboBox, QListWidget
        from ..cue import videofx
        self.videofx = videofx
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.effect_box = QComboBox()
        for name, definition in videofx.EFFECTS.items():
            self.effect_box.addItem(definition["title"], name)
        self.add_button = QPushButton("Aggiungi")
        self.add_button.clicked.connect(self.add_effect)
        top.addWidget(self.effect_box, 1)
        top.addWidget(self.add_button)
        layout.addLayout(top)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._show_parameters)
        self.list.itemChanged.connect(self._item_changed)
        layout.addWidget(self.list)
        buttons = QHBoxLayout()
        self.remove_button = QPushButton("Rimuovi")
        self.remove_button.clicked.connect(self.remove_effect)
        self.up_button = QPushButton("Su")
        self.up_button.clicked.connect(lambda: self.move_effect(-1))
        self.down_button = QPushButton("Giù")
        self.down_button.clicked.connect(lambda: self.move_effect(1))
        self.reset_button = QPushButton("Default")
        self.reset_button.clicked.connect(self.reset_effect)
        for button in (self.remove_button, self.up_button, self.down_button, self.reset_button):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Parametro", "Valore"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemChanged.connect(self._parameter_changed)
        layout.addWidget(self.table)

    def effects(self) -> list:
        return self.cue.params.setdefault("video_fx", []) if self.cue is not None else []

    def load(self, cue: Cue | None) -> None:
        self.cue = cue
        self._fill_list(0)

    def _fill_list(self, row: int) -> None:
        self._loading = True
        from PySide6.QtWidgets import QListWidgetItem
        self.list.clear()
        for effect in self.effects():
            title = self.videofx.EFFECTS.get(effect["name"], {}).get("title", effect["name"])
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
        if 0 <= row < len(effects) and effects[row]["name"] in self.videofx.EFFECTS:
            merged = dict(self.videofx.EFFECTS[effects[row]["name"]]["parameters"])
            merged.update(effects[row]["parameters"])
            for key, value in merged.items():
                index = self.table.rowCount()
                self.table.insertRow(index)
                key_item = QTableWidgetItem(key)
                key_item.setFlags(key_item.flags() & ~Qt.ItemIsEditable)
                self.table.setItem(index, 0, key_item)
                text = ", ".join(str(item) for item in value) if isinstance(value, list) else str(value)
                self.table.setItem(index, 1, QTableWidgetItem(text))
        self._loading = was_loading

    def add_effect(self) -> None:
        if self.cue is None:
            return
        self.effects().append(self.videofx.new_effect(self.effect_box.currentData()))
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

    def reset_effect(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.effects()):
            self.effects()[row] = self.videofx.new_effect(self.effects()[row]["name"])
            self._fill_list(row)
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
        key = self.table.item(item.row(), 0).text()
        try:
            text = item.text().replace(";", ",")
            default = self.videofx.EFFECTS[effects[row]["name"]]["parameters"][key]
            value = [float(part) for part in text.split(",")] if isinstance(default, list) else float(text.replace(",", "."))
            self.videofx.set_parameter(effects[row], key, value)
        except ValueError:
            self._show_parameters(row)
            return
        self.changed.emit()


def euler_to_quaternion(x_degrees: float, y_degrees: float, z_degrees: float) -> list:
    """Rotazioni attorno a X, Y, Z (in gradi, applicate nell'ordine Z·Y·X) → quaternione [w, x, y, z]."""
    import math
    half_x = math.radians(x_degrees) / 2.0
    half_y = math.radians(y_degrees) / 2.0
    half_z = math.radians(z_degrees) / 2.0
    cx, sx = math.cos(half_x), math.sin(half_x)
    cy, sy = math.cos(half_y), math.sin(half_y)
    cz, sz = math.cos(half_z), math.sin(half_z)
    return [cx * cy * cz + sx * sy * sz, sx * cy * cz - cx * sy * sz, cx * sy * cz + sx * cy * sz,
            cx * cy * sz - sx * sy * cz]


def quaternion_to_euler(quaternion: list) -> tuple:
    import math
    w, x, y, z = [float(value) for value in quaternion]
    x_angle = math.atan2(2.0 * (w * x + y * z), 1.0 - 2.0 * (x * x + y * y))
    y_angle = math.asin(max(-1.0, min(1.0, 2.0 * (w * y - z * x))))
    z_angle = math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))
    return math.degrees(x_angle), math.degrees(y_angle), math.degrees(z_angle)


LAYER_TOP = 1000
LAYER_BOTTOM = -1


class VideoGeometryEditor(QWidget):
    """Scheda Geometry di Video/Camera/Text (manuale 6.2): Fill Stage (Fit/Fill/Stretch) o Custom, opacità, smooth,
    layer (bottom, 1-999, top), fusione, stage, posizione, scala, crop, rotazione 3D (angoli di Eulero)."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.cue: Cue | None = None
        self._loading = False
        form = QFormLayout(self)
        self.mode = QComboBox()
        self.mode.addItems(["Fill Stage", "Custom"])
        self.style = QComboBox()
        self.style.addItems(["Fit", "Fill", "Stretch"])
        self.opacity = QDoubleSpinBox()
        self.opacity.setRange(0.0, 1.0)
        self.opacity.setSingleStep(0.05)
        self.smooth = QCheckBox("Smooth")
        self.layer = QSpinBox()
        self.layer.setRange(LAYER_BOTTOM, LAYER_TOP)
        self.layer.setSpecialValueText("bottom")
        self.layer.setToolTip("-1 = bottom, 1-999, 1000 = top")
        self.blend = QComboBox()
        self.blend.addItems(["normal", "add", "multiply", "screen"])
        self.stage = QSpinBox()
        self.stage.setRange(0, 999)
        self.stage.setSpecialValueText("(unpatched)")
        self.spins = {}
        for key, label in (("translation_x", "Posizione X"), ("translation_y", "Posizione Y"), ("scale_x", "Scala X"),
                           ("scale_y", "Scala Y"), ("rotation_x", "Rotazione X"), ("rotation_y", "Rotazione Y"),
                           ("rotation_z", "Rotazione Z"), ("crop_top", "Crop alto"), ("crop_bottom", "Crop basso"),
                           ("crop_left", "Crop sinistra"), ("crop_right", "Crop destra")):
            spin = QDoubleSpinBox()
            spin.setRange(-100000.0, 100000.0)
            spin.setDecimals(3)
            self.spins[key] = spin
        form.addRow("Modo", self.mode)
        form.addRow("Stile", self.style)
        form.addRow("Opacità", self.opacity)
        form.addRow("", self.smooth)
        form.addRow("Layer", self.layer)
        form.addRow("Fusione", self.blend)
        form.addRow("Stage", self.stage)
        for key, spin in self.spins.items():
            form.addRow(key.replace("_", " "), spin)
        for widget in (self.mode, self.style, self.blend):
            widget.currentIndexChanged.connect(self._write)
        for widget in [self.opacity, self.layer, self.stage] + list(self.spins.values()):
            widget.valueChanged.connect(self._write)
        self.smooth.toggled.connect(self._write)

    def load(self, cue: Cue | None) -> None:
        self._loading = True
        self.cue = cue
        if cue is not None:
            params = cue.params
            self.mode.setCurrentIndex(0 if params.get("fill_stage", True) == True else 1)
            style = params.get("fill_style", "")
            if style == "":
                style = "fit" if params.get("preserve_aspect_ratio", True) == True else "stretch"
            self.style.setCurrentIndex(["fit", "fill", "stretch"].index(style))
            self.style.setEnabled(self.mode.currentIndex() == 0)
            self.opacity.setValue(float(params.get("opacity", 1.0)))
            self.smooth.setChecked(bool(params.get("smooth", True)))
            self.layer.setValue(int(params.get("layer", 0)))
            self.blend.setCurrentText(str(params.get("blend_mode", "normal")))
            self.stage.setValue(int(params.get("stage", 1)))
            translation = params.get("translation", [0.0, 0.0])
            scale = params.get("scale", [1.0, 1.0])
            crop = params.get("crop", [0.0, 0.0, 0.0, 0.0])
            rotation = quaternion_to_euler(params.get("quaternion", [1.0, 0.0, 0.0, 0.0]))
            values = {"translation_x": translation[0], "translation_y": translation[1], "scale_x": scale[0],
                      "scale_y": scale[1], "rotation_x": rotation[0], "rotation_y": rotation[1],
                      "rotation_z": rotation[2], "crop_top": crop[0], "crop_bottom": crop[1], "crop_left": crop[2],
                      "crop_right": crop[3]}
            for key, value in values.items():
                self.spins[key].setValue(float(value))
        self._loading = False

    def _write(self) -> None:
        if self._loading == True or self.cue is None:
            return
        params = self.cue.params
        params["fill_stage"] = self.mode.currentIndex() == 0
        style = ["fit", "fill", "stretch"][self.style.currentIndex()]
        params["fill_style"] = style
        params["preserve_aspect_ratio"] = style != "stretch"
        self.style.setEnabled(params["fill_stage"] == True)
        params["opacity"] = float(self.opacity.value())
        params["smooth"] = self.smooth.isChecked()
        params["layer"] = int(self.layer.value())
        params["blend_mode"] = self.blend.currentText()
        params["stage"] = int(self.stage.value())
        spins = self.spins
        params["translation"] = [spins["translation_x"].value(), spins["translation_y"].value()]
        params["scale"] = [spins["scale_x"].value(), spins["scale_y"].value()]
        params["crop"] = [spins["crop_top"].value(), spins["crop_bottom"].value(), spins["crop_left"].value(),
                          spins["crop_right"].value()]
        params["quaternion"] = euler_to_quaternion(spins["rotation_x"].value(), spins["rotation_y"].value(),
                                                   spins["rotation_z"].value())
        self.changed.emit()
