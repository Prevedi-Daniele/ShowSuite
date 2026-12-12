import numpy as np
import pytest

from showsuite.cue.audio import AudioMixer
from showsuite.cue.engine import ManualClock, Runtime
from showsuite.cue.lightbridge import LocalLightBridge, install_light_bridge
from showsuite.cue.model import TYPE_AUDIO, TYPE_LIGHT, Workspace


def test_input_and_output_levels_scale_rows_and_columns():
    workspace = Workspace("M")
    runtime = Runtime(workspace, ManualClock())
    mixer = AudioMixer(runtime, output_channels=2) if "output_channels" in AudioMixer.__init__.__code__.co_varnames else AudioMixer(runtime)
    cue = workspace.new_cue(TYPE_AUDIO)
    cue.params["levels"] = {"main": 0.0, "1/1": 0.0, "2/2": 0.0, "1/0": -200.0, "0/2": -6.0}
    matrix = mixer._crosspoints(cue, 2, 0)
    assert matrix[0, 0] == 0.0
    assert abs(float(matrix[1, 1]) - 10 ** (-6.0 / 20.0)) < 1e-5


def test_collate_applies_previous_light_cues():
    pytest.importorskip("PySide6")
    from showsuite.light.control.actions import ActionRunner
    from showsuite.light.engine import LightEngine
    from showsuite.light.fixtures import FixtureInstance, generic_rgb
    engine = LightEngine()
    engine.project.patch.add(FixtureInstance("Par 1", generic_rgb(), 1, 1))
    workspace = Workspace("L")
    runtime = Runtime(workspace, ManualClock())
    install_light_bridge(runtime, LocalLightBridge(ActionRunner(engine)))
    first = workspace.new_cue(TYPE_LIGHT)
    first.params["commands"] = ["Par 1.Red 100"]
    second = workspace.new_cue(TYPE_LIGHT)
    second.params["commands"] = ["Par 1.Green 100"]
    second.params["collate_previous"] = True
    runtime.start_cue(second)
    assert engine.get_value("Par 1", "Red") == 255
    assert engine.get_value("Par 1", "Green") == 255
