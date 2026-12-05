import numpy as np

from showsuite.cue.audiomap import add_mark, add_object, new_map
from showsuite.cue.engine import ManualClock, Runtime
from showsuite.cue.model import TYPE_AUDIO, TYPE_VIDEO, Workspace
from showsuite.ui.cue_monitors import MapMonitor, VideoInputMonitor, VideoOutputMonitor


def solid_frame(color):
    frame = np.zeros((90, 160, 4), dtype=np.uint8)
    frame[..., 0] = color
    frame[..., 3] = 255
    return frame


def test_monitor_uscita_video_float_e_clone():
    requested = []

    def source(stage):
        requested.append(stage)
        return solid_frame(200)

    monitor = VideoOutputMonitor(source, 2)
    monitor.show()
    assert requested == [2] and monitor.view.shown_size == (160, 90)
    monitor.float_box.setChecked(True)
    assert bool(monitor.windowFlags() & monitor.windowFlags().__class__.WindowStaysOnTopHint) == True
    copies = []
    monitor.cloned.connect(copies.append)
    copy = monitor.clone()
    assert copies == [copy] and copy.stage_number == 2 and copy.float_box.isChecked() == True and copy is not monitor
    monitor.hide()
    copy.hide()


def test_monitor_ingresso_senza_segnale():
    monitor = VideoInputMonitor(lambda patch: None, 1)
    monitor.show()
    assert monitor.view.shown_size is None and monitor.view.text() == "Nessun segnale"
    monitor.hide()


def test_monitor_mappa_mostra_oggetti_dei_cue_in_riproduzione():
    workspace = Workspace()
    audio_map = new_map("Sala")
    audio_map["name"] = "Sala"
    add_mark(audio_map, "Sinistra", 100, 500)
    add_object(audio_map, "A", 500, 500)
    workspace.patches["audio_map"] = [audio_map]
    cue = workspace.new_cue(TYPE_AUDIO)
    cue.params["file_target"] = "x.wav"
    cue.params["media_duration"] = 30.0
    cue.params["audio_map"] = audio_map["unique_id"]
    cue.params["objects"] = [{"name": "Voce", "x": 300.0, "y": 400.0}]
    runtime = Runtime(workspace, ManualClock())
    monitor = MapMonitor(workspace, runtime, audio_map["unique_id"])
    monitor.refresh()
    assert monitor.live_objects == []
    runtime.start_cue(cue)
    monitor.refresh()
    assert [item["name"] for item in monitor.live_objects] == ["Voce"]
    assert monitor.clone().map_reference == audio_map["unique_id"]
    runtime.stop_cue(cue, hard=True)
    runtime.advance(0.1)
    monitor.refresh()
    assert monitor.live_objects == []


def test_finestra_apre_monitor_e_audition_automatica(monkeypatch):
    from showsuite.ui.cue_window import CueWindow
    window = CueWindow()
    output = window.open_monitor("output", 1)
    assert window.open_monitor("output", 1) is output
    window.fill_monitor_menu()
    assert any("Stage 1" in action.text() for action in window.monitor_menu.actions())
    window.workspace.settings["audition"]["video"] = "window"
    cue = window.workspace.new_cue(TYPE_VIDEO)
    window.runtime.start_cue(cue, audition=True)
    assert "monitor:audition:1" in window.tool_windows
    window.close()
