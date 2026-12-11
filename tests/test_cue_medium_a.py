import json
import numpy as np

from showsuite.cue.audio import envelope_value, shape_fraction
from showsuite.cue.engine import ManualClock, Runtime
from showsuite.cue.model import TYPE_WAIT, Workspace
from showsuite.cue.osc import MemoryClient
from showsuite.cue.qlab_api import QLabApi
from showsuite.cue.video import BLEND_MODES, blend, blend_colors


def test_shape_fraction_curves():
    assert shape_fraction(0.5, "linear") == 0.5
    assert shape_fraction(0.5, "s_curve") == 0.5
    assert shape_fraction(0.5, "ease_in") == 0.25
    assert shape_fraction(0.5, "ease_out") == 0.75


def test_envelope_value_uses_curve():
    points = [[0.0, -60.0], [10.0, 0.0]]
    assert envelope_value(points, 5.0) == -30.0
    assert envelope_value(points, 5.0, "ease_in") == -45.0


def test_blend_colors_modes():
    dest = np.full((1, 1, 3), 0.5, dtype=np.float32)
    source = np.full((1, 1, 3), 0.25, dtype=np.float32)
    assert abs(float(blend_colors(dest, source, "multiply")[0, 0, 0]) - 0.125) < 1e-6
    assert abs(float(blend_colors(dest, source, "difference")[0, 0, 0]) - 0.25) < 1e-6
    assert abs(float(blend_colors(dest, source, "darken")[0, 0, 0]) - 0.25) < 1e-6
    assert abs(float(blend_colors(dest, source, "subtract")[0, 0, 0]) - 0.25) < 1e-6
    assert abs(float(blend_colors(dest, source, "normal")[0, 0, 0]) - 0.25) < 1e-6
    for mode in BLEND_MODES:
        result = blend_colors(dest, source, mode)
        assert result.shape == dest.shape


def test_blend_function_with_new_mode():
    canvas = np.zeros((1, 1, 4), dtype=np.uint8)
    canvas[..., :3] = 128
    canvas[..., 3] = 255
    blend(canvas, np.full((1, 1, 3), 255, dtype=np.uint8), np.ones((1, 1), dtype=np.float32), "difference")
    assert abs(int(canvas[0, 0, 0]) - 127) <= 1


def make_runtime():
    workspace = Workspace("Prova")
    workspace.settings["passcodes"] = [{"passcode": "", "view": True, "edit": True, "control": True}]
    cues = [workspace.new_cue(TYPE_WAIT, name=name) for name in ("Uno", "Due", "Tre")]
    return workspace, Runtime(workspace, ManualClock()), cues


def test_skip_disarmed_moves_playhead_past_cue():
    workspace, runtime, cues = make_runtime()
    cues[1].armed = False
    cues[1].params["skip_if_disarmed"] = True
    runtime.set_playhead(cues[0])
    runtime.move_playhead_next()
    assert runtime.playhead().unique_id == cues[2].unique_id


def test_disarmed_without_flag_is_not_skipped():
    workspace, runtime, cues = make_runtime()
    cues[1].armed = False
    runtime.set_playhead(cues[0])
    runtime.move_playhead_next()
    assert runtime.playhead().unique_id == cues[1].unique_id


def test_skip_disarmed_after_go():
    workspace, runtime, cues = make_runtime()
    cues[1].armed = False
    cues[1].params["skip_if_disarmed"] = True
    runtime.set_playhead(cues[0])
    runtime.go()
    assert runtime.playhead().unique_id == cues[2].unique_id


def test_osc_move_manual_form():
    workspace, runtime, cues = make_runtime()
    api = QLabApi([runtime])
    client = MemoryClient()
    api.handle("/move/%s" % cues[2].unique_id, [0], client)
    assert workspace.active_list().children[0].unique_id == cues[2].unique_id


def test_trigger_problems_found_and_valid():
    from showsuite.cue.triggers import trigger_problems
    assert trigger_problems({"midi": None}) == []
    assert trigger_problems({"midi": {"status": "note_on", "channel": 1, "byte1": "60", "byte2": "any"}}) == []
    assert len(trigger_problems({"midi": {"status": "boh", "channel": 20, "byte1": "x"}})) == 3
    assert len(trigger_problems({"wall_clock": {"time": "25:00:00"}})) == 1
    assert len(trigger_problems({"timecode": {"time": "a:b"}})) == 1


def test_invalid_trigger_is_soft_warning():
    workspace, runtime, cues = make_runtime()
    cues[0].triggers["wall_clock"] = {"time": "99:99", "days": []}
    assert len(runtime.soft_warnings(cues[0])) == 1
    assert runtime.soft_warnings(cues[1]) == []


def test_live_average_level_reports_mixer_level():
    from showsuite.cue.audio import AudioMixer
    workspace, runtime, cues = make_runtime()
    state = runtime.states.get(cues[0].unique_id)
    api = QLabApi([runtime])
    client = MemoryClient()
    api.handle("/cue_id/%s/liveAverageLevel/1" % cues[0].unique_id, [], client)
    reply = json.loads(client.messages[-1][1][0])
    assert reply["data"] == -200.0


def test_live_average_level_reads_state_levels():
    workspace, runtime, cues = make_runtime()
    runtime.start_cue(cues[0])
    runtime.states[cues[0].unique_id].live_levels = [-12.0, -6.0]
    api = QLabApi([runtime])
    client = MemoryClient()
    api.handle("/cue_id/%s/liveAverageLevel/2" % cues[0].unique_id, [], client)
    assert json.loads(client.messages[-1][1][0])["data"] == -6.0
