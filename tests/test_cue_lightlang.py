import pytest

from showsuite.cue import lightlang
from showsuite.cue.engine import ManualClock, Runtime
from showsuite.cue.lightbridge import LocalLightBridge, install_light_bridge
from showsuite.cue.model import TYPE_FADE, TYPE_LIGHT, TYPE_MEMO, Workspace


def test_uguale_con_o_senza_spazi_e_percentuale():
    for line in ("10=53", "10 = 53", "10 = 53%"):
        command = lightlang.parse_commands(line)[0]
        assert command["fixture"] == "10" and command["channel"] == "" and abs(command["value"] - 0.53) < 1e-9
    assert lightlang.parse_commands("Par 1.Red = 100")[0]["fixture"] == "Par 1"
    assert lightlang.parse_commands("Par 1.Red = 100")[0]["channel"] == "Red"
    assert abs(lightlang.parse_commands("3 = 10,5")[0]["value"] - 0.105) < 1e-9


def test_intervalli_elenchi_e_gruppi_ad_hoc_si_espandono():
    assert [c["fixture"] for c in lightlang.parse_commands("1 - 3 = 50")] == ["1", "2", "3"]
    assert [c["fixture"] for c in lightlang.parse_commands("10, 12, 14 = 75")] == ["10", "12", "14"]
    assert [c["fixture"] for c in lightlang.parse_commands("[1-2, 7] = 50")] == ["1", "2", "7"]
    assert all(c["lenient"] for c in lightlang.parse_commands("1 - 3 = 50"))
    assert lightlang.parse_commands("10 = 5")[0]["lenient"] == False
    assert [c["fixture"] for c in lightlang.parse_commands("1 - 2.Red = 10")] == ["1", "2"]


def test_pass_home_e_pull_con_moltiplicatore():
    assert lightlang.parse_commands("12 = pass")[0]["mode"] == "pass"
    assert lightlang.parse_commands("12 = HOME")[0]["mode"] == "home"
    command = lightlang.parse_commands("10.zoom = cue A * .5")[0]
    assert command["mode"] == "pull" and command["source_cue"] == "A" and command["factor"] == 0.5
    assert lightlang.parse_commands("10 = cue 7")[0]["factor"] == 1.0


def test_dialetto_precedente_resta_valido():
    assert lightlang.parse_commands("cue Rosso")[0]["kind"] == "cue"
    assert lightlang.parse_commands("Front Wash.Red 50")[0]["fixture"] == "Front Wash"
    assert lightlang.parse_commands("blackout 100")[0] == {"kind": "plain", "action": "blackout", "value": 1.0}
    assert lightlang.parse_commands("osc /master 0.5")[0]["kind"] == "osc"


def test_errori_chiari_e_problems():
    for bad in ("", "10 = abc", "10 = cue", "10 = cue A * x", "= 50", "1 - = 5", "solo"):
        with pytest.raises(ValueError):
            lightlang.parse_commands(bad)
    assert lightlang.problems(["10 = 50", "10 = zz"])[0].startswith("10 = zz")
    assert lightlang.problems(["10 = 50"]) == []


def make_engine():
    pytest.importorskip("PySide6")
    from showsuite.light.control.actions import ActionRunner
    from showsuite.light.engine import LightEngine
    from showsuite.light.fixtures import FixtureInstance, generic_dimmer, generic_rgb
    from showsuite.light.stage import FixtureGroup
    engine = LightEngine()
    engine.project.patch.add(FixtureInstance("1", generic_dimmer(), 1, 1))
    engine.project.patch.add(FixtureInstance("2", generic_dimmer(), 1, 2))
    engine.project.patch.add(FixtureInstance("Par 1", generic_rgb(), 1, 10))
    engine.project.groups.append(FixtureGroup("Fronte", ["1", "2", "Par 1"]))
    return engine, ActionRunner(engine)


def run_light(lines, setup=None):
    engine, runner = make_engine()
    workspace = Workspace("L")
    runtime = Runtime(workspace, ManualClock())
    install_light_bridge(runtime, LocalLightBridge(runner))
    cue = workspace.new_cue(TYPE_LIGHT)
    cue.params["commands"] = lines
    if setup is not None:
        setup(workspace)
    runtime.start_cue(cue)
    return engine, workspace, runtime, cue


def test_light_cue_applica_intervallo_gruppo_e_ignora_chi_non_ha_il_parametro():
    engine, workspace, runtime, cue = run_light(["1 - 2 = 100", "Fronte.Red = 50"])
    assert engine.get_value("1", "Dimmer") == 255 and engine.get_value("2", "Dimmer") == 255
    assert 120 <= engine.get_value("Par 1", "Red") <= 135


def test_pass_non_tocca_home_riporta_al_default_e_pull_copia_dal_cue():
    def setup(workspace):
        source = workspace.new_cue(TYPE_LIGHT)
        source.number = "A"
        source.params["commands"] = ["1 = 80"]
    engine, workspace, runtime, cue = run_light(["1 = cue A * .5", "2 = pass", "Par 1.Red = home"], setup)
    assert abs(engine.get_value("1", "Dimmer") - 0.4 * 255) < 2
    assert engine.get_value("2", "Dimmer") == 0
    assert engine.get_value("Par 1", "Red") == 0


def test_riga_non_valida_rende_il_cue_rotto_e_non_parte():
    engine, workspace, runtime, cue = run_light(["1 = 100", "1 = abc"])
    assert "comando luce non valido" in runtime.broken_reason(cue)
    assert engine.get_value("1", "Dimmer") == 0


def test_strumento_singolo_inesistente_e_errore_non_ignorato():
    engine, workspace, runtime, cue = run_light(["99 = 50"])
    assert len(runtime.events("light_invalid")) == 1


def test_fade_con_targets_light_porta_gli_strumenti_al_valore():
    engine, runner = make_engine()
    workspace = Workspace("F")
    runtime = Runtime(workspace, ManualClock())
    install_light_bridge(runtime, LocalLightBridge(runner))
    memo = workspace.new_cue(TYPE_MEMO)
    fade = workspace.new_cue(TYPE_FADE)
    fade.target_id = memo.unique_id
    fade.duration = 2.0
    fade.params.update({"targets_light": True, "light_commands": ["1 = 100"], "stop_target_when_done": False})
    fade.params["curve"] = {"type": "linear", "intensity": 0.5, "rising": [], "falling": []}
    runtime.start_cue(fade)
    runtime.advance(1.0)
    assert 100 <= engine.get_value("1", "Dimmer") <= 155
    runtime.advance(1.5)
    assert engine.get_value("1", "Dimmer") == 255


def test_editor_comandi_luce_valida_e_scrive_le_righe():
    pytest.importorskip("PySide6")
    from showsuite.ui.cue_window import Inspector
    workspace = Workspace("E")
    inspector = Inspector(workspace)
    cue = workspace.new_cue(TYPE_LIGHT)
    inspector.load(cue)
    titles = [inspector.tabs.tabText(index) for index in range(inspector.tabs.count())]
    assert "Comandi" in titles
    editor = inspector.light_editor
    editor.text.setPlainText("1 - 3 = 50\n\n  Par 1.Red = 100  ")
    assert cue.params["commands"] == ["1 - 3 = 50", "Par 1.Red = 100"] and editor.status.text() == ""
    editor.text.setPlainText("1 = abc")
    assert "1 = abc" in editor.status.text() and cue.params["commands"] == ["1 = abc"]
