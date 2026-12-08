import numpy as np
import pytest

from showsuite.cue import ndi
from showsuite.cue.engine import ManualClock, Runtime
from showsuite.cue.model import TYPE_CAMERA, Workspace


class FakeBackend:
    def __init__(self):
        self.opened = []
        self.sent = []
        self.closed = []
        self.frame = np.full((4, 6, 4), 90, dtype=np.uint8)

    def open_sender(self, name, width, height, frame_rate=30.0):
        self.opened.append((name, width, height))
        return name

    def send(self, sender, frame):
        self.sent.append((sender, frame.shape))

    def close_sender(self, sender):
        self.closed.append(sender)

    def list_sources(self):
        return ["PC (Camera)"]

    def open_receiver(self, source_name):
        self.receiver_name = source_name
        return {"name": source_name}

    def receive(self, handle):
        return self.frame

    def close_receiver(self, handle):
        self.closed.append("rx")


def make_workspace():
    workspace = Workspace("N")
    workspace.patches["video_route"] = [{"name": "Proiettore", "stage": 1, "region": "", "output": "ndi"},
                                        {"name": "Finestra", "stage": 1, "region": ""}]
    return workspace


def test_ndi_sink_invia_solo_le_route_ndi_e_riapre_se_cambia_dimensione():
    backend = FakeBackend()
    sink = ndi.NdiSink(make_workspace(), backend)
    sink.send("Finestra", np.zeros((4, 4, 4), dtype=np.uint8))
    assert backend.sent == []
    sink.send("Proiettore", np.zeros((4, 6, 4), dtype=np.uint8))
    sink.send("Proiettore", np.zeros((4, 6, 4), dtype=np.uint8))
    assert backend.opened == [("Proiettore", 6, 4)] and len(backend.sent) == 2
    sink.send("Proiettore", np.zeros((8, 6, 4), dtype=np.uint8))
    assert len(backend.opened) == 2 and backend.closed == ["Proiettore"]
    sink.close()
    assert sink.senders == {}


def test_is_ndi_route_sconosciuta():
    assert ndi.NdiSink(make_workspace(), FakeBackend()).is_ndi_route("Boh") == False


def test_composite_sink_inoltra_a_tutti():
    from showsuite.cue.video import MemorySink
    first, second = MemorySink(), MemorySink()
    ndi.CompositeSink([first, second]).send("R", np.zeros((2, 2, 4), dtype=np.uint8))
    assert "R" in first.frames and "R" in second.frames


def test_receiver_converte_rgb_in_rgba_e_mantiene_ultimo_frame():
    backend = FakeBackend()
    backend.frame = np.full((4, 6, 3), 50, dtype=np.uint8)
    source = ndi.NdiReceiverSource("PC (Camera)", backend)
    frame = source.latest()
    assert frame.shape == (4, 6, 4) and frame[0, 0, 3] == 255
    backend.frame = None
    assert source.latest() is frame
    source.release()
    assert backend.closed == ["rx"]


def test_list_sources_senza_libreria_e_con_backend_finto():
    assert ndi.list_sources(FakeBackend()) == ["PC (Camera)"]


def test_backend_reale_senza_cyndilib_da_errore_chiaro(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "cyndilib", None)
    with pytest.raises(ndi.NdiUnavailable):
        ndi.CyndilibBackend()
    assert ndi.list_sources() == []


def test_camera_cue_con_ingresso_ndi_usa_il_ricevitore():
    from showsuite.cue.video import VideoCompositor
    workspace = Workspace("N")
    workspace.patches["video_input"] = [{"name": "NDI 1", "kind": "ndi", "source": "PC (Camera)"}]
    runtime = Runtime(workspace, ManualClock())
    compositor = VideoCompositor(runtime)
    backend = FakeBackend()
    compositor.ndi_backend = backend
    cue = workspace.new_cue(TYPE_CAMERA)
    source = compositor._source_for(cue)
    assert backend.receiver_name == "PC (Camera)"
    assert source.frame_at(0.0).shape == (4, 6, 4)
    source.release()
