"""Trigger dei cue: hotkey, MIDI, MIDI Show Control, wall clock, timecode (MTC/LTC già decodificati).

Il gestore non apre porte: riceve eventi (`midi_in`, `key_event`, `wall_clock_tick`, `timecode_input`) da chi li produce."""
from __future__ import annotations

import datetime

from .engine import ORIGIN_TRIGGER, Runtime
from .model import TYPE_CART, TYPE_LIST, Cue
from .playback import INFINITE
from .protocols import (MSC_ACCEPTED_FORMATS, MSC_COMMANDS, MtcDecoder, parse_msc, parse_timecode_text,
                        timecode_to_seconds)

VOICE_NAMES = {"note_off": 0x80, "note_on": 0x90, "key_pressure": 0xA0, "control_change": 0xB0,
               "program_change": 0xC0, "channel_pressure": 0xD0, "pitch_bend": 0xE0}


def match_byte(pattern, value: int) -> bool:
    """Regole: 'any', numero, '>N', 'N-M'."""
    text = str(pattern).strip().lower()
    if text in ("any", "*", ""):
        return True
    if text.startswith(">"):
        return value > int(text[1:])
    if text.startswith("<"):
        return value < int(text[1:])
    if "-" in text[1:]:
        low, high = text.split("-", 1)
        return int(low) <= value <= int(high)
    return value == int(text)


def match_midi_trigger(trigger: dict, data: bytes) -> bool:
    if len(data) < 2 or data[0] >= 0xF0:
        return False
    status = VOICE_NAMES.get(trigger.get("status", "note_on"), 0x90)
    channel = int(trigger.get("channel", 0))
    if (data[0] & 0xF0) != status:
        return False
    if channel > 0 and (data[0] & 0x0F) != channel - 1:
        return False
    byte2 = data[2] if len(data) > 2 else 0
    # Note On con velocity 0 è un Note Off: non scatta
    if status == 0x90 and byte2 == 0 and len(data) > 2:
        return False
    return match_byte(trigger.get("byte1", "any"), data[1]) and match_byte(trigger.get("byte2", "any"), byte2)


def trigger_problems(triggers: dict) -> list:
    """Problemi dei trigger di un cue (valori che non scatterebbero mai)."""
    found = []
    midi = triggers.get("midi")
    if midi:
        if midi.get("status", "note_on") not in VOICE_NAMES:
            found.append("trigger MIDI: tipo di messaggio sconosciuto")
        if not 0 <= int(midi.get("channel", 0)) <= 16:
            found.append("trigger MIDI: canale fuori da 0-16")
        for key in ("byte1", "byte2"):
            try:
                match_byte(midi.get(key, "any"), 0)
            except ValueError:
                found.append("trigger MIDI: valore non valido in " + key)
    wall = triggers.get("wall_clock")
    if wall:
        try:
            parts = [int(item) for item in str(wall.get("time", "")).split(":")]
            if len(parts) < 2 or not 0 <= parts[0] <= 23 or not 0 <= parts[1] <= 59:
                raise ValueError("ora")
        except ValueError:
            found.append("trigger wall clock: ora non valida")
    timecode = triggers.get("timecode")
    if timecode:
        try:
            parse_timecode_text(str(timecode.get("time", "")))
        except (ValueError, IndexError):
            found.append("trigger timecode: tempo non valido")
    return found


def trigger_moment(trigger: dict, format_index: int) -> float:
    """Istante del trigger timecode: `h:m:s:frame` oppure, con `real_time`, `h:m:s:millisecondi`."""
    hours, minutes, seconds, last = parse_timecode_text(str(trigger.get("time", "0:0:0:0")))
    if trigger.get("real_time", False) == True:
        return hours * 3600.0 + minutes * 60.0 + seconds + last / 1000.0
    return timecode_to_seconds(hours, minutes, seconds, last, format_index)


class TriggerManager:
    def __init__(self, runtime: Runtime):
        self.runtime = runtime
        self.last_wall_second: dict[str, str] = {}
        self.timecode_state: dict[str, dict] = {}
        self.held_keys: dict[str, Cue] = {}
        self.mtc = MtcDecoder()
        self.midi_capture = None
        self.osc_capture = None

    # --- util ---
    def _cues_with(self, key: str) -> list[Cue]:
        return [cue for cue in self.runtime.workspace.all_cues() if cue.triggers.get(key)]

    def _fire(self, cue: Cue, source: str = "") -> None:
        self.runtime.logs.add("trigger", "%s avviato da trigger %s" % (cue.number + " " + cue.name, source))
        if self.runtime.workspace.settings.get("show_mode", False) == False or True:
            self.runtime.start_cue(cue, origin=ORIGIN_TRIGGER)

    # --- hotkey ---
    def key_event(self, sequence: str, pressed: bool) -> list[Cue]:
        fired = []
        with self.runtime.lock:
            if pressed == True:
                for cue in self._cues_with("hotkey"):
                    if cue.triggers["hotkey"] == sequence:
                        self.held_keys[sequence] = cue
                        self._fire(cue, "hotkey " + sequence)
                        fired.append(cue)
            else:
                cue = self.held_keys.pop(sequence, None)
                if cue is not None:
                    self.runtime.release_trigger(cue)
        return fired

    # --- MIDI e MSC ---
    def midi_in(self, data: bytes) -> list[Cue]:
        fired = []
        settings = self.runtime.workspace.settings
        self.runtime.logs.add("midi_in", data.hex(" "))
        with self.runtime.lock:
            if data[:1] == b"\xF0":
                if settings["overrides"].get("mscInput", True) == False:
                    return fired
                if settings.get("use_msc", False) == True:
                    self._handle_msc(data)
                return fired
            if self.midi_capture is not None and (data[0] & 0xF0) in (0x80, 0x90, 0xB0, 0xC0):
                callback = self.midi_capture
                self.midi_capture = None
                callback(bytes(data))
                return fired
            if settings["overrides"].get("midiInput", True) == False:
                return fired
            if settings.get("use_musical_midi", False) == True:
                self._musical_control(data)
            for cue in self._cues_with("midi"):
                trigger = cue.triggers["midi"]
                if match_midi_trigger(trigger, data):
                    if (data[0] & 0xF0) == 0x80 or ((data[0] & 0xF0) == 0x90 and len(data) > 2 and data[2] == 0):
                        continue
                    self._fire(cue, "MIDI")
                    fired.append(cue)
        return fired

    def midi_release(self, data: bytes) -> None:
        """Note Off / Note On vel 0: vale come rilascio per `secondTriggerOnRelease`."""
        with self.runtime.lock:
            for cue in self._cues_with("midi"):
                trigger = cue.triggers["midi"]
                if (data[0] & 0xF0) in (0x80, 0x90) and trigger.get("status", "note_on") in ("note_on", "note_off"):
                    if match_byte(trigger.get("byte1", "any"), data[1]):
                        self.runtime.release_trigger(cue)

    def selected_cues(self) -> list[Cue]:
        found = []
        for unique_id in self.runtime.selection:
            cue = self.runtime.workspace.find_by_id(unique_id)
            if cue is not None:
                found.append(cue)
        return found

    def run_control(self, command: str) -> bool:
        """Controlli di workspace (Settings > Controls) azionati da MIDI musicale o OSC."""
        runtime = self.runtime
        selected = self.selected_cues()
        first = selected[0] if len(selected) > 0 else None
        audition = runtime.workspace.settings.get("always_audition", False) == True
        if command == "go":
            runtime.go(audition=audition)
        elif command == "preview":
            runtime.preview(first, audition=audition)
        elif command == "load":
            for cue in selected:
                runtime.load_cue(cue)
        elif command == "panic":
            for cue in selected:
                runtime.panic_cue(cue)
        elif command == "pause":
            for cue in selected:
                runtime.pause_cue(cue)
        elif command == "pause_all":
            runtime.pause_all()
        elif command == "resume_all":
            runtime.resume_all()
        elif command == "panic_all":
            runtime.panic_all()
        else:
            return False
        return True

    def _musical_control(self, data: bytes) -> None:
        settings = self.runtime.workspace.settings
        channel = int(settings.get("midi_channel", 0))
        if channel > 0 and (data[0] & 0x0F) != channel - 1:
            return
        byte2 = data[2] if len(data) > 2 else 0
        for command, mapping in settings.get("musical_midi_controls", {}).items():
            if mapping.get("status", "") == "":
                continue
            status = VOICE_NAMES.get(mapping["status"], 0)
            if (data[0] & 0xF0) != status:
                continue
            if match_byte(mapping.get("byte1", "any"), data[1]) == False:
                continue
            if status != 0xC0 and match_byte(mapping.get("byte2", "any"), byte2) == False:
                continue
            self.run_control(command)

    def osc_control(self, address: str) -> bool:
        if self.osc_capture is not None:
            callback = self.osc_capture
            self.osc_capture = None
            callback(address)
            return True
        for command, mapped in self.runtime.workspace.settings.get("osc_controls", {}).items():
            if mapped != "" and mapped == address:
                self.run_control(command)
                return True
        return False

    def _handle_msc(self, data: bytes) -> None:
        message = parse_msc(data)
        settings = self.runtime.workspace.settings
        runtime = self.runtime
        if message is None or message["command_format"] not in MSC_ACCEPTED_FORMATS:
            return
        device = int(settings.get("msc_device_id", 0))
        if message["device_id"] not in (device, 127):
            return
        command = message["command"]
        number = message["q_number"]
        target = runtime.workspace.find_by_number(number) if number != "" else None
        if number != "" and target is None and command in (1, 2, 3, 5, 10):
            return
        if command == MSC_COMMANDS["GO"]:
            if target is None:
                runtime.go(origin=ORIGIN_TRIGGER)
            else:
                runtime.start_cue(target, origin=ORIGIN_TRIGGER)
        elif command == MSC_COMMANDS["STOP"]:
            if target is None:
                for cue in self.selected_cues():
                    runtime.pause_cue(cue)
            else:
                runtime.pause_cue(target)
        elif command == MSC_COMMANDS["RESUME"]:
            if target is None:
                runtime.resume_all()
            else:
                runtime.resume_cue(target)
        elif command == MSC_COMMANDS["LOAD"]:
            if target is not None:
                runtime.load_cue(target)
            else:
                for cue in self.selected_cues():
                    runtime.load_cue(cue)
        elif command == MSC_COMMANDS["ALL_OFF"]:
            runtime.panic_all()
        elif command == MSC_COMMANDS["STANDBY_PLUS"]:
            runtime.move_playhead_next()
        elif command == MSC_COMMANDS["STANDBY_MINUS"]:
            runtime.move_playhead_previous()
        elif command == MSC_COMMANDS["SEQUENCE_PLUS"]:
            runtime.move_playhead_next_sequence()
        elif command == MSC_COMMANDS["SEQUENCE_MINUS"]:
            runtime.move_playhead_previous_sequence()
        elif command == MSC_COMMANDS["RESET"]:
            if target is None:
                runtime.reset_workspace()
            else:
                runtime.reset_cue(target)

    # --- wall clock ---
    def wall_clock_tick(self, now: datetime.datetime | None = None) -> list[Cue]:
        now = now if now is not None else datetime.datetime.now()
        stamp = now.strftime("%Y-%m-%d %H:%M:%S")
        text = now.strftime("%H:%M:%S")
        fired = []
        with self.runtime.lock:
            for cue in self._cues_with("wall_clock"):
                trigger = cue.triggers["wall_clock"]
                wanted = trigger.get("time", "")
                if len(wanted.split(":")) == 2:
                    wanted = wanted + ":00"
                days = trigger.get("days", [])
                if wanted != text or (len(days) > 0 and now.weekday() not in days):
                    continue
                if self.last_wall_second.get(cue.unique_id) == stamp:
                    continue
                self.last_wall_second[cue.unique_id] = stamp
                self._fire(cue, "wall clock")
                fired.append(cue)
        return fired

    # --- timecode ---
    def timecode_input(self, container: Cue, seconds: float, now: float | None = None) -> list[Cue]:
        """Posizione timecode (secondi) di una lista/cart con sync attivo."""
        runtime = self.runtime
        now = now if now is not None else runtime.clock.now()
        params = container.params
        if params.get("timecode_sync", False) == False:
            return []
        fired = []
        with runtime.lock:
            state = self.timecode_state.setdefault(container.unique_id, {"last": None, "running": False,
                                                                       "last_arrival": now, "paused": False})
            previous = state["last"]
            state["last_arrival"] = now
            if state["paused"] == True:
                runtime.resume_cue(container)
                state["paused"] = False
            fired_range = None
            if previous is None or state["running"] == False:
                state["running"] = True
                low, high = self._start_range(params, seconds)
                fired_range = (low, high, True)
            elif seconds > previous and seconds - previous < 1.0:
                fired_range = (previous, seconds, False)
            if fired_range is not None:
                fired = self._fire_timecode(container, fired_range[0], fired_range[1], include_low=fired_range[2])
                if fired_range[2] == True:
                    fired = fired + self._fire_running_late(container, fired_range[0], fired_range[1])
            state["last"] = seconds
        return fired

    @staticmethod
    def _start_range(params: dict, seconds: float) -> tuple[float, float]:
        behavior = int(params.get("timecode_start_behavior", 0))
        if behavior == 0:
            return seconds, seconds
        if behavior == 1:
            return max(0.0, seconds - 60.0), seconds
        if behavior == 2:
            return max(0.0, seconds - 3600.0), seconds
        if behavior == 3:
            return max(0.0, seconds - float(params.get("timecode_lookback_time", 5.0))), seconds
        return 0.0, seconds

    def _fire_running_late(self, container: Cue, low: float, high: float) -> list[Cue]:
        """Cue il cui trigger precede il lookback ma la cui durata li farebbe ancora suonare: partono dal punto giusto
        (manuale 2.7: 'except cues with durations which ought to still be running'). Quelli già finiti non partono."""
        format_index = int(container.params.get("timecode_format", 1))
        late = []
        for cue in container.walk():
            trigger = cue.triggers.get("timecode")
            if not trigger:
                continue
            moment = trigger_moment(trigger, format_index)
            if moment >= low - 1e-9:
                continue
            duration = self.runtime.action_duration(cue)
            if duration == INFINITE or duration <= 0.0:
                continue
            if moment + duration > high:
                self.runtime.load_cue(cue, high - moment)
                self._fire(cue, "timecode")
                late.append(cue)
        return late

    def _fire_timecode(self, container: Cue, low: float, high: float, include_low: bool = True) -> list[Cue]:
        format_index = int(container.params.get("timecode_format", 1))
        fired = []
        for cue in container.walk():
            trigger = cue.triggers.get("timecode")
            if not trigger:
                continue
            moment = trigger_moment(trigger, format_index)
            above = moment >= low - 1e-9 if include_low == True else moment > low + 1e-9
            if above == True and moment <= high + 1e-9:
                self._fire(cue, "timecode")
                fired.append(cue)
        return fired

    def timecode_check_signal(self, container: Cue, now: float | None = None) -> None:
        """Da chiamare periodicamente: gestisce freewheel e stop behavior quando il segnale sparisce."""
        runtime = self.runtime
        now = now if now is not None else runtime.clock.now()
        state = self.timecode_state.get(container.unique_id)
        if state is None or state["running"] == False:
            return
        freewheel = min(2.0, max(0.0, float(container.params.get("timecode_freewheel_time", 0.0))))
        if now - state["last_arrival"] <= freewheel:
            return
        state["running"] = False
        state["last"] = None
        behavior = int(container.params.get("timecode_stop_behavior", 0))
        if behavior == 1:
            runtime.pause_cue(container)
            state["paused"] = True
        elif behavior == 2:
            runtime.stop_cue(container)
