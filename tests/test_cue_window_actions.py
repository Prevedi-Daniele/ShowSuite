import os

import numpy
import pytest
import soundfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from showsuite.cue.engine import ManualClock, Runtime
from showsuite.cue.model import TYPE_AUDIO, TYPE_GROUP, TYPE_VIDEO, TYPE_WAIT, Workspace


def make_window():
    from PySide6.QtWidgets import QApplication
    from showsuite.ui.cue_window import CueWindow
    QApplication.instance() or QApplication([])
    workspace = Workspace("Demo")
    return CueWindow(workspace, Runtime(workspace, ManualClock()))


def select(window, cues):
    window.tree.clearSelection()
    for cue in cues:
        window._items[cue.unique_id].setSelected(True)


def test_copia_incolla_taglia_creano_cue_nuovi_senza_numero_duplicato():
    window = make_window()
    window.add_cue(TYPE_WAIT)
    window.add_cue(TYPE_WAIT)
    first, second = window.workspace.active_list().children
    select(window, [first])
    window.copy_selected()
    select(window, [second])
    window.paste_cues()
    children = window.workspace.active_list().children
    assert len(children) == 3 and children[2].cue_type == TYPE_WAIT
    assert children[2].unique_id not in (first.unique_id, second.unique_id) and children[2].number == ""
    select(window, [children[2]])
    window.cut_selected()
    assert len(window.workspace.active_list().children) == 2
    window.paste_cues()
    assert len(window.workspace.active_list().children) == 3
    window.close()


def test_incolla_dentro_un_group_e_senza_copiare_i_figli_due_volte():
    window = make_window()
    window.add_cue(TYPE_GROUP)
    group = window.workspace.active_list().children[0]
    window.add_cue(TYPE_WAIT)
    child = group.children[0]
    data = window.workspace.copy_cues_data([group, child])
    assert len(data) == 1 and len(data[0]["children"]) == 1
    select(window, [group])
    window._clipboard_payload([child])
    window.paste_cues()
    assert len(group.children) == 2
    window.close()


def test_modifica_in_linea_di_nome_pre_wait_e_numero():
    window = make_window()
    window.add_cue(TYPE_WAIT)
    cue = window.workspace.active_list().children[0]
    item = window._items[cue.unique_id]
    window._editing_cue_id = cue.unique_id
    item.setText(2, "Buio")
    window._item_edited(item, 2)
    assert cue.name == "Buio"
    item = window._items[cue.unique_id]
    window._editing_cue_id = cue.unique_id
    item.setText(4, "0:02")
    window._item_edited(item, 4)
    assert cue.pre_wait == 2.0
    item = window._items[cue.unique_id]
    window._editing_cue_id = cue.unique_id
    item.setText(1, "7")
    window._item_edited(item, 1)
    assert cue.number == "7"
    window.close()


def test_doppio_clic_su_colonna_non_modificabile_avvia_il_cue():
    window = make_window()
    window.add_cue(TYPE_WAIT)
    cue = window.workspace.active_list().children[0]
    window._item_double_clicked(window._items[cue.unique_id], 8)
    assert window.runtime.is_active(cue) == True
    window.close()


def test_trascinare_file_crea_cue_per_tipo_e_cartelle_si_espandono(tmp_path):
    window = make_window()
    audio = tmp_path / "b.wav"
    soundfile.write(str(audio), numpy.zeros((4800, 2), dtype="float32"), 48000)
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")
    (tmp_path / "note.txt").write_text("no")
    window._files_dropped([str(tmp_path)], None)
    children = window.workspace.active_list().children
    assert [cue.cue_type for cue in children] == [TYPE_VIDEO, TYPE_AUDIO]
    assert children[1].params["file_target"] == str(audio)
    window.close()


def test_trascinare_un_file_sul_cue_ne_cambia_il_target(tmp_path):
    window = make_window()
    window.add_cue(TYPE_AUDIO)
    cue = window.workspace.active_list().children[0]
    path = tmp_path / "c.wav"
    soundfile.write(str(path), numpy.zeros((4800, 2), dtype="float32"), 48000)
    window._files_dropped([str(path)], window._items[cue.unique_id])
    assert cue.params["file_target"] == str(path) and len(window.workspace.active_list().children) == 1
    window.close()


def test_selettore_file_dell_inspector_imposta_il_target(tmp_path):
    window = make_window()
    window.add_cue(TYPE_AUDIO)
    cue = window.workspace.active_list().children[0]
    path = tmp_path / "d.wav"
    soundfile.write(str(path), numpy.zeros((48000, 1), dtype="float32"), 48000)
    window.inspector.file_bar.chosen.emit(str(path))
    assert cue.params["file_target"] == str(path)
    assert "1.00 s" in window.inspector.file_bar.label.text() and "1 can." in window.inspector.file_bar.label.text()
    window.close()


def test_chiusura_chiede_di_salvare_solo_se_richiesto_e_modificato(monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    window = make_window()
    window.workspace.modified = True
    assert window.confirm_save_on_close() == True
    window.ask_save_on_close = True
    monkeypatch.setattr(QMessageBox, "question", lambda *arguments, **keywords: QMessageBox.Cancel)
    assert window.confirm_save_on_close() == False
    monkeypatch.setattr(QMessageBox, "question", lambda *arguments, **keywords: QMessageBox.Discard)
    assert window.confirm_save_on_close() == True
    window.workspace.modified = False
    assert window.confirm_save_on_close() == True
    window.close()


def test_titolo_finestra_con_indicatore_modifiche_e_standby():
    window = make_window()
    window.add_cue(TYPE_WAIT)
    window.update_status()
    assert window.windowTitle().startswith("Demo") and window.windowTitle().endswith("•")
    assert window.standby_label.text() != "—"
    window.workspace.modified = False
    window.update_status()
    assert window.windowTitle().endswith("•") == False
    window.close()


def test_rinomina_ed_elimina_lista():
    window = make_window()
    window.add_list(False)
    assert len(window.workspace.lists) == 2
    container = window.workspace.active_list()
    window.workspace.rename_list(container, "Atto 2")
    assert container.name == "Atto 2"
    window.workspace.delete_list(container)
    assert len(window.workspace.lists) == 1
    window.close()


def test_scorciatoie_di_salvataggio_apertura_e_annulla():
    window = make_window()
    shortcuts = {}
    for menu_action in window.menuBar().actions():
        for action in menu_action.menu().actions():
            if action.shortcut().toString() != "":
                shortcuts[action.shortcut().toString()] = action.text()
    for key in ("Ctrl+S", "Ctrl+O", "Ctrl+Z", "Ctrl+C", "Ctrl+V", "Ctrl+X", "Ctrl+Shift+S"):
        assert key in shortcuts, key
    window.close()


def test_modifica_multipla_applica_solo_i_campi_cambiati_e_blocca_tempi_non_validi():
    window = make_window()
    window.add_cue(TYPE_WAIT)
    window.add_cue(TYPE_WAIT)
    first, second = window.workspace.active_list().children
    select(window, [first, second])
    panel = window.inspector.batch_panel
    assert window.inspector.batch_panel.isHidden() == False and "2 cue" in window.inspector.title.text()
    panel.color.setCurrentIndex(panel.color.findData("red"))
    panel.armed.setCurrentIndex(panel.armed.findData(False))
    panel.pre_wait.setText("abc")
    panel.apply()
    assert first.color == "none" and panel.error.text() != ""
    panel.pre_wait.setText("0:03")
    panel.apply()
    assert first.color == second.color == "red" and first.armed == second.armed == False
    assert first.pre_wait == second.pre_wait == 3.0 and first.post_wait == 0.0
    select(window, [first])
    assert window.inspector.batch_panel.isHidden() == True
    window.close()
