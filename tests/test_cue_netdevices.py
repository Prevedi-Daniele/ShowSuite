import os

import pytest

from showsuite.cue import netdevices

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_device_names_contiene_i_dispositivi_noti():
    names = netdevices.device_names()
    assert "ETC Eos" in names and "Proiettore PJLink" in names and len(names) == len(set(names))


def test_device_defaults_osc_usa_udp_e_tcp_resta_tcp():
    assert netdevices.device_defaults("Behringer X32 / Midas M32") == {"kind": "udp", "port": 10023}
    assert netdevices.device_defaults("Proiettore PJLink") == {"kind": "tcp", "port": 4352}
    assert netdevices.device_defaults("Sconosciuto") == {}


def test_device_commands_ritorna_copia_e_vuoto_se_sconosciuto():
    commands = netdevices.device_commands("Reaper")
    assert ("Play", "/play") in commands
    commands.clear()
    assert len(netdevices.device_commands("Reaper")) > 0
    assert netdevices.device_commands("Sconosciuto") == []


def test_command_message_restituisce_protocollo_e_testo():
    assert netdevices.command_message("Proiettore PJLink", "Accendi") == {"message_kind": "tcp", "message": "%1POWR 1\\r"}
    assert netdevices.command_message("QLab", "Go") == {"message_kind": "osc", "message": "/go"}
    assert netdevices.command_message("QLab", "Inesistente") == {}
    assert netdevices.command_message("Sconosciuto", "Go") == {}


def test_ogni_comando_ha_titolo_unico_e_testo_non_vuoto():
    for name in netdevices.device_names():
        titles = [title for title, text in netdevices.device_commands(name)]
        assert len(titles) == len(set(titles))
        assert all(text != "" for title, text in netdevices.device_commands(name))


def test_network_editor_scegliere_un_comando_riempie_il_cue():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from showsuite.cue.model import TYPE_NETWORK, Workspace
    from showsuite.ui.cue_message_editors import NetworkEditor
    QApplication.instance() or QApplication([])
    workspace = Workspace("N")
    cue = workspace.new_cue(TYPE_NETWORK)
    editor = NetworkEditor()
    editor.load(cue)
    editor.device_box.setCurrentIndex(editor.device_box.findData("Proiettore PJLink"))
    assert editor.command_box.count() == len(netdevices.device_commands("Proiettore PJLink"))
    index = editor.command_box.findData("Accendi")
    editor.command_box.setCurrentIndex(index)
    editor._command_chosen(index)
    assert cue.params["message_kind"] == "tcp" and cue.params["message"] == "%1POWR 1\\r"
    editor.device_box.setCurrentIndex(0)
    assert editor.command_box.count() == 0
