"""Scelta e trascinamento dei file multimediali: selettore del file target, estensioni riconosciute, albero che accetta i drop."""
from __future__ import annotations

import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QPushButton, QTreeWidget, QWidget

from ..cue.model import TYPE_AUDIO, TYPE_MIDI_FILE, TYPE_VIDEO, Cue

AUDIO_EXTENSIONS = (".wav", ".aif", ".aiff", ".flac", ".ogg", ".oga", ".mp3", ".m4a", ".aac", ".wma", ".opus")
VIDEO_EXTENSIONS = (".mov", ".mp4", ".m4v", ".avi", ".mkv", ".webm", ".mpg", ".mpeg", ".wmv",
                    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff")
MIDI_EXTENSIONS = (".mid", ".midi")
FILTERS = {TYPE_AUDIO: "Audio (%s)" % " ".join("*" + item for item in AUDIO_EXTENSIONS),
           TYPE_VIDEO: "Video e immagini (%s)" % " ".join("*" + item for item in VIDEO_EXTENSIONS),
           TYPE_MIDI_FILE: "File MIDI (%s)" % " ".join("*" + item for item in MIDI_EXTENSIONS)}


def cue_type_for_path(path: str) -> str | None:
    """Tipo di cue adatto a un file, scelto dall'estensione (None se non riconosciuta)."""
    extension = os.path.splitext(path)[1].lower()
    if extension in AUDIO_EXTENSIONS:
        return TYPE_AUDIO
    if extension in VIDEO_EXTENSIONS:
        return TYPE_VIDEO
    if extension in MIDI_EXTENSIONS:
        return TYPE_MIDI_FILE
    return None


def expand_paths(paths: list) -> list:
    """Espande le cartelle (un livello, ordine alfabetico) e scarta i file di tipo sconosciuto."""
    result = []
    for path in paths:
        if os.path.isdir(path):
            for name in sorted(os.listdir(path), key=str.lower):
                full = os.path.join(path, name)
                if os.path.isfile(full) and cue_type_for_path(full) is not None:
                    result.append(full)
        elif os.path.isfile(path) and cue_type_for_path(path) is not None:
            result.append(path)
    return result


def choose_file(parent, cue: Cue) -> str:
    """Finestra di scelta del file per il tipo del cue; ritorna il percorso o stringa vuota."""
    start = os.path.dirname(cue.params.get("file_target", "")) if cue.params.get("file_target", "") != "" else ""
    path, selected = QFileDialog.getOpenFileName(parent, "Scegli il file", start,
                                                 FILTERS.get(cue.cue_type, "Tutti i file (*)") + ";;Tutti i file (*)")
    return path


class FileTargetBar(QWidget):
    """Riga con il file target del cue, pulsante Scegli e proprieta' lette dal file."""
    chosen = Signal(str)

    def __init__(self):
        super().__init__()
        self.cue: Cue | None = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel("(nessun file)")
        self.label.setWordWrap(True)
        self.button = QPushButton("Scegli file…")
        self.button.clicked.connect(self.pick)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.button)

    def load(self, cue: Cue | None, info: dict | None = None) -> None:
        self.cue = cue
        self.setVisible(cue is not None and cue.has_file_target())
        if cue is None:
            return
        path = cue.params.get("file_target", "")
        text = os.path.basename(path) if path != "" else "(nessun file)"
        if info is not None:
            parts = ["%.2f s" % info["duration"]]
            if info.get("channels", 0) > 0:
                parts.append("%d can." % info["channels"])
            if info.get("sample_rate", 0) > 0:
                parts.append("%d Hz" % info["sample_rate"])
            text = text + "  (" + ", ".join(parts) + ")"
        self.label.setText(text)
        self.label.setToolTip(path)

    def pick(self) -> None:
        if self.cue is None:
            return
        path = choose_file(self, self.cue)
        if path != "":
            self.chosen.emit(path)


class CueTree(QTreeWidget):
    """Albero dei cue: oltre al riordino interno accetta file e cartelle trascinati dal file manager."""
    files_dropped = Signal(list, object)

    @staticmethod
    def _paths(mime) -> list:
        return [url.toLocalFile() for url in mime.urls() if url.isLocalFile()] if mime.hasUrls() else []

    def dragEnterEvent(self, event) -> None:
        if len(self._paths(event.mimeData())) > 0:
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if len(self._paths(event.mimeData())) > 0:
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        paths = self._paths(event.mimeData())
        if len(paths) > 0:
            self.files_dropped.emit(paths, self.itemAt(event.position().toPoint()))
            event.acceptProposedAction()
            return
        super().dropEvent(event)
