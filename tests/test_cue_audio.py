import numpy as np
import pytest

soundfile = pytest.importorskip("soundfile")

from showsuite.cue.audio import AudioMixer, biquad_coefficients, db_to_gain, envelope_value, render_offline
from showsuite.cue.engine import ManualClock, Runtime
from showsuite.cue.model import TYPE_AUDIO, TYPE_FADE, Workspace

RATE = 8000


def make(tmp_path, seconds=2.0, channels=2, value=0.5):
    path = str(tmp_path / "tone.wav")
    data = np.full((int(RATE * seconds), channels), value, dtype=np.float32)
    soundfile.write(path, data, RATE)
    workspace = Workspace("A")
    runtime = Runtime(workspace, ManualClock())
    mixer = AudioMixer(runtime, sample_rate=RATE, output_channels=4, block_size=400)
    mixer.install()
    cue = workspace.new_cue(TYPE_AUDIO)
    cue.params.update({"file_target": path, "media_duration": seconds, "media_channels": channels})
    return workspace, runtime, mixer, cue


def test_riproduzione_matrice_di_default_e_fine(tmp_path):
    workspace, runtime, mixer, cue = make(tmp_path)
    runtime.start_cue(cue)
    audio = render_offline(runtime, mixer, 2.5)
    assert audio[100, 0] == pytest.approx(0.5, abs=1e-3) and audio[100, 1] == pytest.approx(0.5, abs=1e-3)
    assert audio[100, 2] == 0.0
    assert abs(audio[int(RATE * 2.2)]).max() == 0.0
    assert runtime.is_active(cue) == False


def test_livello_main_e_crosspoint_verso_altre_uscite(tmp_path):
    workspace, runtime, mixer, cue = make(tmp_path)
    cue.params["levels"] = {"main": -6.0206, "1/3": 0.0, "2/4": -6.0206}
    runtime.start_cue(cue)
    audio = render_offline(runtime, mixer, 0.5)
    assert audio[800, 0] == 0.0
    assert audio[800, 2] == pytest.approx(0.5 * 0.5, abs=1e-2)
    assert audio[800, 3] == pytest.approx(0.5 * 0.25, abs=1e-2)


def test_patch_con_canale_iniziale(tmp_path):
    workspace, runtime, mixer, cue = make(tmp_path)
    workspace.patches["audio"] = [{"name": "Uscite 3-4", "first_channel": 3}]
    runtime.start_cue(cue)
    audio = render_offline(runtime, mixer, 0.2)
    assert audio[100, 0] == 0.0 and audio[100, 2] == pytest.approx(0.5, abs=1e-3)


def test_loop_infinito_e_rate_doppio(tmp_path):
    workspace, runtime, mixer, cue = make(tmp_path, seconds=1.0)
    cue.params["infinite_loop"] = True
    cue.params["rate"] = 2.0
    runtime.start_cue(cue)
    audio = render_offline(runtime, mixer, 3.0)
    assert runtime.is_running(cue)
    assert audio[-10, 0] == pytest.approx(0.5, abs=1e-3)
    runtime.stop_cue(cue)
    assert render_offline(runtime, mixer, 0.1).max() == 0.0


def test_fade_cue_abbassa_il_livello_nel_mix(tmp_path):
    workspace, runtime, mixer, cue = make(tmp_path, seconds=4.0)
    fade = workspace.new_cue(TYPE_FADE)
    fade.target_id = cue.unique_id
    fade.params["levels"] = {"main": -20.0}
    fade.params["curve"] = {"type": "linear", "intensity": 0.5, "rising": [], "falling": []}
    fade.duration = 1.0
    runtime.start_cue(cue)
    runtime.start_cue(fade)
    audio = render_offline(runtime, mixer, 1.6)
    assert audio[10, 0] == pytest.approx(0.5, abs=0.02)
    assert audio[int(RATE * 1.5), 0] == pytest.approx(0.5 * db_to_gain(-20.0), abs=0.01)


def test_envelope_integrato_e_panic(tmp_path):
    assert envelope_value([[0, 0], [2, -20]], 1.0) == pytest.approx(-10.0)
    workspace, runtime, mixer, cue = make(tmp_path, seconds=4.0)
    cue.params["integrated_fade"] = {"enabled": True, "points": [[0.0, 0.0], [1.0, -60.0]]}
    runtime.start_cue(cue)
    audio = render_offline(runtime, mixer, 1.2)
    assert audio[int(RATE * 1.1), 0] < 0.001
    workspace.settings["panic_duration"] = 1.0
    cue2 = workspace.new_cue(TYPE_AUDIO)
    cue2.params.update(cue.params)
    cue2.params["integrated_fade"] = {"enabled": False, "points": []}
    runtime.start_cue(cue2)
    runtime.panic_cue(cue2)
    out = render_offline(runtime, mixer, 1.2)
    assert out[100, 0] > out[int(RATE * 0.8), 0] > 0.0
    assert runtime.is_active(cue2) == False


def test_eq_passa_alto_taglia_la_continua(tmp_path):
    workspace, runtime, mixer, cue = make(tmp_path, seconds=2.0)
    cue.params["audio_fx"] = [{"type": "highpass", "frequency": 500.0, "q": 0.707}]
    runtime.start_cue(cue)
    audio = render_offline(runtime, mixer, 1.5)
    assert abs(audio[-100:, 0]).max() < 0.01
    b, a = biquad_coefficients("peak", 1000.0, 6.0, 1.0, RATE)
    assert len(b) == 3 and len(a) == 3


def test_mute_e_solo(tmp_path):
    workspace, runtime, mixer, cue = make(tmp_path)
    cue.params["mute"] = True
    runtime.start_cue(cue)
    assert render_offline(runtime, mixer, 0.2).max() == 0.0


def test_slice_con_loop_poi_devamp(tmp_path):
    workspace, runtime, mixer, cue = make(tmp_path, seconds=3.0)
    cue.params["slices"] = [{"time": 0.0, "play_count": "inf"}, {"time": 1.0, "play_count": 1}]
    runtime.start_cue(cue)
    render_offline(runtime, mixer, 5.0)
    assert runtime.is_running(cue)
    runtime.devamp_cue(cue)
    render_offline(runtime, mixer, 4.0)
    assert runtime.is_active(cue) == False


def test_mute_e_solo_delle_uscite_patch():
    import numpy as np
    from showsuite.cue.audio import AudioMixer
    from showsuite.cue.engine import ManualClock, Runtime
    from showsuite.cue.model import Workspace
    workspace = Workspace("M")
    workspace.patches["audio"] = [{"name": "A", "first_channel": 1, "channels": 2, "mute": [1], "solo": []}]
    mixer = AudioMixer(Runtime(workspace, ManualClock()))
    block = np.ones((4, 2), dtype=np.float32)
    mixer._apply_output_mute_solo(block)
    assert block[:, 0].sum() == 0 and block[:, 1].sum() == 4
    workspace.patches["audio"][0].update({"mute": [], "solo": [2]})
    block = np.ones((4, 2), dtype=np.float32)
    mixer._apply_output_mute_solo(block)
    assert block[:, 0].sum() == 0 and block[:, 1].sum() == 4


def test_object_audio_instrada_un_oggetto_sulle_uscite_della_mappa(tmp_path):
    from showsuite.cue import audiomap
    workspace, runtime, mixer, cue = make(tmp_path, channels=1)
    audio_map = audiomap.new_map("Sala", 1000, 1000)
    audiomap.add_mark(audio_map, "L", 0, 500, {1: 0.0})
    audiomap.add_mark(audio_map, "R", 1000, 500, {2: 0.0})
    audiomap.add_object(audio_map, "Radio", 1000, 500)
    workspace.patches["audio_map"] = [audio_map]
    cue.params.update({"audio_map": "Sala", "objects": [{"channel": 1, "map_object": "Radio"}]})
    runtime.start_cue(cue)
    audio = render_offline(runtime, mixer, 0.2)
    assert audio[100, 1] == pytest.approx(0.5, abs=1e-3) and audio[100, 0] == pytest.approx(0.0, abs=1e-3)
    audio_map["objects"][0]["x"] = 0.0
    runtime2 = Runtime(workspace, ManualClock())
    mixer2 = AudioMixer(runtime2, sample_rate=RATE, output_channels=4, block_size=400)
    mixer2.install()
    runtime2.start_cue(cue)
    audio2 = render_offline(runtime2, mixer2, 0.2)
    assert audio2[100, 0] == pytest.approx(0.5, abs=1e-3) and audio2[100, 1] == pytest.approx(0.0, abs=1e-3)


def test_trim_per_uscita_e_fuori_dall_automazione(tmp_path):
    workspace, runtime, mixer, cue = make(tmp_path)
    cue.params["trim_outputs"] = {"1": -6.0206}
    runtime.start_cue(cue)
    audio = render_offline(runtime, mixer, 0.5)
    assert audio[800, 0] == pytest.approx(0.25, abs=1e-2)
    assert audio[800, 1] == pytest.approx(0.5, abs=1e-2)


def test_avvisi_patch_audio(tmp_path):
    from showsuite.ui.cue_active import warning_rows
    workspace, runtime, mixer, cue = make(tmp_path)
    runtime.check_files = False
    assert runtime.broken_reason(cue) == ""
    workspace.patches["audio"].append({"name": "Main", "device": ""})
    assert runtime.broken_reason(cue) == "patch audio senza dispositivo"
    assert any("Patch audio 1" in row["name"] for row in warning_rows(runtime))
    workspace.patches["audio"][0]["device"] = "Scheda"
    assert runtime.broken_reason(cue) == ""
    cue.params["audio_output_patch"] = 3
    assert runtime.broken_reason(cue) == "nessuna patch di uscita audio"


def test_audition_audio_nessuna_uscita_e_patch_alternativa(tmp_path):
    workspace, runtime, mixer, cue = make(tmp_path)
    workspace.settings["audition"]["audio"] = "none"
    runtime.start_cue(cue, audition=True)
    silent = render_offline(runtime, mixer, 0.3)
    assert abs(silent).max() == 0.0
    runtime.stop_cue(cue, hard=True)
    workspace.settings["audition"]["audio"] = "unchanged"
    runtime.start_cue(cue, audition=True)
    assert abs(render_offline(runtime, mixer, 0.3)).max() > 0.1
    runtime.stop_cue(cue, hard=True)
    workspace.settings["audition"]["audio"] = "patch:2"
    workspace.patches["audio"] = [{"name": "Main", "device": "A", "first_channel": 1},
                                  {"name": "Cuffia", "device": "B", "first_channel": 2}]
    mixer.output_channels = 4
    runtime.start_cue(cue, audition=True)
    assert mixer._patch_first(cue) == 1


def dominant_frequency(signal):
    spectrum = np.abs(np.fft.rfft(signal * np.hanning(len(signal))))
    return float(np.argmax(spectrum)) * RATE / len(signal)


def make_sine(tmp_path, frequency=400.0, seconds=2.0):
    path = str(tmp_path / "sine.wav")
    times = np.arange(int(RATE * seconds)) / RATE
    data = (0.5 * np.sin(2 * np.pi * frequency * times)).astype(np.float32)[:, None]
    soundfile.write(path, np.repeat(data, 2, axis=1), RATE)
    workspace = Workspace("A")
    runtime = Runtime(workspace, ManualClock())
    mixer = AudioMixer(runtime, sample_rate=RATE, output_channels=2, block_size=400)
    mixer.install()
    cue = workspace.new_cue(TYPE_AUDIO)
    cue.params.update({"file_target": path, "media_duration": seconds, "media_channels": 2, "rate": 2.0})
    return runtime, mixer, cue


def test_rate_senza_preserve_pitch_raddoppia_il_tono(tmp_path):
    runtime, mixer, cue = make_sine(tmp_path)
    runtime.start_cue(cue)
    audio = render_offline(runtime, mixer, 0.8)
    assert dominant_frequency(audio[:4000, 0]) == pytest.approx(800.0, abs=20.0)


def test_preserve_pitch_mantiene_il_tono_e_la_durata_dimezza(tmp_path):
    runtime, mixer, cue = make_sine(tmp_path)
    cue.params["preserve_pitch"] = True
    runtime.start_cue(cue)
    audio = render_offline(runtime, mixer, 1.5)
    assert dominant_frequency(audio[1000:5000, 0]) == pytest.approx(400.0, abs=40.0)
    assert abs(audio[int(RATE * 1.2):, 0]).max() < 1e-3


def test_stretched_samples_ampiezza_circa_costante(tmp_path):
    runtime, mixer, cue = make_sine(tmp_path)
    cue.params["preserve_pitch"] = True
    runtime.start_cue(cue)
    audio = render_offline(runtime, mixer, 0.5)
    assert 0.35 < abs(audio[1000:3000, 0]).max() < 0.65


def test_mic_cue_legge_l_ingresso():
    from showsuite.cue.model import TYPE_MIC
    workspace = Workspace("A")
    runtime = Runtime(workspace, ManualClock())
    mixer = AudioMixer(runtime, sample_rate=RATE, output_channels=2, block_size=400)
    mixer.install()
    cue = workspace.new_cue(TYPE_MIC)
    runtime.start_cue(cue)
    mixer.feed_input(np.full((400, 2), 0.25, dtype=np.float32))
    block = mixer.render(400)
    assert block[100, 0] == pytest.approx(0.25, abs=1e-3)
    assert mixer.render(400)[100, 0] == 0.0


def test_take_input_sceglie_i_canali():
    mixer = AudioMixer(Runtime(Workspace("A"), ManualClock()), sample_rate=RATE)
    mixer.feed_input(np.stack([np.full(10, 0.1), np.full(10, 0.7)], axis=1))
    result = mixer.take_input(10, 1, 1)
    assert result[0, 0] == pytest.approx(0.7)


def test_open_input_stream_con_sounddevice_finto(monkeypatch):
    import sys, types
    created = {}
    class FakeStream:
        def __init__(self, **options):
            created.update(options)
        def start(self): pass
        def stop(self): pass
        def close(self): pass
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(InputStream=FakeStream))
    mixer = AudioMixer(Runtime(Workspace("A"), ManualClock()), sample_rate=RATE)
    mixer.open_input_stream(channels=4)
    created["callback"](np.ones((5, 4), dtype=np.float32), 5, None, None)
    assert created["channels"] == 4 and mixer.input_buffer.shape == (5, 4)
    mixer.close_stream()
    assert mixer.input_stream is None


def test_ltc_su_scheda_audio_roundtrip():
    from showsuite.cue.model import TYPE_TIMECODE
    from showsuite.cue.outputs import OutputHub
    from showsuite.cue.protocols import LtcDecoder
    from showsuite.cue.qlab_api import QLabApi
    workspace = Workspace("A")
    runtime = Runtime(workspace, ManualClock())
    hub = OutputHub(runtime, QLabApi([runtime]))
    hub.install()
    mixer = AudioMixer(runtime, sample_rate=48000, output_channels=4, block_size=480)
    mixer.install()
    mixer.attach_ltc(hub)
    workspace.patches["audio"] = [{"name": "LTC", "first_channel": 3}]
    cue = workspace.new_cue(TYPE_TIMECODE)
    cue.params.update({"kind": "ltc", "channel": 2, "format": 1, "start_time": "00:00:10:00"})
    runtime.start_cue(cue)
    audio = render_offline(runtime, mixer, 1.0)
    assert abs(audio[:, 0]).max() == 0.0 and abs(audio[:, 2]).max() == 0.0
    assert abs(audio[:, 3]).max() > 0.4
    found = LtcDecoder(48000).feed(audio[:, 3])
    assert len(found) >= 10
    assert found[0][2] >= 9 or found[0][2] == 10


class FakePluginBackend:
    def __init__(self):
        self.made = []
        self.blocks = 0

    def make_effect(self, effect):
        self.made.append(effect)
        return {"gain": float(effect.get("parameters", {}).get("gain", 2.0))}

    def process(self, board, block, sample_rate):
        self.blocks = self.blocks + 1
        return (block * board["gain"]).astype(np.float32)


def test_effetto_plugin_con_backend_finto_e_istanza_unica(tmp_path):
    runtime, mixer, cue = make_sine(tmp_path)
    cue.params["rate"] = 1.0
    cue.params["audio_fx"] = [{"type": "plugin", "path": "x.vst3", "parameters": {"gain": 0.5}}]
    mixer.plugin_backend = FakePluginBackend()
    runtime.start_cue(cue)
    audio = render_offline(runtime, mixer, 0.2)
    assert len(mixer.plugin_backend.made) == 1 and mixer.plugin_backend.blocks > 1
    assert 0.2 < abs(audio[:, 0]).max() < 0.3


def test_effetto_plugin_senza_libreria_lascia_passare_il_segnale(tmp_path, monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "pedalboard", None)
    runtime, mixer, cue = make_sine(tmp_path)
    cue.params["rate"] = 1.0
    cue.params["audio_fx"] = [{"type": "builtin", "name": "Reverb"}]
    runtime.start_cue(cue)
    audio = render_offline(runtime, mixer, 0.2)
    assert abs(audio[:, 0]).max() > 0.4


def test_audioplugins_backend_reale_errori_e_nome_sconosciuto(monkeypatch):
    import sys, types
    from showsuite.cue import audioplugins
    fake = types.SimpleNamespace(Pedalboard=lambda plugins: plugins, Reverb=lambda: types.SimpleNamespace(room_size=0.0),
                                 load_plugin=lambda path: types.SimpleNamespace(parameters={"a": 1}))
    monkeypatch.setitem(sys.modules, "pedalboard", fake)
    backend = audioplugins.PedalboardBackend()
    board = backend.make_effect({"type": "builtin", "name": "Reverb", "parameters": {"room_size": 0.7}})
    assert board[0].room_size == 0.7
    with pytest.raises(audioplugins.PluginUnavailable):
        backend.make_effect({"type": "builtin", "name": "Inesistente"})
    assert backend.parameter_names("x.vst3") == ["a"]
    assert audioplugins.plugin_errors({"errors": {"k": "boom"}}) == ["boom"]
