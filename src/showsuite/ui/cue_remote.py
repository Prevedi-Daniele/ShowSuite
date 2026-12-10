"""Finestra "Remote" della collaborazione (manuale QLab 5, 8.1 "Using A Remote").

Mostra la lista dei cue del primary (replica), lo stato (playhead e cue attivi che girano sul primary), i collaboratori che
hanno selezionato ogni cue e permette, secondo i permessi: modificare numero, nome e note (Modifica), GO / Stop / Pause /
Resume / Panic / Load (Controlla). NON e' l'editor completo: Inspector, Timeline, patch e impostazioni non sono
disponibili da remoto; per modificare altro servono i permessi sul primary stesso. Non provata su due macchine reali."""
from __future__ import annotations

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMainWindow, QMessageBox, QPushButton, QSpinBox, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

from PySide6.QtWidgets import QCheckBox, QComboBox

from ..cue import discovery
from ..cue.collab import CollabRemote

COLUMNS = ["", "Numero", "Nome", "Tipo", "Collaboratori"]
EDITABLE_COLUMNS = {1: "number", 2: "name"}
PURPLE = "#6a3fb5"


class ConnectDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Connetti a workspace")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.host_edit = QLineEdit("127.0.0.1")
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1024, 65535)
        self.port_spin.setValue(53100)
        from ..cue.preferences import load_preferences
        self.name_edit = QLineEdit(load_preferences()["collaborator_name"] or "Collaboratore")
        self.found_box = QComboBox()
        self.found_box.activated.connect(self._found_chosen)
        self.search_button = QPushButton("Cerca in rete")
        self.search_button.clicked.connect(self.search)
        self.full_check = QCheckBox("Editor completo (Inspector, Timeline, patch)")
        self.full_check.setChecked(True)
        self.browse_backend = None
        form.addRow(self.search_button, self.found_box)
        form.addRow("Indirizzo del primary", self.host_edit)
        form.addRow("Porta", self.port_spin)
        form.addRow("Il tuo nome", self.name_edit)
        layout.addLayout(form)
        layout.addWidget(self.full_check)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def search(self) -> None:
        self.found_box.clear()
        for entry in discovery.browse_primaries(2.0, backend=self.browse_backend):
            self.found_box.addItem("%s (%s:%d)" % (entry["name"], entry["host"], entry["port"]), entry)
        if self.found_box.count() > 0:
            self._found_chosen(0)

    def _found_chosen(self, index: int) -> None:
        entry = self.found_box.itemData(index)
        if entry is not None:
            self.host_edit.setText(entry["host"])
            self.port_spin.setValue(int(entry["port"]))

    def values(self) -> tuple:
        return self.host_edit.text().strip(), int(self.port_spin.value()), self.name_edit.text().strip()


class RemoteWindow(QMainWindow):
    refresh_needed = Signal()

    def __init__(self, remote: CollabRemote):
        super().__init__()
        self.remote = remote
        self.setWindowTitle("Remote - " + remote.workspace.name)
        self.setStyleSheet("QMainWindow { border: 3px solid %s; }" % PURPLE)
        self._items: dict = {}
        self._loading = False
        central = QWidget()
        layout = QVBoxLayout(central)
        self.banner = QLabel("")
        self.banner.setStyleSheet("background: %s; color: white; padding: 4px;" % PURPLE)
        layout.addWidget(self.banner)
        buttons = QHBoxLayout()
        self.buttons = {}
        for key, label in (("go", "GO"), ("stop", "Stop"), ("pause", "Pause"), ("resume", "Resume"), ("panic", "Panic"),
                           ("load", "Load")):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, name=key: self.control(name))
            self.buttons[key] = button
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(len(COLUMNS))
        self.tree.setHeaderLabels(COLUMNS)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.itemChanged.connect(self._item_changed)
        self.tree.itemSelectionChanged.connect(self._selection_changed)
        layout.addWidget(self.tree, 1)
        self.message_label = QLabel("")
        layout.addWidget(self.message_label)
        self.setCentralWidget(central)
        self.refresh_needed.connect(self.refresh)
        remote.on_change = self.refresh_needed.emit
        self.rejection_count = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.refresh()

    def start(self) -> None:
        self.timer.start(300)

    def closeEvent(self, event) -> None:
        self.timer.stop()
        self.remote.on_change = None
        self.remote.close()
        super().closeEvent(event)

    # --- aggiornamento ---
    def _tick(self) -> None:
        if len(self.remote.rejections) != self.rejection_count:
            self.rejection_count = len(self.remote.rejections)
            self.message_label.setText(self.remote.rejections[-1])
        self._refresh_collaborators()

    def refresh(self) -> None:
        self._loading = True
        with self.remote.lock:
            workspace = self.remote.workspace
            self.tree.clear()
            self._items = {}
            for container in workspace.lists:
                self._add(container, None)
        self._loading = False
        self.tree.expandAll()
        self.banner.setText("Remote - permessi: %s" % ", ".join(sorted(self.remote.permissions)))
        for key in ("go", "stop", "pause", "resume", "panic", "load"):
            self.buttons[key].setEnabled("control" in self.remote.permissions)
        self._apply_status()
        self._refresh_collaborators()

    def _add(self, cue, parent_item) -> None:
        item = QTreeWidgetItem([("" if cue.parent is None else ""), cue.number, cue.name, cue.cue_type, ""])
        item.setData(0, Qt.UserRole, cue.unique_id)
        if "edit" in self.remote.permissions:
            item.setFlags(item.flags() | Qt.ItemIsEditable)
        if parent_item is None:
            self.tree.addTopLevelItem(item)
        else:
            parent_item.addChild(item)
        self._items[cue.unique_id] = item
        for child in cue.children:
            self._add(child, item)

    def _apply_status(self) -> None:
        playhead = self.remote.status.get("playhead", "")
        active = set(self.remote.status.get("active", []))
        for identifier, item in self._items.items():
            item.setText(0, "▶" if identifier in active else ("●" if identifier == playhead else ""))
            item.setBackground(0, QBrush(QColor("#2e8b57") if identifier in active else QColor(0, 0, 0, 0)))

    def _refresh_collaborators(self) -> None:
        self._apply_status()
        marks: dict = {}
        for name, ids in dict(self.remote.selections).items():
            for identifier in ids:
                marks.setdefault(identifier, []).append(name)
        for identifier, item in self._items.items():
            item.setText(4, ", ".join(marks.get(identifier, [])))

    # --- azioni ---
    def selected_ids(self) -> list:
        return [item.data(0, Qt.UserRole) for item in self.tree.selectedItems()]

    def _selection_changed(self) -> None:
        if self._loading == False:
            self.remote.select(self.selected_ids())

    def _item_changed(self, item, column: int) -> None:
        if self._loading == True or column not in EDITABLE_COLUMNS:
            return
        cue = self.remote.workspace.find_by_id(item.data(0, Qt.UserRole))
        if cue is None:
            return
        with self.remote.lock:
            setattr(cue, EDITABLE_COLUMNS[column], item.text(column))
        self.remote.push_local_changes()
        if "edit" not in self.remote.permissions:
            self.refresh()

    def control(self, name: str) -> list | None:
        """Invia un comando di controllo al primary (serve il permesso Controlla)."""
        selected = self.selected_ids()
        if name == "go":
            address = "/go"
        elif name == "panic":
            address = "/panic"
        elif name in ("pause", "resume") and len(selected) == 0:
            address = "/" + name
        elif len(selected) > 0:
            address = "/cue_id/%s/%s" % (selected[0], name)
        else:
            self.message_label.setText("Seleziona un cue")
            return None
        replies = self.remote.send_osc(address, [])
        if replies is not None and len(replies) > 0 and replies[0].get("status") != "ok":
            self.message_label.setText("Action Rejected")
        return replies


def connect_dialog_and_open(parent=None):
    dialog = ConnectDialog(parent)
    if dialog.exec() != QDialog.Accepted:
        return None
    host, port, name = dialog.values()
    remote = CollabRemote(host, port, name)
    try:
        connected = remote.connect()
    except OSError as error:
        QMessageBox.warning(parent, "Connetti a workspace", "Connessione non riuscita: %s" % error)
        return None
    if connected == False:
        QMessageBox.warning(parent, "Connetti a workspace", remote.denied_reason or "Connessione non riuscita")
        return None
    if dialog.full_check.isChecked() == True:
        editor = RemoteEditor(remote)
        editor.start()
        return editor
    window = RemoteWindow(remote)
    window.start()
    window.show()
    return window


class RemoteEditor(QWidget):
    """Editor completo da remoto: la vera finestra Cue sulla replica, con un runtime che inoltra i comandi al primary.
    Le modifiche locali vengono inviate ogni 300 ms (se hai il permesso Modifica; altrimenti la replica viene ripristinata)."""

    def __init__(self, remote: CollabRemote):
        super().__init__()
        from ..cue.remote_runtime import RemoteRuntime
        from .cue_window import CueWindow
        self.remote = remote
        self.runtime = RemoteRuntime(remote.workspace, remote)
        self.window = CueWindow(remote.workspace, self.runtime, {"announce": False})
        self.window.setWindowTitle("Remote - %s (%s)" % (remote.workspace.name, ", ".join(sorted(remote.permissions))))
        self.window.setStyleSheet("QMainWindow { border: 3px solid %s; }" % PURPLE)
        self.window.services.errors = []
        self.window.refresh_tree()
        self.change_pending = False
        self.remote.on_change = self._remote_changed
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)

    def _remote_changed(self) -> None:
        self.change_pending = True

    def tick(self) -> None:
        if self.change_pending == True:
            self.change_pending = False
            self.window.refresh_tree()
        self.remote.push_local_changes()

    def start(self) -> None:
        self.window.timer.start()
        self.timer.start(300)
        self.window.show()

    def close(self) -> bool:
        self.timer.stop()
        self.remote.on_change = None
        self.window.timer.stop()
        result = self.window.close()
        self.remote.close()
        return result
