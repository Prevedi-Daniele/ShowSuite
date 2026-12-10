"""Lettura delle proprieta' di un file multimediale (durata, canali, frequenza) per i cue Audio, Video e MIDI File.

Audio: soundfile (WAV, AIFF, FLAC, OGG; NON mp4/m4a/aac). Video: OpenCV (durata dal numero di fotogrammi, senza audio).
MIDI: mido. Se la lettura non riesce ritorna None: il chiamante tratta il file come non leggibile."""
from __future__ import annotations

import os


def probe_media(path: str, cue_type: str) -> dict | None:
    """Ritorna {duration, channels, sample_rate} oppure None se il file non esiste o non e' leggibile."""
    if path == "" or os.path.isfile(path) == False:
        return None
    try:
        if cue_type == "audio":
            try:
                import soundfile
                info = soundfile.info(path)
                return {"duration": float(info.frames) / float(info.samplerate), "channels": int(info.channels),
                        "sample_rate": int(info.samplerate)}
            except Exception:
                from .decode import probe_with_ffmpeg
                return probe_with_ffmpeg(path)
        if cue_type == "video":
            import cv2
            capture = cv2.VideoCapture(path)
            try:
                frames = float(capture.get(cv2.CAP_PROP_FRAME_COUNT))
                rate = float(capture.get(cv2.CAP_PROP_FPS))
            finally:
                capture.release()
            if frames <= 0 or rate <= 0:
                return None
            from .decode import probe_with_ffmpeg
            audio = probe_with_ffmpeg(path)
            return {"duration": frames / rate, "channels": audio["channels"] if audio is not None else 0,
                    "sample_rate": audio["sample_rate"] if audio is not None else 0}
        if cue_type == "midi_file":
            import mido
            return {"duration": float(mido.MidiFile(path).length), "channels": 0, "sample_rate": 0}
    except Exception:
        return None
    return None


_PEAK_CACHE: dict = {}


def compute_peaks(path: str, buckets: int = 1200):
    """Picchi per la forma d'onda: array (buckets, 2) con minimo e massimo (mix dei canali) e la durata in secondi.
    Ritorna None se il file non si legge. Il risultato e' in cache per percorso e data di modifica."""
    if path == "" or os.path.isfile(path) == False:
        return None
    key = (path, os.path.getmtime(path), buckets)
    if key in _PEAK_CACHE:
        return _PEAK_CACHE[key]
    result = None
    try:
        import numpy
        from .decode import read_audio
        data, rate = read_audio(path)
        if len(data) > 0:
            mono = data.mean(axis=1)
            edges = numpy.linspace(0, len(mono), buckets + 1).astype(int)
            peaks = numpy.zeros((buckets, 2), dtype=numpy.float32)
            for index in range(buckets):
                chunk = mono[edges[index]:max(edges[index + 1], edges[index] + 1)]
                if len(chunk) > 0:
                    peaks[index, 0] = float(chunk.min())
                    peaks[index, 1] = float(chunk.max())
            result = (peaks, float(len(mono)) / float(rate))
    except Exception:
        result = None
    if len(_PEAK_CACHE) > 20:
        _PEAK_CACHE.clear()
    _PEAK_CACHE[key] = result
    return result
