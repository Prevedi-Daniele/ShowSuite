"""Forma d'onda con marker trascinabili di inizio, fine e slice (cue Audio e Video con audio)."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

GRAB_PIXELS = 6


class WaveformView(QWidget):
    start_changed = Signal(float)
    end_changed = Signal(float)
    slice_moved = Signal(int, float)
    slice_added = Signal(float)
    slice_removed = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(90)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.peaks = None
        self.duration = 0.0
        self.start_time = 0.0
        self.end_time = 0.0
        self.slice_times: list = []
        self._dragging = None

    def set_audio(self, peaks, duration: float) -> None:
        self.peaks = peaks
        self.duration = float(duration)
        self.update()

    def set_markers(self, start_time: float, end_time: float, slice_times: list) -> None:
        self.start_time = float(start_time)
        self.end_time = float(end_time)
        self.slice_times = list(slice_times)
        self.update()

    def _x_of(self, seconds: float) -> float:
        return 0.0 if self.duration <= 0 else seconds / self.duration * self.width()

    def _time_of(self, x: float) -> float:
        if self.duration <= 0 or self.width() <= 0:
            return 0.0
        return max(0.0, min(self.duration, x / self.width() * self.duration))

    def _marker_at(self, x: float):
        """('start', 0), ('end', 0), ('slice', indice) o None: il marker piu' vicino entro GRAB_PIXELS."""
        candidates = [("start", 0, self._x_of(self.start_time)), ("end", 0, self._x_of(self.end_time))]
        for index, time_value in enumerate(self.slice_times):
            candidates.append(("slice", index, self._x_of(time_value)))
        best = None
        for kind, index, position in candidates:
            distance = abs(position - x)
            if distance <= GRAB_PIXELS and (best is None or distance < best[0]):
                best = (distance, kind, index)
        return None if best is None else (best[1], best[2])

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#1d1f23"))
        middle = self.height() / 2.0
        if self.peaks is None or self.duration <= 0:
            painter.setPen(QColor("#777"))
            painter.drawText(self.rect(), Qt.AlignCenter, "Forma d'onda non disponibile")
            return
        painter.fillRect(QRectF(self._x_of(self.start_time), 0, max(0.0, self._x_of(self.end_time) - self._x_of(self.start_time)),
                                self.height()), QColor(40, 70, 110, 90))
        painter.setPen(QPen(QColor("#58a6d6"), 1))
        count = len(self.peaks)
        for index in range(count):
            x = (index + 0.5) / count * self.width()
            low = float(self.peaks[index, 0])
            high = float(self.peaks[index, 1])
            painter.drawLine(QPointF(x, middle - high * middle * 0.95), QPointF(x, middle - low * middle * 0.95))
        painter.setPen(QPen(QColor("#4cd964"), 2))
        painter.drawLine(QPointF(self._x_of(self.start_time), 0), QPointF(self._x_of(self.start_time), self.height()))
        painter.setPen(QPen(QColor("#ff453a"), 2))
        painter.drawLine(QPointF(self._x_of(self.end_time), 0), QPointF(self._x_of(self.end_time), self.height()))
        painter.setPen(QPen(QColor("#ffd60a"), 1))
        for time_value in self.slice_times:
            painter.drawLine(QPointF(self._x_of(time_value), 0), QPointF(self._x_of(time_value), self.height()))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.RightButton:
            found = self._marker_at(event.position().x())
            if found is not None and found[0] == "slice":
                self.slice_removed.emit(found[1])
            return
        self._dragging = self._marker_at(event.position().x())

    def mouseMoveEvent(self, event) -> None:
        if self._dragging is None:
            return
        kind, index = self._dragging
        seconds = self._time_of(event.position().x())
        if kind == "start":
            seconds = min(seconds, self.end_time) if self.end_time > 0 else seconds
            self.start_time = seconds
            self.start_changed.emit(seconds)
        elif kind == "end":
            seconds = max(seconds, self.start_time)
            self.end_time = seconds
            self.end_changed.emit(seconds)
        else:
            self.slice_times[index] = seconds
            self.slice_moved.emit(index, seconds)
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        self._dragging = None

    def mouseDoubleClickEvent(self, event) -> None:
        if self.duration > 0 and self._marker_at(event.position().x()) is None:
            self.slice_added.emit(self._time_of(event.position().x()))
