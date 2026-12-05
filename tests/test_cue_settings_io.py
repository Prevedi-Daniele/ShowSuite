import pytest

from showsuite.cue import settings_io
from showsuite.cue.model import Workspace


def test_esporta_e_importa_per_sezione(tmp_path):
    source = Workspace("A")
    source.settings["min_go_time"] = 2.5
    source.settings["midi_channel"] = 4
    source.patches["video_stage"] = [{"name": "Palco", "width": 800, "height": 600, "regions": []}]
    path = str(tmp_path / "impostazioni.showsettings")
    settings_io.save_settings_file(source, path, ["General", "Video"])
    target = Workspace("B")
    applied = settings_io.import_settings(target, settings_io.load_settings_file(path))
    assert sorted(applied) == ["General", "Video"]
    assert target.settings["min_go_time"] == 2.5 and target.settings["midi_channel"] == 0
    assert target.patches["video_stage"][0]["name"] == "Palco"


def test_importa_solo_sezioni_scelte_e_rifiuta_file_estraneo():
    source = Workspace("A")
    source.settings["min_go_time"] = 3.0
    source.settings["midi_channel"] = 5
    data = settings_io.export_settings(source)
    target = Workspace("B")
    settings_io.import_settings(target, data, ["MIDI"])
    assert target.settings["midi_channel"] == 5 and target.settings["min_go_time"] != 3.0
    with pytest.raises(ValueError):
        settings_io.import_settings(target, {"kind": "altro"})


def test_impostazioni_predefinite_ripristinano_sezione():
    workspace = Workspace("A")
    workspace.settings["min_go_time"] = 9.0
    settings_io.import_settings(workspace, settings_io.default_settings_file(), ["General"])
    assert workspace.settings["min_go_time"] == Workspace().settings["min_go_time"]
