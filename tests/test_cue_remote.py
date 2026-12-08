import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from showsuite.cue import collab
from showsuite.ui.cue_remote import RemoteWindow
from tests.test_cue_collab import connect, make_primary, wait_until


def pump(condition, seconds=3.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return condition()


def open_window(permissions):
    workspace, runtime, primary, first, second = make_primary(ask_before=False)
    workspace.settings["collaboration"]["default_permissions"] = permissions
    remote = connect(primary)
    window = RemoteWindow(remote)
    window.start()
    return workspace, runtime, primary, first, second, remote, window


def finish(primary, window):
    window.close()
    primary.stop()


def test_remote_mostra_i_cue_e_lo_stato():
    workspace, runtime, primary, first, second, remote, window = open_window(["view"])
    assert window.tree.topLevelItemCount() == 1
    runtime.start_cue(first)
    assert pump(lambda: window._items[first.unique_id].text(0) == "▶")
    assert window.buttons["go"].isEnabled() == False
    finish(primary, window)


def test_remote_modifica_nome_con_permesso_edit():
    workspace, runtime, primary, first, second, remote, window = open_window(["view", "edit"])
    item = window._items[first.unique_id]
    item.setText(2, "Rinominato")
    assert pump(lambda: first.name == "Rinominato")
    finish(primary, window)


def test_remote_senza_edit_ripristina_il_nome():
    workspace, runtime, primary, first, second, remote, window = open_window(["view"])
    window._items[first.unique_id].setText(2, "Abusivo")
    QApplication.processEvents()
    assert first.name == "Uno"
    assert window._items[first.unique_id].text(2) == "Uno"
    finish(primary, window)


def test_remote_controllo_go_e_stop_sul_cue_selezionato():
    workspace, runtime, primary, first, second, remote, window = open_window(["view", "control"])
    window._items[second.unique_id].setSelected(True)
    replies = window.control("load")
    assert replies is not None
    replies = window.control("go")
    assert replies is not None
    window.tree.clearSelection()
    window._items[first.unique_id].setSelected(True)
    replies = window.control("pause")
    assert replies is not None
    finish(primary, window)


def test_remote_selezione_visibile_agli_altri():
    workspace, runtime, primary, first, second, remote, window = open_window(["view"])
    other = connect(primary, "Altro")
    window._items[first.unique_id].setSelected(True)
    assert wait_until(lambda: other.selections.get("Mario") == [first.unique_id])
    other.close()
    finish(primary, window)


def test_dialogo_connessione_cerca_in_rete():
    from showsuite.ui.cue_remote import ConnectDialog
    dialog = ConnectDialog()
    dialog.browse_backend = lambda timeout: [{"name": "Teatro", "host": "10.0.0.5", "port": 53123}]
    dialog.search()
    assert dialog.host_edit.text() == "10.0.0.5" and dialog.port_spin.value() == 53123
    assert dialog.values() == ("10.0.0.5", 53123, "Collaboratore")
    assert dialog.full_check.isChecked() == True


def make_editor(permissions):
    from showsuite.ui.cue_remote import RemoteEditor
    workspace, runtime, primary, first, second = make_primary(ask_before=False)
    workspace.settings["collaboration"]["default_permissions"] = permissions
    remote = connect(primary)
    editor = RemoteEditor(remote)
    return workspace, runtime, primary, first, second, remote, editor


def test_editor_completo_mostra_i_cue_e_inoltra_start():
    workspace, runtime, primary, first, second, remote, editor = make_editor(["view", "control"])
    assert editor.window.tree.topLevelItemCount() >= 1
    assert editor.runtime.start_cue(first) == True
    assert pump(lambda: runtime.is_active(first))
    assert pump(lambda: editor.runtime.is_active(first))
    editor.runtime.stop_cue(first)
    assert pump(lambda: runtime.is_active(first) == False)
    editor.close()
    primary.stop()


def test_editor_completo_go_playhead_e_panic():
    workspace, runtime, primary, first, second, remote, editor = make_editor(["view", "control"])
    editor.runtime.set_playhead(second)
    assert pump(lambda: runtime.playhead() is second)
    assert pump(lambda: editor.runtime.playhead() is not None and editor.runtime.playhead().unique_id == second.unique_id)
    assert editor.runtime.go() == True
    assert pump(lambda: runtime.is_active(second))
    editor.runtime.hard_stop_all()
    assert pump(lambda: runtime.is_active(second) == False)
    assert [cue.unique_id for cue in editor.runtime.active_cues()] == []
    editor.close()
    primary.stop()


def test_editor_completo_modifiche_arrivano_al_primary_solo_con_edit():
    workspace, runtime, primary, first, second, remote, editor = make_editor(["view", "edit"])
    editor.remote.workspace.find_by_id(first.unique_id).pre_wait = 2.5
    editor.tick()
    assert pump(lambda: first.pre_wait == 2.5)
    editor.close()
    primary.stop()
    workspace, runtime, primary, first, second, remote, editor = make_editor(["view"])
    editor.remote.workspace.find_by_id(first.unique_id).pre_wait = 9.0
    editor.tick()
    assert first.pre_wait != 9.0
    assert editor.remote.workspace.find_by_id(first.unique_id).pre_wait != 9.0
    editor.close()
    primary.stop()


def test_editor_completo_ricarica_albero_alle_modifiche_del_primary():
    workspace, runtime, primary, first, second, remote, editor = make_editor(["view"])
    first.name = "Ricevuto"
    assert wait_until(lambda: editor.change_pending == True)
    editor.tick()
    assert editor.window._items[first.unique_id].text(2).endswith("Ricevuto")
    editor.close()
    primary.stop()
