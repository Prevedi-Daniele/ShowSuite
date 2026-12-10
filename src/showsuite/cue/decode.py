"""Lettura di file audio: soundfile per i formati liberi (WAV, AIFF, FLAC, OGG), ffmpeg per tutto il resto
(MP3 non supportato dalla vecchia libsndfile, M4A/AAC, MP4/MOV e altri contenitori video con traccia audio).

ffmpeg viene cercato nel PATH e poi nel pacchetto opzionale `imageio-ffmpeg` (extra `media`). Senza ffmpeg i formati
non liberi non si leggono. Il file e' convertito in un WAV temporaneo a 32 bit float che mantiene canali e frequenza."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile

import numpy as np

CHANNEL_LAYOUTS = {"mono": 1, "stereo": 2, "2.1": 3, "3.0": 3, "quad": 4, "4.0": 4, "5.0": 5, "5.1": 6, "6.1": 7, "7.1": 8}


def find_ffmpeg() -> str | None:
    program = shutil.which("ffmpeg")
    if program is not None:
        return program
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def read_audio(path: str):
    """Ritorna (dati float32 [campioni, canali], frequenza). Solleva RuntimeError se il file non e' leggibile."""
    try:
        import soundfile
        data, rate = soundfile.read(path, dtype="float32", always_2d=True)
        return data, rate
    except Exception as first_error:
        program = find_ffmpeg()
        if program is None:
            raise RuntimeError("formato non leggibile senza ffmpeg: %s" % first_error)
    import soundfile
    with tempfile.TemporaryDirectory() as folder:
        target = os.path.join(folder, "audio.wav")
        result = subprocess.run([program, "-v", "error", "-nostdin", "-i", path, "-vn", "-c:a", "pcm_f32le", target],
                                capture_output=True, timeout=600)
        if result.returncode != 0 or os.path.isfile(target) == False:
            raise RuntimeError("ffmpeg: " + result.stderr.decode("utf-8", errors="replace").strip()[:300])
        data, rate = soundfile.read(target, dtype="float32", always_2d=True)
    return data, rate


def probe_with_ffmpeg(path: str) -> dict | None:
    """Durata, canali e frequenza dell'audio di un file letti da ffmpeg (None se non c'e' audio o ffmpeg manca)."""
    program = find_ffmpeg()
    if program is None:
        return None
    try:
        result = subprocess.run([program, "-nostdin", "-i", path], capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = result.stderr.decode("utf-8", errors="replace")
    duration_found = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    audio_found = re.search(r"Audio:[^\n]*?(\d+) Hz,\s*([^,\n]+)", text)
    if duration_found is None or audio_found is None:
        return None
    duration = int(duration_found.group(1)) * 3600 + int(duration_found.group(2)) * 60 + float(duration_found.group(3))
    layout = audio_found.group(2).strip()
    channels = CHANNEL_LAYOUTS.get(layout.split("(")[0].strip())
    if channels is None:
        count_found = re.match(r"(\d+) channels", layout)
        channels = int(count_found.group(1)) if count_found is not None else 2
    return {"duration": duration, "channels": channels, "sample_rate": int(audio_found.group(1))}


def has_audio_stream(path: str) -> bool:
    return probe_with_ffmpeg(path) is not None
