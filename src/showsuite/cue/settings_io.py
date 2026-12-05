"""Import ed export delle impostazioni del workspace (manuale 2.2) per sezione."""
from __future__ import annotations

import copy
import json

from .model import Workspace, default_settings

SETTINGS_FILE_KIND = "showsuite-settings"

# sezione -> (chiavi di workspace.settings, chiavi di workspace.patches)
SECTIONS = {
    "General": (["min_go_time", "key_up", "panic_duration", "auto_number", "auto_number_increment", "auto_load_default",
                 "lock_playhead_to_selection", "start_cue_on_open", "prompt_cue_on_close", "copy_media",
                 "autosave_seconds", "backup_auto", "backup_before_save", "backup_rotate", "open_cue_number",
                 "close_cue_number", "always_audition", "max_volume", "min_volume", "display_size",
                 "active_cues_sort"], []),
    "Controls": (["keyboard_controls", "musical_midi_controls", "osc_controls", "use_musical_midi"], []),
    "Network": (["osc_access", "osc_port", "osc_reply_port", "osc_plain_port", "passcodes"], ["network"]),
    "MIDI": (["midi_channel", "use_msc", "msc_device_id", "msc_broadcast"], ["midi"]),
    "Audio": ([], ["audio", "audio_input", "audio_map"]),
    "Video": ([], ["video_stage", "video_route"]),
    "Light": ([], ["light"]),
    "Audition": (["audition"], []),
    "Templates": (["cue_templates"], []),
    "Overrides": (["overrides"], []),
}


def export_settings(workspace: Workspace, sections: list[str] | None = None) -> dict:
    chosen = list(SECTIONS) if sections is None else sections
    data = {"kind": SETTINGS_FILE_KIND, "sections": {}}
    for name in chosen:
        setting_keys, patch_keys = SECTIONS[name]
        data["sections"][name] = {
            "settings": {key: copy.deepcopy(workspace.settings[key]) for key in setting_keys if key in workspace.settings},
            "patches": {key: copy.deepcopy(workspace.patches[key]) for key in patch_keys if key in workspace.patches}}
    return data


def import_settings(workspace: Workspace, data: dict, sections: list[str] | None = None) -> list[str]:
    """Le impostazioni importate sostituiscono quelle esistenti. Ritorna le sezioni applicate."""
    if data.get("kind") != SETTINGS_FILE_KIND:
        raise ValueError("non è un file di impostazioni ShowSuite")
    applied = []
    for name, content in data.get("sections", {}).items():
        if name not in SECTIONS or (sections is not None and name not in sections):
            continue
        workspace.settings.update(copy.deepcopy(content.get("settings", {})))
        workspace.patches.update(copy.deepcopy(content.get("patches", {})))
        applied.append(name)
    workspace.modified = True
    return applied


def default_settings_file() -> dict:
    """Impostazioni di fabbrica nello stesso formato di un file esportato (sorgente 'impostazioni predefinite')."""
    fresh = Workspace()
    fresh.settings = default_settings()
    return export_settings(fresh)


def save_settings_file(workspace: Workspace, path: str, sections: list[str] | None = None) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(export_settings(workspace, sections), handle, indent=1, ensure_ascii=False)


def load_settings_file(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)
