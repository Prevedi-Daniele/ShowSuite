import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from showsuite.cue.model import Workspace
from showsuite.ui.cue_video_stage_editor import VideoStageEditor, clamp_bounds, snap_value


def make_editor():
    QApplication.instance() or QApplication([])
    workspace = Workspace("S")
    workspace.patches["video_stage"] = [{"name": "Main", "width": 1000, "height": 500, "regions": []}]
    workspace.patches["video_route"] = [{"name": "Proiettore", "stage": 1, "region": ""}]
    editor = VideoStageEditor(workspace)
    editor.show()
    return workspace, editor


def mouse(kind, point, modifiers=Qt.NoModifier):
    return QMouseEvent(kind, QPointF(point), QPointF(point), Qt.LeftButton, Qt.LeftButton, modifiers)


def test_snap_e_limiti():
    assert snap_value(103.0, [0, 100, 500], 8.0) == 100
    assert snap_value(120.0, [0, 100, 500], 8.0) == 120.0
    assert clamp_bounds([-5, 490, 2000, 100], 1000, 500) == [0, 400, 1000, 100]


def test_nuovo_stage_regioni_e_route():
    workspace, editor = make_editor()
    editor.add_region()
    region = workspace.patches["video_stage"][0]["regions"][0]
    assert region["bounds"] == [0, 0, 1000, 500]
    editor.region_name.setText("Sinistra")
    editor.region_spins["width"].setValue(500)
    editor.region_spins["width"].editingFinished.emit()
    editor._write_region()
    assert region["name"] == "Sinistra" and region["bounds"][2] == 500
    editor.region_route.setCurrentIndex(1)
    editor._route_chosen(1)
    assert workspace.patches["video_route"][0]["region"] == "Sinistra"
    editor.region_name.setText("Sx")
    editor._write_region()
    assert workspace.patches["video_route"][0]["region"] == "Sx"
    editor.blend_spins["right"].setValue(40)
    assert region["edge_blend"]["right"] == 40
    editor.gamma_spin.setValue(2.0)
    assert region["edge_blend"]["gamma"] == 2.0
    editor.delete_region()
    assert workspace.patches["video_stage"][0]["regions"] == [] and workspace.patches["video_route"][0]["region"] == ""
    editor.add_stage()
    assert len(workspace.patches["video_stage"]) == 2
    editor.delete_stage()
    assert len(workspace.patches["video_stage"]) == 1


def test_attributi_maschera_e_resize_con_regioni():
    workspace, editor = make_editor()
    stage = workspace.patches["video_stage"][0]
    editor.add_region()
    stage["regions"][0]["bounds"] = [500, 0, 500, 500]
    editor.keep_check.setChecked(True)
    editor.layer_spin.setValue(7)
    editor.set_mask("/tmp/mask.png")
    assert stage["keep_rendering"] == True and stage["layer"] == 7 and stage["mask"] == "/tmp/mask.png"
    editor.clear_mask()
    assert stage["mask"] is None
    editor.width_spin.setValue(2000)
    editor.resize_stage()
    assert stage["width"] == 2000 and stage["height"] == 1000 and stage["regions"][0]["bounds"] == [1000, 0, 1000, 1000]
    editor.resize_regions_check.setChecked(False)
    editor.keep_aspect_check.setChecked(False)
    editor.width_spin.setValue(1500)
    editor.resize_stage()
    assert stage["regions"][0]["bounds"] == [500, 0, 1000, 1000]


def test_canvas_sposta_ridimensiona_con_aggancio_e_disegna():
    workspace, editor = make_editor()
    stage = workspace.patches["video_stage"][0]
    canvas = editor.canvas
    editor.add_region()
    stage["regions"][0]["bounds"] = [100, 100, 200, 200]
    canvas.selected = 0
    start = canvas.to_screen(200, 200)
    canvas.mousePressEvent(mouse(QEvent.MouseButtonPress, start))
    target = canvas.to_screen(203, 200 + 2)
    canvas.mouseMoveEvent(mouse(QEvent.MouseMove, target))
    canvas.mouseReleaseEvent(mouse(QEvent.MouseButtonRelease, target))
    # la regione si sposta e il bordo sinistro si aggancia a 100... il centro di 1000 è 500: nessun aggancio vicino
    assert stage["regions"][0]["bounds"][2:] == [200, 200]
    right_edge = canvas.to_screen(300, 200)
    canvas.mousePressEvent(mouse(QEvent.MouseButtonPress, right_edge))
    canvas.mouseMoveEvent(mouse(QEvent.MouseMove, canvas.to_screen(497, 200)))
    canvas.mouseReleaseEvent(mouse(QEvent.MouseButtonRelease, canvas.to_screen(497, 200)))
    assert stage["regions"][0]["bounds"][0] + stage["regions"][0]["bounds"][2] == 500
    canvas.draw_mode = True
    canvas.mousePressEvent(mouse(QEvent.MouseButtonPress, canvas.to_screen(600, 100)))
    canvas.mouseMoveEvent(mouse(QEvent.MouseMove, canvas.to_screen(800, 300), Qt.ControlModifier))
    canvas.mouseReleaseEvent(mouse(QEvent.MouseButtonRelease, canvas.to_screen(800, 300)))
    assert len(stage["regions"]) == 2 and stage["regions"][1]["bounds"][2] > 150
