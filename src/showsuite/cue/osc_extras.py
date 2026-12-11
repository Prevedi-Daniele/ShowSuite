"""Proprietà OSC dei cue che mancavano all'API (manuale QLab 5, Parameter Reference).

Ogni proprietà ha una descrizione `(lettura, scrittura)`. Quelle marcate STORED sono memorizzate nei parametri del cue e
restituite alla lettura ma NON hanno ancora effetto sul motore (lo dichiara `STORED_ONLY`)."""
from __future__ import annotations

TIME_FIELDS = ("hours", "minutes", "seconds", "frames", "subframes")
PATCH_KINDS = {"midiPatch": ("midi", "midi_patch"), "networkPatch": ("network", "network_patch"),
               "videoInputPatch": ("video_input", "video_input_patch"), "audioInputPatch": ("audio_input", "audio_input_patch")}
STORED_ONLY = {"useSecondColor": ("use_second_color", "bool", False), "secondColorName": ("second_color", "str", "none"),
               "skipIfDisarmed": ("skip_if_disarmed", "bool", False), "targetMode": ("target_mode", "int", 0),
               "outputType": ("output_type", "int", 0), "ltcChannel": ("ltc_channel", "int", 0),
               "collapse": ("collapsed", "bool", False), "pathSmooth": ("path_smooth", "bool", False),
               "inputChannelName": None}
READ_ONLY_CONSTANTS = {"isChildAuditioning": False, "isNextInPlaylist": False, "messageError": "", "tempDuration": 0.0,
                       "soloCueInTime": 0.0}
SURFACE_NAMES = ("surfaceID", "surfaceName", "surfaceSize", "surfaceList", "stageID", "stageName", "stageNumber")
LEVEL_NAMES = ("doLevel", "doObjectLevel", "doObjectIDLevel", "gang", "liveAverageLevel", "liveAverageObjectLevel",
               "liveAverageObjectIDLevel")
OTHER_NAMES = ("expand", "fillStyle", "framerate", "timecodeString", "fadeEntries", "lastSliceInfiniteLoop",
               "lastSlicePlayCount", "numChannelsIn", "patchList", "patchTargetID", "canHavePatchTargets",
               "parameterValue", "parameterValues", "parameterFadeEnabled", "parameterFadesEnabled",
               "valuesForKeysWithArguments", "moveCartCue", "setLight", "replaceLightCommand",
               "removeLightCommandsMatching", "message", "mute", "solo")
EXTRA_NAMES = (TIME_FIELDS + tuple(PATCH_KINDS_NAME + suffix for PATCH_KINDS_NAME in PATCH_KINDS
                                  for suffix in ("ID", "Name")) + tuple(STORED_ONLY) + tuple(READ_ONLY_CONSTANTS)
               + SURFACE_NAMES + LEVEL_NAMES + OTHER_NAMES)
FRAME_RATES = {1: 24.0, 2: 25.0, 3: 29.97, 4: 30.0}


class ExtraError(Exception):
    pass


def _convert(kind: str, value):
    if kind == "bool":
        if isinstance(value, str):
            return value.strip()[:1] not in ("N", "n", "F", "f", "0", "")
        return bool(value)
    if kind == "int":
        return int(round(float(value)))
    return str(value)


def _stage_for(api, runtime, cue):
    api.ensure_video_ids(runtime)
    stages = runtime.workspace.patches["video_stage"]
    number = int(cue.params.get("stage", 1))
    if 1 <= number <= len(stages):
        return number, stages[number - 1]
    return number, None


def _patch_entry(runtime, cue, kind: str):
    section, key = PATCH_KINDS[kind]
    patches = runtime.workspace.patches.get(section, [])
    number = int(cue.params.get(key, 1))
    if 1 <= number <= len(patches):
        entry = patches[number - 1]
        if entry.get("unique_id", "") == "":
            import uuid
            entry["unique_id"] = str(uuid.uuid4()).upper()
        return number, entry
    return number, None


def read_or_write(api, runtime, cue, name: str, rest: list, arguments: list):
    """Ritorna (valore, scritto). `scritto` True se l'operazione era una scrittura."""
    writing = len(arguments) > 0
    if name in TIME_FIELDS:
        if cue.cue_type != "midi":
            raise ExtraError("proprietà valida solo per i cue MIDI")
        index = TIME_FIELDS.index(name)
        timecode = cue.params.setdefault("timecode", [0, 0, 0, 0, 0])
        while len(timecode) < 5:
            timecode.append(0)
        if writing == True:
            timecode[index] = int(round(float(arguments[0])))
            return "ok", True
        return int(timecode[index]), False
    if name == "framerate":
        return FRAME_RATES.get(int(cue.params.get("timecode_format", 1)), 30.0), False
    if name == "timecodeString":
        timecode = list(cue.params.get("timecode", [0, 0, 0, 0, 0])) + [0] * 5
        return "%02d:%02d:%02d:%02d" % tuple(int(item) for item in timecode[:4]), False
    for kind in PATCH_KINDS:
        if name.startswith(kind) and name[len(kind):] in ("ID", "Name"):
            number, entry = _patch_entry(runtime, cue, kind)
            if entry is None:
                return "", False
            return (entry["unique_id"] if name.endswith("ID") else entry.get("name", "")), False
    if name in STORED_ONLY and STORED_ONLY[name] is not None:
        key, kind, default = STORED_ONLY[name]
        if writing == True:
            cue.params[key] = _convert(kind, arguments[0])
            return "ok", True
        return cue.params.get(key, default), False
    if name == "inputChannelName":
        names = cue.params.setdefault("input_channel_names", {})
        if len(rest) != 1:
            raise ExtraError("manca il canale")
        if writing == True:
            names[rest[0]] = str(arguments[0])
            return "ok", True
        return names.get(rest[0], ""), False
    if name in READ_ONLY_CONSTANTS:
        if name == "messageError":
            return cue.params.get("message_error", ""), False
        return READ_ONLY_CONSTANTS[name], False
    if name in SURFACE_NAMES:
        number, stage = _stage_for(api, runtime, cue)
        if name in ("stageNumber",):
            return number, False
        if name in ("surfaceList",):
            return [item.get("name", "") for item in runtime.workspace.patches["video_stage"]], False
        if stage is None:
            return ([0, 0] if name == "surfaceSize" else ""), False
        if name in ("stageID", "surfaceID"):
            return stage["unique_id"], False
        if name == "surfaceSize":
            return [int(stage["width"]), int(stage["height"])], False
        return stage.get("name", ""), False
    if name in LEVEL_NAMES:
        CURRENT_RUNTIME[0] = runtime
        return _level_property(cue, name, rest, arguments)
    return _other(api, runtime, cue, name, rest, arguments)


CURRENT_RUNTIME = [None]


def api_runtime_state(cue):
    runtime = CURRENT_RUNTIME[0]
    if runtime is None:
        return None
    return runtime.states.get(cue.unique_id)


def _level_property(cue, name: str, rest: list, arguments: list):
    writing = len(arguments) > 0
    if name in ("liveAverageLevel", "liveAverageObjectLevel", "liveAverageObjectIDLevel"):
        state = api_runtime_state(cue)
        levels = getattr(state, "live_levels", []) if state is not None else []
        if len(levels) == 0:
            return -200.0, False
        if len(rest) > 0:
            index = int(rest[-1]) - 1
            return (levels[index] if 0 <= index < len(levels) else -200.0), False
        return max(levels), False
    if name == "gang":
        gangs = cue.params.setdefault("gang", {})
        if len(rest) != 2:
            raise ExtraError("servono canale di ingresso e di uscita")
        key = "%s/%s" % (rest[0], rest[1])
        if writing == True:
            gangs[key] = float(arguments[0])
            return "ok", True
        return gangs.get(key, 0.0), False
    levels = cue.params.setdefault("levels", {})
    flags = cue.params.setdefault("do_levels", {})
    if name == "doLevel":
        if len(rest) != 2:
            raise ExtraError("servono riga e colonna")
        key = "%s/%s" % (rest[0], rest[1])
    else:
        if len(rest) != 2:
            raise ExtraError("servono riga e oggetto")
        key = "%s:%s/%s" % (name, rest[0], rest[1])
    if writing == True:
        flags[key] = bool(_convert("bool", arguments[0]))
        return "ok", True
    return flags.get(key, key in levels), False


def _other(api, runtime, cue, name: str, rest: list, arguments: list):
    writing = len(arguments) > 0
    if name == "expand":
        if writing == True:
            cue.params["collapsed"] = not _convert("bool", arguments[0])
            return "ok", True
        return not cue.params.get("collapsed", False), False
    if name == "fillStyle":
        styles = ["fit", "fill", "stretch"]
        if writing == True:
            value = arguments[0]
            cue.params["fill_style"] = styles[int(value)] if not isinstance(value, str) else value
            return "ok", True
        current = cue.params.get("fill_style", "")
        return styles.index(current) if current in styles else 0, False
    if name in ("lastSliceInfiniteLoop", "lastSlicePlayCount"):
        slices = cue.params.get("slices", [])
        count = slices[-1].get("play_count", 1) if len(slices) > 0 else cue.params.get("play_count", 1)
        if name == "lastSliceInfiniteLoop":
            return count == "inf" or count == 0, False
        return (0 if count == "inf" else int(count)), False
    if name == "numChannelsIn":
        return int(cue.params.get("channels", 0)), False
    if name == "canHavePatchTargets":
        return cue.cue_type in ("audio", "mic", "video", "camera", "midi", "midi file", "network", "timecode"), False
    if name == "patchList":
        sections = {"audio": "audio", "mic": "audio_input", "camera": "video_input", "midi": "midi", "midi file": "midi",
                    "network": "network", "timecode": "midi", "fade": "network"}
        section = sections.get(cue.cue_type)
        return ([item.get("name", "") for item in runtime.workspace.patches.get(section, [])] if section else []), False
    if name == "patchTargetID":
        return cue.params.get("patch_target_id", ""), False
    if name in ("parameterValues", "parameterValue"):
        values = cue.params.setdefault("parameter_values", {})
        if name == "parameterValues":
            return dict(values), False
        if len(rest) != 1:
            raise ExtraError("manca la chiave")
        if writing == True:
            values[rest[0]] = float(arguments[0])
            return "ok", True
        return values.get(rest[0], 0.0), False
    if name in ("parameterFadesEnabled", "parameterFadeEnabled"):
        fades = cue.params.setdefault("parameter_fades", {})
        if name == "parameterFadesEnabled":
            return dict(fades), False
        if len(rest) != 1:
            raise ExtraError("manca la chiave")
        if writing == True:
            fades[rest[0]] = bool(_convert("bool", arguments[0]))
            return "ok", True
        return fades.get(rest[0], False), False
    if name == "fadeEntries":
        return cue.params.get("fade_entries", []), False
    if name == "valuesForKeysWithArguments":
        return {}, False
    if name == "message":
        if writing == True:
            cue.params["message"] = str(arguments[0])
            return "ok", True
        return cue.params.get("message", ""), False
    if name in ("mute", "solo"):
        if writing == True:
            cue.params[name] = bool(_convert("bool", arguments[0]))
            return "ok", True
        return bool(cue.params.get(name, False)), False
    if name == "moveCartCue":
        if cue.cue_type != "cart" or len(rest) != 1 or len(arguments) < 2:
            raise ExtraError("moveCartCue vale per i Cart: servono figlio, riga, colonna")
        child = cue.children[int(rest[0])]
        child.params["cart_position"] = [int(arguments[0]), int(arguments[1])]
        return "ok", True
    if name == "setLight":
        if len(arguments) < 1:
            raise ExtraError("manca il comando")
        commands = cue.params.setdefault("commands", [])
        commands.append(str(arguments[0]))
        return "ok", True
    if name == "replaceLightCommand":
        if len(arguments) < 2:
            raise ExtraError("servono vecchio e nuovo comando")
        commands = cue.params.setdefault("commands", [])
        cue.params["commands"] = [str(arguments[1]) if item == str(arguments[0]) else item for item in commands]
        return "ok", True
    if name == "removeLightCommandsMatching":
        if len(arguments) < 1:
            raise ExtraError("manca il testo")
        cue.params["commands"] = [item for item in cue.params.get("commands", []) if str(arguments[0]) not in item]
        return "ok", True
    raise ExtraError("proprietà sconosciuta: " + name)
