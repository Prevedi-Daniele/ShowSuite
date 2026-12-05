"""Workspace Templates (manuale 2.3) e workspace recenti (Launcher, 3.4). Nessuna dipendenza da Qt."""
from __future__ import annotations

import json
import os
import shutil

from .model import Workspace, new_unique_id

TEMPLATE_EXTENSION = ".showtemplate"
MAXIMUM_RECENT = 20
DEFAULT_TEMPLATE_KEY = "default_template"


def configuration_directory() -> str:
    base = os.environ.get("SHOWSUITE_CONFIG", "")
    if base == "":
        base = os.path.join(os.path.expanduser("~"), ".config", "showsuite")
    os.makedirs(base, exist_ok=True)
    return base


def template_directory(directory: str | None = None) -> str:
    path = directory if directory is not None else os.path.join(configuration_directory(), "templates")
    os.makedirs(path, exist_ok=True)
    return path


def _template_path(name: str, directory: str | None) -> str:
    cleaned = name.strip().replace("/", "_").replace("\\", "_")
    if cleaned == "":
        raise ValueError("nome template vuoto")
    return os.path.join(template_directory(directory), cleaned + TEMPLATE_EXTENSION)


def _preferences_path(directory: str | None) -> str:
    return os.path.join(template_directory(directory), "preferences.json")


def _read_preferences(directory: str | None) -> dict:
    try:
        with open(_preferences_path(directory), "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def _write_preferences(preferences: dict, directory: str | None) -> None:
    with open(_preferences_path(directory), "w", encoding="utf-8") as handle:
        json.dump(preferences, handle, indent=1)


def list_templates(directory: str | None = None) -> list[dict]:
    """Elenco dei template: nome, percorso, valido (un file non leggibile come template è 'invalid')."""
    found = []
    folder = template_directory(directory)
    default = default_template_name(directory)
    for file_name in sorted(os.listdir(folder)):
        if file_name.endswith(TEMPLATE_EXTENSION) == False:
            continue
        path = os.path.join(folder, file_name)
        name = file_name[:-len(TEMPLATE_EXTENSION)]
        try:
            with open(path, "r", encoding="utf-8") as handle:
                Workspace.from_dict(json.load(handle))
            valid = True
        except (OSError, ValueError, KeyError, TypeError):
            valid = False
        found.append({"name": name, "path": path, "valid": valid, "default": name == default})
    return found


def save_template(workspace: Workspace, name: str, directory: str | None = None, replace: bool = False) -> str:
    path = _template_path(name, directory)
    if os.path.exists(path) == True and replace == False:
        raise FileExistsError(name)
    temporary_path = path + ".tmp"
    with open(temporary_path, "w", encoding="utf-8") as handle:
        json.dump(workspace.to_dict(), handle, indent=1, ensure_ascii=False)
    os.replace(temporary_path, path)
    return path


def new_from_template(name: str, directory: str | None = None) -> Workspace:
    """Copia esatta del template: nuovo workspace non salvato, con un nuovo identificatore."""
    with open(_template_path(name, directory), "r", encoding="utf-8") as handle:
        workspace = Workspace.from_dict(json.load(handle))
    workspace.workspace_id = new_unique_id()
    workspace.path = ""
    workspace.modified = False
    return workspace


def delete_template(name: str, directory: str | None = None) -> None:
    os.remove(_template_path(name, directory))
    preferences = _read_preferences(directory)
    if preferences.get(DEFAULT_TEMPLATE_KEY) == name:
        preferences.pop(DEFAULT_TEMPLATE_KEY)
        _write_preferences(preferences, directory)


def rename_template(old_name: str, new_name: str, directory: str | None = None) -> None:
    new_path = _template_path(new_name, directory)
    if os.path.exists(new_path) == True:
        raise FileExistsError(new_name)
    os.rename(_template_path(old_name, directory), new_path)
    preferences = _read_preferences(directory)
    if preferences.get(DEFAULT_TEMPLATE_KEY) == old_name:
        preferences[DEFAULT_TEMPLATE_KEY] = new_name.strip()
        _write_preferences(preferences, directory)


def set_default_template(name: str | None, directory: str | None = None) -> None:
    preferences = _read_preferences(directory)
    if name is None:
        preferences.pop(DEFAULT_TEMPLATE_KEY, None)
    else:
        if os.path.exists(_template_path(name, directory)) == False:
            raise FileNotFoundError(name)
        preferences[DEFAULT_TEMPLATE_KEY] = name
    _write_preferences(preferences, directory)


def default_template_name(directory: str | None = None) -> str | None:
    name = _read_preferences(directory).get(DEFAULT_TEMPLATE_KEY)
    if name is None or os.path.exists(_template_path(name, directory)) == False:
        return None
    return name


def new_default_workspace(directory: str | None = None) -> Workspace:
    """Nuovo workspace col template predefinito (se c'è e si legge), altrimenti vuoto."""
    name = default_template_name(directory)
    if name is not None:
        try:
            return new_from_template(name, directory)
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return Workspace()


def export_template(name: str, destination: str, directory: str | None = None) -> None:
    shutil.copyfile(_template_path(name, directory), destination)


def import_template(source: str, directory: str | None = None) -> str:
    name = os.path.basename(source)
    if name.endswith(TEMPLATE_EXTENSION):
        name = name[:-len(TEMPLATE_EXTENSION)]
    with open(source, "r", encoding="utf-8") as handle:
        Workspace.from_dict(json.load(handle))
    shutil.copyfile(source, _template_path(name, directory))
    return name


# ---------------------------------------------------------------- workspace recenti
def _recent_path() -> str:
    return os.path.join(configuration_directory(), "recent.json")


def list_recent() -> list[str]:
    try:
        with open(_recent_path(), "r", encoding="utf-8") as handle:
            paths = json.load(handle)
    except (OSError, ValueError):
        return []
    return [path for path in paths if isinstance(path, str)]


def add_recent(path: str) -> None:
    paths = [item for item in list_recent() if item != path]
    paths.insert(0, path)
    with open(_recent_path(), "w", encoding="utf-8") as handle:
        json.dump(paths[:MAXIMUM_RECENT], handle)


def clear_recent() -> None:
    with open(_recent_path(), "w", encoding="utf-8") as handle:
        json.dump([], handle)
