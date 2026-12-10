import numpy
import pytest
import soundfile

from showsuite.cue.engine import Runtime
from showsuite.cue.media import probe_media
from showsuite.cue.model import TYPE_AUDIO, TYPE_VIDEO, Workspace


def write_wave(path, seconds=3, channels=2, rate=48000):
    soundfile.write(str(path), numpy.zeros((rate * seconds, channels), dtype="float32"), rate)


def test_probe_media_legge_durata_canali_e_frequenza(tmp_path):
    path = tmp_path / "a.wav"
    write_wave(path, 3, 2, 44100)
    assert probe_media(str(path), "audio") == {"duration": 3.0, "channels": 2, "sample_rate": 44100}


def test_probe_media_file_mancante_o_illeggibile_ritorna_none(tmp_path):
    bad = tmp_path / "b.wav"
    bad.write_bytes(b"non e' audio")
    assert probe_media(str(tmp_path / "manca.wav"), "audio") is None
    assert probe_media(str(bad), "audio") is None
    assert probe_media("", "audio") is None
    assert probe_media(str(bad), "testo") is None


def test_probe_media_video_con_opencv(tmp_path):
    cv2 = pytest.importorskip("cv2")
    path = tmp_path / "v.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10.0, (32, 24))
    for index in range(20):
        writer.write(numpy.zeros((24, 32, 3), dtype="uint8"))
    writer.release()
    info = probe_media(str(path), "video")
    assert info is not None and abs(info["duration"] - 2.0) < 0.2


def test_audio_cue_con_file_reale_ha_durata_e_parte(tmp_path):
    path = tmp_path / "a.wav"
    write_wave(path, 3)
    workspace = Workspace("T")
    cue = workspace.new_cue(TYPE_AUDIO)
    cue.params["file_target"] = str(path)
    runtime = Runtime(workspace)
    assert runtime.media_duration(cue) == 3.0
    runtime.start_cue(cue)
    assert runtime.is_active(cue) == True


def test_durata_manuale_ha_la_precedenza_e_file_mancante_resta_none(tmp_path):
    path = tmp_path / "a.wav"
    write_wave(path, 3)
    workspace = Workspace("T")
    cue = workspace.new_cue(TYPE_AUDIO)
    cue.params["file_target"] = str(path)
    cue.params["media_duration"] = 1.5
    runtime = Runtime(workspace)
    assert runtime.media_duration(cue) == 1.5
    cue.params["media_duration"] = None
    cue.params["file_target"] = str(tmp_path / "manca.wav")
    assert runtime.media_duration(cue) is None
    video = workspace.new_cue(TYPE_VIDEO)
    assert runtime.media_duration(video) is None
