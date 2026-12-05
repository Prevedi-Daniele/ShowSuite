"""Monitor Windows (manuale 3.5): uscita video, ingresso video, audition e mappa audio.

Tutte hanno la casella "float" (finestra sempre in primo piano) e il pulsante "clone" (una copia della finestra).
Le immagini vengono richieste a funzioni passate dal chiamante, così le finestre non dipendono dal compositore."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from .cue_audiomap_editor import MapCanvas

REFRESH_MILLISECONDS = 100


class FrameView(QLabel):
    """Mostra un'immagine numpy RGBA mantenendo le proporzioni."""

    def __init__(self):
        super().__init__("Nessun segnale")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(240, 135)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet("background: #101214; color: #8b90a0;")
        self.frame = None
        self.shown_size = None

    def set_frame(self, frame) -> None:
        self.frame = frame
        if frame is None:
            self.shown_size = None
            self.setPixmap(QPixmap())
            self.setText("Nessun segnale")
            return
        height, width = frame.shape[0], frame.shape[1]
        self.shown_size = (width, height)
        contiguous = frame if frame.flags["C_CONTIGUOUS"] else frame.copy()
        image = QImage(contiguous.data, width, height, width * 4, QImage.Format_RGBA8888).copy()
        self.setText("")
        self.setPixmap(QPixmap.fromImage(image).scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.frame is not None:
            self.set_frame(self.frame)


class MonitorWindow(QWidget):
    """Base: barra con float e clone, corpo, aggiornamento periodico finché la finestra è visibile."""
    cloned = Signal(object)

    def __init__(self, title: str):
        super().__init__()
        self.setWindowTitle(title)
        self.resize(480, 320)
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.float_box = QCheckBox("float")
        self.float_box.toggled.connect(self.set_floating)
        self.clone_button = QPushButton("clone")
        self.clone_button.clicked.connect(self.clone)
        self.caption = QLabel(title)
        bar.addWidget(self.caption, 1)
        bar.addWidget(self.float_box)
        bar.addWidget(self.clone_button)
        layout.addLayout(bar)
        self.body = QVBoxLayout()
        layout.addLayout(self.body, 1)
        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH_MILLISECONDS)
        self.timer.timeout.connect(self.refresh)

    def set_floating(self, floating: bool) -> None:
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, floating)
        if was_visible == True:
            self.show()

    def make_copy(self) -> "MonitorWindow":
        raise NotImplementedError

    def clone(self) -> "MonitorWindow":
        copy = self.make_copy()
        copy.float_box.setChecked(self.float_box.isChecked())
        copy.show()
        self.cloned.emit(copy)
        return copy

    def refresh(self) -> None:
        pass

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh()
        self.timer.start()

    def hideEvent(self, event) -> None:
        self.timer.stop()
        super().hideEvent(event)


class VideoOutputMonitor(MonitorWindow):
    """Copia dal vivo di ciò che va a uno stage. `frame_source(stage)` ritorna un'immagine RGBA o None."""

    def __init__(self, frame_source, stage_number: int = 1, kind: str = "Uscita video"):
        super().__init__("%s - Stage %d" % (kind, stage_number))
        self.frame_source = frame_source
        self.stage_number = stage_number
        self.kind = kind
        self.view = FrameView()
        self.body.addWidget(self.view)

    def refresh(self) -> None:
        self.view.set_frame(self.frame_source(self.stage_number))

    def make_copy(self) -> "VideoOutputMonitor":
        return VideoOutputMonitor(self.frame_source, self.stage_number, self.kind)


class VideoInputMonitor(VideoOutputMonitor):
    """Segnale di una patch di ingresso video: serve a controllare dispositivo e inquadratura prima di un Camera cue."""

    def __init__(self, frame_source, patch_number: int = 1):
        super().__init__(frame_source, patch_number, "Ingresso video")
        self.setWindowTitle("Ingresso video - Patch %d" % patch_number)

    def make_copy(self) -> "VideoInputMonitor":
        return VideoInputMonitor(self.frame_source, self.stage_number)


class MapMonitor(MonitorWindow):
    """Stato dal vivo di una mappa audio: marks, filtri, oggetti della mappa e oggetti dei cue in riproduzione."""

    def __init__(self, workspace, runtime, map_reference: str = ""):
        super().__init__("Mappa audio")
        self.workspace = workspace
        self.runtime = runtime
        self.map_reference = map_reference
        self.canvas = MapCanvas()
        self.canvas.mousePressEvent = lambda event: None
        self.canvas.mouseMoveEvent = lambda event: None
        self.canvas.mouseReleaseEvent = lambda event: None
        self.canvas.paintEvent = self._paint
        self.body.addWidget(self.canvas)
        self.live_objects: list = []

    def current_map(self):
        from ..cue.audiomap import find_map
        return find_map(self.workspace.patches.get("audio_map", []), self.map_reference)

    def collect_live_objects(self) -> list:
        found = []
        audio_map = self.current_map()
        if audio_map is None:
            return found
        for cue in self.runtime.active_cues():
            if self.runtime.get_param(cue, "audio_map", "") != audio_map["unique_id"] and \
                    self.runtime.get_param(cue, "audio_map", "") != audio_map["name"]:
                continue
            for entry in self.runtime.get_param(cue, "objects", []):
                x, y = float(entry.get("x", 0.0)), float(entry.get("y", 0.0))
                found.append({"name": str(entry.get("name", "")), "x": x, "y": y, "cue": cue.display_name()})
        return found

    def refresh(self) -> None:
        self.canvas.audio_map = self.current_map()
        self.live_objects = self.collect_live_objects()
        self.canvas.update()

    def _paint(self, event) -> None:
        MapCanvas.paintEvent(self.canvas, event)
        if self.canvas.audio_map is None:
            return
        painter = QPainter(self.canvas)
        painter.setRenderHint(QPainter.Antialiasing)
        for item in self.live_objects:
            center = self.canvas.to_screen(item["x"], item["y"])
            painter.setBrush(QColor("#2fd0d0"))
            painter.setPen(QPen(QColor("#000000"), 2))
            painter.drawEllipse(center, 7, 7)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(center.x() + 10, center.y() + 4, "%s (%s)" % (item["name"], item["cue"]))

    def make_copy(self) -> "MapMonitor":
        return MapMonitor(self.workspace, self.runtime, self.map_reference)
