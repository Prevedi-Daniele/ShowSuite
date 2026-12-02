import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from showsuite.cue.model import GROUP_PLAYLIST, Workspace
from showsuite.ui.cue_window import CueWindow


def make_window():
    QApplication.instance() or QApplication([])
    workspace = Workspace("M")
    first = workspace.new_cue("wait")
    first.number = "1"
    second = workspace.new_cue("start")
    second.number = "2"
    second.target_id = first.unique_id
    return workspace, CueWindow(workspace), first, second


def test_impostazioni_checkable_si_salvano():
    workspace, window, first, second = make_window()
    menu = window.tools_menu
    assert workspace.settings.get("always_audition", False) == False
    menu.audition_action.setChecked(True)
    menu.live_fade_action.setChecked(False)
    assert workspace.settings["always_audition"] == True and workspace.settings["live_fade_preview"] == False


def test_elimina_numeri_e_salta_al_target():
    workspace, window, first, second = make_window()
    window.select_cue_by_id(second.unique_id)
    window.tools_menu.jump_to_targets()
    assert window.selected_cues() == [first]
    window.select_cues_by_ids([first.unique_id, second.unique_id])
    window.tools_menu.delete_numbers()
    assert first.number == "" and second.number == ""
    window.tools_menu.jump_to_targets()
    assert window.status_label.text() == "Nessun target" or window.selected_cues() != []


def test_cue_correlati_evidenziati():
    workspace, window, first, second = make_window()
    window.tools_menu.highlight_action.setChecked(True)
    window.select_cue_by_id(first.unique_id)
    assert window.tools_menu.related_ids == [second.unique_id]
    window.tools_menu.highlight_action.setChecked(False)
    assert window.tools_menu.related_ids == []


def test_registrazione_sequenza_da_menu(monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    workspace, window, first, second = make_window()
    monkeypatch.setattr(QInputDialog, "getItem", lambda *arguments, **keywords: ("Timeline", True))
    window.tools_menu.toggle_recording()
    assert window.tools_menu.recorder.recording == True
    window.runtime.start_cue(first, origin="go")
    window.tools_menu.toggle_recording()
    groups = [cue for cue in workspace.all_cues() if cue.cue_type == "group"]
    assert len(groups) == 1 and groups[0].children[0].target_id == first.unique_id
    assert window.tools_menu.recorder.recording == False
    monkeypatch.setattr(QInputDialog, "getItem", lambda *arguments, **keywords: ("Start First", False))
    window.tools_menu.toggle_recording()
    assert window.tools_menu.recorder.recording == False


def test_shuffle_file_mancanti_e_fade(tmp_path):
    workspace, window, first, second = make_window()
    group = workspace.new_cue("group")
    group.params["group_mode"] = GROUP_PLAYLIST
    for number in range(6):
        workspace.new_cue("wait", group)
    window.refresh_tree()
    window.select_cue_by_id(group.unique_id)
    window.tools_menu.shuffle_group()
    audio = workspace.new_cue("audio")
    audio.params["file_target"] = "/non/esiste/brano.wav"
    (tmp_path / "brano.wav").write_bytes(b"x")
    window.refresh_tree()
    window.tools_menu.search_missing_files(str(tmp_path))
    assert audio.params["file_target"] == str(tmp_path / "brano.wav")
    assert "Ricollegati 1 su 1" in window.status_label.text()
    audio.params["levels"] = {"main": -3.0}
    fade = workspace.new_cue("fade")
    fade.target_id = audio.unique_id
    window.refresh_tree()
    window.select_cue_by_id(fade.unique_id)
    window.tools_menu.set_levels_from_target()
    assert fade.params["levels"] == {"main": -3.0}
    window.tools_menu.revert_fade()
    assert window.status_label.text() == "Azione del Fade annullata"
    window.select_cue_by_id(audio.unique_id)
    window.tools_menu.paste_levels()
    assert window.status_label.text() == "Copia prima un cue (Copia proprietà)"
    window.copy_properties()
    window.tools_menu.paste_levels()
    assert "su 1 cue" in window.status_label.text()
