"""Finestra Active Cues e finestra Avvisi (cue broken) del workspace Cue."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QHeaderView, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from ..cue.engine import Runtime
from ..cue.timeutil import format_time


def active_rows(runtime: Runtime) -> list[dict]:
    """Un dict per ogni cue attivo (pre-wait, azione, post-wait, pausa o dissolvenza in uscita)."""
    rows = []
    for state in list(runtime.states.values()):
        if state.is_active() == False:
            continue
        cue = state.cue
        status = runtime.status(cue)
        if status["pre_wait_running"] == True:
            phase = "Pre-wait"
            elapsed = status["pre_wait_elapsed"]
            total = cue.pre_wait
        elif status["paused"] == True:
            phase = "In pausa"
            elapsed = status["action_elapsed"]
            total = status["action_duration"]
        else:
            phase = "In corso" if status["running"] == True else "Post-wait"
            elapsed = status["action_elapsed"] if status["running"] == True else status["post_wait_elapsed"]
            total = status["action_duration"] if status["running"] == True else cue.post_wait
        rows.append({"cue": cue, "number": cue.number, "name": cue.display_name(), "phase": phase,
                     "elapsed": elapsed, "total": total})
    # ordine di avvio (manuale 2.2, Sort Active Cues): il più recente in fondo o in cima
    if runtime.workspace.settings.get("active_cues_sort", "newest_last") == "newest_first":
        rows.reverse()
    return rows


KIND_LABELS = {"broken": "Bloccante", "soft": "Non bloccante", "flagged": "Flag", "patch": "Patch"}


def warning_key(row: dict) -> str:
    """Chiave stabile di un avviso (per nasconderlo): cue o patch, tipo e testo."""
    owner = row["cue"].unique_id if row["cue"] is not None else row["name"]
    return "%s|%s|%s" % (owner, row["kind"], row["reason"])


def warning_rows(runtime: Runtime, include_hidden: bool = True) -> list[dict]:
    """Avvisi del workspace: cue rotti (bloccanti), avvisi non bloccanti, cue con flag, patch audio. Quelli nascosti
    dall'utente (settings `hidden_warnings`) si omettono se include_hidden e' falso; ogni riga ha `hidden`."""
    rows = []
    for cue in runtime.workspace.all_cues():
        reason = runtime.broken_reason(cue)
        if reason != "":
            rows.append({"cue": cue, "number": cue.number, "name": cue.display_name(), "reason": reason, "kind": "broken"})
        for text in runtime.soft_warnings(cue):
            rows.append({"cue": cue, "number": cue.number, "name": cue.display_name(), "reason": text, "kind": "soft"})
        if cue.flagged == True:
            rows.append({"cue": cue, "number": cue.number, "name": cue.display_name(), "reason": "cue con flag", "kind": "flagged"})
    for index in range(len(runtime.workspace.patches.get("audio", []))):
        reason = runtime.audio_patch_reason(index + 1)
        if reason != "":
            name = runtime.workspace.patches["audio"][index].get("name", "")
            rows.append({"cue": None, "number": "", "name": "Patch audio %d %s" % (index + 1, name), "reason": reason,
                         "kind": "patch"})
    hidden = set(runtime.workspace.settings.get("hidden_warnings", []))
    for row in rows:
        row["key"] = warning_key(row)
        row["hidden"] = row["key"] in hidden
    if include_hidden == False:
        rows = [row for row in rows if row["hidden"] == False]
    return rows


class ActiveCuesWindow(QWidget):
    def __init__(self, runtime: Runtime):
        super().__init__()
        self.setWindowTitle("Active Cues")
        self.runtime = runtime
        self.rows: list[dict] = []
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["N.", "Nome", "Stato", "Trascorso", "Durata"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        for label, action in (("Pause", self.pause_selected), ("Resume", self.resume_selected),
                              ("Stop", self.stop_selected), ("Panic", self.panic_selected)):
            button = QPushButton(label)
            button.clicked.connect(action)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.refresh)

    def showEvent(self, event) -> None:
        self.timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self.timer.stop()
        super().hideEvent(event)

    def refresh(self) -> None:
        self.rows = active_rows(self.runtime)
        self.table.setRowCount(len(self.rows))
        for index, row in enumerate(self.rows):
            total = row["total"]
            values = [row["number"], row["name"], row["phase"], format_time(row["elapsed"]),
                      "∞" if total == float("inf") else format_time(total)]
            for column, value in enumerate(values):
                self.table.setItem(index, column, QTableWidgetItem(str(value)))

    def _selected(self) -> list:
        rows = sorted({index.row() for index in self.table.selectedIndexes()})
        return [self.rows[row]["cue"] for row in rows if row < len(self.rows)]

    def pause_selected(self) -> None:
        for cue in self._selected():
            self.runtime.pause_cue(cue)

    def resume_selected(self) -> None:
        for cue in self._selected():
            self.runtime.resume_cue(cue)

    def stop_selected(self) -> None:
        for cue in self._selected():
            self.runtime.stop_cue(cue)

    def panic_selected(self) -> None:
        for cue in self._selected():
            self.runtime.panic_cue(cue)


class WarningsWindow(QWidget):
    inspect_requested = Signal(str)

    def __init__(self, runtime: Runtime):
        super().__init__()
        self.setWindowTitle("Avvisi")
        self.runtime = runtime
        self.rows: list = []
        layout = QVBoxLayout(self)
        self.show_hidden = QCheckBox("Mostra gli avvisi nascosti")
        self.show_hidden.toggled.connect(lambda state: self.refresh())
        layout.addWidget(self.show_hidden)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["N.", "Nome", "Tipo", "Problema"])
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.cellDoubleClicked.connect(lambda row, column: self.inspect_selected())
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        for label, action in (("Mostra il cue", self.inspect_selected), ("Nascondi / mostra", self.toggle_hidden_selected),
                              ("Aggiorna", self.refresh)):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, function=action: function())
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.refresh()

    def refresh(self) -> None:
        self.rows = warning_rows(self.runtime, include_hidden=self.show_hidden.isChecked())
        self.table.setRowCount(len(self.rows))
        for index, row in enumerate(self.rows):
            texts = (str(row["number"]), str(row["name"]), KIND_LABELS.get(row["kind"], row["kind"]),
                     str(row["reason"]) + (" (nascosto)" if row["hidden"] else ""))
            for column, text in enumerate(texts):
                self.table.setItem(index, column, QTableWidgetItem(text))

    def _selected_row(self):
        index = self.table.currentRow()
        return self.rows[index] if 0 <= index < len(self.rows) else None

    def inspect_selected(self) -> None:
        row = self._selected_row()
        if row is not None and row["cue"] is not None:
            self.inspect_requested.emit(row["cue"].unique_id)

    def toggle_hidden_selected(self) -> None:
        row = self._selected_row()
        if row is None:
            return
        hidden = list(self.runtime.workspace.settings.get("hidden_warnings", []))
        if row["key"] in hidden:
            hidden.remove(row["key"])
        else:
            hidden.append(row["key"])
        self.runtime.workspace.settings["hidden_warnings"] = hidden
        self.runtime.workspace.modified = True
        self.refresh()
