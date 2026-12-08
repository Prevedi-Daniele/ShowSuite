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
