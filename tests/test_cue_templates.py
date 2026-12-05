import os

import pytest

from showsuite.cue import templates
from showsuite.cue.model import TYPE_WAIT, Workspace


def test_salva_e_nuovo_da_template(tmp_path):
    workspace = Workspace("Base")
    cue = workspace.new_cue(TYPE_WAIT)
    cue.name = "Attesa"
    workspace.settings["min_go_time"] = 0.7
    templates.save_template(workspace, "Il mio", str(tmp_path))
    fresh = templates.new_from_template("Il mio", str(tmp_path))
    assert fresh.workspace_id != workspace.workspace_id and fresh.path == ""
    assert fresh.settings["min_go_time"] == 0.7
    assert [item.name for item in fresh.all_cues() if item.cue_type == TYPE_WAIT] == ["Attesa"]


def test_salva_template_con_stesso_nome_chiede_sostituzione(tmp_path):
    workspace = Workspace("A")
    templates.save_template(workspace, "T", str(tmp_path))
    with pytest.raises(FileExistsError):
        templates.save_template(workspace, "T", str(tmp_path))
    templates.save_template(workspace, "T", str(tmp_path), replace=True)


def test_elenco_template_con_invalidi_e_predefinito(tmp_path):
    templates.save_template(Workspace("A"), "Uno", str(tmp_path))
    with open(os.path.join(str(tmp_path), "Rotto" + templates.TEMPLATE_EXTENSION), "w") as handle:
        handle.write("non json")
    templates.set_default_template("Uno", str(tmp_path))
    found = {item["name"]: item for item in templates.list_templates(str(tmp_path))}
    assert found["Uno"]["valid"] == True and found["Uno"]["default"] == True
    assert found["Rotto"]["valid"] == False


def test_rinomina_elimina_e_predefinito(tmp_path):
    folder = str(tmp_path)
    workspace = Workspace("A")
    workspace.settings["min_go_time"] = 2.0
    templates.save_template(workspace, "Uno", folder)
    templates.set_default_template("Uno", folder)
    templates.rename_template("Uno", "Due", folder)
    assert templates.default_template_name(folder) == "Due"
    assert templates.new_default_workspace(folder).settings["min_go_time"] == 2.0
    templates.delete_template("Due", folder)
    assert templates.default_template_name(folder) is None
    assert templates.new_default_workspace(folder).settings["min_go_time"] == Workspace().settings["min_go_time"]


def test_esporta_e_importa_template(tmp_path):
    folder = str(tmp_path / "a")
    other = str(tmp_path / "b")
    templates.save_template(Workspace("A"), "Uno", folder)
    destination = str(tmp_path / "Uno.showtemplate")
    templates.export_template("Uno", destination, folder)
    assert templates.import_template(destination, other) == "Uno"
    assert [item["name"] for item in templates.list_templates(other)] == ["Uno"]


def test_workspace_recenti(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOWSUITE_CONFIG", str(tmp_path))
    assert templates.list_recent() == []
    templates.add_recent("/a.showcue")
    templates.add_recent("/b.showcue")
    templates.add_recent("/a.showcue")
    assert templates.list_recent() == ["/a.showcue", "/b.showcue"]
    templates.clear_recent()
    assert templates.list_recent() == []
