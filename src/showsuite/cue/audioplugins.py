"""Effetti audio esterni (plugin VST3 / effetti integrati di Pedalboard) per i cue Audio.

Un effetto in `audio_fx` puo' essere {"type": "plugin", "path": "<file .vst3>", "parameters": {nome: valore}} oppure
{"type": "builtin", "name": "Reverb", "parameters": {...}}. Si usa la libreria opzionale `pedalboard` (extra `plugins`).
NON PROVATO: l'ambiente di sviluppo non ha permesso di installare `pedalboard`, quindi l'uso della sua API (load_plugin,
Pedalboard, processo a blocchi con reset=False) e' scritto dalla documentazione e testato solo con un backend finto.
Non e' Audio Unit (solo macOS): su Windows/Linux si usano VST3. Latenza dei plugin non compensata."""
from __future__ import annotations

import numpy as np

BUILTIN_NAMES = ("Chorus", "Compressor", "Convolution", "Delay", "Distortion", "Gain", "HighShelfFilter", "HighpassFilter",
                 "LadderFilter", "Limiter", "LowShelfFilter", "LowpassFilter", "NoiseGate", "PeakFilter", "Phaser",
                 "PitchShift", "Reverb")


class PluginUnavailable(Exception):
    pass


class PedalboardBackend:
    def __init__(self):
        try:
            import pedalboard
        except ImportError as error:
            raise PluginUnavailable("pedalboard non installato (pip install showsuite[plugins]): " + str(error))
        self.module = pedalboard

    def make_effect(self, effect: dict):
        if effect.get("type") == "plugin":
            plugin = self.module.load_plugin(str(effect.get("path", "")))
        else:
            name = str(effect.get("name", ""))
            if name not in BUILTIN_NAMES:
                raise PluginUnavailable("effetto integrato sconosciuto: " + name)
            plugin = getattr(self.module, name)()
        for key, value in dict(effect.get("parameters", {})).items():
            setattr(plugin, key, value)
        return self.module.Pedalboard([plugin])

    def process(self, board, block: np.ndarray, sample_rate: int) -> np.ndarray:
        # pedalboard lavora con (canali, campioni) float32; reset=False mantiene la coda (riverbero, delay) tra i blocchi
        processed = board(np.ascontiguousarray(block.T, dtype=np.float32), sample_rate, reset=False)
        return np.ascontiguousarray(processed.T, dtype=np.float32)

    def parameter_names(self, path: str) -> list:
        plugin = self.module.load_plugin(path)
        return list(plugin.parameters.keys())


def apply_effect(voice_state: dict, index: int, effect: dict, block: np.ndarray, sample_rate: int, backend=None) -> np.ndarray:
    """Applica un effetto plugin a un blocco. `voice_state` conserva l'istanza per cue/voce. Se la libreria manca o il
    plugin non si carica, il blocco passa inalterato e l'errore resta in voice_state["errors"]."""
    key = ("plugin", index, effect.get("path", effect.get("name", "")))
    errors = voice_state.setdefault("errors", {})
    if key in errors:
        return block
    board = voice_state.get(key)
    try:
        if board is None:
            active = backend if backend is not None else PedalboardBackend()
            board = active.make_effect(effect)
            voice_state[key] = board
            voice_state[("backend", key)] = active
        return voice_state[("backend", key)].process(board, block, sample_rate)
    except (PluginUnavailable, OSError, ValueError, RuntimeError, ImportError) as error:
        errors[key] = str(error)
        return block


def plugin_errors(voice_state: dict) -> list:
    return list(voice_state.get("errors", {}).values())
