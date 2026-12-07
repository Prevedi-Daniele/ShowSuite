"""Editor del Warping di una regione (manuale QLab 5, "The Warping Tab").

Tipo (perspective / linear / bezier), suddivisioni orizzontali e verticali (1-32), punti di controllo trascinabili;
frecce = 1 px, Shift+frecce = 10 px, WASD = seleziona il punto vicino. "Size of Route" riporta la griglia all'identita'.
Non fatto: punti collegati tra regioni, Alt-trascina per spostare tutta la regione, trascinare i bordi."""
from __future__ import annotations

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget

from ..cue import warp as warp_module

POINT_RADIUS = 6.0
WASD_DIRECTIONS = {Qt.Key_W: (0, -1), Qt.Key_S: (0, 1), Qt.Key_A: (-1, 0), Qt.Key_D: (1, 0)}
ARROW_DIRECTIONS = {Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1), Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0)}


class WarpCanvas(QWidget):
    edited = Signal()

    def __init__(self, region: dict):
        super().__init__()
        self.region = region
        self.selected = 0
        self.dragging = False
        self.setMinimumSize(480, 300)
        self.setFocusPolicy(Qt.StrongFocus)

    def size_of_region(self) -> tuple:
        return int(self.region["bounds"][2]), int(self.region["bounds"][3])

    def scale(self) -> float:
        width, height = self.size_of_region()
        return min((self.width() - 40) / float(width), (self.height() - 40) / float(height))

    def to_screen(self, x: float, y: float) -> QPointF:
        return QPointF(20 + x * self.scale(), 20 + y * self.scale())

    def to_region(self, point: QPointF) -> tuple:
        return (point.x() - 20) / self.scale(), (point.y() - 20) / self.scale()

    def points(self) -> list:
        return self.region["warp"]["points"]

    def columns(self) -> int:
        warp = self.region["warp"]
        return warp_module.grid_shape(warp["type"], warp["splits"])[0]

    def nearest_point(self, screen_point: QPointF) -> int:
        best = -1
        best_distance = POINT_RADIUS * 2.0
        for index, point in enumerate(self.points()):
            screen = self.to_screen(point[0], point[1])
            distance = ((screen.x() - screen_point.x()) ** 2 + (screen.y() - screen_point.y()) ** 2) ** 0.5
            if distance < best_distance:
                best_distance = distance
                best = index
        return best

    def move_selected(self, delta_x: float, delta_y: float) -> None:
        points = self.points()
        if 0 <= self.selected < len(points):
            points[self.selected] = [points[self.selected][0] + delta_x, points[self.selected][1] + delta_y]
            self.edited.emit()
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#303030"))
        width, height = self.size_of_region()
        painter.setPen(QPen(QColor("#707070"), 1, Qt.DashLine))
        painter.drawRect(20, 20, int(width * self.scale()), int(height * self.scale()))
        columns = self.columns()
        points = self.points()
        painter.setPen(QPen(QColor("#4a90e2"), 1))
        for index, point in enumerate(points):
            screen = self.to_screen(point[0], point[1])
            if (index % columns) + 1 < columns:
                other = self.to_screen(points[index + 1][0], points[index + 1][1])
                painter.drawLine(screen, other)
            if index + columns < len(points):
                other = self.to_screen(points[index + columns][0], points[index + columns][1])
                painter.drawLine(screen, other)
        for index, point in enumerate(points):
            screen = self.to_screen(point[0], point[1])
            painter.setBrush(QColor("#f5a623") if index == self.selected else QColor("#ffffff"))
            painter.setPen(QPen(QColor("#000000"), 1))
            painter.drawEllipse(screen, POINT_RADIUS, POINT_RADIUS)

    def mousePressEvent(self, event) -> None:
        self.setFocus()
        index = self.nearest_point(event.position())
        if index >= 0:
            self.selected = index
            self.dragging = True
            self.update()

    def mouseMoveEvent(self, event) -> None:
        if self.dragging == True:
            x, y = self.to_region(event.position())
            self.points()[self.selected] = [x, y]
            self.edited.emit()
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        self.dragging = False

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key in ARROW_DIRECTIONS:
            step = 10 if event.modifiers() & Qt.ShiftModifier else 1
            self.move_selected(ARROW_DIRECTIONS[key][0] * step, ARROW_DIRECTIONS[key][1] * step)
        elif key in WASD_DIRECTIONS:
            columns = self.columns()
            column = self.selected % columns + WASD_DIRECTIONS[key][0]
            row = self.selected // columns + WASD_DIRECTIONS[key][1]
            if 0 <= column < columns and 0 <= row < len(self.points()) // columns:
                self.selected = row * columns + column
                self.update()
        else:
            super().keyPressEvent(event)


class WarpEditor(QWidget):
    changed = Signal()

    def __init__(self, region: dict):
        super().__init__()
        self.setWindowTitle("Warping - %s" % region.get("name", ""))
        self.region = region
        if warp_module.is_valid(region.get("warp", {})) == False:
            region["warp"] = warp_module.new_warp("perspective", [1, 1], int(region["bounds"][2]), int(region["bounds"][3]))
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        self.type_box = QComboBox()
        for warp_type in warp_module.WARP_TYPES:
            self.type_box.addItem(warp_type, warp_type)
        self.type_box.setCurrentIndex(self.type_box.findData(region["warp"]["type"]))
        self.columns_spin = QSpinBox()
        self.rows_spin = QSpinBox()
        for spin in (self.columns_spin, self.rows_spin):
            spin.setRange(1, warp_module.MAXIMUM_SPLITS)
        self.columns_spin.setValue(int(region["warp"]["splits"][0]))
        self.rows_spin.setValue(int(region["warp"]["splits"][1]))
        self.reset_button = QPushButton("Size of Route (reset)")
        for widget in (QLabel("Tipo"), self.type_box, QLabel("Colonne"), self.columns_spin, QLabel("Righe"),
                       self.rows_spin, self.reset_button):
            top.addWidget(widget)
        top.addStretch(1)
        root.addLayout(top)
        self.canvas = WarpCanvas(region)
        self.canvas.edited.connect(self._touched)
        root.addWidget(self.canvas, 1)
        self.type_box.activated.connect(self._type_chosen)
        self.columns_spin.editingFinished.connect(self._splits_changed)
        self.rows_spin.editingFinished.connect(self._splits_changed)
        self.reset_button.clicked.connect(self.reset)

    def _touched(self) -> None:
        self.changed.emit()

    def _size(self) -> tuple:
        return int(self.region["bounds"][2]), int(self.region["bounds"][3])

    def _type_chosen(self, index: int) -> None:
        width, height = self._size()
        self.region["warp"] = warp_module.change_type(self.region["warp"], self.type_box.itemData(index), width, height)
        self.canvas.selected = 0
        self.canvas.update()
        self.changed.emit()

    def _splits_changed(self) -> None:
        width, height = self._size()
        new_splits = [int(self.columns_spin.value()), int(self.rows_spin.value())]
        if new_splits == self.region["warp"]["splits"]:
            return
        self.region["warp"] = warp_module.change_splits(self.region["warp"], new_splits, width, height)
        self.canvas.selected = 0
        self.canvas.update()
        self.changed.emit()

    def reset(self) -> None:
        width, height = self._size()
        warp = self.region["warp"]
        self.region["warp"] = warp_module.new_warp(warp["type"], warp["splits"], width, height)
        self.canvas.update()
        self.changed.emit()
