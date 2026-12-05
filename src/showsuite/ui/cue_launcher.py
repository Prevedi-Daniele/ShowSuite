"""Launcher Window (manuale 3.4) e gestione dei Workspace Templates (2.3)."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QTabWidget, QVBoxLayout, QWidget)

from ..cue import templates


class TemplateManager(QDialog):
    """Elenco dei template con rinomina, elimina, predefinito, esporta e importa."""

    def __init__(self, directory: str | None = None, parent=None):
        super().__init__(parent)
        self.directory = directory
        self.setWindowTitle("Gestisci template")
        layout = QVBoxLayout(self)
        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget)
        row = QHBoxLayout()
        for label, handler in (("Rinomina…", self.ask_rename), ("Elimina", self.delete_selected),
                               ("Usa come predefinito", self.make_default), ("Esporta…", self.ask_export),
                               ("Importa…", self.ask_import)):
            button = QPushButton(label)
            button.clicked.connect(handler)
            row.addWidget(button)
        layout.addLayout(row)
        self.refresh()

    def refresh(self) -> None:
        self.list_widget.clear()
        for item in templates.list_templates(self.directory):
            text = item["name"] + ("  (predefinito)" if item["default"] else "") + ("  (non valido)" if item["valid"] == False else "")
            entry = QListWidgetItem(text)
            entry.setData(Qt.UserRole, item["name"])
            self.list_widget.addItem(entry)

    def selected_name(self) -> str | None:
        entry = self.list_widget.currentItem()
        return None if entry is None else entry.data(Qt.UserRole)

    def rename_selected(self, new_name: str) -> None:
        name = self.selected_name()
        if name is not None and new_name.strip() != "":
            templates.rename_template(name, new_name, self.directory)
            self.refresh()

    def delete_selected(self) -> None:
        name = self.selected_name()
        if name is not None:
            templates.delete_template(name, self.directory)
            self.refresh()

    def make_default(self) -> None:
        name = self.selected_name()
        if name is not None:
            templates.set_default_template(name, self.directory)
            self.refresh()

    def ask_rename(self) -> None:
        new_name, accepted = QInputDialog.getText(self, "Rinomina template", "Nuovo nome:", text=self.selected_name() or "")
        if accepted == True:
            self.rename_selected(new_name)

    def ask_export(self) -> None:
        name = self.selected_name()
        if name is None:
            return
        path, selected = QFileDialog.getSaveFileName(self, "Esporta template", name + templates.TEMPLATE_EXTENSION)
        if path != "":
            templates.export_template(name, path, self.directory)

    def ask_import(self) -> None:
        path, selected = QFileDialog.getOpenFileName(self, "Importa template", "", "Template (*%s)" % templates.TEMPLATE_EXTENSION)
        if path != "":
            try:
                templates.import_template(path, self.directory)
            except (OSError, ValueError, KeyError, TypeError):
                QMessageBox.warning(self, "Importa template", "Il file non è un template valido.")
            self.refresh()


class LauncherWindow(QWidget):
    """Punto di partenza: apri, nuovo, workspace recenti e template. Connetti (collaborazione) e Licenze non esistono."""
    open_requested = Signal(str)
    new_requested = Signal()
    browse_requested = Signal()
    template_requested = Signal(str)

    def __init__(self, directory: str | None = None):
        super().__init__()
        self.directory = directory
        self.setWindowTitle("ShowSuite Cue")
        layout = QHBoxLayout(self)
        left = QVBoxLayout()
        left.addWidget(QLabel("<b>ShowSuite Cue</b>"))
        self.open_button = QPushButton("Apri workspace…")
        self.open_button.clicked.connect(self.browse_requested.emit)
        self.new_button = QPushButton("Nuovo workspace")
        self.new_button.clicked.connect(self.new_requested.emit)
        self.connect_button = QPushButton("Connetti a workspace")
        self.connect_button.setEnabled(False)
        self.connect_button.setToolTip("Collaborazione non disponibile in ShowSuite")
        self.licenses_button = QPushButton("Licenze")
        self.licenses_button.setEnabled(False)
        self.licenses_button.setToolTip("ShowSuite non usa licenze")
        for button in (self.open_button, self.new_button, self.connect_button, self.licenses_button):
            left.addWidget(button)
        left.addStretch(1)
        layout.addLayout(left)
        self.tabs = QTabWidget()
        self.recent_list = QListWidget()
        self.recent_list.itemDoubleClicked.connect(lambda item: self.open_selected_recent())
        self.template_list = QListWidget()
        self.template_list.itemDoubleClicked.connect(lambda item: self.create_from_selected_template())
        template_page = QWidget()
        template_layout = QVBoxLayout(template_page)
        template_layout.addWidget(self.template_list)
        buttons = QHBoxLayout()
        self.from_template_button = QPushButton("Nuovo workspace dal template")
        self.from_template_button.clicked.connect(self.create_from_selected_template)
        self.manage_button = QPushButton("Gestisci…")
        self.manage_button.clicked.connect(self.manage_templates)
        buttons.addWidget(self.from_template_button)
        buttons.addWidget(self.manage_button)
        template_layout.addLayout(buttons)
        self.tabs.addTab(self.recent_list, "Workspace recenti")
        self.tabs.addTab(template_page, "Template")
        layout.addWidget(self.tabs, 1)
        self.resize(640, 360)
        self.refresh()

    def refresh(self) -> None:
        self.recent_list.clear()
        for path in templates.list_recent():
            entry = QListWidgetItem(os.path.basename(path))
            entry.setToolTip(path)
            entry.setData(Qt.UserRole, path)
            self.recent_list.addItem(entry)
        self.template_list.clear()
        for item in templates.list_templates(self.directory):
            if item["valid"] == False:
                continue
            entry = QListWidgetItem(item["name"] + ("  (predefinito)" if item["default"] else ""))
            entry.setData(Qt.UserRole, item["name"])
            self.template_list.addItem(entry)

    def open_selected_recent(self) -> None:
        entry = self.recent_list.currentItem()
        if entry is not None:
            self.open_requested.emit(entry.data(Qt.UserRole))

    def create_from_selected_template(self) -> None:
        entry = self.template_list.currentItem()
        if entry is not None:
            self.template_requested.emit(entry.data(Qt.UserRole))

    def manage_templates(self) -> None:
        dialog = TemplateManager(self.directory, self)
        dialog.exec()
        self.refresh()
