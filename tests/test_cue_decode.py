import subprocess

import numpy
import pytest
import soundfile

from showsuite.cue import decode
from showsuite.cue.audio import AudioMixer, render_offline
from showsuite.cue.engine import ManualClock, Runtime
from showsuite.cue.media import probe_media
from showsuite.cue.model import TYPE_AUDIO, TYPE_MIC, TYPE_VIDEO, Workspace
from showsuite.cue.preferences import DuplicateFilter, MediaLogger, load_preferences, save_preferences

needs_ffmpeg = pytest.mark.skipif(decode.find_ffmpeg() is None, reason="ffmpeg non disponibile")


def make_m4a(tmp_path, seconds=2):
    wave = tmp_path / "tone.wav"
    time = numpy.arange(48000 * seconds) / 48000.0
    tone = (0.5 * numpy.sin(2 * numpy.pi * 440 * time)).astype("float32")
    soundfile.write(str(wave), numpy.stack([tone, tone], axis=1), 48000)
    target = tmp_path / "tone.m4a"
    subprocess.run([decode.find_ffmpeg(), "-v", "error", "-y", "-i", str(wave), "-c:a", "aac", str(target)], check=True)
    return target


@needs_ffmpeg
def test_read_audio_legge_m4a_con_ffmpeg(tmp_path):
    path = make_m4a(tmp_path)
    data, rate = decode.read_audio(str(path))
    assert rate == 48000 and data.shape[1] == 2 and abs(len(data) / rate - 2.0) < 0.2
    assert float(numpy.abs(data).max()) > 0.3


@needs_ffmpeg
def test_probe_media_m4a_e_cue_audio_m4a_suona(tmp_path):
    path = make_m4a(tmp_path)
    info = probe_media(str(path), "audio")
    assert info["channels"] == 2 and info["sample_rate"] == 48000 and abs(info["duration"] - 2.0) < 0.2
    workspace = Workspace("T")
    cue = workspace.new_cue(TYPE_AUDIO)
    cue.params["file_target"] = str(path)
    runtime = Runtime(workspace, ManualClock())
    mixer = AudioMixer(runtime)
    mixer.install()
    runtime.start_cue(cue)
    rendered = render_offline(runtime, mixer, 0.5)
    assert float(numpy.abs(rendered).max()) > 0.1


@needs_ffmpeg
def test_video_con_audio_suona_e_video_senza_audio_resta_muto(tmp_path):
    with_audio = tmp_path / "con.mp4"
    subprocess.run([decode.find_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=64x48:rate=10:duration=2",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:v", "mpeg4", "-c:a", "aac", "-shortest",
                    str(with_audio)], check=True)
    without_audio = tmp_path / "senza.mp4"
    subprocess.run([decode.find_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=64x48:rate=10:duration=2",
                    "-c:v", "mpeg4", str(without_audio)], check=True)
    assert probe_media(str(with_audio), "video")["channels"] > 0
    assert probe_media(str(without_audio), "video")["channels"] == 0
    for path, expect_sound in ((with_audio, True), (without_audio, False)):
        workspace = Workspace("T")
        cue = workspace.new_cue(TYPE_VIDEO)
        cue.params["file_target"] = str(path)
        runtime = Runtime(workspace, ManualClock())
        mixer = AudioMixer(runtime)
        mixer.install()
        runtime.start_cue(cue)
        rendered = render_offline(runtime, mixer, 0.5)
        assert (float(numpy.abs(rendered).max()) > 0.05) == expect_sound


def test_file_non_audio_emette_audio_unreadable(tmp_path):
    bad = tmp_path / "x.wav"
    bad.write_bytes(b"niente")
    workspace = Workspace("T")
    cue = workspace.new_cue(TYPE_AUDIO)
    cue.params["file_target"] = str(bad)
    cue.params["media_duration"] = 1.0
    runtime = Runtime(workspace, ManualClock())
    mixer = AudioMixer(runtime)
    mixer.install()
    runtime.start_cue(cue)
    assert len(runtime.events("audio_unreadable")) == 1


def test_ingresso_microfono_viene_aperto_dai_servizi_con_patch_e_mic_cue():
    from showsuite.cue.services import Services
    workspace = Workspace("T")
    workspace.patches["audio_input"] = [{"name": "Radio", "device": "Scheda", "first_channel": 3, "channels": 2}]
    workspace.new_cue(TYPE_MIC)
    runtime = Runtime(workspace, ManualClock())
    services = Services(runtime, use_audio_device=True)
    opened = []
    services.mixer.open_input_stream = lambda device=None, channels=2: opened.append((device, channels))
    assert services._open_audio_input() == True
    assert opened == [("Scheda", 4)] and services.mixer.input_channel_offset == 2


def test_ingresso_microfono_non_si_apre_senza_mic_cue_o_senza_patch():
    from showsuite.cue.services import Services
    workspace = Workspace("T")
    runtime = Runtime(workspace, ManualClock())
    services = Services(runtime, use_audio_device=True)
    assert services._open_audio_input() == False
    workspace.patches["audio_input"] = [{"name": "R", "device": "", "first_channel": 1, "channels": 1}]
    assert services._open_audio_input() == False


def test_preferenze_salvate_e_rilette_con_valori_non_validi_scartati(tmp_path):
    values = dict(load_preferences())
    values["collaborator_name"] = "Daniele"
    values["audio_block_size"] = 256
    save_preferences(values)
    loaded = load_preferences()
    assert loaded["collaborator_name"] == "Daniele" and loaded["audio_block_size"] == 256
    with open(__import__("showsuite.cue.preferences", fromlist=["x"]).preferences_path(), "w") as handle:
        handle.write('{"audio_block_size": "grande", "osc_duplicate_seconds": 1}')
    loaded = load_preferences()
    assert loaded["audio_block_size"] == 512 and loaded["osc_duplicate_seconds"] == 1.0


def test_filtro_osc_duplicati():
    moment = [0.0]
    duplicates = DuplicateFilter(0.5, clock=lambda: moment[0])
    assert duplicates.accept("/go", []) == True
    moment[0] = 0.2
    assert duplicates.accept("/go", []) == False
    assert duplicates.accept("/cue/1/start", []) == True
    moment[0] = 0.9
    assert duplicates.accept("/go", []) == True
    assert DuplicateFilter(0.0).accept("/go", []) == True


def test_registro_media_csv_scrive_una_riga_per_audio_avviato(tmp_path):
    path = tmp_path / "wave.wav"
    soundfile.write(str(path), numpy.zeros((4800, 2), dtype="float32"), 48000)
    log_path = tmp_path / "registro.csv"
    workspace = Workspace("Serata")
    cue = workspace.new_cue(TYPE_AUDIO)
    cue.params["file_target"] = str(path)
    runtime = Runtime(workspace, ManualClock())
    logger = MediaLogger(runtime, str(log_path))
    runtime.start_cue(cue)
    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert lines[0].startswith("data_ora") and len(lines) == 2 and str(path) in lines[1] and "Serata" in lines[1]
    logger.close()
    runtime.start_cue(cue)
    assert len(log_path.read_text(encoding="utf-8").strip().splitlines()) == 2
