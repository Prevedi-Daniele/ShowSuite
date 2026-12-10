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
            import soundfile
            info = soundfile.info(path)
            return {"duration": float(info.frames) / float(info.samplerate), "channels": int(info.channels),
                    "sample_rate": int(info.samplerate)}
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
            return {"duration": frames / rate, "channels": 0, "sample_rate": 0}
        if cue_type == "midi_file":
            import mido
            return {"duration": float(mido.MidiFile(path).length), "channels": 0, "sample_rate": 0}
    except Exception:
        return None
    return None
