import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from showsuite.cue.model import GROUP_TIMELINE, TYPE_AUDIO, TYPE_WAIT, Workspace


def make_timeline():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    workspace = Workspace("T")
    first = workspace.new_cue(TYPE_WAIT, name="Luce")
    first.duration = 4.0
    second = workspace.new_cue(TYPE_AUDIO, name="Musica")
    second.params.update({"media_duration": 10.0, "rate": 2.0})
    second.pre_wait = 2.0
    group = workspace.make_group([first, second], GROUP_TIMELINE)
    return workspace, group, first, second


def test_lunghezza_figli_e_layout():
    from showsuite.ui.cue_timeline import LABEL_WIDTH, TimelineEditor, child_length
    workspace, group, first, second = make_timeline()
    assert child_length(first) == 4.0 and child_length(second) == 5.0
    editor = TimelineEditor()
    editor.load(group)
    layout = editor.layout()
    assert len(layout) == 2
    assert layout[1][1].left() == LABEL_WIDTH + 2.0 * editor.pixels_per_second
    assert layout[1][1].width() == 5.0 * editor.pixels_per_second
    assert editor.total_length() == 9.0


def test_spostare_una_barra_cambia_il_pre_wait_con_snap():
    from showsuite.ui.cue_timeline import TimelineEditor
    workspace, group, first, second = make_timeline()
    editor = TimelineEditor()
    editor.load(group)
    seen = []
    editor.changed.connect(lambda: seen.append(1))
    editor.move_child(first, 3.04)
    assert first.pre_wait == pytest.approx(3.0)
    editor.move_child(first, -5.0)
    assert first.pre_wait == 0.0
    assert len(seen) == 2


def test_trascinamento_con_il_mouse():
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from showsuite.ui.cue_timeline import TimelineEditor
    workspace, group, first, second = make_timeline()
    editor = TimelineEditor()
    editor.load(group)
    rect = editor.child_rect(1)
    start = QPointF(rect.left() + 5, rect.center().y())
    editor.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, start, start, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    end = QPointF(start.x() + 80, start.y())
    editor.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, end, end, Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    editor.mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, end, end, Qt.LeftButton, Qt.NoButton, Qt.NoModifier))
    assert second.pre_wait == pytest.approx(4.0)
    assert editor.drag_child is None


def test_inspector_mostra_la_scheda_timeline_solo_per_gruppi_timeline():
    from showsuite.ui.cue_window import Inspector
    workspace, group, first, second = make_timeline()
    inspector = Inspector(workspace)
    inspector.load(group)
    assert inspector.tabs.tabText(inspector.tabs.count() - 1) == "Timeline"
    inspector.load(first)
    assert "Timeline" not in [inspector.tabs.tabText(index) for index in range(inspector.tabs.count())]


def test_playhead_segue_il_tempo_reale_del_gruppo():
    from showsuite.cue.engine import ManualClock, Runtime
    from showsuite.cue.model import GROUP_TIMELINE, TYPE_GROUP, TYPE_NETWORK, Workspace
    from showsuite.ui.cue_timeline import TimelineEditor
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    workspace = Workspace("S")
    group = workspace.new_cue(TYPE_GROUP)
    group.params["mode"] = GROUP_TIMELINE
    child = workspace.new_cue(TYPE_NETWORK, parent=group)
    child.duration = 5.0
    clock = ManualClock()
    runtime = Runtime(workspace, clock)
    editor = TimelineEditor()
    editor.load(group)
    editor.refresh_playhead(runtime)
    assert editor.playhead is None
    runtime.start_cue(group)
    clock.advance(2.0)
    runtime.update()
    editor.refresh_playhead(runtime)
    assert editor.playhead is not None
    assert abs(editor.playhead - 2.0) < 0.2


def test_nudge_e_selezione_nella_timeline():
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from showsuite.cue.model import TYPE_GROUP, TYPE_NETWORK
    from showsuite.ui.cue_timeline import TimelineEditor
    workspace = Workspace("T")
    group = workspace.new_cue(TYPE_GROUP)
    group.params["group_mode"] = GROUP_TIMELINE
    first = workspace.new_cue(TYPE_NETWORK, parent=group)
    second = workspace.new_cue(TYPE_NETWORK, parent=group)
    editor = TimelineEditor()
    editor.load(group)
    editor.selected_children = [first]
    editor.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Right, Qt.AltModifier))
    editor.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Right, Qt.AltModifier | Qt.ShiftModifier))
    assert abs(first.pre_wait - 0.11) < 1e-9 and second.pre_wait == 0.0
    editor.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Left, Qt.AltModifier))
    assert first.pre_wait == 0.01
    editor.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Left, Qt.AltModifier))
    assert first.pre_wait == 0.0


def test_timeline_trim_slip_snap_e_pin():
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from showsuite.cue.model import TYPE_AUDIO
    from showsuite.ui.cue_timeline import LABEL_WIDTH, TimelineEditor
    workspace, group, first, second = make_timeline()
    audio = workspace.new_cue(TYPE_AUDIO, parent=group)
    audio.params.update({"file_target": "a.wav", "media_duration": 20.0, "start_time": 2.0, "end_time": 12.0})
    audio.pre_wait = 1.0
    editor = TimelineEditor()
    editor.load(group)
    index = editor.ordered_children().index(audio)

    def press(rect_x, y, modifiers=Qt.NoModifier):
        point = QPointF(rect_x, y)
        editor.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, point, point, Qt.LeftButton, Qt.LeftButton, modifiers))

    def move(x, y, modifiers=Qt.NoModifier):
        point = QPointF(x, y)
        editor.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, point, point, Qt.NoButton, Qt.LeftButton, modifiers))

    rect = editor.child_rect(index)
    press(rect.left() + 2, rect.center().y())
    assert editor.drag_mode == "trim_start"
    move(rect.left() + 2 + 2.0 * editor.pixels_per_second, rect.center().y(), Qt.ShiftModifier)
    editor.mouseReleaseEvent(None)
    assert audio.pre_wait == pytest.approx(3.0, abs=0.05) and audio.params["start_time"] == pytest.approx(4.0, abs=0.05)
    rect = editor.child_rect(index)
    press(rect.right() - 2, rect.center().y())
    assert editor.drag_mode == "trim_end"
    move(rect.right() - 2 - 3.0 * editor.pixels_per_second, rect.center().y(), Qt.ShiftModifier)
    editor.mouseReleaseEvent(None)
    assert audio.params["end_time"] == pytest.approx(9.0, abs=0.1)
    rect = editor.child_rect(index)
    press(rect.center().x(), rect.center().y(), Qt.AltModifier)
    assert editor.drag_mode == "slip"
    before = audio.pre_wait
    move(rect.center().x() + 1.0 * editor.pixels_per_second, rect.center().y(), Qt.AltModifier)
    editor.mouseReleaseEvent(None)
    assert audio.pre_wait == before and audio.params["start_time"] == pytest.approx(5.0, abs=0.05)
    # snap alla fine di un altro cue
    editor.selected_children = [audio]
    first_end = first.pre_wait + first.duration
    assert editor.snap_time(first_end + 3.0 / editor.pixels_per_second, None) == first_end
    assert editor.snap_time(first_end + 3.0 / editor.pixels_per_second, None, False) != first_end
    assert editor.snap_time(first_end + 30.0 / editor.pixels_per_second, None) != first_end
    editor.selected_children = [audio]
    editor.toggle_pin()
    assert editor.ordered_children()[0] is audio
    editor.toggle_pin()
    assert editor.ordered_children()[0] is not audio
    zoom = editor.pixels_per_second
    editor.zoom(2.0)
    assert editor.pixels_per_second == pytest.approx(zoom * 2.0)
