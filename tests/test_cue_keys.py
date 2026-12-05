import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from showsuite.cue.model import Workspace
from showsuite.ui.cue_keys import control_for_key
from showsuite.ui.cue_window import CueWindow


def press(window, key, text=""):
    window.keyPressEvent(QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, text))


def make_window():
    QApplication.instance() or QApplication([])
    workspace = Workspace("K")
    first = workspace.new_cue("wait")
    first.number = "1"
    second = workspace.new_cue("wait")
    second.number = "2"
    window = CueWindow(workspace)
    window.show()
    return workspace, window, first, second


def test_control_per_tasto_e_personalizzazione():
    workspace = Workspace("K")
    assert control_for_key(workspace, "Space") == "go"
    assert control_for_key(workspace, "F") == "flag"
    assert control_for_key(workspace, "Z") is None
    workspace.settings["keyboard_controls"]["go"] = "G"
    assert control_for_key(workspace, "Space") is None and control_for_key(workspace, "G") == "go"
    workspace.settings["keyboard_controls"]["flag"] = ""
    assert control_for_key(workspace, "") is None


def test_go_con_tasto_personalizzato():
    workspace, window, first, second = make_window()
    workspace.settings["keyboard_controls"]["go"] = "G"
    press(window, Qt.Key_Space)
    assert window.runtime.status(first)["running"] == False
    press(window, Qt.Key_G, "g")
    assert window.runtime.events("go") != [] or window.runtime.events("start") != []


def test_flag_modifica_e_show_mode():
    workspace, window, first, second = make_window()
    window.select_cue_by_id(first.unique_id)
    press(window, Qt.Key_F, "f")
    assert first.flagged == True
    press(window, Qt.Key_F, "f")
    assert first.flagged == False
    window.show_mode_action.setChecked(True)
    press(window, Qt.Key_F, "f")
    assert first.flagged == False
    window.show_mode_action.setChecked(False)
    press(window, Qt.Key_E, "e")
    assert window.focusWidget() == window.inspector.pre_wait


def test_tasti_ignorati_se_si_scrive_in_un_campo():
    workspace, window, first, second = make_window()
    window.select_cue_by_id(first.unique_id)
    window.inspector.name.setFocus()
    press(window, Qt.Key_F, "f")
    assert first.flagged == False


def test_pause_panic_e_preview_su_selezione():
    workspace, window, first, second = make_window()
    first.params["duration"] = 30.0
    window.select_cue_by_id(first.unique_id)
    window.runtime.start_cue(first, origin="go")
    press(window, Qt.Key_P, "p")
    assert window.runtime.status(first)["paused"] == True
    press(window, Qt.Key_BracketRight, "]")
    assert window.runtime.status(first)["paused"] == False
    press(window, Qt.Key_Escape)
    window.runtime.update()
    for _step in range(5):
        window.runtime.clock.advance(1.0) if hasattr(window.runtime.clock, "advance") else None
        window.runtime.update()
    window.select_cue_by_id(second.unique_id)
    press(window, Qt.Key_V, "v")
    press(window, Qt.Key_L, "l")
    assert window.runtime.events("load") != []


def test_shortcut_override_accettato_solo_per_tasti_mappati():
    workspace, window, first, second = make_window()
    mapped = QKeyEvent(QEvent.ShortcutOverride, Qt.Key_Space, Qt.NoModifier, " ")
    other = QKeyEvent(QEvent.ShortcutOverride, Qt.Key_Z, Qt.NoModifier, "z")
    mapped.setAccepted(False)
    other.setAccepted(False)
    assert window.event(mapped) == True and mapped.isAccepted() == True
    window.event(other)
    assert other.isAccepted() == False


def test_tasto_escape_con_nomi_diversi():
    from showsuite.cue.model import Workspace
    from showsuite.ui.cue_keys import control_for_key
    workspace = Workspace("E")
    assert control_for_key(workspace, "Esc") == "panic_all"
    assert control_for_key(workspace, "Escape") == "panic_all"
    workspace.settings["keyboard_controls"]["panic_all"] = "Esc"
    assert control_for_key(workspace, "Escape") == "panic_all"
