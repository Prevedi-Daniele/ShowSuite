"""Integrazione Cue <-> Light: il Light cue pilota la sezione Light (in locale o via OSC).

Il linguaggio dei comandi (una riga per comando nel parametro `commands`) e' descritto in `lightlang.py`:
sintassi QLab `10 = 53`, `Par 1.Red = 100`, intervalli, elenchi, gruppi, `pass`, `home`, `cue A` e le vecchie forme."""
from __future__ import annotations

from . import curves
from .engine import ActionHandler, CueState, Runtime
from .model import TYPE_LIGHT
from .lightlang import parse_commands, parse_all

DIMMER_NAMES = ("dimmer", "intensity")


def parse_command(line: str) -> dict:
    """Primo comando di una riga (compatibilita'): vedi lightlang.parse_commands per l'espansione completa."""
    return parse_commands(line)[0]


def pulled_value(runtime: Runtime, command: dict):
    """Valore (0-1) che `command` prende dal Light cue indicato in `source_cue` (con il moltiplicatore); None se non c'e'."""
    source = runtime.workspace.find_by_number(command["source_cue"])
    if source is None or source.cue_type != TYPE_LIGHT:
        return None
    try:
        commands = parse_all(source.params.get("commands", []))
    except ValueError:
        return None
    for candidate in commands:
        if candidate["kind"] == "fixture" and candidate["fixture"] == command["fixture"] \
                and candidate["channel"].lower() == command["channel"].lower() and candidate["mode"] == "value":
            return max(0.0, min(1.0, candidate["value"] * command["factor"]))
    return None


def run_light_fade(bridge, runtime: Runtime, state: CueState, position: float) -> None:
    """Fade cue con `targets_light`: porta gli strumenti dei comandi `light_commands` del Fade al loro valore (stesse regole del Light cue)."""
    if getattr(state, "light_fade_commands", None) is None:
        commands = LightHandler(bridge).resolve_commands(runtime, state.cue.params.get("light_commands", []))
        state.light_fade_commands = [command for command in commands if command["kind"] == "fixture"]
        state.light_fade_begin = {index: bridge.current_value(command) for index, command in enumerate(state.light_fade_commands)}
    curve = state.cue.params.get("curve")
    for index, command in enumerate(state.light_fade_commands):
        bridge.apply(command, curves.interpolate(state.light_fade_begin[index], command["value"], position, curve))


class LocalLightBridge:
    """Pilota direttamente un `ActionRunner` della sezione Light nello stesso processo."""

    def __init__(self, runner):
        self.runner = runner

    def _project(self):
        return self.runner.engine.project

    def _fixture_names(self, name: str) -> list:
        """Strumenti indicati da un nome: un gruppo del progetto, `all` o un singolo strumento."""
        project = self._project()
        lowered = name.strip().lower()
        for group in getattr(project, "groups", []):
            if group.name.lower() == lowered:
                return list(group.fixtures)
        if lowered == "all":
            return [fixture.name for fixture in project.patch.fixtures]
        return [name]

    def _has_channel(self, fixture: str, channel: str) -> bool:
        try:
            fx = self._project().patch.find(fixture)
        except Exception:
            return False
        if channel == "":
            return len(fx.profile.channels) > 0
        return any(candidate.name.lower() == channel.lower() for candidate in fx.profile.channels)

    def expand(self, command: dict) -> list:
        """Espande gruppi e `all`; gli strumenti senza il parametro sono ignorati se il comando e' multiplo, altrimenti e' un errore."""
        if command["kind"] != "fixture":
            return [command]
        names = self._fixture_names(command["fixture"])
        multiple = len(names) > 1 or command["fixture"].strip().lower() == "all" or command.get("lenient", False) == True \
            or names != [command["fixture"]]
        result = []
        for name in names:
            if self._has_channel(name, command["channel"]) == True:
                entry = dict(command)
                entry["fixture"] = name
                result.append(entry)
            elif multiple == False:
                try:
                    self._project().patch.find(name)
                except Exception:
                    raise ValueError("strumento sconosciuto: " + name)
                raise ValueError("canale sconosciuto: " + command["channel"])
        return result

    def fade_light(self, runtime: Runtime, state: CueState, position: float) -> None:
        run_light_fade(self, runtime, state, position)

    def home_value(self, command: dict) -> float:
        name = self._channel_name(command["fixture"], command["channel"])
        fx = self._project().patch.find(command["fixture"])
        for candidate in fx.profile.channels:
            if candidate.name == name:
                return float(candidate.default) / 255.0
        return 0.0

    def _channel_name(self, fixture: str, channel: str) -> str:
        fx = self.runner.engine.project.patch.find(fixture)
        if channel == "":
            for candidate in fx.profile.channels:
                if candidate.name.lower() in DIMMER_NAMES:
                    return candidate.name
            return fx.profile.channels[0].name
        for candidate in fx.profile.channels:
            if candidate.name.lower() == channel.lower():
                return candidate.name
        raise ValueError("canale sconosciuto: " + channel)

    def current_value(self, command: dict) -> float:
        name = self._channel_name(command["fixture"], command["channel"])
        return self.runner.engine.get_value(command["fixture"], name) / 255.0

    def apply(self, command: dict, value: float | None = None) -> None:
        kind = command["kind"]
        if kind == "cue":
            self.runner.run("cue", {"cue": command["name"]}, 1.0 if command["on"] else 0.0)
        elif kind == "plain":
            self.runner.run(command["action"], {}, command["value"])
        elif kind == "fixture":
            if command.get("mode", "value") == "pass":
                return
            name = self._channel_name(command["fixture"], command["channel"])
            level = value if value is not None else command["value"]
            if level is None:
                level = self.home_value(command)
            self.runner.run("fixture", {"fixture": command["fixture"], "channel": name}, level)
        elif kind == "osc":
            from ..light.control.osc import dispatch
            dispatch(self.runner, command["address"], command["arguments"])

    def dashboard(self, path: list, arguments: list):
        if path[:1] == ["clear"]:
            self.runner.engine.clear_programmer()
            return "ok"
        if path[:1] == ["setLight"]:
            target = path[1] if len(path) > 1 else str(arguments[0])
            value = float(arguments[-1] if len(path) > 1 else arguments[1])
            fixture, dot, channel = target.rpartition(".")
            if dot == "":
                fixture, channel = target, ""
            for command in self.expand({"kind": "fixture", "fixture": fixture, "channel": channel, "value": value / 100.0,
                                        "mode": "value", "source_cue": "", "factor": 1.0, "lenient": False}):
                self.apply(command)
            return "ok"
        raise ValueError("comando dashboard non supportato: " + "/".join(path))


class RemoteLightBridge:
    """Invia a Light i comandi come messaggi OSC (stile Lightkey) tramite un patch di rete dei Cue."""

    def __init__(self, hub, network_patch: int):
        self.hub = hub
        self.network_patch = network_patch
        self.known: dict = {}

    def expand(self, command: dict) -> list:
        return [command]

    def home_value(self, command: dict) -> float:
        return 0.0

    def fade_light(self, runtime: Runtime, state: CueState, position: float) -> None:
        run_light_fade(self, runtime, state, position)

    def current_value(self, command: dict) -> float:
        return self.known.get((command["fixture"], command["channel"]), 0.0)

    def apply(self, command: dict, value: float | None = None) -> None:
        from .osc import encode_message
        kind = command["kind"]
        if kind == "cue":
            address, arguments = "/cue/" + command["name"], [1.0 if command["on"] else 0.0]
        elif kind == "plain":
            address, arguments = "/" + command["action"], [command["value"]]
        elif kind == "fixture":
            if command.get("mode", "value") == "pass":
                return
            level = value if value is not None else command["value"]
            if level is None:
                level = self.home_value(command)
            self.known[(command["fixture"], command["channel"])] = level
            channel = command["channel"] or "Dimmer"
            address, arguments = "/fixture/%s/%s" % (command["fixture"], channel), [level]
        else:
            address, arguments = command["address"], command["arguments"]
        self.hub.send_network(self.network_patch, "osc", encode_message(address, arguments), address, arguments)

    def dashboard(self, path: list, arguments: list):
        raise ValueError("dashboard remoto non disponibile")


class LightHandler(ActionHandler):
    def __init__(self, bridge):
        self.bridge = bridge

    def start(self, runtime: Runtime, state: CueState) -> None:
        if runtime.audition_setting(state.cue, "light") in ("none", "window"):
            # Audition → "No output" oppure "Redirect to Audition tab" (la scheda Audition del Dashboard non c'è: nessun DMX)
            state.light_commands = []
            state.light_begin = {}
            return
        if state.cue.params.get("collate_previous", False) == True:
            self.collate_previous(runtime, state.cue)
        commands = self.resolve_commands(runtime, state.cue.params.get("commands", []))
        state.light_commands = commands
        state.light_begin = {}
        for index, command in enumerate(commands):
            if command["kind"] == "fixture" and state.action_duration > 0:
                state.light_begin[index] = self.bridge.current_value(command)
            elif command["kind"] != "fixture" or state.action_duration <= 0:
                self.bridge.apply(command)
        if state.action_duration <= 0:
            return
        self.update(runtime, state)

    def collate_previous(self, runtime: Runtime, cue) -> None:
        """"Collate": prima del cue applica, nell'ordine, lo stato finale dei Light cue che lo precedono nella lista."""
        for other in runtime.workspace.all_cues():
            if other.unique_id == cue.unique_id:
                break
            if other.cue_type == cue.cue_type:
                for command in self.resolve_commands(runtime, other.params.get("commands", [])):
                    self.bridge.apply(command)

    def resolve_commands(self, runtime: Runtime, lines: list) -> list:
        """Interpreta le righe, espande gruppi/intervalli e risolve home e `cue N`; gli strumenti `pass` sono scartati.
        Una riga non valida annulla tutto il cue (evento `light_invalid`)."""
        try:
            parsed = parse_all(lines)
            expanded = []
            for command in parsed:
                expanded.extend(self.bridge.expand(command) if hasattr(self.bridge, "expand") else [command])
        except ValueError as error:
            runtime.emit("light_invalid", None, {"reason": str(error)})
            return []
        resolved = []
        for command in expanded:
            if command["kind"] == "fixture":
                if command["mode"] == "pass":
                    continue
                if command["mode"] == "home":
                    command = dict(command, value=self.bridge.home_value(command), mode="value")
                elif command["mode"] == "pull":
                    value = pulled_value(runtime, command)
                    if value is None:
                        continue
                    command = dict(command, value=value, mode="value")
            resolved.append(command)
        return resolved

    def update(self, runtime: Runtime, state: CueState) -> None:
        if state.action_duration <= 0:
            return
        position = min(1.0, state.action_elapsed / state.action_duration)
        curve = state.cue.params.get("curve")
        for index, begin in state.light_begin.items():
            command = state.light_commands[index]
            value = curves.interpolate(begin, command["value"], position, curve)
            self.bridge.apply(command, value)

    def stop(self, runtime: Runtime, state: CueState, hard: bool) -> None:
        if hard == False and state.action_duration > 0 and state.action_elapsed >= state.action_duration - 1e-6:
            for index in getattr(state, "light_begin", {}):
                self.bridge.apply(state.light_commands[index])


def install_light_bridge(runtime: Runtime, bridge) -> None:
    runtime.light_bridge = bridge
    runtime.register_handler(TYPE_LIGHT, LightHandler(bridge))
