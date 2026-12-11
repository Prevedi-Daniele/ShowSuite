import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from showsuite.cue.engine import ManualClock, Runtime
from showsuite.cue.model import TYPE_AUDIO, TYPE_WAIT, Workspace


def make():
    workspace = Workspace("A")
    first = workspace.new_cue(TYPE_WAIT, name="Attesa")
    first.duration = 10.0
    second = workspace.new_cue(TYPE_AUDIO, name="Brano")
    second.params["file_target"] = "/non/esiste.wav"
    runtime = Runtime(workspace, ManualClock(), check_files=True)
    return workspace, runtime, first, second


def test_righe_active_cues():
    from showsuite.ui.cue_active import active_rows
    workspace, runtime, first, second = make()
    assert active_rows(runtime) == []
    runtime.start_cue(first)
    runtime.advance(2.0)
    rows = active_rows(runtime)
    assert len(rows) == 1 and rows[0]["phase"] == "In corso" and rows[0]["elapsed"] == pytest.approx(2.0)
    runtime.pause_cue(first)
    assert active_rows(runtime)[0]["phase"] == "In pausa"


def test_righe_avvisi_per_cue_broken():
    from showsuite.ui.cue_active import warning_rows
    workspace, runtime, first, second = make()
    rows = warning_rows(runtime)
    assert [row["cue"] for row in rows] == [second]
    assert rows[0]["reason"] != ""


def test_finestra_active_cues_comandi():
    from PySide6.QtWidgets import QApplication
    from showsuite.ui.cue_active import ActiveCuesWindow, WarningsWindow
    QApplication.instance() or QApplication([])
    workspace, runtime, first, second = make()
    runtime.start_cue(first)
    window = ActiveCuesWindow(runtime)
    window.refresh()
    assert window.table.rowCount() == 1
    window.table.selectRow(0)
    window.pause_selected()
    assert runtime.status(first)["paused"] == True
    window.resume_selected()
    window.stop_selected()
    assert runtime.is_running(first) == False
    assert WarningsWindow(runtime).table.rowCount() == 1


def test_active_cues_ordine_di_avvio_e_cart_troppo_piccolo():
    from showsuite.cue.model import TYPE_CART, TYPE_WAIT
    from showsuite.ui.cue_active import active_rows
    workspace, runtime, first, unused = make()
    second = workspace.new_cue(TYPE_WAIT, name="Seconda")
    second.duration = 10.0
    runtime.start_cue(second)
    runtime.start_cue(first)
    assert [row["cue"] for row in active_rows(runtime)] == [second, first]
    workspace.settings["active_cues_sort"] = "newest_first"
    assert [row["cue"] for row in active_rows(runtime)] == [first, second]
    cart = workspace.lists[0]
    cart.cue_type = TYPE_CART
    cart.params.update({"rows": 2, "columns": 2})
    child = workspace.new_cue(TYPE_WAIT, parent=cart)
    child.cart_row, child.cart_column = 3, 1
    assert "troppo piccolo" in runtime.broken_reason(cart)
    workspace.set_cart_size(cart, 20, 20)
    assert cart.params["rows"] == 15 and cart.params["columns"] == 15


def test_avvisi_flaggati_non_bloccanti_e_nascondere():
    from PySide6.QtWidgets import QApplication
    from showsuite.cue.model import TYPE_CAMERA, TYPE_MIC, TYPE_WAIT
    from showsuite.ui.cue_active import WarningsWindow, warning_rows
    QApplication.instance() or QApplication([])
    workspace = Workspace("W")
    flagged = workspace.new_cue(TYPE_WAIT)
    flagged.flagged = True
    mic = workspace.new_cue(TYPE_MIC)
    effect_cue = workspace.new_cue(TYPE_WAIT)
    effect_cue.params["audio_fx"] = [{"type": "plugin", "path": "/non/esiste.vst3", "enabled": True}]
    runtime = Runtime(workspace, ManualClock())
    kinds = sorted((row["kind"], row["reason"]) for row in warning_rows(runtime))
    assert ("flagged", "cue con flag") in kinds
    assert any(kind == "soft" and "ingresso" in reason for kind, reason in kinds)
    assert any(kind == "soft" and "plugin audio mancante" in reason for kind, reason in kinds)
    window = WarningsWindow(runtime)
    count = window.table.rowCount()
    window.table.selectRow(0)
    window.toggle_hidden_selected()
    assert window.table.rowCount() == count - 1
    window.show_hidden.setChecked(True)
    assert window.table.rowCount() == count and "(nascosto)" in window.table.item(0, 3).text()
    requested = []
    window.inspect_requested.connect(requested.append)
    window.table.selectRow(0)
    window.inspect_selected()
    assert len(requested) == 1


def test_mic_con_patch_ingresso_insufficiente_e_audio_illeggibile_sono_rotti(tmp_path):
    from showsuite.cue.model import TYPE_AUDIO, TYPE_MIC
    workspace = Workspace("W")
    workspace.patches["audio_input"] = [{"name": "R", "device": "Scheda", "first_channel": 1, "channels": 2}]
    mic = workspace.new_cue(TYPE_MIC)
    runtime = Runtime(workspace, ManualClock())
    assert runtime.broken_reason(mic) == ""
    mic.params["audio_input_patch"] = 3
    assert "patch d'ingresso" in runtime.broken_reason(mic)
    mic.params["audio_input_patch"] = 1
    mic.params["channels"] = 3
    assert "abbastanza canali" in runtime.broken_reason(mic)
    bad = tmp_path / "x.wav"
    bad.write_bytes(b"niente")
    audio = workspace.new_cue(TYPE_AUDIO)
    audio.params["file_target"] = str(bad)
    runtime.check_files = True
    assert "non leggibile" in runtime.broken_reason(audio)
