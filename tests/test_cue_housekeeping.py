import datetime
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from showsuite.cue import housekeeping
from showsuite.cue.model import Workspace


def saved_workspace(tmp_path):
    workspace = Workspace("H")
    workspace.new_cue("wait")
    workspace.save(str(tmp_path / "show.showcue"))
    return workspace


def test_backup_prima_del_salvataggio_uno_al_minuto(tmp_path):
    workspace = saved_workspace(tmp_path)
    moment = datetime.datetime(2026, 12, 2, 10, 0, 5)
    first = housekeeping.backup_existing_file(workspace.path, moment)
    assert os.path.basename(first) == "show (Backup 2026-12-02_100005).showcue-backup"
    second = housekeeping.backup_existing_file(workspace.path, moment.replace(second=40))
    directory = housekeeping.backup_directory(workspace.path)
    assert os.listdir(directory) == [os.path.basename(second)]
    assert housekeeping.backup_existing_file(str(tmp_path / "manca.showcue")) is None


def test_backup_stato_attuale_richiede_salvataggio(tmp_path):
    assert housekeeping.backup_current_state(Workspace("N")) is None
    workspace = saved_workspace(tmp_path)
    workspace.new_cue("wait")
    path = housekeeping.backup_current_state(workspace, datetime.datetime(2026, 12, 2, 10, 0, 0))
    assert len(list(Workspace.load(path).all_cues())) == len(list(workspace.all_cues()))


def make_backups(tmp_path, moments):
    workspace = saved_workspace(tmp_path)
    directory = housekeeping.backup_directory(workspace.path)
    os.makedirs(directory, exist_ok=True)
    for moment in moments:
        open(os.path.join(directory, housekeeping.backup_name(workspace.path, moment)), "w").write("{}")
    return workspace, directory



def test_rotazione_backup(tmp_path):
    now = datetime.datetime(2026, 12, 2, 12, 0, 0)
    moments = [now - datetime.timedelta(minutes=minute) for minute in range(1, 31)]          # 30 nell'ultima ora
    moments += [now - datetime.timedelta(hours=2, minutes=minute) for minute in (0, 10, 20)]  # stessa ora
    moments += [now - datetime.timedelta(days=3, minutes=minute) for minute in (0, 30)]       # stesso giorno
    workspace, directory = make_backups(tmp_path, moments)
    removed = housekeeping.rotate_backups(workspace.path, now)
    left = sorted(os.listdir(directory))
    assert len(removed) == 10 + 1 + 1
    assert len(left) == 20 + 2 + 1
    assert housekeeping.backup_name(workspace.path, now - datetime.timedelta(minutes=1)) in left
    assert housekeeping.backup_name(workspace.path, now - datetime.timedelta(minutes=30)) not in left
    assert housekeeping.rotate_backups(str(tmp_path / "altro.showcue"), now) == []


def test_autosaver(tmp_path):
    workspace = saved_workspace(tmp_path)
    saver = housekeeping.AutoSaver(workspace)
    assert saver.tick(0.0) is None
    workspace.settings["autosave_seconds"] = 10
    assert saver.tick(1.0) is None
    workspace.modified = True
    assert saver.tick(2.0) is None and saver.tick(8.0) is None
    path = saver.tick(12.5)
    assert path is not None and os.path.exists(path)
    assert saver.tick(13.0) is None
    workspace.settings["backup_auto"] = False
    assert saver.tick(100.0) is None
    workspace.settings["backup_auto"] = True
    workspace.path = ""
    assert saver.tick(200.0) is None


def test_copia_media_nel_progetto(tmp_path):
    workspace = saved_workspace(tmp_path)
    source = tmp_path / "fuori" / "brano.wav"
    source.parent.mkdir()
    source.write_bytes(b"audio")
    audio = workspace.new_cue("audio")
    audio.params["file_target"] = str(source)
    assert housekeeping.copy_media_files(workspace) == 1
    copied = audio.params["file_target"]
    assert copied == str(tmp_path / "show media" / "audio" / "brano.wav") and open(copied, "rb").read() == b"audio"
    assert housekeeping.copy_media_files(workspace) == 0
    other = workspace.new_cue("audio")
    other.params["file_target"] = str(source)
    assert housekeeping.copy_media_files(workspace) == 1 and other.params["file_target"] == copied
    different = tmp_path / "altro" / "brano.wav"
    different.parent.mkdir()
    different.write_bytes(b"diverso")
    third = workspace.new_cue("audio")
    third.params["file_target"] = str(different)
    housekeeping.copy_media_files(workspace)
    assert third.params["file_target"].endswith("brano 2.wav")
    assert housekeeping.copy_media_files(Workspace("senza percorso")) == 0


def test_finestra_salva_apri_chiudi_e_tasto(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication, QMessageBox
    from showsuite.ui.cue_window import CueWindow
    QApplication.instance() or QApplication([])
    workspace = saved_workspace(tmp_path)
    cue = workspace.new_cue("wait")
    cue.number = "9"
    workspace.settings.update({"start_cue_on_open": True, "open_cue_number": "9", "prompt_cue_on_close": True,
                               "close_cue_number": "9", "display_size": "large"})
    window = CueWindow(workspace)
    try:
        check_window(window, workspace, cue, tmp_path, monkeypatch)
    finally:
        workspace.settings["prompt_cue_on_close"] = False


def check_window(window, workspace, cue, tmp_path, monkeypatch):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QMessageBox
    assert window.tree.font().pointSize() == 16
    assert window.run_open_cue() == True
    assert window.runtime.status(cue)["running"] == True
    window.runtime.hard_stop_all()
    monkeypatch.setattr(QMessageBox, "question", lambda *arguments, **keywords: QMessageBox.Cancel)
    assert window.confirm_close_cue() == False
    monkeypatch.setattr(QMessageBox, "question", lambda *arguments, **keywords: QMessageBox.Yes)
    assert window.confirm_close_cue() == True and window.runtime.status(cue)["running"] == True
    workspace.settings["copy_media"] = True
    audio = workspace.new_cue("audio")
    source = tmp_path / "x.wav"
    source.write_bytes(b"1")
    audio.params["file_target"] = str(source)
    window.save_workspace()
    assert "show media" in audio.params["file_target"]
    assert len(os.listdir(housekeeping.backup_directory(workspace.path))) == 1
    workspace.settings["key_up"] = True
    window.services.triggers.key_event = lambda sequence, down: (window.__dict__.setdefault("pressed", []).append(sequence) if down == True else None) or True
    press = QKeyEvent(QEvent.KeyPress, Qt.Key_Space, Qt.NoModifier)
    window.keyPressEvent(press)
    window.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Space, Qt.NoModifier))
    assert window.pressed == ["Space"]
    window.keyReleaseEvent(QKeyEvent(QEvent.KeyRelease, Qt.Key_Space, Qt.NoModifier))
    window.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Space, Qt.NoModifier))
    assert window.pressed == ["Space", "Space"]
