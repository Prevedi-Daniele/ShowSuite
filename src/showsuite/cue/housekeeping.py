"""Backup, copia dei media nel progetto e rotazione (manuale QLab 5, 2.2 Workspace Settings → File Management)."""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil

STAMP_FORMAT = "%Y-%m-%d_%H%M%S"
BACKUP_PATTERN = re.compile(r"\(Backup (\d{4}-\d{2}-\d{2}_\d{6})\)")
MAX_RECENT = 20
FILE_TARGET_TYPES = ("audio", "video")


def backup_directory(workspace_path: str) -> str:
    folder, name = os.path.split(workspace_path)
    return os.path.join(folder, os.path.splitext(name)[0] + " backups")


def backup_name(workspace_path: str, moment: datetime.datetime) -> str:
    stem = os.path.splitext(os.path.basename(workspace_path))[0]
    return "%s (Backup %s).showcue-backup" % (stem, moment.strftime(STAMP_FORMAT))


def _write_backup(workspace_path: str, moment: datetime.datetime, writer) -> str:
    directory = backup_directory(workspace_path)
    os.makedirs(directory, exist_ok=True)
    minute = moment.replace(second=0)
    # Un solo backup al minuto: quelli dello stesso minuto sono sostituiti dall'ultimo.
    for name in os.listdir(directory):
        found = BACKUP_PATTERN.search(name)
        if found is not None and datetime.datetime.strptime(found.group(1), STAMP_FORMAT).replace(second=0) == minute:
            os.remove(os.path.join(directory, name))
    path = os.path.join(directory, backup_name(workspace_path, moment))
    writer(path)
    return path


def backup_existing_file(workspace_path: str, moment: datetime.datetime | None = None) -> str | None:
    """Copia il file salvato così com'è (backup prima del salvataggio)."""
    if os.path.exists(workspace_path) == False:
        return None
    return _write_backup(workspace_path, moment or datetime.datetime.now(), lambda path: shutil.copy2(workspace_path, path))


def backup_current_state(workspace, moment: datetime.datetime | None = None) -> str | None:
    """Scrive lo stato attuale (anche non salvato) nella cartella dei backup. Richiede un workspace già salvato una volta."""
    if workspace.path == "":
        return None

    def write(path: str) -> None:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(workspace.to_dict(), handle, indent=1, ensure_ascii=False)
    return _write_backup(workspace.path, moment or datetime.datetime.now(), write)


def rotate_backups(workspace_path: str, now: datetime.datetime | None = None) -> list[str]:
    """Tiene i 20 backup più recenti dell'ultima ora, l'ultimo di ogni ora nell'ultimo giorno e l'ultimo di ogni giorno oltre.
    Ritorna i percorsi eliminati."""
    now = now or datetime.datetime.now()
    directory = backup_directory(workspace_path)
    if os.path.isdir(directory) == False:
        return []
    entries = []
    for name in os.listdir(directory):
        found = BACKUP_PATTERN.search(name)
        if found is not None:
            entries.append((datetime.datetime.strptime(found.group(1), STAMP_FORMAT), os.path.join(directory, name)))
    entries.sort(reverse=True)
    keep = set()
    recent = 0
    seen_hours = set()
    seen_days = set()
    for moment, path in entries:
        age = now - moment
        if age <= datetime.timedelta(hours=1):
            if recent < MAX_RECENT:
                keep.add(path)
            recent = recent + 1
        elif age <= datetime.timedelta(days=1):
            key = moment.strftime("%Y-%m-%d_%H")
            if key not in seen_hours:
                seen_hours.add(key)
                keep.add(path)
        else:
            key = moment.strftime("%Y-%m-%d")
            if key not in seen_days:
                seen_days.add(key)
                keep.add(path)
    removed = []
    for _moment, path in entries:
        if path not in keep:
            os.remove(path)
            removed.append(path)
    return removed


class AutoSaver:
    """Backup automatico: dopo `autosave_seconds` dalla prima modifica non salvata scrive un backup dello stato attuale.
    Approssimazione: QLab attende dall'ULTIMA modifica; qui si parte dalla prima modifica dopo l'ultimo salvataggio."""

    def __init__(self, workspace):
        self.workspace = workspace
        self.dirty_since: float | None = None
        self.override_seconds = 0.0

    def tick(self, now: float) -> str | None:
        seconds = float(self.override_seconds) if self.override_seconds > 0 else float(self.workspace.settings.get("autosave_seconds", 0))
        if seconds <= 0 or self.workspace.settings.get("backup_auto", True) == False or self.workspace.path == "":
            self.dirty_since = None
            return None
        if self.workspace.modified == False:
            self.dirty_since = None
            return None
        if self.dirty_since is None:
            self.dirty_since = now
        if now - self.dirty_since < min(max(seconds, 5.0), 600.0):
            return None
        self.dirty_since = None
        path = backup_current_state(self.workspace)
        if self.workspace.settings.get("backup_rotate", True) == True:
            rotate_backups(self.workspace.path)
        return path


def _file_digest(path: str) -> str:
    digest = hashlib.sha1()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def copy_into_project(workspace_path: str, source: str, kind: str) -> str:
    """Copia il file nella cartella `<progetto> media/<kind>`; se ce n'è già uno identico lo riusa. Ritorna il nuovo percorso."""
    folder, name = os.path.split(workspace_path)
    media_directory = os.path.join(folder, os.path.splitext(name)[0] + " media", kind)
    if os.path.abspath(os.path.dirname(source)) == os.path.abspath(media_directory):
        return source
    os.makedirs(media_directory, exist_ok=True)
    base, extension = os.path.splitext(os.path.basename(source))
    candidate = os.path.join(media_directory, base + extension)
    counter = 1
    while os.path.exists(candidate) == True:
        if os.path.getsize(candidate) == os.path.getsize(source) and _file_digest(candidate) == _file_digest(source):
            return candidate
        counter = counter + 1
        candidate = os.path.join(media_directory, "%s %d%s" % (base, counter, extension))
    shutil.copy2(source, candidate)
    return candidate


def copy_media_files(workspace) -> int:
    """Copia nel progetto i file target dei cue Audio/Video esistenti; ritorna quanti cue sono stati aggiornati."""
    if workspace.path == "":
        return 0
    changed = 0
    for cue in workspace.all_cues():
        if cue.cue_type not in FILE_TARGET_TYPES:
            continue
        source = cue.params.get("file_target", "")
        if source == "" or os.path.isfile(source) == False:
            continue
        new_path = copy_into_project(workspace.path, source, cue.cue_type)
        if new_path != source:
            cue.params["file_target"] = new_path
            changed = changed + 1
    if changed > 0:
        workspace.modified = True
    return changed
