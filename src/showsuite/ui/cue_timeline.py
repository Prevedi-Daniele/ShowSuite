"""Editor Timeline per i gruppi in modalità Timeline: una traccia per figlio, trascinando la barra si cambia il pre-wait.

Come in QLab, in una Timeline tutti i figli partono insieme alla partenza del gruppo e la loro posizione sull'asse del tempo
è il loro pre-wait. Si può trascinare (con snap alle guide: inizio/fine degli altri cue e playhead; Maiusc lo disattiva), rifilare inizio
e fine ai bordi, fare slip tenendo Alt, fissare cue in alto (pin) e zoomare con Ctrl+= / Ctrl+-.
Approssimazioni: nessuna traccia multipla per figlio, nessuna scala verticale per singolo cue, le guide non includono le
slice, niente scorrimento di anteprima audio."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..cue.model import Cue
from ..cue import workflow

TRACK_HEIGHT = 26
RULER_HEIGHT = 22
LABEL_WIDTH = 130
MINIMUM_VISIBLE_LENGTH = 0.5
SNAP_STEP = 0.1
EDGE_WIDTH = 6
SNAP_PIXELS = 7
PINNED_KEY = "timeline_pinned"


def child_length(child: Cue) -> float:
    """Durata mostrata di un figlio: durata del cue, altrimenti durata del file / velocità, altrimenti un minimo visibile."""
    if child.duration is not None and float(child.duration) > 0:
        return float(child.duration)
    media = child.params.get("media_duration")
    if media:
        end = child.params.get("end_time")
        start = float(child.params.get("start_time", 0.0))
        length = (float(end) if end is not None else float(media)) - start
        rate = max(0.03, float(child.params.get("rate", 1.0)))
        return max(MINIMUM_VISIBLE_LENGTH, length / rate)
    return MINIMUM_VISIBLE_LENGTH


class TimelineEditor(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.group: Cue | None = None
        self.pixels_per_second = 40.0
        self.playhead: float | None = None
        self.drag_child: Cue | None = None
        self.drag_offset = 0.0
        self.drag_mode = "move"
        self.drag_last_x = 0.0
        self.selected_children: list[Cue] = []
        self.setMinimumHeight(RULER_HEIGHT + TRACK_HEIGHT * 3)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

    def load(self, group: Cue | None) -> None:
        self.group = group
        self.selected_children = []
        height = RULER_HEIGHT + TRACK_HEIGHT * max(3, len(group.children) if group is not None else 3) + 4
        self.setMinimumHeight(height)
        self.update()

    def refresh_playhead(self, runtime) -> None:
        """Porta il playhead al tempo reale del gruppo (secondi dalla sua partenza); nascosto se il gruppo non è attivo."""
        position = None
        if self.group is not None:
            state = runtime.states.get(self.group.unique_id)
            if state is not None and state.is_active() == True:
                position = state.action_elapsed
        if position != self.playhead:
            self.playhead = position
            self.update()

    # --- geometria ---
    def total_length(self) -> float:
        if self.group is None or len(self.group.children) == 0:
            return 10.0
        return max(child.pre_wait + child_length(child) for child in self.group.children) + 2.0

    def ordered_children(self) -> list:
        """Prima i cue fissati (pin), poi gli altri, nell'ordine del gruppo."""
        pinned = self.group.params.get(PINNED_KEY, [])
        return [child for child in self.group.children if child.unique_id in pinned] + \
               [child for child in self.group.children if child.unique_id not in pinned]

    def toggle_pin(self) -> None:
        pinned = list(self.group.params.get(PINNED_KEY, [])) if self.group is not None else []
        for child in self.selected_children:
            if child.unique_id in pinned:
                pinned.remove(child.unique_id)
            else:
                pinned.append(child.unique_id)
        if self.group is not None and len(self.selected_children) > 0:
            self.group.params[PINNED_KEY] = pinned
            self.changed.emit()
            self.update()

    def guidelines(self, exclude: Cue | None = None) -> list:
        """Istanti a cui agganciarsi: inizio e fine degli altri cue e posizione di riproduzione."""
        points = []
        if self.group is None:
            return points
        for child in self.group.children:
            if child is exclude:
                continue
            points.append(child.pre_wait)
            points.append(child.pre_wait + child_length(child))
        if self.playhead is not None:
            points.append(self.playhead)
        return points

    def snap_time(self, value: float, exclude: Cue | None, enabled: bool = True) -> float:
        if enabled == True:
            threshold = SNAP_PIXELS / self.pixels_per_second
            for point in sorted(self.guidelines(exclude), key=lambda item: abs(item - value)):
                if abs(point - value) <= threshold:
                    return point
        return value

    def zoom(self, factor: float) -> None:
        self.pixels_per_second = max(5.0, min(400.0, self.pixels_per_second * factor))
        self.update()

    def child_rect(self, index: int) -> QRectF:
        child = self.ordered_children()[index]
        return QRectF(LABEL_WIDTH + child.pre_wait * self.pixels_per_second, RULER_HEIGHT + index * TRACK_HEIGHT + 3,
                      child_length(child) * self.pixels_per_second, TRACK_HEIGHT - 6)

    def layout(self) -> list:
        if self.group is None:
            return []
        return [(child, self.child_rect(index)) for index, child in enumerate(self.ordered_children())]

    def child_at(self, x: float, y: float):
        for child, rect in self.layout():
            if rect.contains(x, y):
                return child, rect
        return None, None

    def move_child(self, child: Cue, new_pre_wait: float) -> None:
        snapped = round(max(0.0, new_pre_wait) / SNAP_STEP) * SNAP_STEP
        child.pre_wait = round(snapped, 3)
        self.changed.emit()
        self.update()

    def nudge(self, seconds: float) -> None:
        """Sposta i cue selezionati sommando `seconds` al pre-wait (manuale 2.9: ⌥← / ⌥→, con ⇧ passi da 0,01 s)."""
        for child in self.selected_children:
            child.pre_wait = round(max(0.0, child.pre_wait + seconds), 3)
        if len(self.selected_children) > 0:
            self.changed.emit()
            self.update()

    def keyPressEvent(self, event) -> None:
        if event.modifiers() & Qt.ControlModifier and event.key() in (Qt.Key_Equal, Qt.Key_Plus, Qt.Key_Minus):
            self.zoom(1.25 if event.key() != Qt.Key_Minus else 0.8)
            event.accept()
            return
        if event.key() == Qt.Key_P and event.modifiers() == Qt.NoModifier:
            self.toggle_pin()
            event.accept()
            return
        if event.modifiers() & Qt.AltModifier and event.key() in (Qt.Key_Left, Qt.Key_Right):
            step = 0.01 if event.modifiers() & Qt.ShiftModifier else 0.1
            self.nudge(step if event.key() == Qt.Key_Right else 0.0 - step)
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event) -> None:
        from PySide6.QtWidgets import QMenu
        child, rect = self.child_at(event.pos().x(), event.pos().y())
        if child is None:
            return
        if child not in self.selected_children:
            self.selected_children = [child]
        menu = QMenu(self)
        menu.addAction("Fissa / sblocca in alto (P)", self.toggle_pin)
        menu.addAction("Zoom avanti", lambda: self.zoom(1.25))
        menu.addAction("Zoom indietro", lambda: self.zoom(0.8))
        menu.exec(event.globalPos())

    # --- mouse ---
    def mousePressEvent(self, event) -> None:
        child, rect = self.child_at(event.position().x(), event.position().y())
        if child is not None and event.button() == Qt.LeftButton:
            if event.modifiers() & Qt.ControlModifier:
                if child in self.selected_children:
                    self.selected_children.remove(child)
                else:
                    self.selected_children.append(child)
            else:
                self.selected_children = [child]
            self.setFocus()
            self.update()
            self.drag_child = child
            self.drag_offset = event.position().x() - rect.left()
            self.drag_last_x = event.position().x()
            self.drag_mode = self.mode_at(event.position().x(), rect, event.modifiers())

    def mode_at(self, x: float, rect: QRectF, modifiers) -> str:
        """Bordi = trim (solo cue con durata), Alt = slip, altrimenti spostamento."""
        if modifiers & Qt.AltModifier:
            return "slip"
        if x - rect.left() <= EDGE_WIDTH:
            return "trim_start"
        if rect.right() - x <= EDGE_WIDTH:
            return "trim_end"
        return "move"

    def apply_drag(self, child: Cue, x: float, shift: bool) -> None:
        snapping = shift == False
        if self.drag_mode == "move":
            left = x - self.drag_offset
            wanted = (left - LABEL_WIDTH) / self.pixels_per_second
            end_wanted = wanted + child_length(child)
            snapped = self.snap_time(wanted, child, snapping)
            if snapped == wanted:
                snapped_end = self.snap_time(end_wanted, child, snapping)
                if snapped_end != end_wanted:
                    snapped = snapped_end - child_length(child)
                else:
                    snapped = round(max(0.0, wanted) / SNAP_STEP) * SNAP_STEP
            child.pre_wait = round(max(0.0, snapped), 3)
        elif self.drag_mode == "trim_start":
            wanted = self.snap_time((x - LABEL_WIDTH) / self.pixels_per_second, child, snapping)
            workflow.trim_start(child, wanted)
        elif self.drag_mode == "trim_end":
            wanted = self.snap_time((x - LABEL_WIDTH) / self.pixels_per_second, child, snapping)
            workflow.trim_end(child, wanted - child.pre_wait)
        elif self.drag_mode == "slip":
            workflow.slip(child, (x - self.drag_last_x) / self.pixels_per_second)
        self.drag_last_x = x
        self.changed.emit()
        self.update()

    def mouseMoveEvent(self, event) -> None:
        if self.drag_child is not None:
            self.apply_drag(self.drag_child, event.position().x(), bool(event.modifiers() & Qt.ShiftModifier))
            return
        child, rect = self.child_at(event.position().x(), event.position().y())
        if child is None:
            self.unsetCursor()
            return
        mode = self.mode_at(event.position().x(), rect, event.modifiers())
        if mode in ("trim_start", "trim_end"):
            self.setCursor(Qt.SizeHorCursor)
        elif mode == "slip":
            self.setCursor(Qt.SplitHCursor)
        else:
            self.setCursor(Qt.OpenHandCursor)

    def mouseReleaseEvent(self, event) -> None:
        self.drag_child = None

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.ControlModifier:
            self.zoom(1.15 if event.angleDelta().y() > 0 else 1 / 1.15)
            event.accept()
        else:
            super().wheelEvent(event)

    # --- disegno ---
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#1e1e1e"))
        painter.setPen(QPen(QColor("#888")))
        step = 1.0 if self.pixels_per_second >= 30 else 5.0
        seconds = 0.0
        while LABEL_WIDTH + seconds * self.pixels_per_second < self.width():
            x = LABEL_WIDTH + seconds * self.pixels_per_second
            painter.drawLine(int(x), RULER_HEIGHT - 6, int(x), self.height())
            painter.drawText(int(x) + 3, RULER_HEIGHT - 8, "%g" % seconds)
            seconds = seconds + step
        if self.group is None:
            return
        metrics = QFontMetrics(painter.font())
        for index, (child, rect) in enumerate(self.layout()):
            top = RULER_HEIGHT + index * TRACK_HEIGHT
            painter.setPen(QPen(QColor("#333")))
            painter.drawLine(0, top + TRACK_HEIGHT, self.width(), top + TRACK_HEIGHT)
            painter.setPen(QPen(QColor("#ddd")))
            pinned = child.unique_id in self.group.params.get(PINNED_KEY, [])
            label = "%s%s %s" % ("▲ " if pinned else "", child.number, child.display_name())
            painter.drawText(4, top + 17, metrics.elidedText(label, Qt.ElideRight, LABEL_WIDTH - 8))
            painter.fillRect(rect, QColor("#2e7d9a") if child.armed else QColor("#555"))
            painter.setPen(QPen(QColor("#9fd8ee")))
            painter.drawRect(rect)
        if self.playhead is not None:
            x = LABEL_WIDTH + self.playhead * self.pixels_per_second
            painter.setPen(QPen(QColor("#ff5252"), 2))
            painter.drawLine(int(x), 0, int(x), self.height())
