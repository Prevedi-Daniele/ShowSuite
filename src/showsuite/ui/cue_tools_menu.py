"""Menu Strumenti della CueWindow (manuale QLab 5, 3.1 The Tools Menu)."""
from __future__ import annotations

import os

from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QBrush, QColor, QDesktopServices, QKeySequence
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from ..cue import workflow
from ..cue.model import GROUP_START_FIRST, GROUP_TIMELINE, TYPE_AUDIO, TYPE_FADE, TYPE_VIDEO
from ..cue.timeutil import parse_time

RELATED_BRUSH = QBrush(QColor(120, 120, 120, 90))


class ToolsMenu:
    def __init__(self, window):
        self.window = window
        self.recorder = None
        self.related_ids: list[str] = []
        menu = window.menuBar().addMenu("Strumenti")
        self.menu = menu
        menu.addAction("Carica a tempo…", self.load_to_time, QKeySequence("Ctrl+T"))
        menu.addAction("Elimina numeri dei cue selezionati", self.delete_numbers)
        menu.addAction("Vai ai target dei cue selezionati", self.jump_to_targets, QKeySequence("Ctrl+Alt+J"))
        self.record_action = menu.addAction("Registra sequenza di cue…", self.toggle_recording)
        menu.addSeparator()
        self.audition_action = self._checkable("Always audition", "always_audition", False)
        self.live_fade_action = self._checkable("Live fade preview", "live_fade_preview", True)
        self.highlight_action = self._checkable("Evidenzia cue correlati", "highlight_related", False)
        self.highlight_action.toggled.connect(lambda checked: self.update_related())
        menu.addSeparator()
        menu.addAction("Mescola l'ordine del gruppo (Playlist)", self.shuffle_group)
        menu.addAction("Apri file target nell'applicazione predefinita", self.open_target_file)
        menu.addAction("Mostra file target nella cartella", self.reveal_target_file)
        menu.addAction("Cerca file target mancanti…", self.search_missing_files)
        menu.addSeparator()
        menu.addAction("Incolla livelli audio", self.paste_levels)
        menu.addAction("Incolla forma del fade", self.paste_fade_shape)
        menu.addAction("Imposta livelli audio dal target", self.set_levels_from_target, QKeySequence("Ctrl+Shift+T"))
        menu.addAction("Annulla azione del Fade (Revert)", self.revert_fade, QKeySequence("Ctrl+Shift+R"))
        window.tree.itemSelectionChanged.connect(self.update_related)

    def _checkable(self, title: str, key: str, default: bool) -> QAction:
        action = self.menu.addAction(title)
        action.setCheckable(True)
        action.setChecked(self.window.workspace.settings.get(key, default) == True)
        action.toggled.connect(lambda checked, chosen=key: self._store(chosen, checked))
        return action

    def _store(self, key: str, value: bool) -> None:
        self.window.workspace.settings[key] = value == True
        self.window.workspace.modified = True

    def say(self, text: str) -> None:
        self.window.status_label.setText(text)

    def one_selected(self):
        cues = self.window.selected_cues()
        return cues[0] if len(cues) == 1 else None

    # --- tempi, numeri, salti ---
    def load_to_time(self) -> None:
        cue = self.one_selected() or self.window.runtime.playhead()
        if cue is None:
            return
        text, accepted = QInputDialog.getText(self.window, "Carica a tempo", "Tempo (negativo = dalla fine):", text="0")
        if accepted == False:
            return
        negative = text.strip().startswith("-")
        try:
            seconds = parse_time(text.strip().lstrip("-"))
        except ValueError:
            self.say("Tempo non valido")
            return
        self.window.runtime.load_cue(cue, -seconds if negative == True else seconds)
        self.say("Cue caricato a " + text.strip())

    def delete_numbers(self) -> None:
        cues = self.window.selected_cues()
        if len(cues) > 0:
            self.window._mutate()
            self.window.workspace.delete_numbers(cues)
            self.window.refresh_tree()

    def jump_to_targets(self) -> None:
        targets = workflow.jump_targets(self.window.workspace, self.window.selected_cues())
        if len(targets) == 0:
            self.say("Nessun target")
            return
        self.window.select_cue_by_id(targets[0].unique_id)
        for target in targets[1:]:
            item = self.window._items.get(target.unique_id)
            if item is not None:
                item.setSelected(True)

    # --- registrazione sequenza ---
    def toggle_recording(self) -> None:
        window = self.window
        if self.recorder is not None and self.recorder.recording == True:
            group = self.recorder.stop(after=self.one_selected())
            self.record_action.setText("Registra sequenza di cue…")
            if group is not None:
                window._mutate()
                window.refresh_tree()
                self.say("Sequenza registrata: %d cue Start" % len(group.children))
            else:
                self.say("Nessun cue avviato durante la registrazione")
            return
        choice, accepted = QInputDialog.getItem(window, "Registra sequenza", "Tipo di gruppo:",
                                                ["Timeline", "Start First"], 0, False)
        if accepted == False:
            return
        self.recorder = workflow.SequenceRecorder(window.runtime)
        self.recorder.start(GROUP_TIMELINE if choice == "Timeline" else GROUP_START_FIRST)
        self.record_action.setText("Ferma registrazione")
        self.say("Registrazione in corso: avvia i cue, poi Ferma registrazione")

    # --- cue correlati ---
    def update_related(self) -> None:
        window = self.window
        for identifier in self.related_ids:
            item = window._items.get(identifier)
            if item is not None:
                for column in range(window.tree.columnCount()):
                    item.setBackground(column, QBrush())
        self.related_ids = []
        if self.highlight_action.isChecked() == False:
            return
        for cue in workflow.related_cues(window.workspace, self.one_selected()):
            item = window._items.get(cue.unique_id)
            if item is not None:
                for column in range(window.tree.columnCount()):
                    item.setBackground(column, RELATED_BRUSH)
                self.related_ids.append(cue.unique_id)

    # --- gruppi e file ---
    def shuffle_group(self) -> None:
        cue = self.one_selected()
        if cue is not None and workflow.shuffle_group(cue, self.window.runtime.random) == True:
            self.window._mutate()
            self.window.refresh_tree()
        else:
            self.say("Seleziona un Group in modalità Playlist")

    def _target_path(self) -> str:
        cue = self.one_selected()
        if cue is None or cue.cue_type not in (TYPE_AUDIO, TYPE_VIDEO):
            return ""
        return cue.params.get("file_target", "")

    def open_target_file(self) -> None:
        path = self._target_path()
        if path == "" or os.path.exists(path) == False:
            self.say("File target non disponibile")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def reveal_target_file(self) -> None:
        path = self._target_path()
        if path == "" or os.path.isdir(os.path.dirname(path)) == False:
            self.say("File target non disponibile")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def search_missing_files(self, folder: str | None = None) -> None:
        window = self.window
        missing = workflow.missing_file_cues(window.runtime)
        if len(missing) == 0:
            self.say("Nessun file target mancante")
            return
        if folder is None:
            folder = QFileDialog.getExistingDirectory(window, "Cartella in cui cercare i file mancanti")
        if folder == "":
            return
        found = workflow.search_missing_files(missing, folder)
        unique = {identifier: paths[0] for identifier, paths in found.items() if len(paths) == 1}
        if len(unique) > 0:
            window._mutate()
            for cue in missing:
                if cue.unique_id in unique:
                    workflow.relink(cue, unique[cue.unique_id])
            window.refresh_tree()
        ambiguous = len(found) - len(unique)
        self.say("Ricollegati %d su %d file mancanti%s" % (len(unique), len(missing),
                 ("; %d ambigui da correggere a mano" % ambiguous) if ambiguous > 0 else ""))

    # --- livelli e fade ---
    def paste_levels(self) -> None:
        snapshot = getattr(self.window, "property_clipboard", None)
        if snapshot is None:
            self.say("Copia prima un cue (Copia proprietà)")
            return
        self.window._mutate()
        changed = sum(1 for cue in self.window.selected_cues()
                      if workflow.paste_levels(snapshot["params"].get("levels", {}), cue))
        self.window.refresh_tree()
        self.say("Livelli incollati su %d cue" % changed)

    def paste_fade_shape(self) -> None:
        snapshot = getattr(self.window, "property_clipboard", None)
        if snapshot is None:
            self.say("Copia prima un cue (Copia proprietà)")
            return
        shape = snapshot["params"].get("integrated_fade") if snapshot["cue_type"] == TYPE_AUDIO else snapshot["params"].get("curve")
        self.window._mutate()
        changed = sum(1 for cue in self.window.selected_cues() if workflow.paste_fade_shape(shape, cue))
        self.window.refresh_tree()
        self.say("Forma del fade incollata su %d cue" % changed)

    def set_levels_from_target(self) -> None:
        self.window._mutate()
        changed = sum(1 for cue in self.window.selected_cues()
                      if workflow.set_levels_from_target(self.window.workspace, cue))
        self.window.refresh_tree()
        self.say("Livelli copiati dal target su %d Fade" % changed)

    def revert_fade(self) -> None:
        cue = self.one_selected()
        if cue is None or cue.cue_type != TYPE_FADE:
            self.say("Seleziona un Fade cue")
            return
        self.window.runtime.revert_fade(cue)
        self.say("Azione del Fade annullata")
