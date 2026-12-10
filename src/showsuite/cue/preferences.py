"""Preferenze dell'applicazione (valide per tutti i workspace, non per uno solo): file JSON nella cartella di configurazione.

Chiavi: collaborator_name, startup_action (last/launcher/new/nothing), autosave_seconds (0 = usa quello del workspace),
media_log_path (CSV dei media riprodotti, vuoto = spento), prevent_sleep (non far dormire il computer in Show mode),
osc_duplicate_seconds (ignora lo stesso messaggio OSC ricevuto entro questo tempo), audio_block_size, debug_level.
Il blocco della sospensione usa SetThreadExecutionState su Windows e systemd-inhibit su Linux: NON provato su macchine reali."""
from __future__ import annotations

import csv
import datetime
import json
import os
import shutil
import subprocess

from .model import TYPE_AUDIO, TYPE_CAMERA, TYPE_MIC, TYPE_VIDEO
from .templates import configuration_directory

DEFAULTS = {"collaborator_name": "", "startup_action": "last", "autosave_seconds": 0, "media_log_path": "",
            "prevent_sleep": False, "osc_duplicate_seconds": 0.0, "audio_block_size": 512, "debug_level": "normal"}
STARTUP_ACTIONS = ["last", "launcher", "new", "nothing"]
DEBUG_LEVELS = ["normal", "verbose"]
BLOCK_SIZES = [128, 256, 512, 1024, 2048]


def preferences_path() -> str:
    return os.path.join(configuration_directory(), "preferences.json")


def load_preferences() -> dict:
    result = dict(DEFAULTS)
    try:
        with open(preferences_path(), "r", encoding="utf-8") as handle:
            stored = json.load(handle)
        for key in DEFAULTS:
            if key in stored and type(stored[key]) == type(DEFAULTS[key]):
                result[key] = stored[key]
            elif key in stored and isinstance(DEFAULTS[key], float) and isinstance(stored[key], int):
                result[key] = float(stored[key])
    except (OSError, ValueError):
        pass
    return result


def save_preferences(values: dict) -> None:
    clean = {key: values.get(key, DEFAULTS[key]) for key in DEFAULTS}
    with open(preferences_path(), "w", encoding="utf-8") as handle:
        json.dump(clean, handle, indent=2, ensure_ascii=False)


class MediaLogger:
    """Aggiunge a un file CSV una riga per ogni audio/video avviato (data, workspace, numero, nome cue, file): serve per i registri SIAE."""

    def __init__(self, runtime, path: str):
        self.runtime = runtime
        self.path = path
        self.written = 0
        runtime.listeners.append(self._listener)

    def close(self) -> None:
        if self._listener in self.runtime.listeners:
            self.runtime.listeners.remove(self._listener)

    def _listener(self, name: str, cue, data: dict) -> None:
        if name != "action_start" or cue is None or self.path == "":
            return
        if cue.cue_type not in (TYPE_AUDIO, TYPE_VIDEO) or cue.params.get("file_target", "") == "":
            return
        if data.get("virtual", False) == True or data.get("broken", False) == True:
            return
        new_file = os.path.exists(self.path) == False
        try:
            with open(self.path, "a", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                if new_file == True:
                    writer.writerow(["data_ora", "workspace", "numero", "nome", "tipo", "file"])
                writer.writerow([datetime.datetime.now().isoformat(timespec="seconds"), self.runtime.workspace.name,
                                 cue.number, cue.display_name(self.runtime.workspace), cue.cue_type,
                                 cue.params["file_target"]])
            self.written = self.written + 1
        except OSError:
            pass


class SleepInhibitor:
    """Impedisce la sospensione del sistema finche' e' attivo (Show mode)."""

    def __init__(self):
        self.active = False
        self.process = None

    def enable(self) -> bool:
        if self.active == True:
            return True
        if os.name == "nt":
            try:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001 | 0x00000002)
                self.active = True
            except Exception:
                return False
            return True
        program = shutil.which("systemd-inhibit")
        if program is None:
            return False
        try:
            self.process = subprocess.Popen([program, "--what=sleep:idle", "--who=ShowSuite", "--why=Show mode",
                                             "sleep", "infinity"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            return False
        self.active = True
        return True

    def disable(self) -> None:
        if self.active == False:
            return
        if os.name == "nt":
            try:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
            except Exception:
                pass
        if self.process is not None:
            self.process.terminate()
            self.process = None
        self.active = False


class DuplicateFilter:
    """Scarta un messaggio OSC identico a uno ricevuto meno di `seconds` fa (rimbalzi di controller o doppi invii)."""

    def __init__(self, seconds: float, clock=None):
        import time
        self.seconds = seconds
        self.clock = clock if clock is not None else time.monotonic
        self.last: dict = {}

    def accept(self, address: str, arguments: list) -> bool:
        if self.seconds <= 0:
            return True
        key = (address, repr(list(arguments)))
        now = self.clock()
        previous = self.last.get(key)
        self.last[key] = now
        if len(self.last) > 2000:
            self.last = {item: moment for item, moment in self.last.items() if now - moment < self.seconds}
        return previous is None or now - previous >= self.seconds
