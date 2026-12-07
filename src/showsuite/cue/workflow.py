"""Strumenti del menu Tools di QLab 5 (manuale cap. 3.1), in forma di funzioni sul modello e sul motore."""
from __future__ import annotations

import copy
import os

from .model import (TYPE_AUDIO, TYPE_FADE, TYPE_GROUP, TYPE_START, TYPE_VIDEO, GROUP_PLAYLIST, GROUP_START_FIRST,
                    GROUP_TIMELINE, Cue, Workspace)

FILE_TYPES = (TYPE_AUDIO, TYPE_VIDEO)


def jump_targets(workspace: Workspace, cues: list[Cue]) -> list[Cue]:
    """Cue bersaglio dei cue indicati (Jump to selected cues' targets)."""
    found = []
    for cue in cues:
        target = workspace.find_by_id(cue.target_id) if cue.target_id != "" else None
        if target is not None and target not in found:
            found.append(target)
    return found


def related_cues(workspace: Workspace, cue: Cue | None) -> list[Cue]:
    """Cue che hanno `cue` come bersaglio o che sono il suo bersaglio (Highlight Related Cues)."""
    if cue is None:
        return []
    related = []
    for other in workspace.all_cues():
        if other is cue:
            continue
        if other.target_id == cue.unique_id or cue.target_id == other.unique_id:
            related.append(other)
    return related


def shuffle_group(group: Cue, random_source) -> bool:
    """Mescola l'ordine dei figli di un Group Playlist; per gli altri gruppi non fa nulla."""
    if group.cue_type != TYPE_GROUP or group.params.get("group_mode") != GROUP_PLAYLIST:
        return False
    random_source.shuffle(group.children)
    return True


class SequenceRecorder:
    """Record Cue Sequence: registra i cue avviati a mano e crea un Group di cue Start con i tempi reali."""

    def __init__(self, runtime):
        self.runtime = runtime
        self.recording = False
        self.mode = GROUP_TIMELINE
        self.started: list[tuple[float, Cue]] = []
        self.origin_time = 0.0

    def start(self, mode: int = GROUP_TIMELINE) -> None:
        self.mode = mode
        self.started = []
        self.origin_time = self.runtime.clock.now()
        self.recording = True
        self.runtime.listeners.append(self._listener)

    def _listener(self, name: str, cue, data: dict) -> None:
        if self.recording == False or name != "start" or cue is None:
            return
        if data.get("origin") not in ("go", "trigger", "osc", "script") or data.get("preview", False) == True:
            return
        if any(item is cue for _time, item in self.started):
            return
        self.started.append((self.runtime.clock.now() - self.origin_time, cue))

    def stop(self, after: Cue | None = None) -> Cue | None:
        """Ferma la registrazione e crea il gruppo sotto `after` (o in fondo alla lista attiva)."""
        self.recording = False
        if self._listener in self.runtime.listeners:
            self.runtime.listeners.remove(self._listener)
        if len(self.started) == 0:
            return None
        workspace = self.runtime.workspace
        parent = after.parent if after is not None and after.parent is not None else workspace.active_list()
        index = parent.children.index(after) + 1 if after is not None and after in parent.children else None
        group = workspace.new_cue(TYPE_GROUP, parent, index)
        group.name = "Sequenza registrata"
        group.params["group_mode"] = self.mode
        previous_time = 0.0
        for seconds, source in self.started:
            start = workspace.new_cue(TYPE_START, group)
            start.target_id = source.unique_id
            start.target_number = source.number
            if self.mode == GROUP_TIMELINE:
                start.pre_wait = round(seconds, 3)
            else:
                start.pre_wait = round(seconds - previous_time, 3)
                start.continue_mode = 1
            previous_time = seconds
        if self.mode != GROUP_TIMELINE:
            group.children[-1].continue_mode = 0
        workspace.modified = True
        return group


def missing_file_cues(runtime) -> list[Cue]:
    return [cue for cue in runtime.workspace.all_cues()
            if cue.cue_type in FILE_TYPES and cue.params.get("file_target", "") != ""
            and os.path.exists(cue.params["file_target"]) == False]


def search_missing_files(cues: list[Cue], folder: str) -> dict[str, list[str]]:
    """Cerca nella cartella (ricorsivamente) i file con lo stesso nome dei target mancanti: {unique_id: [percorsi]}."""
    wanted = {}
    for cue in cues:
        wanted.setdefault(os.path.basename(cue.params["file_target"]).lower(), []).append(cue.unique_id)
    result: dict[str, list[str]] = {}
    for root, _directories, files in os.walk(folder):
        for name in files:
            for identifier in wanted.get(name.lower(), []):
                result.setdefault(identifier, []).append(os.path.join(root, name))
    return result


def relink(cue: Cue, path: str) -> None:
    cue.params["file_target"] = path
    cue.params["media_duration"] = None


def copy_levels(cue: Cue) -> dict:
    return copy.deepcopy(cue.params.get("levels", {}))


def paste_levels(levels: dict, cue: Cue) -> bool:
    """Incolla i livelli audio su un cue Audio o Fade."""
    if cue.cue_type not in (TYPE_AUDIO, TYPE_FADE):
        return False
    cue.params["levels"] = copy.deepcopy(levels)
    return True


def copy_fade_shape(cue: Cue) -> dict | None:
    if cue.cue_type == TYPE_AUDIO:
        return copy.deepcopy(cue.params.get("integrated_fade"))
    if cue.cue_type == TYPE_FADE:
        return copy.deepcopy(cue.params.get("curve"))
    return None


def paste_fade_shape(shape: dict | None, cue: Cue) -> bool:
    if shape is None:
        return False
    if cue.cue_type == TYPE_AUDIO and "points" in shape:
        cue.params["integrated_fade"] = copy.deepcopy(shape)
        return True
    if cue.cue_type == TYPE_FADE and "type" in shape:
        cue.params["curve"] = copy.deepcopy(shape)
        return True
    return False


def set_levels_from_target(workspace: Workspace, fade: Cue) -> bool:
    target = workspace.find_by_id(fade.target_id) if fade.target_id != "" else None
    if fade.cue_type != TYPE_FADE or target is None or target.cue_type not in (TYPE_AUDIO, TYPE_VIDEO):
        return False
    fade.params["levels"] = copy.deepcopy(target.params.get("levels", {}))
    return True


SILENT_LEVEL = -200.0


def set_all_silent(cue: Cue, input_count: int, output_count: int) -> None:
    """Levels → Set all silent: tutti i crosspoint a -inf (il main non cambia)."""
    levels = cue.params.setdefault("levels", {})
    for key in [key for key in levels if "/" in key]:
        del levels[key]
    for row in range(1, input_count + 1):
        for column in range(1, output_count + 1):
            levels["%d/%d" % (row, column)] = SILENT_LEVEL


def set_default_levels(cue: Cue) -> None:
    """Levels → Set Default Levels: main a 0 dB, matrice di default (diagonale), nessun gang."""
    levels = cue.params.setdefault("levels", {})
    for key in [key for key in levels if "/" in key]:
        del levels[key]
    levels["main"] = 0.0
    cue.params["level_gangs"] = {}


def gang_move(cue: Cue, key: str, new_value: float, current_value: float, maximum: float = 12.0) -> dict:
    """Muove un crosspoint e, insieme, quelli dello stesso gang della stessa quantità; chi arriva al limite si ferma
    (APPROSSIMAZIONE: il manuale dice che dopo il limite gli altri 'si riallineano'; qui restano ai limiti)."""
    levels = cue.params.setdefault("levels", {})
    gangs = cue.params.get("level_gangs", {})
    delta = new_value - current_value
    members = [key]
    label = gangs.get(key, "")
    if label != "":
        members = [name for name, value in gangs.items() if value == label]
        if key not in members:
            members.append(key)
    changed = {}
    for member in members:
        base = float(levels.get(member, SILENT_LEVEL))
        if member == key:
            target = new_value
        elif base <= SILENT_LEVEL and delta < 0:
            target = base
        else:
            target = base + delta
        levels[member] = max(SILENT_LEVEL, min(maximum, target))
        changed[member] = levels[member]
    return changed


# ---------------------------------------------------------------- trim e slip nella Timeline (manuale 2.10)
MINIMUM_TRIM_LENGTH = 0.05


def _media_bounds(cue: Cue):
    """(start, end, media, rate) per un cue Audio/Video con file di durata nota, altrimenti None."""
    from .model import TYPE_AUDIO, TYPE_VIDEO
    media = cue.params.get("media_duration")
    if cue.cue_type not in (TYPE_AUDIO, TYPE_VIDEO) or not media:
        return None
    end = cue.params.get("end_time")
    return (float(cue.params.get("start_time", 0.0)), float(end) if end is not None else float(media), float(media),
            max(0.03, float(cue.params.get("rate", 1.0))))


def trim_start(cue: Cue, new_pre_wait: float) -> bool:
    """Trascinare l'inizio: cambiano insieme pre-wait e punto d'inizio (o, senza media, la durata)."""
    wanted_delta = max(0.0, new_pre_wait) - cue.pre_wait
    bounds = _media_bounds(cue)
    if bounds is not None:
        start, end, media, rate = bounds
        new_start = min(max(0.0, start + wanted_delta * rate), end - MINIMUM_TRIM_LENGTH * rate)
        delta = (new_start - start) / rate
        cue.params["start_time"] = round(new_start, 4)
        cue.pre_wait = round(max(0.0, cue.pre_wait + delta), 4)
        return True
    length = float(cue.duration)
    if length <= 0:
        return False
    delta = min(wanted_delta, length - MINIMUM_TRIM_LENGTH)
    if cue.pre_wait + delta < 0.0:
        delta = 0.0 - cue.pre_wait
    cue.pre_wait = round(cue.pre_wait + delta, 4)
    cue.duration = round(length - delta, 4)
    return True


def trim_end(cue: Cue, new_length: float) -> bool:
    """Trascinare la fine: cambia il punto finale (Audio/Video) o la durata; la durata del cue ne segue."""
    bounds = _media_bounds(cue)
    if bounds is not None:
        start, end, media, rate = bounds
        new_end = min(media, max(start + MINIMUM_TRIM_LENGTH * rate, start + new_length * rate))
        cue.params["end_time"] = None if abs(new_end - media) < 1e-6 else round(new_end, 4)
        return True
    if float(cue.duration) <= 0:
        return False
    cue.duration = round(max(MINIMUM_TRIM_LENGTH, new_length), 4)
    return True


def slip(cue: Cue, delta_seconds: float) -> bool:
    """Sposta il tratto di file usato senza cambiare pre-wait e durata; solo Audio/Video senza slice."""
    bounds = _media_bounds(cue)
    if bounds is None or len(cue.params.get("slices", [])) > 0:
        return False
    start, end, media, rate = bounds
    delta = delta_seconds * rate
    delta = max(0.0 - start, min(media - end, delta))
    cue.params["start_time"] = round(start + delta, 4)
    new_end = end + delta
    cue.params["end_time"] = None if abs(new_end - media) < 1e-6 else round(new_end, 4)
    return True
