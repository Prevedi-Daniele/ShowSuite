import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from showsuite.cue.model import TYPE_AUDIO, Workspace
from PySide6.QtCore import Qt


def make_cue():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    workspace = Workspace("E")
    cue = workspace.new_cue(TYPE_AUDIO)
    cue.params["media_channels"] = 2
    return workspace, cue


def test_matrice_default_e_modifica_materializza_la_diagonale():
    from showsuite.ui.cue_editors import LevelsEditor
    workspace, cue = make_cue()
    editor = LevelsEditor(workspace)
    editor.load(cue)
    assert editor.crosspoint(0, 0) == 0.0 and editor.crosspoint(0, 1) <= -100
    editor.table.item(0, 1).setText("-6")
    assert cue.params["levels"]["1/2"] == -6.0
    assert cue.params["levels"]["1/1"] == 0.0 and cue.params["levels"]["2/2"] == 0.0
    editor.table.item(1, 1).setText("-inf")
    assert cue.params["levels"]["2/2"] <= -100
    editor.reset_matrix()
    assert [key for key in cue.params["levels"] if "/" in key] == []


def test_matrice_valore_non_valido_ripristina_la_cella():
    from showsuite.ui.cue_editors import LevelsEditor
    workspace, cue = make_cue()
    editor = LevelsEditor(workspace)
    editor.load(cue)
    editor.table.item(0, 0).setText("abc")
    assert editor.table.item(0, 0).text() == "0"
    assert "levels" not in cue.params or "1/1" not in cue.params["levels"]


def test_main_trim_e_numero_di_uscite_dalla_patch():
    from showsuite.ui.cue_editors import LevelsEditor
    workspace, cue = make_cue()
    workspace.patches["audio"] = [{"name": "A", "first_channel": 1, "channels": 4}]
    editor = LevelsEditor(workspace)
    editor.load(cue)
    assert editor.table.columnCount() == 4
    editor.main.setValue(-3.0)
    editor.trim.setValue(2.0)
    assert cue.params["levels"]["main"] == -3.0 and cue.params["trim"] == 2.0


def test_slice_editor_aggiunge_ordina_e_infinito():
    from showsuite.ui.cue_editors import SliceEditor
    workspace, cue = make_cue()
    cue.params["media_duration"] = 10.0
    editor = SliceEditor()
    editor.load(cue)
    editor.add_slice()
    editor.table.item(0, 0).setText("7")
    editor.add_slice()
    editor.table.item(1, 0).setText("3")
    editor.table.item(1, 1).setText("∞")
    assert cue.params["slices"] == [{"time": 3.0, "play_count": "inf"}, {"time": 7.0, "play_count": 1}]
    editor.table.item(1, 1).setText("0")
    assert cue.params["slices"][0] == {"time": 3.0, "play_count": 0}
    editor.table.setCurrentCell(0, 0)
    editor.remove_selected()
    assert len(cue.params["slices"]) == 1
    editor.rate.setValue(2.0)
    editor.loop.setChecked(True)
    assert cue.params["rate"] == 2.0 and cue.params["infinite_loop"] == True


def test_envelope_editor_punti_ordinati_e_abilitazione():
    from showsuite.ui.cue_editors import EnvelopeEditor
    workspace, cue = make_cue()
    editor = EnvelopeEditor()
    editor.load(cue)
    editor.add_point()
    editor.add_point()
    editor.table.item(0, 0).setText("5")
    editor.table.item(0, 1).setText("-12")
    editor.enabled.setChecked(True)
    fade = cue.params["integrated_fade"]
    assert fade["enabled"] == True
    assert fade["points"] == [[2.0, 0.0], [5.0, -12.0]] or fade["points"] == [[1.0, 0.0], [5.0, -12.0]]
    editor.table.setCurrentCell(0, 0)
    editor.remove_selected()
    assert len(cue.params["integrated_fade"]["points"]) == 1


def test_inspector_mostra_le_schede_solo_per_cue_audio():
    from showsuite.ui.cue_window import Inspector
    workspace, cue = make_cue()
    inspector = Inspector(workspace)
    inspector.load(cue)
    titles = [inspector.tabs.tabText(index) for index in range(inspector.tabs.count())]
    assert titles[-5:] == ["Livelli", "Slice", "Envelope", "Oggetti", "Effetti audio"]
    other = workspace.new_cue("wait")
    inspector.load(other)
    assert inspector.tabs.count() == 3


def test_network_editor_scrive_i_parametri_e_abilita_il_fade():
    from showsuite.ui.cue_message_editors import NetworkEditor
    from showsuite.cue.model import TYPE_NETWORK
    workspace, cue = make_cue()
    network = workspace.new_cue(TYPE_NETWORK)
    editor = NetworkEditor()
    editor.load(network)
    assert editor.fade_from.isEnabled() == False
    editor.message.setText("/fader $1")
    editor.message.editingFinished.emit()
    editor.kind.setCurrentIndex(editor.kind.findData("udp"))
    editor.fade_type.setCurrentIndex(1)
    editor.fade_to.setValue(0.75)
    editor.curve.kind.setCurrentText("linear")
    assert network.params["message"] == "/fader $1" and network.params["message_kind"] == "udp"
    assert network.params["fade_type"] == 1 and network.params["fade_to"] == 0.75
    assert network.params["curve"]["type"] == "linear"
    assert editor.fade_from.isEnabled() == True


def test_midi_editor_mostra_i_campi_del_tipo_e_scrive():
    from showsuite.ui.cue_message_editors import MidiEditor
    from showsuite.cue.model import TYPE_MIDI
    workspace, cue = make_cue()
    midi = workspace.new_cue(TYPE_MIDI)
    editor = MidiEditor()
    editor.show()
    editor.load(midi)
    assert editor.visible_group() == "voice" and editor.channel.isVisible() == True and editor.raw.isVisible() == False
    editor.channel.setValue(5)
    editor.end_value.setText("100")
    editor.end_value.editingFinished.emit()
    assert midi.params["channel"] == 5 and midi.params["end_value"] == 100
    editor.message_type.setCurrentIndex(1)
    assert midi.params["message_type"] == 2 and editor.q_number.isVisible() == True and editor.channel.isVisible() == False
    editor.command.setCurrentIndex(editor.command.findData(6))
    assert midi.params["command"] == 6
    editor.message_type.setCurrentIndex(2)
    editor.raw.setText("F0 7F F7")
    editor.raw.editingFinished.emit()
    assert midi.params["raw_string"] == "F0 7F F7" and midi.params["message_type"] == 3


def test_fade_editor_livelli_e_parametri():
    from showsuite.ui.cue_message_editors import FadeEditor
    from showsuite.cue.model import TYPE_FADE
    workspace, cue = make_cue()
    fade = workspace.new_cue(TYPE_FADE)
    editor = FadeEditor()
    editor.load(fade)
    editor.add_level("main", -12.0)
    editor.add_level("1/2", -200.0)
    assert fade.params["levels"] == {"main": -12.0, "1/2": -200.0}
    editor.levels_mode.setCurrentIndex(1)
    editor.do_opacity.setChecked(True)
    editor.opacity.setValue(0.25)
    editor.stop_target.setChecked(True)
    assert fade.params["levels_mode"] == "relative" and fade.params["do_opacity"] == True
    assert fade.params["opacity"] == 0.25 and fade.params["stop_target_when_done"] == True


def test_inspector_schede_per_tipo():
    from showsuite.ui.cue_window import Inspector
    from showsuite.cue.model import TYPE_FADE, TYPE_MIDI, TYPE_NETWORK
    workspace, cue = make_cue()
    inspector = Inspector(workspace)
    for cue_type, title in ((TYPE_NETWORK, "Network"), (TYPE_MIDI, "MIDI"), (TYPE_FADE, "Fade")):
        inspector.load(workspace.new_cue(cue_type))
        assert inspector.tabs.tabText(inspector.tabs.count() - 1) == title


def test_objects_editor_mappa_e_oggetti():
    from showsuite.cue import audiomap
    from showsuite.cue.model import Workspace, TYPE_AUDIO
    from showsuite.ui.cue_editors import ObjectsEditor
    workspace = Workspace("O")
    audio_map = audiomap.new_map("Sala")
    workspace.patches["audio_map"] = [audio_map]
    cue = workspace.new_cue(TYPE_AUDIO)
    editor = ObjectsEditor(workspace)
    editor.load(cue)
    assert editor.map_box.count() == 2
    editor.map_box.setCurrentIndex(1)
    assert cue.params["audio_map"] == audio_map["unique_id"]
    editor.add_object()
    editor.table.item(0, 2).setText("A")
    editor.table.item(0, 3).setText("12,5")
    entry = cue.params["objects"][0]
    assert entry["map_object"] == "A" and entry["x"] == 12.5
    editor.table.item(0, 4).setText("abc")
    assert entry["y"] == 0.0 and editor.table.item(0, 4).text() == "0.0"
    editor.table.setCurrentCell(0, 0)
    editor.remove_object()
    assert cue.params["objects"] == []
    editor.load(cue)
    assert editor.map_box.currentData() == audio_map["unique_id"]


def test_video_effects_editor():
    from showsuite.cue.model import Workspace
    from PySide6.QtCore import Qt
    from showsuite.ui.cue_editors import VideoEffectsEditor
    workspace = Workspace("E")
    cue = workspace.new_cue("video")
    editor = VideoEffectsEditor()
    editor.load(cue)
    editor.effect_box.setCurrentIndex(editor.effect_box.findData("Exposure"))
    editor.add_effect()
    editor.effect_box.setCurrentIndex(editor.effect_box.findData("Gamma"))
    editor.add_effect()
    assert [effect["name"] for effect in cue.params["video_fx"]] == ["Exposure", "Gamma"]
    assert editor.table.item(0, 0).text() == "inputPower"
    editor.table.item(0, 1).setText("2,5")
    assert cue.params["video_fx"][1]["parameters"]["inputPower"] == 2.5
    editor.table.item(0, 1).setText("abc")
    assert editor.table.item(0, 1).text() == "2.5"
    editor.move_effect(-1)
    assert [effect["name"] for effect in cue.params["video_fx"]] == ["Gamma", "Exposure"]
    editor.list.item(0).setCheckState(Qt.Unchecked)
    assert cue.params["video_fx"][0]["enabled"] == False
    editor.reset_effect()
    assert cue.params["video_fx"][0]["parameters"]["inputPower"] == 1.0
    editor.remove_effect()
    assert len(cue.params["video_fx"]) == 1


def test_livelli_silenzio_default_gang_e_trim():
    from showsuite.cue import workflow
    from showsuite.ui.cue_editors import LevelsEditor
    workspace, cue = make_cue()
    editor = LevelsEditor(workspace)
    editor.load(cue)
    editor.set_all_silent()
    assert all(value <= -100 for key, value in cue.params["levels"].items() if "/" in key)
    editor.set_default_levels()
    assert editor.crosspoint(0, 0) == 0.0 and cue.params["levels"]["main"] == 0.0
    editor.gang_button.setChecked(True)
    editor.table.item(0, 0).setText("a")
    editor.table.item(1, 1).setText("a")
    editor.gang_button.setChecked(False)
    editor.table.item(0, 0).setText("-10")
    assert cue.params["levels"]["1/1"] == -10.0 and cue.params["levels"]["2/2"] == -10.0
    editor.trim_table.item(0, 1).setText("-3")
    assert cue.params["trim_outputs"]["2"] == -3.0
    moved = workflow.gang_move(cue, "1/1", 20.0, -10.0)
    assert moved["1/1"] == 12.0 and moved["2/2"] == 12.0


def test_geometry_video_stile_layer_e_rotazione():
    from showsuite.ui.cue_editors import VideoGeometryEditor, euler_to_quaternion, quaternion_to_euler
    workspace = Workspace("V")
    cue = workspace.new_cue("video")
    editor = VideoGeometryEditor()
    editor.load(cue)
    editor.style.setCurrentIndex(1)
    assert cue.params["fill_style"] == "fill" and cue.params["preserve_aspect_ratio"] == True
    editor.style.setCurrentIndex(2)
    assert cue.params["preserve_aspect_ratio"] == False
    editor.layer.setValue(1000)
    editor.spins["rotation_z"].setValue(30.0)
    assert cue.params["layer"] == 1000
    angles = quaternion_to_euler(cue.params["quaternion"])
    assert abs(angles[2] - 30.0) < 1e-6
    assert quaternion_to_euler(euler_to_quaternion(10.0, 20.0, 30.0)) == pytest.approx((10.0, 20.0, 30.0), abs=1e-6)
    editor.mode.setCurrentIndex(1)
    assert cue.params["fill_stage"] == False and editor.style.isEnabled() == False


def test_percorso_2d_del_network_cue():
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from showsuite.ui.cue_message_editors import NetworkEditor, path_flipped, path_reversed, path_rotated
    workspace = Workspace("N")
    cue = workspace.new_cue("network")
    editor = NetworkEditor()
    editor.load(cue)
    canvas = editor.path_canvas
    canvas.resize(200, 200)
    for x, y in ((100, 100), (150, 50)):
        point = QPointF(x, y)
        canvas.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, point, point, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
        canvas.mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, point, point, Qt.LeftButton, Qt.NoButton, Qt.NoModifier))
    assert cue.params["path"] == [[0.0, 0.0], [50.0, 50.0]]
    editor.transform_path(path_reversed)
    assert cue.params["path"] == [[50.0, 50.0], [0.0, 0.0]]
    assert path_flipped([[0, 0], [10, 5]], True) == [[10, 0], [0, 5]]
    assert path_rotated([[0.0, 0.0], [10.0, 0.0]]) == [[5.0, 5.0], [5.0, -5.0]]
    right = QPointF(100, 100)
    canvas.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, right, right, Qt.RightButton, Qt.RightButton, Qt.NoModifier))
    assert cue.params["path"] == [[50.0, 50.0]]


def test_fade_editor_percorso_2d():
    from showsuite.ui.cue_message_editors import FadeEditor
    from showsuite.cue.model import TYPE_FADE
    workspace, cue = make_cue()
    fade = workspace.new_cue(TYPE_FADE)
    editor = FadeEditor()
    editor.load(fade)
    editor.fade_mode.setCurrentIndex(editor.fade_mode.findData("path"))
    editor.path_axis_y.setCurrentIndex(editor.path_axis_y.findData("scale_x"))
    editor.path_canvas.path = [[0.0, 0.0], [50.0, 20.0]]
    editor._path_points_changed()
    editor.path_merge.setValue(25)
    editor.path_smooth.setChecked(True)
    editor.path_loop.setChecked(True)
    assert fade.params["fade_mode"] == "path" and fade.params["path_axes"] == ["translation_x", "scale_x"]
    assert fade.params["path_points"] == [[0.0, 0.0], [50.0, 20.0]]
    assert fade.params["path_merge"] == 25.0 and fade.params["path_smooth"] == True and fade.params["path_loop"] == True


def test_warp_editor_edit_and_keys(qtbot_free=None):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent
    from showsuite.ui.cue_warp_editor import WarpEditor
    region = {"name": "A", "bounds": [0, 0, 200, 100]}
    editor = WarpEditor(region)
    assert region["warp"]["type"] == "perspective"
    editor.columns_spin.setValue(2)
    editor._splits_changed()
    assert len(region["warp"]["points"]) == 6
    editor.canvas.selected = 0
    editor.canvas.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Right, Qt.ShiftModifier))
    assert region["warp"]["points"][0][0] == 10
    editor.canvas.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_D, Qt.NoModifier))
    assert editor.canvas.selected == 1
    editor.type_box.setCurrentIndex(2)
    editor._type_chosen(2)
    assert len(region["warp"]["points"]) == 7 * 4
    editor.reset()
    assert region["warp"]["points"][0] == [0, 0]
    editor.grab().save("/tmp/claude-0/-home-claude/b0255772-cd02-5220-a572-c623bc8cc68e/scratchpad/warp.png")
    editor.close()


def test_audio_effects_editor_aggiunge_modifica_e_sposta():
    from showsuite.cue.model import TYPE_AUDIO, Workspace
    from showsuite.ui.cue_audio_effects import AudioEffectsEditor, new_effect, parameter_rows, set_parameter
    workspace = Workspace("A")
    cue = workspace.new_cue(TYPE_AUDIO)
    editor = AudioEffectsEditor()
    editor.load(cue)
    seen = []
    editor.changed.connect(lambda: seen.append(1))
    editor.kind_box.setCurrentIndex(editor.kind_box.findData("delay"))
    editor.add_effect()
    editor.kind_box.setCurrentIndex(editor.kind_box.findData("builtin"))
    editor.add_effect()
    assert [item["type"] for item in cue.params["audio_fx"]] == ["delay", "builtin"]
    editor.list.setCurrentRow(0)
    editor.table.item(0, 1).setText("0,5")
    assert cue.params["audio_fx"][0]["time"] == 0.5
    editor.table.item(0, 1).setText("abc")
    assert cue.params["audio_fx"][0]["time"] == 0.5
    editor.move_effect(1)
    assert cue.params["audio_fx"][1]["type"] == "delay"
    editor.list.setCurrentRow(0)
    editor.table.item(1, 1).setText('{"room_size": 0.4}')
    assert cue.params["audio_fx"][0]["parameters"] == {"room_size": 0.4}
    editor.list.item(0).setCheckState(Qt.Unchecked)
    assert cue.params["audio_fx"][0]["enabled"] == False
    editor.remove_effect()
    assert len(cue.params["audio_fx"]) == 1 and len(seen) >= 5
    assert parameter_rows(new_effect("plugin"))[0] == ("path", "")
    with pytest.raises(ValueError):
        set_parameter(new_effect("builtin"), "name", "Inesistente")
    with pytest.raises(ValueError):
        set_parameter(new_effect("builtin"), "parameters", "[1]")


def test_waveform_trascinamento_marker_aggiorna_il_cue(tmp_path):
    import numpy
    import soundfile
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from showsuite.ui.cue_editors import SliceEditor
    path = tmp_path / "w.wav"
    soundfile.write(str(path), numpy.sin(numpy.linspace(0, 400, 48000 * 10)).astype("float32"), 48000)
    workspace, cue = make_cue()
    cue.params["file_target"] = str(path)
    cue.params["media_duration"] = 10.0
    editor = SliceEditor()
    editor.resize(500, 300)
    editor.load(cue)
    view = editor.waveform
    view.resize(500, 90)
    assert view.peaks is not None and abs(view.duration - 10.0) < 0.01
    assert view.end_time == 10.0
    editor.table.setRowCount(0)
    editor._slice_added_on_waveform(4.0)
    assert cue.params["slices"] == [{"time": 4.0, "play_count": 1}]
    assert view.slice_times == [4.0]
    view._dragging = ("slice", 0)
    view.mouseMoveEvent(QMouseEvent(QMouseEvent.MouseMove, QPointF(350, 10), Qt.NoButton, Qt.NoButton, Qt.NoModifier))
    assert abs(cue.params["slices"][0]["time"] - 7.0) < 0.05
    view._dragging = ("end", 0)
    view.mouseMoveEvent(QMouseEvent(QMouseEvent.MouseMove, QPointF(250, 10), Qt.NoButton, Qt.NoButton, Qt.NoModifier))
    assert abs(cue.params["end_time"] - 5.0) < 0.05
    editor._slice_removed_on_waveform(0)
    assert cue.params["slices"] == []


def test_inspector_mostra_io_per_mic_video_camera_e_audio_per_video_e_mic():
    from showsuite.cue.model import TYPE_CAMERA, TYPE_MIC, TYPE_VIDEO
    from showsuite.ui.cue_window import Inspector
    workspace = Workspace("T")
    inspector = Inspector(workspace)
    expected = {TYPE_MIC: ["I/O", "Livelli", "Effetti audio"],
                TYPE_VIDEO: ["I/O", "Livelli", "Slice", "Envelope", "Effetti audio", "Geometry", "Effetti video"],
                TYPE_CAMERA: ["I/O", "Geometry", "Effetti video"]}
    for cue_type, titles in expected.items():
        cue = workspace.new_cue(cue_type)
        inspector.load(cue)
        shown = [inspector.tabs.tabText(index) for index in range(3, inspector.tabs.count())]
        assert shown == titles, cue_type


def test_io_editor_scrive_patch_e_canali_del_mic():
    from showsuite.cue.model import TYPE_MIC
    from showsuite.ui.cue_window import Inspector
    workspace = Workspace("T")
    workspace.patches["audio_input"] = [{"name": "Radio 1"}, {"name": "Radio 2"}]
    inspector = Inspector(workspace)
    cue = workspace.new_cue(TYPE_MIC)
    inspector.load(cue)
    editor = inspector.io_editor
    assert editor.input_patch.count() == 2
    editor.input_patch.setCurrentIndex(1)
    editor.channels.setValue(2)
    editor.first_input.setValue(3)
    assert cue.params["audio_input_patch"] == 2 and cue.params["channels"] == 2 and cue.params["first_input"] == 3
    assert editor.stage.isHidden() == True
