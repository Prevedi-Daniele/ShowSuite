import os
import socket

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from showsuite.cue.engine import ManualClock, Runtime
from showsuite.cue.model import TYPE_NETWORK, TYPE_VIDEO, Workspace
from showsuite.cue.osc import encode_message
from showsuite.cue.services import ChainHandler, Services


def test_catena_video_audio_e_compositor():
    workspace = Workspace("S")
    runtime = Runtime(workspace, ManualClock())
    services = Services(runtime)
    handler = runtime.handlers[TYPE_VIDEO]
    assert isinstance(handler, ChainHandler)
    assert len(handler.handlers) == 2
    assert TYPE_NETWORK in runtime.handlers


def test_server_osc_avviato_dai_servizi_controlla_il_workspace():
    workspace = Workspace("S")
    cue = workspace.new_cue(TYPE_NETWORK)
    cue.number = "7"
    cue.duration = 30.0
    workspace.settings["passcodes"] = [{"passcode": "", "view": True, "edit": True, "control": True}]
    runtime = Runtime(workspace, ManualClock())
    services = Services(runtime, osc_port=0)
    services.start()
    assert services.osc_server is not None
    udp_port = services.osc_server.bound_ports()[0]
    client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    client.sendto(encode_message("/cue/7/start", []), ("127.0.0.1", udp_port))
    import time
    deadline = time.time() + 2
    while time.time() < deadline and runtime.states.get(cue.unique_id) is None:
        time.sleep(0.02)
    services.stop()
    assert cue.unique_id in runtime.states


def test_finestra_inoltra_hotkey_ai_trigger():
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication
    from showsuite.ui.cue_window import CueWindow
    QApplication.instance() or QApplication([])
    workspace = Workspace("S")
    cue = workspace.new_cue(TYPE_NETWORK)
    cue.params["message"] = "/x"
    cue.triggers["hotkey"] = "F5"
    runtime = Runtime(workspace, ManualClock())
    window = CueWindow(workspace, runtime)
    window.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_F5, Qt.NoModifier))
    assert cue.unique_id in runtime.states


def test_sostituzione_workspace_ricrea_i_servizi():
    from PySide6.QtWidgets import QApplication
    from showsuite.ui.cue_window import CueWindow
    QApplication.instance() or QApplication([])
    workspace = Workspace("S")
    window = CueWindow(workspace, Runtime(workspace, ManualClock()))
    old = window.services
    window._replace_workspace(Workspace("Altro"))
    assert window.services is not old
    assert window.services.runtime is window.runtime
    assert TYPE_NETWORK in window.runtime.handlers


def test_porte_osc_dalle_impostazioni_del_workspace():
    workspace = Workspace("S")
    workspace.settings["osc_port"] = 54321
    workspace.settings["osc_reply_port"] = 54322
    workspace.settings["osc_plain_port"] = 54323
    services = Services(Runtime(workspace, ManualClock()), osc_from_workspace=True)
    assert services.osc_ports() == (54321, 54322, 54323)
    workspace.settings["osc_access"] = False
    assert services.osc_ports() is None
    explicit = Services(Runtime(Workspace("S"), ManualClock()), osc_port=12345)
    assert explicit.osc_ports() == (12345, 53001, 53535)
    assert Services(Runtime(Workspace("S"), ManualClock())).osc_ports() is None


def test_riavvio_osc_applica_la_nuova_porta():
    workspace = Workspace("S")
    workspace.settings["osc_port"] = 0
    workspace.settings["osc_plain_port"] = 0
    workspace.settings["osc_reply_port"] = 0
    services = Services(Runtime(workspace, ManualClock()), osc_from_workspace=True)
    services.start_osc()
    assert services.osc_server is not None
    services.restart_osc()
    assert services.osc_server is not None
    workspace.settings["osc_access"] = False
    services.restart_osc()
    assert services.osc_server is None
    services.stop()


def test_annuncio_mdns_con_motore_finto():
    from showsuite.cue.discovery import ServiceAnnouncer

    class FakeEngine:
        def __init__(self):
            self.services = []
            self.closed = False

        def register_service(self, info):
            self.services.append(info)

        def unregister_service(self, info):
            self.services.remove(info)

        def close(self):
            self.closed = True

    engine = FakeEngine()
    announcer = ServiceAnnouncer(lambda: engine)
    assert announcer.start("Spettacolo", 53000) == True
    assert [item["port"] for item in engine.services] == [53000, 53000]
    assert engine.services[0]["name"].startswith("Spettacolo.")
    assert "annunciato" in announcer.status
    announcer.stop()
    assert engine.services == [] and engine.closed == True and announcer.status == "non avviato"


def test_annuncio_mdns_senza_libreria_o_rete():
    from showsuite.cue.discovery import ServiceAnnouncer

    def broken():
        raise OSError("nessuna interfaccia")

    announcer = ServiceAnnouncer(broken)
    assert announcer.start("X", 53000) == False and "non disponibile" in announcer.status


def test_collaborazione_avviata_e_fermata_dai_servizi():
    from showsuite.cue.engine import ManualClock, Runtime
    from showsuite.cue.model import Workspace
    from showsuite.cue.services import Services
    workspace = Workspace("Spettacolo")
    assert Services(Runtime(workspace, ManualClock()), announce=False).start_collaboration() is None
    workspace.settings["collaboration"].update({"allow": True, "port": 0})
    services = Services(Runtime(workspace, ManualClock()), announce=False)
    assert services.start_collaboration() > 0
    services.stop_collaboration()
    assert services.collab is None and services.collab_announcer is None


def test_annuncio_collaborazione_usa_il_tipo_dedicato():
    from showsuite.cue.discovery import COLLAB_SERVICE_TYPES, ServiceAnnouncer
    registered = []

    class FakeEngine:
        def register_service(self, info):
            registered.append(info)
        def unregister_service(self, info):
            registered.remove(info)
        def close(self):
            pass

    announcer = ServiceAnnouncer(engine_factory=FakeEngine, service_types=COLLAB_SERVICE_TYPES, app_name="X")
    assert announcer.start("Teatro", 53100) == True
    assert [item["type"] for item in registered] == ["_showsuite-collab._tcp.local."]
    announcer.stop()
    assert registered == []


def test_browse_primaries_con_backend_finto_e_senza_zeroconf(monkeypatch):
    from showsuite.cue import discovery
    result = discovery.browse_primaries(0.1, backend=lambda timeout: [{"name": "Teatro", "host": "10.0.0.5", "port": 53100}])
    assert result[0]["host"] == "10.0.0.5"
    import sys
    monkeypatch.setitem(sys.modules, "zeroconf", None)
    assert discovery.browse_primaries(0.1) == []
