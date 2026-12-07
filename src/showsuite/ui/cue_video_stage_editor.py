"""Video Stage Editor (manuale QLab 5, 6.5): stage, regioni e route.

In alto gli attributi dello stage (nome, dimensioni, layer, keep rendering, maschera); sotto il canvas con le regioni
(si trascinano per spostarle, dai bordi per ridimensionarle; i bordi dello stage, il centro e gli altri bordi attirano,
tenendo Ctrl l'aggancio è disattivato) e i parametri della regione scelta: dimensioni, posizione, edge blend e gamma,
route di uscita. Il pulsante Warping apre l'editor a griglia (ui/cue_warp_editor.py)."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from ..cue.model import Workspace
from .cue_warp_editor import WarpEditor

REGION_COLORS = ["#2f5fd0", "#d0602f", "#2fa05f", "#a02fa0", "#c0a02f", "#2fa0a0", "#a02f4f", "#6f6f6f"]
SNAP_DISTANCE = 8.0
EDGE_NAMES = ("left", "right", "top", "bottom")
MAXIMUM_STAGE_SIZE = 16384


def region_letter(index: int) -> str:
    return chr(ord("A") + index % 26)


def snap_value(value: float, candidates: list, distance: float) -> float:
    """Porta `value` sul candidato più vicino se è entro `distance`, altrimenti lo lascia com'è."""
    best = value
    best_distance = distance
    for candidate in candidates:
        if abs(candidate - value) <= best_distance:
            best = candidate
            best_distance = abs(candidate - value)
    return best


def clamp_bounds(bounds: list, stage_width: int, stage_height: int) -> list:
    """Le regioni non possono uscire dallo stage (manuale 6.5)."""
    x, y, width, height = bounds
    width = max(1, min(int(width), stage_width))
    height = max(1, min(int(height), stage_height))
    x = max(0, min(int(x), stage_width - width))
    y = max(0, min(int(y), stage_height - height))
    return [x, y, width, height]


def new_region(stage: dict, name: str) -> dict:
    return {"name": name, "bounds": [0, 0, int(stage["width"]), int(stage["height"])],
            "edge_blend": {"gamma": 1.0}}


class StageCanvas(QWidget):
    selection_changed = Signal()
    edited = Signal()

    def __init__(self):
        super().__init__()
        self.stage: dict | None = None
        self.selected = -1
        self.drag_mode = ""
        self.drag_origin = QPointF()
        self.drag_bounds: list = []
        self.draw_mode = False
        self.setMinimumSize(420, 260)
        self.setMouseTracking(True)

    # --- coordinate ---
    def scale(self) -> float:
        if self.stage is None:
            return 1.0
        return min((self.width() - 20) / float(self.stage["width"]), (self.height() - 20) / float(self.stage["height"]))

    def origin(self) -> QPointF:
        scale = self.scale()
        return QPointF((self.width() - self.stage["width"] * scale) / 2.0, (self.height() - self.stage["height"] * scale) / 2.0)

    def to_screen(self, x: float, y: float) -> QPointF:
        origin = self.origin()
        return QPointF(origin.x() + x * self.scale(), origin.y() + y * self.scale())

    def to_stage(self, point: QPointF) -> tuple:
        origin = self.origin()
        return (point.x() - origin.x()) / self.scale(), (point.y() - origin.y()) / self.scale()

    def region_rect(self, region: dict) -> QRectF:
        x, y, width, height = region["bounds"]
        return QRectF(self.to_screen(x, y), self.to_screen(x + width, y + height))

    # --- disegno ---
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#303030"))
        if self.stage is None:
            return
        full = QRectF(self.to_screen(0, 0), self.to_screen(self.stage["width"], self.stage["height"]))
        painter.fillRect(full, QColor("#f4f4f4"))
        painter.setPen(QPen(QColor("#202020"), 1))
        for fraction in (0.25, 0.5, 0.75):
            painter.drawLine(QPointF(full.left() + full.width() * fraction, full.top()),
                             QPointF(full.left() + full.width() * fraction, full.bottom()))
            painter.drawLine(QPointF(full.left(), full.top() + full.height() * fraction),
                             QPointF(full.right(), full.top() + full.height() * fraction))
        painter.drawRect(full)
        for index, region in enumerate(self.stage.get("regions", [])):
            color = QColor(REGION_COLORS[index % len(REGION_COLORS)])
            rect = self.region_rect(region)
            fill = QColor(color)
            fill.setAlpha(110)
            painter.fillRect(rect, fill)
            painter.setPen(QPen(color, 3 if index == self.selected else 1.5))
            painter.drawRect(rect)
            painter.setPen(QColor("#000000"))
            painter.drawText(rect.adjusted(4, 2, -4, -2), Qt.AlignTop | Qt.AlignLeft,
                             "%s  %s" % (region_letter(index), region.get("name", "")))

    # --- mouse ---
    def region_at(self, point: QPointF) -> int:
        regions = self.stage.get("regions", []) if self.stage is not None else []
        for index in range(len(regions) - 1, -1, -1):
            if self.region_rect(regions[index]).adjusted(-4, -4, 4, 4).contains(point):
                return index
        return -1

    def edges_at(self, rect: QRectF, point: QPointF) -> str:
        margin = 7.0
        mode = ""
        if abs(point.x() - rect.left()) <= margin:
            mode = mode + "l"
        elif abs(point.x() - rect.right()) <= margin:
            mode = mode + "r"
        if abs(point.y() - rect.top()) <= margin:
            mode = mode + "t"
        elif abs(point.y() - rect.bottom()) <= margin:
            mode = mode + "b"
        return mode

    def mousePressEvent(self, event) -> None:
        if self.stage is None or event.button() != Qt.LeftButton:
            return
        point = event.position()
        if self.draw_mode == True:
            x, y = self.to_stage(point)
            regions = self.stage.setdefault("regions", [])
            region = new_region(self.stage, "Regione %d" % (len(regions) + 1))
            region["bounds"] = clamp_bounds([x, y, 1, 1], int(self.stage["width"]), int(self.stage["height"]))
            regions.append(region)
            self.selected = len(regions) - 1
            self.drag_mode = "draw"
            self.drag_origin = point
            self.drag_bounds = list(region["bounds"])
            self.selection_changed.emit()
            return
        index = self.region_at(point)
        self.selected = index
        if index >= 0:
            region = self.stage["regions"][index]
            rect = self.region_rect(region)
            edges = self.edges_at(rect, point)
            self.drag_mode = edges if edges != "" else "move"
            self.drag_origin = point
            self.drag_bounds = list(region["bounds"])
        self.selection_changed.emit()
        self.update()

    def _snap_candidates(self, axis: int, skip: int) -> list:
        stage_size = int(self.stage["width"] if axis == 0 else self.stage["height"])
        candidates = [0, stage_size / 2.0, stage_size]
        for index, region in enumerate(self.stage.get("regions", [])):
            if index == skip:
                continue
            x, y, width, height = region["bounds"]
            if axis == 0:
                candidates.extend([x, x + width])
            else:
                candidates.extend([y, y + height])
        return candidates

    def mouseMoveEvent(self, event) -> None:
        if self.stage is None:
            return
        if self.drag_mode == "" or self.selected < 0:
            return
        region = self.stage["regions"][self.selected]
        stage_width, stage_height = int(self.stage["width"]), int(self.stage["height"])
        delta_x = (event.position().x() - self.drag_origin.x()) / self.scale()
        delta_y = (event.position().y() - self.drag_origin.y()) / self.scale()
        x, y, width, height = self.drag_bounds
        snapping = (event.modifiers() & Qt.ControlModifier) == 0
        distance = SNAP_DISTANCE / self.scale()
        left, top, right, bottom = float(x), float(y), float(x + width), float(y + height)
        if self.drag_mode == "move":
            left, top = x + delta_x, y + delta_y
            if snapping == True:
                snapped_left = snap_value(left, self._snap_candidates(0, self.selected), distance)
                snapped_right = snap_value(left + width, self._snap_candidates(0, self.selected), distance)
                left = snapped_left if abs(snapped_left - left) <= abs(snapped_right - (left + width)) else snapped_right - width
                snapped_top = snap_value(top, self._snap_candidates(1, self.selected), distance)
                snapped_bottom = snap_value(top + height, self._snap_candidates(1, self.selected), distance)
                top = snapped_top if abs(snapped_top - top) <= abs(snapped_bottom - (top + height)) else snapped_bottom - height
            right, bottom = left + width, top + height
        elif self.drag_mode == "draw":
            right, bottom = x + max(1.0, delta_x), y + max(1.0, delta_y)
        else:
            if "l" in self.drag_mode:
                left = left + delta_x
            if "r" in self.drag_mode:
                right = right + delta_x
            if "t" in self.drag_mode:
                top = top + delta_y
            if "b" in self.drag_mode:
                bottom = bottom + delta_y
            if snapping == True:
                if "l" in self.drag_mode:
                    left = snap_value(left, self._snap_candidates(0, self.selected), distance)
                if "r" in self.drag_mode:
                    right = snap_value(right, self._snap_candidates(0, self.selected), distance)
                if "t" in self.drag_mode:
                    top = snap_value(top, self._snap_candidates(1, self.selected), distance)
                if "b" in self.drag_mode:
                    bottom = snap_value(bottom, self._snap_candidates(1, self.selected), distance)
        region["bounds"] = clamp_bounds([min(left, right - 1), min(top, bottom - 1), abs(right - left), abs(bottom - top)],
                                        stage_width, stage_height)
        self.selection_changed.emit()
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self.drag_mode != "":
            self.drag_mode = ""
            self.edited.emit()


class VideoStageEditor(QWidget):
    """Finestra di modifica di uno stage del workspace (`workspace.patches["video_stage"]`)."""
    changed = Signal()

    def __init__(self, workspace: Workspace):
        super().__init__()
        self.setWindowTitle("Video Stage Editor")
        self.resize(900, 640)
        self.workspace = workspace
        self._loading = False
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        self.stage_box = QComboBox()
        self.stage_box.currentIndexChanged.connect(self._stage_chosen)
        self.new_stage_button = QPushButton("Nuovo stage")
        self.new_stage_button.clicked.connect(self.add_stage)
        self.delete_stage_button = QPushButton("Elimina stage")
        self.delete_stage_button.clicked.connect(self.delete_stage)
        for widget in (QLabel("Stage"), self.stage_box, self.new_stage_button, self.delete_stage_button):
            top.addWidget(widget)
        top.addStretch(1)
        root.addLayout(top)
        attributes = QFormLayout()
        self.name_edit = QLineEdit()
        self.width_spin = QSpinBox()
        self.height_spin = QSpinBox()
        for spin in (self.width_spin, self.height_spin):
            spin.setRange(1, MAXIMUM_STAGE_SIZE)
        self.layer_spin = QSpinBox()
        self.layer_spin.setRange(-1000, 1000)
        self.keep_check = QCheckBox("Keep rendering between cues")
        self.mask_label = QLabel("(nessuna)")
        mask_row = QHBoxLayout()
        load_mask = QPushButton("Carica maschera…")
        load_mask.clicked.connect(self.choose_mask)
        clear_mask = QPushButton("Rimuovi")
        clear_mask.clicked.connect(self.clear_mask)
        for widget in (self.mask_label, load_mask, clear_mask):
            mask_row.addWidget(widget)
        self.keep_aspect_check = QCheckBox("Ridimensiona mantenendo le proporzioni")
        self.keep_aspect_check.setChecked(True)
        self.resize_regions_check = QCheckBox("Ridimensiona anche le regioni")
        self.resize_regions_check.setChecked(True)
        attributes.addRow("Nome", self.name_edit)
        size_row = QHBoxLayout()
        size_row.addWidget(self.width_spin)
        size_row.addWidget(QLabel("×"))
        size_row.addWidget(self.height_spin)
        attributes.addRow("Dimensioni", size_row)
        attributes.addRow("", self.keep_aspect_check)
        attributes.addRow("", self.resize_regions_check)
        attributes.addRow("Layer", self.layer_spin)
        attributes.addRow("", self.keep_check)
        attributes.addRow("Maschera", mask_row)
        root.addLayout(attributes)
        body = QHBoxLayout()
        self.canvas = StageCanvas()
        self.canvas.selection_changed.connect(self._region_selected)
        self.canvas.edited.connect(self._touch)
        body.addWidget(self.canvas, 3)
        side = QVBoxLayout()
        self.region_list = QListWidget()
        self.region_list.currentRowChanged.connect(self._list_row_changed)
        side.addWidget(self.region_list)
        buttons = QHBoxLayout()
        self.add_region_button = QPushButton("Nuova regione")
        self.add_region_button.clicked.connect(self.add_region)
        self.delete_region_button = QPushButton("Elimina regione")
        self.delete_region_button.clicked.connect(self.delete_region)
        buttons.addWidget(self.add_region_button)
        buttons.addWidget(self.delete_region_button)
        side.addLayout(buttons)
        self.warp_button = QPushButton("Warping…")
        self.warp_button.clicked.connect(self.open_warp)
        side.addWidget(self.warp_button)
        self.warp_editor = None
        self.draw_check = QCheckBox("Disegna regioni (altrimenti sposta)")
        self.draw_check.toggled.connect(self._draw_toggled)
        side.addWidget(self.draw_check)
        form = QFormLayout()
        self.region_name = QLineEdit()
        self.region_spins = {}
        for key, label in (("x", "Sinistra"), ("y", "Alto"), ("width", "Larghezza"), ("height", "Altezza")):
            spin = QSpinBox()
            spin.setRange(0, MAXIMUM_STAGE_SIZE)
            self.region_spins[key] = spin
            form.addRow(label, spin)
        self.region_route = QComboBox()
        self.blend_spins = {}
        for edge in EDGE_NAMES:
            spin = QSpinBox()
            spin.setRange(0, MAXIMUM_STAGE_SIZE)
            self.blend_spins[edge] = spin
            form.addRow("Edge blend " + edge, spin)
        self.gamma_spin = QDoubleSpinBox()
        self.gamma_spin.setRange(0.1, 5.0)
        self.gamma_spin.setSingleStep(0.1)
        self.gamma_spin.setValue(1.0)
        self.lower_left_label = QLabel("")
        self.upper_right_label = QLabel("")
        form.insertRow(0, "Nome regione", self.region_name)
        form.addRow("Route", self.region_route)
        form.addRow("Gamma (tutto lo stage)", self.gamma_spin)
        form.addRow("Basso-sinistra dal centro", self.lower_left_label)
        form.addRow("Alto-destra dal centro", self.upper_right_label)
        side.addLayout(form)
        body.addLayout(side, 2)
        root.addLayout(body, 1)
        self.name_edit.editingFinished.connect(self._write_stage)
        self.layer_spin.valueChanged.connect(self._write_stage)
        self.keep_check.toggled.connect(self._write_stage)
        self.width_spin.editingFinished.connect(self.resize_stage)
        self.height_spin.editingFinished.connect(self.resize_stage)
        self.region_name.editingFinished.connect(self._write_region)
        for spin in self.region_spins.values():
            spin.editingFinished.connect(self._write_region)
        for spin in self.blend_spins.values():
            spin.valueChanged.connect(self._write_region)
        self.gamma_spin.valueChanged.connect(self._write_gamma)
        self.region_route.activated.connect(self._route_chosen)
        self.reload()

    # --- caricamento ---
    def stages(self) -> list:
        return self.workspace.patches.setdefault("video_stage", [])

    def current_stage(self) -> dict | None:
        index = self.stage_box.currentIndex()
        stages = self.stages()
        return stages[index] if 0 <= index < len(stages) else None

    def reload(self) -> None:
        self._loading = True
        keep = self.stage_box.currentIndex()
        self.stage_box.clear()
        for index, stage in enumerate(self.stages()):
            self.stage_box.addItem("%d  %s" % (index + 1, stage.get("name", "")))
        if self.stage_box.count() > 0:
            self.stage_box.setCurrentIndex(max(0, min(keep, self.stage_box.count() - 1)))
        self._loading = False
        self._stage_chosen()

    def _stage_chosen(self) -> None:
        if self._loading == True:
            return
        self._loading = True
        stage = self.current_stage()
        self.canvas.stage = stage
        self.canvas.selected = -1
        enabled = stage is not None
        for widget in (self.name_edit, self.width_spin, self.height_spin, self.layer_spin, self.keep_check,
                       self.add_region_button, self.delete_stage_button):
            widget.setEnabled(enabled)
        if stage is not None:
            self.name_edit.setText(str(stage.get("name", "")))
            self.width_spin.setValue(int(stage["width"]))
            self.height_spin.setValue(int(stage["height"]))
            self.layer_spin.setValue(int(stage.get("layer", 0)))
            self.keep_check.setChecked(bool(stage.get("keep_rendering", False)))
            mask = stage.get("mask")
            self.mask_label.setText(mask if isinstance(mask, str) else "(nessuna)" if mask is None else "(matrice)")
            self.gamma_spin.setValue(self._gamma(stage))
        self._fill_regions()
        self._loading = False
        self._region_selected()
        self.canvas.update()

    @staticmethod
    def _gamma(stage: dict) -> float:
        for region in stage.get("regions", []):
            if "gamma" in region.get("edge_blend", {}):
                return float(region["edge_blend"]["gamma"])
        return 1.0

    def _fill_regions(self) -> None:
        stage = self.current_stage()
        self.region_list.blockSignals(True)
        self.region_list.clear()
        if stage is not None:
            for index, region in enumerate(stage.get("regions", [])):
                self.region_list.addItem("%s  %s" % (region_letter(index), region.get("name", "")))
        if stage is not None and 0 <= self.canvas.selected < self.region_list.count():
            self.region_list.setCurrentRow(self.canvas.selected)
        self.region_list.blockSignals(False)

    def _list_row_changed(self, row: int) -> None:
        if self._loading == True:
            return
        self.canvas.selected = row
        self._region_selected()
        self.canvas.update()

    def _region_selected(self) -> None:
        stage = self.current_stage()
        regions = stage.get("regions", []) if stage is not None else []
        index = self.canvas.selected
        was_loading = self._loading
        self._loading = True
        valid = 0 <= index < len(regions)
        for widget in [self.region_name, self.region_route, self.delete_region_button] + list(self.region_spins.values()) + list(self.blend_spins.values()):
            widget.setEnabled(valid)
        if valid:
            region = regions[index]
            self.region_name.setText(str(region.get("name", "")))
            x, y, width, height = region["bounds"]
            for key, value in (("x", x), ("y", y), ("width", width), ("height", height)):
                self.region_spins[key].setValue(int(value))
            blend = region.get("edge_blend", {})
            for edge in EDGE_NAMES:
                self.blend_spins[edge].setValue(int(blend.get(edge, 0)))
            stage_width, stage_height = int(stage["width"]), int(stage["height"])
            self.lower_left_label.setText("%d, %d" % (x - stage_width / 2, stage_height / 2 - (y + height)))
            self.upper_right_label.setText("%d, %d" % (x + width - stage_width / 2, stage_height / 2 - y))
            self._fill_routes(region)
            self.region_list.setCurrentRow(index)
        self._loading = was_loading

    def _fill_routes(self, region: dict) -> None:
        self.region_route.clear()
        self.region_route.addItem("(nessuna)", "")
        current = ""
        stage_number = self.stage_box.currentIndex() + 1
        for route in self.workspace.patches.get("video_route", []):
            self.region_route.addItem(route.get("name", ""), route.get("name", ""))
            if int(route.get("stage", 1)) == stage_number and route.get("region", "") == region.get("name", ""):
                current = route.get("name", "")
        self.region_route.setCurrentIndex(max(0, self.region_route.findData(current)))

    # --- scrittura ---
    def _touch(self) -> None:
        self.workspace.modified = True
        self._region_selected()
        self._fill_regions()
        self.changed.emit()

    def _write_stage(self, *arguments) -> None:
        stage = self.current_stage()
        if self._loading == True or stage is None:
            return
        stage["name"] = self.name_edit.text()
        stage["layer"] = int(self.layer_spin.value())
        stage["keep_rendering"] = self.keep_check.isChecked()
        self.stage_box.setItemText(self.stage_box.currentIndex(), "%d  %s" % (self.stage_box.currentIndex() + 1, stage["name"]))
        self.workspace.modified = True
        self.changed.emit()

    def add_stage(self) -> None:
        stages = self.stages()
        stages.append({"name": "Stage %d" % (len(stages) + 1), "width": 1920, "height": 1080, "regions": []})
        self.workspace.modified = True
        self.reload()
        self.stage_box.setCurrentIndex(len(stages) - 1)

    def delete_stage(self) -> None:
        index = self.stage_box.currentIndex()
        if 0 <= index < len(self.stages()):
            del self.stages()[index]
            self.workspace.modified = True
            self.reload()

    def resize_stage(self) -> None:
        """Cambia la dimensione dello stage; con le opzioni mantiene le proporzioni e/o scala le regioni."""
        stage = self.current_stage()
        if self._loading == True or stage is None:
            return
        old_width, old_height = int(stage["width"]), int(stage["height"])
        new_width, new_height = int(self.width_spin.value()), int(self.height_spin.value())
        if self.keep_aspect_check.isChecked() == True:
            if new_width != old_width:
                new_height = max(1, round(old_height * new_width / old_width))
            elif new_height != old_height:
                new_width = max(1, round(old_width * new_height / old_height))
        if new_width == old_width and new_height == old_height:
            return
        stage["width"], stage["height"] = new_width, new_height
        for region in stage.get("regions", []):
            if self.resize_regions_check.isChecked() == True:
                x, y, width, height = region["bounds"]
                region["bounds"] = [round(x * new_width / old_width), round(y * new_height / old_height),
                                    round(width * new_width / old_width), round(height * new_height / old_height)]
            region["bounds"] = clamp_bounds(region["bounds"], new_width, new_height)
        self._loading = True
        self.width_spin.setValue(new_width)
        self.height_spin.setValue(new_height)
        self._loading = False
        self.workspace.modified = True
        self._region_selected()
        self.canvas.update()
        self.changed.emit()

    def choose_mask(self) -> None:
        stage = self.current_stage()
        if stage is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Maschera dello stage", "", "Immagini (*.png *.jpg *.jpeg *.bmp *.tif)")
        if path != "":
            self.set_mask(path)

    def set_mask(self, path: str | None) -> None:
        stage = self.current_stage()
        if stage is None:
            return
        stage["mask"] = path
        self.mask_label.setText(path if path else "(nessuna)")
        self.workspace.modified = True
        self.changed.emit()

    def clear_mask(self) -> None:
        self.set_mask(None)

    def add_region(self) -> None:
        stage = self.current_stage()
        if stage is None:
            return
        regions = stage.setdefault("regions", [])
        regions.append(new_region(stage, "Regione %d" % (len(regions) + 1)))
        self.canvas.selected = len(regions) - 1
        self._touch()
        self.canvas.update()

    def open_warp(self) -> None:
        stage = self.current_stage()
        index = self.canvas.selected
        if stage is None or not (0 <= index < len(stage.get("regions", []))):
            return
        self.warp_editor = WarpEditor(stage["regions"][index])
        self.warp_editor.changed.connect(self._touch)
        self.warp_editor.show()

    def delete_region(self) -> None:
        stage = self.current_stage()
        index = self.canvas.selected
        if stage is not None and 0 <= index < len(stage.get("regions", [])):
            removed = stage["regions"].pop(index)
            for route in self.workspace.patches.get("video_route", []):
                if route.get("region", "") == removed.get("name", "") and int(route.get("stage", 1)) == self.stage_box.currentIndex() + 1:
                    route["region"] = ""
            self.canvas.selected = -1
            self._touch()
            self.canvas.update()

    def _draw_toggled(self, enabled: bool) -> None:
        self.canvas.draw_mode = enabled

    def _write_region(self, *arguments) -> None:
        stage = self.current_stage()
        index = self.canvas.selected
        if self._loading == True or stage is None or not 0 <= index < len(stage.get("regions", [])):
            return
        region = stage["regions"][index]
        old_name = region.get("name", "")
        region["name"] = self.region_name.text()
        spins = self.region_spins
        region["bounds"] = clamp_bounds([spins["x"].value(), spins["y"].value(), spins["width"].value(),
                                         spins["height"].value()], int(stage["width"]), int(stage["height"]))
        blend = region.setdefault("edge_blend", {})
        for edge in EDGE_NAMES:
            value = int(self.blend_spins[edge].value())
            if value > 0:
                blend[edge] = value
            else:
                blend.pop(edge, None)
        blend["gamma"] = float(self.gamma_spin.value())
        if region["name"] != old_name:
            for route in self.workspace.patches.get("video_route", []):
                if route.get("region", "") == old_name and int(route.get("stage", 1)) == self.stage_box.currentIndex() + 1:
                    route["region"] = region["name"]
        self.workspace.modified = True
        self.canvas.update()
        self._fill_regions()
        self.changed.emit()

    def _write_gamma(self, value: float) -> None:
        """Il gamma vale per tutti gli edge blend dello stage (manuale 6.5)."""
        stage = self.current_stage()
        if self._loading == True or stage is None:
            return
        for region in stage.get("regions", []):
            region.setdefault("edge_blend", {})["gamma"] = float(value)
        self.workspace.modified = True
        self.changed.emit()

    def _route_chosen(self, position: int) -> None:
        stage = self.current_stage()
        index = self.canvas.selected
        if stage is None or not 0 <= index < len(stage.get("regions", [])):
            return
        region_name = stage["regions"][index].get("name", "")
        stage_number = self.stage_box.currentIndex() + 1
        for route in self.workspace.patches.get("video_route", []):
            if int(route.get("stage", 1)) == stage_number and route.get("region", "") == region_name:
                route["region"] = ""
        chosen = self.region_route.itemData(position)
        for route in self.workspace.patches.get("video_route", []):
            if route.get("name", "") == chosen:
                route["stage"] = stage_number
                route["region"] = region_name
        self.workspace.modified = True
        self.changed.emit()
