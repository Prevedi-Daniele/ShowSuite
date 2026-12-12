"""Motore audio dei cue: riproduzione con slice/loop/rate, matrice di mixaggio, envelope, EQ, delay, panic, duck.

Richiede numpy (+ scipy per l'EQ, soundfile per leggere i file). La riproduzione su scheda audio usa `sounddevice`
(opzionale, NON provata su hardware): senza, `AudioMixer.render` produce i blocchi per rendering offline/test.
Preserve pitch: sintesi granulare overlap-add con allineamento di fase WSOLA (qualita' da granulatore semplice, non da libreria professionale). LTC: i cue Timecode LTC sono codificati e mixati sul canale scelto del cue (1 = primo canale) della patch audio (`attach_ltc`). Mic cue: legge
l'ingresso con `feed_input` (test) o `open_input_stream` (sounddevice, NON provato su hardware). Approssimazioni dichiarate: effetti = EQ parametrico,
filtri passa-alto/basso, delay; niente plugin AudioUnit/VST; stop "soft" = taglio immediato (senza coda effetti)."""
from __future__ import annotations

import math

import numpy as np

from .engine import ActionHandler, CueState, Runtime
from .model import TYPE_AUDIO, TYPE_MIC, TYPE_VIDEO, Cue
from .playback import INFINITE, PlaybackPlan
from .protocols import ltc_encode_frame


def db_to_gain(value: float) -> float:
    if value <= -200.0:
        return 0.0
    return 10.0 ** (value / 20.0)


def shape_fraction(fraction: float, curve: str) -> float:
    """Forma della frazione 0..1 fra due punti dell'envelope: linear (e custom), s_curve, ease_in, ease_out."""
    if curve == "s_curve":
        return fraction * fraction * (3.0 - 2.0 * fraction)
    if curve == "ease_in":
        return fraction * fraction
    if curve == "ease_out":
        return 1.0 - (1.0 - fraction) * (1.0 - fraction)
    return fraction


def envelope_value(points: list, time_value: float, curve: str = "linear") -> float:
    """Envelope integrato: lista di [secondi, dB] interpolata fra i punti (default lineare in dB). Vuota = 0 dB."""
    if len(points) == 0:
        return 0.0
    ordered = sorted(points, key=lambda item: item[0])
    if time_value <= ordered[0][0]:
        return float(ordered[0][1])
    for index in range(len(ordered) - 1):
        left, right = ordered[index], ordered[index + 1]
        if left[0] <= time_value <= right[0]:
            if right[0] == left[0]:
                return float(right[1])
            fraction = shape_fraction((time_value - left[0]) / (right[0] - left[0]), curve)
            return float(left[1]) + (float(right[1]) - float(left[1])) * fraction
    return float(ordered[-1][1])


def biquad_coefficients(kind: str, frequency: float, gain_db: float, q: float, sample_rate: float):
    """Coefficienti RBJ (b, a) per peak, lowshelf, highshelf, lowpass, highpass."""
    omega = 2.0 * math.pi * frequency / sample_rate
    alpha = math.sin(omega) / (2.0 * max(q, 0.05))
    cosine = math.cos(omega)
    amplitude = 10.0 ** (gain_db / 40.0)
    if kind == "peak":
        b = [1 + alpha * amplitude, -2 * cosine, 1 - alpha * amplitude]
        a = [1 + alpha / amplitude, -2 * cosine, 1 - alpha / amplitude]
    elif kind == "lowshelf":
        root = 2 * math.sqrt(amplitude) * alpha
        b = [amplitude * ((amplitude + 1) - (amplitude - 1) * cosine + root),
             2 * amplitude * ((amplitude - 1) - (amplitude + 1) * cosine),
             amplitude * ((amplitude + 1) - (amplitude - 1) * cosine - root)]
        a = [(amplitude + 1) + (amplitude - 1) * cosine + root, -2 * ((amplitude - 1) + (amplitude + 1) * cosine),
             (amplitude + 1) + (amplitude - 1) * cosine - root]
    elif kind == "highshelf":
        root = 2 * math.sqrt(amplitude) * alpha
        b = [amplitude * ((amplitude + 1) + (amplitude - 1) * cosine + root),
             -2 * amplitude * ((amplitude - 1) + (amplitude + 1) * cosine),
             amplitude * ((amplitude + 1) + (amplitude - 1) * cosine - root)]
        a = [(amplitude + 1) - (amplitude - 1) * cosine + root, 2 * ((amplitude - 1) - (amplitude + 1) * cosine),
             (amplitude + 1) - (amplitude - 1) * cosine - root]
    elif kind == "lowpass":
        b = [(1 - cosine) / 2, 1 - cosine, (1 - cosine) / 2]
        a = [1 + alpha, -2 * cosine, 1 - alpha]
    elif kind == "highpass":
        b = [(1 + cosine) / 2, -(1 + cosine), (1 + cosine) / 2]
        a = [1 + alpha, -2 * cosine, 1 - alpha]
    else:
        raise ValueError("tipo di banda EQ sconosciuto: " + kind)
    return np.array(b) / a[0], np.array(a) / a[0]


class Voice:
    def __init__(self, state: CueState, data: np.ndarray, file_rate: int, plan: PlaybackPlan, channels_out: int):
        self.state = state
        self.data = data
        self.file_rate = file_rate
        self.plan = plan
        self.time = 0.0
        self.matrix_previous: np.ndarray | None = None
        self.filters: list = []
        self.filter_state: dict = {}
        self.delay_buffers: dict = {}
        self.finished = False
        self.ending = False
        self.live = False
        self.plugin_state: dict = {}
        self.sample_counter = 0
        self.grain_starts: dict = {}


class AudioMixer(ActionHandler):
    def __init__(self, runtime: Runtime, sample_rate: int = 48000, output_channels: int = 2, block_size: int = 512):
        self.runtime = runtime
        self.sample_rate = sample_rate
        self.output_channels = output_channels
        self.block_size = block_size
        self.voices: dict[str, Voice] = {}
        self.cache: dict[str, tuple] = {}
        self.stream = None
        self.input_stream = None
        self.ltc_source = None
        self.plugin_backend = None
        self.input_channel_offset = 0
        self.load_errors: dict = {}
        self.ltc_queues: dict = {}
        self.ltc_states: dict = {}
        self.input_buffer = np.zeros((0, 1), dtype=np.float32)
        self.input_channels = 1

    def install(self) -> None:
        self.runtime.register_handler(TYPE_AUDIO, self)
        self.runtime.register_handler(TYPE_VIDEO, self)
        self.runtime.register_handler(TYPE_MIC, self)

    # --- handler ---
    def _load(self, path: str):
        """Dati e frequenza del file, oppure None se non si puo' leggere o non ha audio (il risultato e' in cache)."""
        if path not in self.cache:
            from .decode import read_audio
            try:
                data, rate = read_audio(path)
                self.cache[path] = (data, rate) if len(data) > 0 else None
            except Exception as error:
                self.load_errors[path] = str(error)
                self.cache[path] = None
        return self.cache[path]

    def load(self, runtime: Runtime, cue: Cue, seconds) -> None:
        path = cue.params.get("file_target", "")
        if path != "":
            try:
                self._load(path)
            except Exception:
                pass

    def start(self, runtime: Runtime, state: CueState) -> None:
        cue = state.cue
        if cue.cue_type == TYPE_MIC:
            voice = Voice(state, np.zeros((1, 1), dtype=np.float32), self.sample_rate, state.plan, self.output_channels)
            voice.live = True
            self.voices[cue.unique_id] = voice
            return
        if state.plan is None:
            return
        loaded = self._load(cue.params["file_target"])
        if loaded is None:
            if cue.cue_type == TYPE_AUDIO:
                runtime.emit("audio_unreadable", cue, {"reason": self.load_errors.get(cue.params["file_target"], "")})
            return
        data, rate = loaded
        voice = Voice(state, data, rate, state.plan, self.output_channels)
        self.voices[cue.unique_id] = voice

    def stop(self, runtime: Runtime, state: CueState, hard: bool) -> None:
        voice = self.voices.get(state.cue.unique_id)
        if voice is None:
            return
        natural = state.action_duration != INFINITE and state.action_elapsed >= state.action_duration - 1e-6
        if hard == False and natural == True:
            voice.ending = True
        else:
            del self.voices[state.cue.unique_id]

    def panic(self, runtime: Runtime, state: CueState, duration: float) -> None:
        pass

    # --- parametri ---
    def _crosspoints(self, cue: Cue, file_channels: int, patch_first: int) -> np.ndarray:
        levels = self.runtime.get_param(cue, "levels", {})
        main = levels.get("main", 0.0)
        trim = float(self.runtime.get_param(cue, "trim", 0.0))
        matrix = np.zeros((file_channels, self.output_channels), dtype=np.float32)
        explicit = [key for key in levels if "/" in key]
        if len(explicit) == 0:
            for channel in range(file_channels):
                target = patch_first + channel
                if 0 <= target < self.output_channels:
                    matrix[channel, target] = db_to_gain(0.0)
        else:
            for key in explicit:
                input_index, output_index = key.split("/")
                column = int(output_index) - 1
                row = int(input_index) - 1
                if 0 <= row < file_channels and 0 <= column < self.output_channels:
                    matrix[row, column] = db_to_gain(float(levels[key]))
        # livelli di ingresso (i/0: tutta la riga) e di uscita (0/j: tutta la colonna)
        for key in explicit:
            input_index, output_index = key.split("/")
            if output_index == "0" and input_index != "0":
                row = int(input_index) - 1
                if 0 <= row < file_channels:
                    matrix[row, :] = matrix[row, :] * np.float32(db_to_gain(float(levels[key])))
            elif input_index == "0" and output_index != "0":
                column = int(output_index) - 1
                if 0 <= column < self.output_channels:
                    matrix[:, column] = matrix[:, column] * np.float32(db_to_gain(float(levels[key])))
        self._apply_objects(cue, matrix, file_channels, patch_first)
        self._apply_cue_mute_solo(cue, matrix, patch_first)
        # Trim (post-fader, non automatabile): un valore per ogni uscita cue, più il trim generale
        for name, value in self.runtime.get_param(cue, "trim_outputs", {}).items():
            column = int(name) - 1
            if 0 <= column < self.output_channels:
                matrix[:, column] = matrix[:, column] * np.float32(db_to_gain(float(value)))
        return matrix * np.float32(db_to_gain(float(main) + trim))

    def _apply_cue_mute_solo(self, cue: Cue, matrix: np.ndarray, patch_first: int) -> None:
        """Mute/solo delle uscite cue (numeri da 1) impostati sul cue."""
        muted = {int(value) for value in cue.params.get("mute_outputs", {}).get("channels", [])}
        soloed = {int(value) for value in cue.params.get("solo_outputs", {}).get("channels", [])}
        for column in range(matrix.shape[1]):
            output = column - patch_first + 1
            if output < 1:
                continue
            if output in muted or (len(soloed) > 0 and output not in soloed):
                matrix[:, column] = 0.0

    def _apply_objects(self, cue: Cue, matrix: np.ndarray, file_channels: int, patch_first: int) -> None:
        """Instradamento da object audio: ogni oggetto del cue prende un canale del file e lo distribuisce alle
        uscite cue secondo la sua posizione nella mappa (vedi audiomap.py, algoritmo approssimato)."""
        from .audiomap import find_map, object_levels
        objects = self.runtime.get_param(cue, "objects", [])
        map_reference = self.runtime.get_param(cue, "audio_map", "")
        if len(objects) == 0 or map_reference == "":
            return
        audio_map = find_map(self.runtime.workspace.patches.get("audio_map", []), map_reference)
        if audio_map is None:
            return
        for index, entry in enumerate(objects):
            row = int(entry.get("channel", index + 1)) - 1
            if not 0 <= row < file_channels:
                continue
            x, y, spread = float(entry.get("x", 0.0)), float(entry.get("y", 0.0)), float(entry.get("spread", 0.0))
            if entry.get("map_object", "") != "":
                for map_object in audio_map["objects"]:
                    if map_object["name"] == entry["map_object"]:
                        x, y, spread = map_object["x"], map_object["y"], map_object["spread"]
            matrix[row, :] = 0.0
            object_gain = db_to_gain(float(cue.params.get("object_levels", {}).get("%d/%s" % (row + 1, entry.get("name", "")), 0.0)))
            levels = object_levels(audio_map, x, y, spread)
            main_gain = db_to_gain(levels[0]) if 0 in levels else 1.0
            for output, decibel in levels.items():
                column = patch_first + output - 1
                if output >= 1 and 0 <= column < self.output_channels:
                    matrix[row, column] = matrix[row, column] + np.float32(db_to_gain(decibel) * main_gain * object_gain)

    def _patch_first(self, cue: Cue) -> int:
        patches = self.runtime.workspace.patches["audio"]
        number = int(cue.params.get("audio_output_patch", 1))
        routed = self.runtime.routed_patch(cue, "audio", number)
        number = number if routed is None else routed
        if 1 <= number <= len(patches):
            return int(patches[number - 1].get("first_channel", 1)) - 1
        return 0

    # --- rendering ---
    def render(self, frames: int) -> np.ndarray:
        output = np.zeros((frames, self.output_channels), dtype=np.float32)
        solo = any(self.runtime.get_param(voice.state.cue, "solo", False) for voice in self.voices.values())
        for identifier in list(self.voices.keys()):
            voice = self.voices[identifier]
            state = voice.state
            if state.paused == True:
                continue
            cue = state.cue
            mute = self.runtime.get_param(cue, "mute", False) == True or (solo and not self.runtime.get_param(cue, "solo", False))
            block = self._render_voice(voice, frames)
            if block is None:
                del self.voices[identifier]
                continue
            if mute == False:
                output += block
        self._render_ltc(output)
        self._apply_output_mute_solo(output)
        low = db_to_gain(float(self.runtime.workspace.settings.get("min_volume", -60.0)))
        high = db_to_gain(float(self.runtime.workspace.settings.get("max_volume", 12.0)))
        return np.clip(output, -high * 4.0, high * 4.0).astype(np.float32)

    def _apply_output_mute_solo(self, output: np.ndarray) -> None:
        """Mute/solo delle uscite del dispositivo (numeri da 1) impostati nelle patch audio."""
        muted = set()
        soloed = set()
        for entry in self.runtime.workspace.patches["audio"]:
            muted.update(int(value) for value in entry.get("mute", []))
            soloed.update(int(value) for value in entry.get("solo", []))
        for channel in range(output.shape[1]):
            number = channel + 1
            if number in muted or (len(soloed) > 0 and number not in soloed):
                output[:, channel] = 0.0

    def _locked_envelope_points(self, voice: Voice, points: list) -> list:
        """Envelope agganciato al cue: i tempi dei punti sono riscalati sulla durata effettiva dell'azione."""
        last_time = max(float(item[0]) for item in points)
        duration = self.runtime.media_duration(voice.state.cue)
        if duration is None or duration <= 0 or last_time <= 0:
            return points
        factor = float(duration) / last_time
        return [[float(item[0]) * factor, item[1]] for item in points]

    def _render_voice(self, voice: Voice, frames: int):
        cue = voice.state.cue
        times = voice.time + np.arange(frames) / self.sample_rate
        if voice.live == True:
            voice.time = voice.time + frames / self.sample_rate
            first = max(1, int(self.runtime.get_param(cue, "first_input", 1)))
            count = max(1, int(self.runtime.get_param(cue, "channels", 1)))
            samples = self.take_input(frames, first - 1 + self.input_channel_offset, count)
        else:
            positions, valid = voice.plan.media_positions(times)
            if not valid.any() and voice.time > 0:
                return None
            if bool(self.runtime.get_param(cue, "preserve_pitch", False)) == True and abs(voice.plan.rate - 1.0) > 1e-6:
                samples = self._stretched_samples(voice, frames)
            else:
                source_index = positions * voice.file_rate
                left = np.clip(np.floor(source_index).astype(np.int64), 0, len(voice.data) - 1)
                right = np.clip(left + 1, 0, len(voice.data) - 1)
                fraction = (source_index - np.floor(source_index)).astype(np.float32)[:, None]
                samples = voice.data[left] * (1.0 - fraction) + voice.data[right] * fraction
                samples = samples * valid[:, None]
            voice.time = voice.time + frames / self.sample_rate
        matrix = self._crosspoints(cue, samples.shape[1], self._patch_first(cue))
        if self.runtime.routed_patch(cue, "audio", int(cue.params.get("audio_output_patch", 1))) is None:
            matrix = matrix * np.float32(0.0)
        envelope = 1.0
        integrated = self.runtime.get_param(cue, "integrated_fade", {"enabled": False, "points": []})
        if integrated.get("enabled", False) == True and len(integrated.get("points", [])) > 0:
            points = integrated["points"]
            if integrated.get("lock_to_cue", False) == True:
                points = self._locked_envelope_points(voice, points)
            curve_name = str(integrated.get("curve", "linear"))
            gains = np.array([db_to_gain(envelope_value(points, value, curve_name)) for value in times],
                             dtype=np.float32)[:, None]
        else:
            gains = np.ones((frames, 1), dtype=np.float32)
        factor = self.runtime.gain_for(cue)
        if voice.state.panicking == True:
            duration = float(self.runtime.workspace.settings.get("panic_duration", 2.0))
            factor = factor * max(0.0, 1.0 - voice.state.panic_elapsed / max(duration, 1e-6))
        previous = voice.matrix_previous if voice.matrix_previous is not None else matrix
        ramp = np.linspace(0.0, 1.0, frames, dtype=np.float32)[:, None, None]
        # matrice interpolata nel blocco: niente "zipper noise" nei fade di livello
        matrix_curve = previous[None, :, :] * (1.0 - ramp) + matrix[None, :, :] * ramp
        mixed = np.einsum("fi,fio->fo", samples, matrix_curve) * gains * np.float32(factor)
        voice.matrix_previous = matrix
        mixed = self._apply_effects(voice, cue, mixed)
        if mixed.shape[0] > 0:
            square = np.mean(np.square(mixed.astype(np.float64)), axis=0)
            voice.state.live_levels = [float(10.0 * math.log10(value)) if value > 1e-20 else -200.0 for value in square]
        return mixed.astype(np.float32)

    # --- uscita LTC su scheda audio (cue Timecode di tipo LTC) ---
    def attach_ltc(self, hub) -> None:
        """Collega l'OutputHub: le frame LTC che accoda vengono codificate (biphase-mark) e mixate sul canale della patch."""
        self.ltc_source = hub

    LTC_LEVEL = 0.5
    LTC_MAXIMUM_QUEUE_SECONDS = 1.0

    def _render_ltc(self, output: np.ndarray) -> None:
        if self.ltc_source is not None:
            pending = list(self.ltc_source.ltc_frames)
            self.ltc_source.ltc_frames.clear()
            for patch_number, timecode, format_index, channel in pending:
                key = (patch_number, max(1, channel))
                state = self.ltc_states.setdefault(key, {"polarity": 1.0, "residual": 0.0})
                samples = ltc_encode_frame(timecode, format_index, self.sample_rate, self.LTC_LEVEL, state)
                queue = self.ltc_queues.setdefault(key, [])
                queue.extend(samples)
                maximum = int(self.sample_rate * self.LTC_MAXIMUM_QUEUE_SECONDS)
                if len(queue) > maximum:
                    del queue[:len(queue) - maximum]
        frames = output.shape[0]
        for (patch_number, channel), queue in self.ltc_queues.items():
            if len(queue) == 0:
                continue
            taken = np.array(queue[:frames], dtype=np.float32)
            del queue[:frames]
            patches = self.runtime.workspace.patches["audio"]
            first = 0
            if 1 <= patch_number <= len(patches):
                first = int(patches[patch_number - 1].get("first_channel", 1)) - 1
            target = first + channel - 1
            if target < output.shape[1]:
                output[:len(taken), target] += taken

    # --- preserve pitch (sintesi granulare overlap-add, griglia di grani ancorata al contatore globale) ---
    GRAIN_HOP = 256
    GRAIN_LENGTH = 1024

    def _stretched_samples(self, voice: Voice, frames: int) -> np.ndarray:
        hop = self.GRAIN_HOP
        length = self.GRAIN_LENGTH
        start = voice.sample_counter
        voice.sample_counter = start + frames
        window = np.hanning(length + 1)[:length].astype(np.float32)
        window = window / np.float32(length / hop / 2.0)
        output = np.zeros((frames, voice.data.shape[1]), dtype=np.float32)
        first_grain = (start - length) // hop + 1
        last_grain = (start + frames - 1) // hop
        grain_starts = np.arange(first_grain, last_grain + 1, dtype=np.int64) * hop
        grain_times = np.maximum(grain_starts, 0) / self.sample_rate
        positions, valid = voice.plan.media_positions(grain_times)
        offsets = np.arange(length) / self.sample_rate * voice.file_rate
        for index, grain_start in enumerate(grain_starts):
            if valid[index] == False:
                continue
            grain_number = int(grain_start // hop)
            source_start = self._aligned_start(voice, grain_number, int(round(positions[index] * voice.file_rate)))
            voice.grain_starts[grain_number] = source_start
            source = np.clip(np.round(source_start + offsets).astype(np.int64), 0, len(voice.data) - 1)
            begin = max(grain_start, start)
            end = min(grain_start + length, start + frames)
            if end <= begin:
                continue
            grain = voice.data[source] * window[:, None]
            output[begin - start:end - start] += grain[begin - grain_start:end - grain_start]
        return output

    def _aligned_start(self, voice: Voice, grain_number: int, nominal: int) -> int:
        """WSOLA: sposta l'inizio del grano (entro +-meta' hop) per allinearne la fase con la continuazione del precedente."""
        previous = voice.grain_starts.get(grain_number - 1)
        if len(voice.grain_starts) > 64:
            for key in sorted(voice.grain_starts.keys())[:-32]:
                del voice.grain_starts[key]
        if previous is None:
            return nominal
        file_hop = int(round(self.GRAIN_HOP * voice.file_rate / self.sample_rate))
        overlap = int(round((self.GRAIN_LENGTH - self.GRAIN_HOP) * voice.file_rate / self.sample_rate))
        data = voice.data.mean(axis=1)
        target_start = previous + file_hop
        if target_start < 0 or target_start + overlap > len(data):
            return nominal
        target = data[target_start:target_start + overlap]
        radius = file_hop // 2
        best_start = nominal
        best_score = -1e30
        for shift in range(-radius, radius + 1, 2):
            candidate = nominal + shift
            if candidate < 0 or candidate + overlap > len(data):
                continue
            score = float(np.dot(data[candidate:candidate + overlap], target))
            if score > best_score:
                best_score = score
                best_start = candidate
        return best_start

    # --- ingresso (Mic cue) ---
    def feed_input(self, block: np.ndarray) -> None:
        """Aggiunge campioni (frames, canali) letti dall'ingresso; si tiene al massimo un secondo."""
        block = np.asarray(block, dtype=np.float32)
        if block.ndim == 1:
            block = block[:, None]
        if self.input_buffer.shape[1] != block.shape[1]:
            self.input_buffer = np.zeros((0, block.shape[1]), dtype=np.float32)
        self.input_buffer = np.concatenate([self.input_buffer, block], axis=0)[-self.sample_rate:]

    def take_input(self, frames: int, first_channel: int, count: int) -> np.ndarray:
        available = self.input_buffer[:frames]
        self.input_buffer = self.input_buffer[frames:]
        result = np.zeros((frames, count), dtype=np.float32)
        for index in range(count):
            channel = first_channel + index
            if channel < available.shape[1]:
                result[:len(available), index] = available[:, channel]
        return result

    def open_input_stream(self, device=None, channels: int = 2):
        import sounddevice
        def callback(indata, frames, time_info, status):
            with self.runtime.lock:
                self.feed_input(indata.copy())
        self.input_stream = sounddevice.InputStream(samplerate=self.sample_rate, channels=channels,
                                                    blocksize=self.block_size, device=device, callback=callback)
        self.input_stream.start()
        return self.input_stream

    def _apply_effects(self, voice: Voice, cue: Cue, block: np.ndarray) -> np.ndarray:
        effects = self.runtime.get_param(cue, "audio_fx", [])
        if len(effects) == 0:
            return block
        from scipy.signal import lfilter
        result = block
        for index, effect in enumerate(effects):
            if effect.get("enabled", True) == False:
                continue
            kind = effect.get("type", "")
            if kind in ("peak", "lowshelf", "highshelf", "lowpass", "highpass"):
                b, a = biquad_coefficients(kind, float(effect.get("frequency", 1000.0)),
                                           float(effect.get("gain", 0.0)), float(effect.get("q", 0.707)),
                                           self.sample_rate)
                key = (index, kind)
                zi = voice.filter_state.get(key)
                if zi is None:
                    zi = np.zeros((max(len(a), len(b)) - 1, result.shape[1]))
                result, zi = lfilter(b, a, result, axis=0, zi=zi)
                voice.filter_state[key] = zi
            elif kind in ("plugin", "builtin"):
                from .audioplugins import apply_effect
                result = apply_effect(voice.plugin_state, index, effect, result, self.sample_rate, self.plugin_backend)
            elif kind == "delay":
                delay_samples = max(1, int(float(effect.get("time", 0.25)) * self.sample_rate))
                feedback = float(effect.get("feedback", 0.3))
                mix = float(effect.get("mix", 0.5))
                buffer = voice.delay_buffers.get(index)
                if buffer is None:
                    buffer = np.zeros((delay_samples, result.shape[1]), dtype=np.float32)
                combined = np.concatenate([buffer, np.zeros_like(result)], axis=0)
                output = np.zeros_like(result)
                for frame in range(len(result)):
                    delayed = combined[frame]
                    output[frame] = result[frame] + mix * delayed
                    combined[frame + delay_samples] = result[frame] + feedback * delayed
                voice.delay_buffers[index] = combined[len(result):len(result) + delay_samples]
                result = output
        return result.astype(np.float32)

    # --- backend reale ---
    def open_stream(self, device=None):
        import sounddevice
        def callback(outdata, frames, time_info, status):
            with self.runtime.lock:
                outdata[:] = self.render(frames)
        self.stream = sounddevice.OutputStream(samplerate=self.sample_rate, channels=self.output_channels,
                                               blocksize=self.block_size, device=device, callback=callback)
        self.stream.start()
        return self.stream

    def close_stream(self) -> None:
        if self.input_stream is not None:
            self.input_stream.stop()
            self.input_stream.close()
            self.input_stream = None
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
            self.stream = None


def render_offline(runtime: Runtime, mixer: AudioMixer, seconds: float, block: int | None = None) -> np.ndarray:
    """Avanza motore e mixer insieme e restituisce l'audio renderizzato (per test e export)."""
    block = block if block is not None else mixer.block_size
    chunks = []
    total = int(round(seconds * mixer.sample_rate))
    done = 0
    while done < total:
        count = min(block, total - done)
        chunks.append(mixer.render(count))
        runtime.advance(count / mixer.sample_rate)
        done = done + count
    return np.concatenate(chunks, axis=0) if chunks else np.zeros((0, mixer.output_channels), dtype=np.float32)
