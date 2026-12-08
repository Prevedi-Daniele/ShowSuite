import time

import pytest

from showsuite.cue import collab
from showsuite.cue.engine import ManualClock, Runtime
from showsuite.cue.model import TYPE_GROUP, TYPE_WAIT, Workspace
from showsuite.cue.qlab_api import QLabApi


def wait_until(condition, seconds=3.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


def make_primary(allow=True, ask=None, ask_before=True):
    workspace = Workspace("Primario")
    workspace.settings["collaboration"].update({"allow": allow, "ask_before_allowing": ask_before})
    workspace.settings["passcodes"] = [{"passcode": "segreto", "view": True, "edit": True, "control": True}]
    first = workspace.new_cue(TYPE_WAIT, name="Uno")
    second = workspace.new_cue(TYPE_WAIT, name="Due")
    runtime = Runtime(workspace, ManualClock())
    api = QLabApi([runtime])
    primary = collab.CollabPrimary(runtime, api, host="127.0.0.1", port=0, ask=ask, poll_seconds=0.05)
    primary.start()
    return workspace, runtime, primary, first, second


def connect(primary, name="Mario"):
    remote = collab.CollabRemote("127.0.0.1", primary.port, name)
    remote.connect()
    return remote


def test_flatten_diff_e_merge():
    workspace = Workspace("A")
    first = workspace.new_cue(TYPE_WAIT, name="Uno")
    before = collab.flatten(workspace)
    first.name = "Cambiato"
    second = workspace.new_cue(TYPE_WAIT, name="Nuovo")
    after = collab.flatten(workspace)
    changes = collab.diff_flat(before, after)
    assert first.unique_id in changes["cues"] and second.unique_id in changes["cues"]
    assert collab.diff_flat(after, after) == {}
    collab.merge_flat(before, changes)
    assert collab.diff_flat(before, after) == {}


def test_apply_changes_in_place_rimuove_e_riordina():
    workspace = Workspace("A")
    first = workspace.new_cue(TYPE_WAIT, name="Uno")
    second = workspace.new_cue(TYPE_WAIT, name="Due")
    other = Workspace.from_dict(workspace.to_dict())
    other_first = other.find_by_id(first.unique_id)
    first.name = "Nuovo nome"
    workspace.lists[0].children.reverse()
    workspace.delete_cue(second) if hasattr(workspace, "delete_cue") else None
    collab.apply_changes(other, collab.diff_flat(collab.flatten(other), collab.flatten(workspace)))
    assert other.find_by_id(first.unique_id) is other_first and other_first.name == "Nuovo nome"
    assert collab.diff_flat(collab.flatten(other), collab.flatten(workspace)) == {}


def test_connessione_rifiutata_se_non_abilitata():
    workspace, runtime, primary, first, second = make_primary(allow=False)
    remote = collab.CollabRemote("127.0.0.1", primary.port, "Mario")
    assert remote.connect() == False and "non sono abilitate" in remote.denied_reason
    primary.stop()


def test_richiesta_di_permesso_rifiuto_e_accettazione():
    workspace, runtime, primary, first, second = make_primary(ask=lambda name, machine, address: None)
    remote = collab.CollabRemote("127.0.0.1", primary.port, "Mario")
    assert remote.connect() == False and remote.denied_reason == "accesso negato"
    primary.ask = lambda name, machine, address: {"view", "edit"}
    remote = collab.CollabRemote("127.0.0.1", primary.port, "Mario", machine_id="M1")
    assert remote.connect() == True and remote.permissions == {"view", "edit"}
    assert workspace.settings["collaboration"]["collaborators"][-1]["machine_id"] == "M1"
    remote.close()
    again = collab.CollabRemote("127.0.0.1", primary.port, "Mario", machine_id="M1")
    primary.ask = None
    assert again.connect() == True
    again.close()
    primary.stop()


def test_permesso_view_disabilitato_per_collaboratore_noto():
    workspace, runtime, primary, first, second = make_primary()
    workspace.settings["collaboration"]["collaborators"] = [{"name": "X", "machine_id": "X1", "view": False}]
    remote = collab.CollabRemote("127.0.0.1", primary.port, "X", machine_id="X1")
    assert remote.connect() == False and "visualizzazione" in remote.denied_reason
    primary.stop()


def test_snapshot_senza_passcode_e_modifiche_dal_primary_alla_replica():
    workspace, runtime, primary, first, second = make_primary(ask_before=False)
    remote = connect(primary)
    assert "passcodes" not in remote.workspace.settings or remote.workspace.settings["passcodes"] != workspace.settings["passcodes"]
    assert remote.workspace.find_by_id(first.unique_id).name == "Uno"
    first.name = "Modificato sul primary"
    assert wait_until(lambda: remote.workspace.find_by_id(first.unique_id).name == "Modificato sul primary")
    remote.close()
    primary.stop()


def test_modifica_del_remote_con_permesso_edit_arriva_al_primary_e_agli_altri():
    workspace, runtime, primary, first, second = make_primary(ask_before=False)
    workspace.settings["collaboration"]["default_permissions"] = ["view", "edit"]
    editor = connect(primary, "Editor")
    watcher = connect(primary, "Osservatore")
    editor.workspace.find_by_id(second.unique_id).name = "Scritto dal remote"
    assert "cues" in editor.push_local_changes()
    assert wait_until(lambda: second.name == "Scritto dal remote")
    assert wait_until(lambda: watcher.workspace.find_by_id(second.unique_id).name == "Scritto dal remote")
    editor.close()
    watcher.close()
    primary.stop()


def test_modifica_senza_permesso_edit_viene_annullata_nella_replica():
    workspace, runtime, primary, first, second = make_primary(ask_before=False)
    remote = connect(primary)
    assert remote.permissions == {"view"}
    remote.workspace.find_by_id(first.unique_id).name = "Abusivo"
    assert remote.push_local_changes() == {}
    assert remote.rejections == ["Change Rejected"]
    assert remote.workspace.find_by_id(first.unique_id).name == "Uno"
    remote.close()
    primary.stop()


def test_edit_forzato_senza_permesso_rifiutato_dal_primary():
    workspace, runtime, primary, first, second = make_primary(ask_before=False)
    remote = connect(primary)
    collab.send_line(remote.connection, {"type": "edit", "changes": {"cues": {}, "meta": {"name": "Hack"}}}, remote.write_lock)
    assert wait_until(lambda: "Change Rejected" in remote.rejections)
    assert workspace.name == "Primario"
    remote.close()
    primary.stop()


def test_controllo_via_osc_con_permessi():
    workspace, runtime, primary, first, second = make_primary(ask_before=False)
    workspace.settings["collaboration"]["default_permissions"] = ["view", "control"]
    remote = connect(primary)
    replies = remote.send_osc("/cue_id/%s/start" % first.unique_id, [])
    assert replies is not None and replies[0]["status"] == "ok"
    assert runtime.is_active(first)
    remote.close()
    primary.stop()


def test_controllo_senza_permesso_rifiutato():
    workspace, runtime, primary, first, second = make_primary(ask_before=False)
    remote = connect(primary)
    replies = remote.send_osc("/cue_id/%s/start" % first.unique_id, [])
    assert replies[0]["status"] == "denied"
    assert wait_until(lambda: "Action Rejected" in remote.rejections)
    assert runtime.is_active(first) == False
    remote.close()
    primary.stop()


def test_selezioni_dei_collaboratori():
    workspace, runtime, primary, first, second = make_primary(ask_before=False)
    one = connect(primary, "Uno")
    two = connect(primary, "Due")
    one.select([first.unique_id])
    assert wait_until(lambda: two.selections.get("Uno") == [first.unique_id])
    one.close()
    assert wait_until(lambda: "Uno" not in two.selections)
    two.close()
    primary.stop()


def test_aggiunta_gruppo_con_figli_sincronizzata():
    workspace, runtime, primary, first, second = make_primary(ask_before=False)
    workspace.settings["collaboration"]["default_permissions"] = ["view", "edit"]
    remote = connect(primary)
    group = workspace.new_cue(TYPE_GROUP, name="G")
    assert wait_until(lambda: remote.workspace.find_by_id(group.unique_id) is not None)
    remote.close()
    primary.stop()


def test_stato_playhead_e_cue_attivi_arriva_ai_remote():
    workspace, runtime, primary, first, second = make_primary(ask_before=False)
    remote = connect(primary)
    runtime.start_cue(first)
    assert wait_until(lambda: first.unique_id in remote.status["active"])
    runtime.set_playhead(second)
    assert wait_until(lambda: remote.status["playhead"] == second.unique_id)
    remote.close()
    primary.stop()
