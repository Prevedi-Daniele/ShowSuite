import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from showsuite.cue.engine import ManualClock, Runtime
from showsuite.cue.model import TYPE_GROUP, TYPE_NETWORK, TYPE_WAIT, Workspace


def make_window():
    from PySide6.QtWidgets import QApplication
    from showsuite.ui.cue_window import CueWindow
    QApplication.instance() or QApplication([])
    workspace = Workspace("Demo")
    runtime = Runtime(workspace, ManualClock())
    return CueWindow(workspace, runtime)


def test_aggiunta_cue_selezione_e_inspector():
    window = make_window()
    window.add_cue(TYPE_WAIT)
    window.add_cue(TYPE_NETWORK)
    assert len(window.workspace.active_list().children) == 2
    cue = window.workspace.active_list().children[1]
    assert window.selected_cues() == [cue]
    window.inspector.number.setText("5")
    window.inspector.number.editingFinished.emit()
    assert cue.number == "5"
    window.inspector.number.setText("1")
    window.inspector.number.editingFinished.emit()
    assert cue.number == "5"
    assert window.inspector.number_error.text() != ""
    window.inspector.pre_wait.setText("1:30")
    window.inspector.pre_wait.editingFinished.emit()
    assert cue.pre_wait == 90.0
    window.close()


def test_go_nella_ui_e_stato_riga():
    window = make_window()
    window.add_cue(TYPE_WAIT)
    window.add_cue(TYPE_WAIT)
    first, second = window.workspace.active_list().children
    first.duration = 5
    window.runtime.set_playhead(first)
    window.go_action.trigger()
    assert window.runtime.is_running(first) == True
    window.runtime.advance(1.0)
    window.paint_states()
    assert "0:01" in window.tree.topLevelItem(0).text(5)
    assert window.runtime.playhead() is second
    window.close()


def test_raggruppa_elimina_undo_show_mode():
    window = make_window()
    for _ in range(3):
        window.add_cue(TYPE_WAIT)
    cues = list(window.workspace.active_list().children)
    window.tree.clearSelection()
    window._items[cues[0].unique_id].setSelected(True)
    window._items[cues[1].unique_id].setSelected(True)
    window.group_selected()
    top = window.workspace.active_list().children
    assert top[0].cue_type == TYPE_GROUP and len(top[0].children) == 2
    window.undo()
    assert len(window.workspace.active_list().children) == 3
    window.set_show_mode(True)
    window.add_cue(TYPE_WAIT)
    assert len(window.workspace.active_list().children) == 3
    window.close()


def test_cart_e_screenshot(tmp_path):
    window = make_window()
    for kind in (TYPE_WAIT, TYPE_NETWORK, TYPE_GROUP):
        window.add_cue(kind)
    cues = list(window.workspace.active_list().children)
    cues[0].name = "Intro"
    cues[0].duration = 8
    cues[0].color = "green"
    cues[1].continue_mode = 1
    cues[1].pre_wait = 2.5
    cues[1].flagged = True
    cues[2].params["group_mode"] = 3
    window.workspace.new_cue(TYPE_WAIT, parent=cues[2], name="Sipario")
    window.refresh_tree()
    window.runtime.go()
    window.runtime.advance(2.0)
    window.paint_states()
    window.show()
    window.grab().save(str(tmp_path / "cue.png"))
    cart = window.workspace.new_list("Cart", cart=True)
    window.workspace.new_cue(TYPE_WAIT, parent=cart, name="Applauso")
    window.refresh_tabs()
    window.workspace.active_list_id = cart.unique_id
    window.refresh_tree()
    assert "Applauso" in window.cart_view.buttons[cart.children[0].unique_id].text()
    window.grab().save(str(tmp_path / "cart.png"))
    assert (tmp_path / "cue.png").stat().st_size > 1000
    import shutil
    shutil.copy(tmp_path / "cue.png", "/tmp/cue_shot.png")
    shutil.copy(tmp_path / "cart.png", "/tmp/cart_shot.png")
    window.close()


def test_impostazioni_audition_nel_dialogo():
    from showsuite.cue.model import Workspace
    from showsuite.ui.cue_window import SettingsDialog
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    workspace = Workspace("A")
    dialog = SettingsDialog(workspace)
    mode, number = dialog.audition_editors["audio"]
    mode.setCurrentIndex(mode.findData("patch"))
    number.setValue(3)
    video_mode, video_number = dialog.audition_editors["video"]
    video_mode.setCurrentIndex(video_mode.findData("window"))
    light_mode, light_number = dialog.audition_editors["light"]
    light_mode.setCurrentIndex(light_mode.findData("none"))
    dialog.apply()
    audition = workspace.settings["audition"]
    assert audition["audio"] == "patch:3" and audition["video"] == "window" and audition["light"] == "none"
    assert audition["midi"] == "unchanged"
    reopened = SettingsDialog(workspace)
    assert reopened.audition_editors["audio"][0].currentData() == "patch" and reopened.audition_editors["audio"][1].value() == 3


def test_impostazioni_controlli_midi_osc_nel_dialogo():
    from showsuite.cue.model import Workspace
    from showsuite.ui.cue_window import SettingsDialog
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    workspace = Workspace("C")
    dialog = SettingsDialog(workspace)
    dialog.controls_table.cellWidget(0, 1).setCurrentIndex(dialog.controls_table.cellWidget(0, 1).findData("note_on"))
    dialog.controls_table.item(0, 2).setText("60")
    dialog.controls_table.item(0, 3).setText(">0")
    dialog.controls_table.item(1, 4).setText("/x/preview")
    dialog.apply()
    assert workspace.settings["musical_midi_controls"] == {"go": {"status": "note_on", "byte1": "60", "byte2": ">0"}}
    assert workspace.settings["osc_controls"] == {"preview": "/x/preview"}
    reopened = SettingsDialog(workspace)
    assert reopened.controls_table.item(0, 2).text() == "60"


def test_impostazioni_msc_broadcast_nel_dialogo():
    from showsuite.cue.model import Workspace
    from showsuite.ui.cue_window import SettingsDialog
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    workspace = Workspace("B")
    dialog = SettingsDialog(workspace)
    dialog.msc_broadcast_enabled.setChecked(True)
    dialog._add_broadcast_row({"patch": 2, "command_format": 32, "device_id": 53})
    dialog.apply()
    assert workspace.settings["msc_broadcast"] == {"enabled": True, "destinations": [
        {"patch": 2, "command_format": 32, "device_id": 53}]}
    assert SettingsDialog(workspace).msc_broadcast_table.rowCount() == 1


def test_launcher_recenti_template_e_gestione(tmp_path, monkeypatch):
    from showsuite.cue import templates
    from showsuite.cue.model import Workspace
    from showsuite.ui.cue_launcher import LauncherWindow, TemplateManager
    monkeypatch.setenv("SHOWSUITE_CONFIG", str(tmp_path / "config"))
    folder = str(tmp_path / "templates")
    templates.save_template(Workspace("T"), "Mio", folder)
    templates.add_recent("/qualche/show.showcue")
    launcher = LauncherWindow(folder)
    assert launcher.recent_list.count() == 1 and launcher.template_list.count() == 1
    assert launcher.connect_button.isEnabled() == False and launcher.licenses_button.isEnabled() == False
    chosen = []
    launcher.template_requested.connect(chosen.append)
    launcher.open_requested.connect(chosen.append)
    launcher.template_list.setCurrentRow(0)
    launcher.create_from_selected_template()
    launcher.recent_list.setCurrentRow(0)
    launcher.open_selected_recent()
    assert chosen == ["Mio", "/qualche/show.showcue"]
    manager = TemplateManager(folder)
    manager.list_widget.setCurrentRow(0)
    manager.make_default()
    manager.list_widget.setCurrentRow(0)
    manager.rename_selected("Nuovo nome")
    assert templates.default_template_name(folder) == "Nuovo nome"
    manager.list_widget.setCurrentRow(0)
    manager.delete_selected()
    assert templates.list_templates(folder) == []


def test_finestra_salva_apre_recente_e_nuovo_usa_template_predefinito(tmp_path, monkeypatch):
    from showsuite.cue import templates
    from showsuite.cue.model import Workspace
    from showsuite.ui.cue_window import CueWindow
    monkeypatch.setenv("SHOWSUITE_CONFIG", str(tmp_path / "config"))
    base = Workspace("Base")
    base.settings["min_go_time"] = 1.5
    templates.save_template(base, "Mio")
    templates.set_default_template("Mio")
    window = CueWindow()
    window.new_workspace()
    assert window.workspace.settings["min_go_time"] == 1.5
    path = str(tmp_path / "show.showcue")
    window.workspace.save(path)
    window.open_path(path)
    assert templates.list_recent()[0] == path
    window.fill_recent_menu()
    assert window.recent_menu.actions()[0].text() == "show.showcue"
    window.close()


def test_impostazioni_tastiera_e_conflitti():
    from PySide6.QtGui import QKeySequence
    from showsuite.cue.model import Workspace
    from showsuite.ui.cue_window import SettingsDialog
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    workspace = Workspace("K")
    dialog = SettingsDialog(workspace)
    assert dialog.keyboard_editors["go"].keySequence().toString() == "Space"
    assert dialog.keyboard_conflicts() == []
    dialog.keyboard_editors["pause"].setKeySequence(QKeySequence("Space"))
    assert dialog.keyboard_conflicts() == [("go", "pause", "Space")]
    dialog.keyboard_editors["pause"].setKeySequence(QKeySequence("H"))
    dialog.apply()
    assert workspace.settings["keyboard_controls"]["pause"] == "H" and workspace.settings["keyboard_controls"]["go"] == "Space"


def test_capture_midi_e_osc_nel_dialogo():
    from showsuite.cue.engine import Runtime
    from showsuite.cue.model import Workspace
    from showsuite.cue.triggers import TriggerManager
    from showsuite.ui.cue_window import SettingsDialog
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    workspace = Workspace("C")
    manager = TriggerManager(Runtime(workspace))
    dialog = SettingsDialog(workspace, None, manager)
    dialog.toggle_capture("midi", 0)
    assert dialog.controls_table.item(0, 2).text() == "Waiting..."
    dialog.toggle_capture("midi", 0)
    assert dialog.controls_table.item(0, 2).text() == "any" and manager.midi_capture is None
    dialog.toggle_capture("midi", 0)
    manager.midi_in(bytes([0x90, 61, 99]))
    QApplication.processEvents()
    assert dialog.controls_table.cellWidget(0, 1).currentData() == "note_on"
    assert dialog.controls_table.item(0, 2).text() == "61" and dialog.controls_table.item(0, 3).text() == "99"
    dialog.toggle_capture("osc", 1)
    assert dialog.controls_table.item(1, 4).text() == "Waiting..."
    assert manager.osc_control("/mio/preview") == True
    QApplication.processEvents()
    assert dialog.controls_table.item(1, 4).text() == "/mio/preview"
    dialog.apply()
    assert workspace.settings["osc_controls"] == {"preview": "/mio/preview"}
    assert workspace.settings["musical_midi_controls"]["go"] == {"status": "note_on", "byte1": "61", "byte2": "99"}


def test_impostazioni_collaborazione_roundtrip(qapp_free=None):
    from showsuite.ui.cue_window import SettingsDialog
    from showsuite.cue.model import Workspace
    workspace = Workspace("C")
    workspace.settings["collaboration"]["collaborators"] = [
        {"name": "Ada", "machine_id": "A1", "address": "10.0.0.2", "view": True, "edit": False, "control": False}]
    dialog = SettingsDialog(workspace)
    dialog.collab_allow.setChecked(True)
    dialog.collab_port.setValue(53200)
    dialog.collab_default["edit"].setChecked(True)
    from PySide6.QtCore import Qt
    dialog.collab_table.item(0, 5).setCheckState(Qt.Checked)
    dialog.apply()
    settings = workspace.settings["collaboration"]
    assert settings["allow"] == True and settings["port"] == 53200
    assert settings["default_permissions"] == ["view", "edit"]
    assert settings["collaborators"][0]["control"] == True and settings["collaborators"][0]["machine_id"] == "A1"
    dialog.collab_table.removeRow(0)
    dialog.apply()
    assert workspace.settings["collaboration"]["collaborators"] == []
    dialog.close()


def test_richiesta_collaboratore_da_thread_di_rete(monkeypatch):
    import threading
    from showsuite.ui.cue_window import CueWindow
    window = CueWindow()
    monkeypatch.setattr(window, "_prompt_collaborator", lambda name, machine, address: {"view", "edit"})
    result = {}

    def worker():
        result["answer"] = window.ask_collaborator("Ada", "A1", "10.0.0.2")

    thread = threading.Thread(target=worker)
    thread.start()
    from PySide6.QtWidgets import QApplication
    import time
    deadline = time.monotonic() + 5.0
    while thread.is_alive() and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    thread.join(1.0)
    assert result["answer"] == {"view", "edit"}
    window.close()
