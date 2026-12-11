"""Compositor video software: stage -> regions -> route -> uscita, maschere, edge blend, warp prospettico.

Pipeline: ogni Video/Camera/Text cue attivo è un `VideoLayer` disegnato sul canvas dello stage (ordine per `layer`,
modi di fusione normal/add/multiply/screen, opacità, crop, scala/traslazione/rotazione 3D con quaternione, anchor).
Le regioni ritagliano lo stage; ogni route manda una regione a un dispositivo (`FrameSink`).
Richiede numpy + opencv. Approssimazioni dichiarate: warp a griglia in cue/warp.py (Bézier tassellato, punti non collegati); legacy 'corners' a 4 angoli,
video effects non implementati, Syphon (solo macOS) sostituito da `FrameSink` (finestra Qt / file; NDI (cue/ndi.py, non provato) e Spout NON
implementati), Camera usa cv2.VideoCapture. Riproduzione NON provata su proiettori reali."""
from __future__ import annotations

import math
import os
import time

import cv2
import numpy as np

from .geometry import euler_to_quaternion  # noqa: F401  (riesportata per compatibilità)
from .warp import render_warp
from .engine import ActionHandler, CueState, Runtime
from .model import TYPE_CAMERA, TYPE_TEXT, TYPE_VIDEO, Cue


def quaternion_to_matrix(quaternion) -> np.ndarray:
    w, x, y, z = [float(value) for value in quaternion]
    norm = math.sqrt(w * w + x * x + y * y + z * z) or 1.0
    w, x, y, z = w / norm, x / norm, y / norm, z / norm
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


class FrameSink:
    def send(self, route_name: str, frame: np.ndarray) -> None:
        raise NotImplementedError


class MemorySink(FrameSink):
    def __init__(self):
        self.frames: dict[str, np.ndarray] = {}

    def send(self, route_name: str, frame: np.ndarray) -> None:
        self.frames[route_name] = frame


class FileSink(FrameSink):
    """Salva l'ultimo frame di ogni route come PNG (utile senza proiettore)."""

    def __init__(self, directory: str):
        self.directory = directory

    def send(self, route_name: str, frame: np.ndarray) -> None:
        import os
        os.makedirs(self.directory, exist_ok=True)
        cv2.imwrite(os.path.join(self.directory, route_name + ".png"), cv2.cvtColor(frame, cv2.COLOR_RGBA2BGRA))


class MediaSource:
    """Sorgente di frame RGBA: immagine fissa, video (seek per tempo) o webcam."""

    def __init__(self, path: str, camera_index: int | None = None, receiver=None):
        self.path = path
        self.receiver = receiver
        self.capture = None
        self.image: np.ndarray | None = None
        self.last_time = -1.0
        self.last_frame: np.ndarray | None = None
        if receiver is not None:
            pass
        elif camera_index is not None:
            self.capture = cv2.VideoCapture(camera_index)
        else:
            image = cv2.imread(path, cv2.IMREAD_UNCHANGED)
            if image is not None:
                self.image = self._to_rgba(image)
            else:
                self.capture = cv2.VideoCapture(path)

    @staticmethod
    def _to_rgba(frame: np.ndarray) -> np.ndarray:
        if frame.ndim == 2:
            frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGRA)
        elif frame.shape[2] == 3:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2BGRA)
        return cv2.cvtColor(frame, cv2.COLOR_BGRA2RGBA)

    def duration(self) -> float | None:
        if self.capture is None or self.image is not None:
            return None
        frames = self.capture.get(cv2.CAP_PROP_FRAME_COUNT)
        rate = self.capture.get(cv2.CAP_PROP_FPS) or 25.0
        return frames / rate if frames > 0 else None

    def frame_at(self, seconds: float) -> np.ndarray | None:
        if self.receiver is not None:
            return self.receiver.latest()
        if self.image is not None:
            return self.image
        if self.capture is None:
            return None
        if self.last_frame is not None and abs(seconds - self.last_time) < 1e-3:
            return self.last_frame
        if self.path != "" and self.last_time >= 0 and 0 <= seconds - self.last_time < 0.5:
            pass
        else:
            self.capture.set(cv2.CAP_PROP_POS_MSEC, seconds * 1000.0)
        ok, frame = self.capture.read()
        if ok == False:
            return self.last_frame
        self.last_time = seconds
        self.last_frame = self._to_rgba(frame)
        return self.last_frame

    def release(self) -> None:
        if self.receiver is not None:
            self.receiver.release()
        if self.capture is not None:
            self.capture.release()


_FONT_CACHE: dict = {}


def find_font(family: str, size: int, bold: bool, italic: bool):
    """Cerca il carattere nel sistema con fontconfig (fc-match) se c'è; altrimenti usa quello incluso in Pillow."""
    from PIL import ImageFont
    key = (family, size, bold, italic)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    font = None
    pattern = family + (":bold" if bold == True else "") + (":italic" if italic == True else "")
    try:
        import subprocess
        result = subprocess.run(["fc-match", "-f", "%{file}", pattern], capture_output=True, text=True, timeout=3)
        if result.returncode == 0 and result.stdout.strip() != "":
            font = ImageFont.truetype(result.stdout.strip(), size)
    except (OSError, ValueError, subprocess.SubprocessError):
        font = None
    if font is None:
        font = ImageFont.load_default(size)
    _FONT_CACHE[key] = font
    return font


def wrap_text(draw, text: str, font, width: int) -> list[str]:
    """Va a capo alle parole in modo che ogni riga stia nella larghezza fissa (0 = nessun limite)."""
    lines = []
    for paragraph in text.split("\n"):
        if width <= 0:
            lines.append(paragraph)
            continue
        current = ""
        for word in paragraph.split(" "):
            candidate = word if current == "" else current + " " + word
            if draw.textlength(candidate, font=font) <= width or current == "":
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def render_text(cue: Cue) -> np.ndarray:
    """Disegna il testo come immagine RGBA (manuale 6.4): carattere, corpo, grassetto/corsivo, colore, sfondo,
    allineamento sinistra/centro/destra/giustificato, larghezza fissa e interlinea. Stile unico per tutto il testo
    (il manuale ammette stili diversi nello stesso cue: non supportato)."""
    from PIL import Image, ImageDraw
    fmt = cue.params.get("format", {})
    size = max(4, int(float(fmt.get("font_size", 48.0))))
    font = find_font(str(fmt.get("font_family", "Sans")), size, bool(fmt.get("bold", False)),
                     bool(fmt.get("italic", False)))
    measure = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    fixed_width = int(cue.params.get("fixed_width", 0))
    lines = wrap_text(measure, str(cue.params.get("text", "")), font, fixed_width)
    ascent, descent = font.getmetrics()
    line_height = int((ascent + descent) * float(fmt.get("line_spacing", 1.0)))
    widest = max([int(measure.textlength(line, font=font)) for line in lines] + [1])
    width = fixed_width if fixed_width > 0 else widest + 4
    height = max(1, line_height * len(lines) + 4)
    background = [int(255 * channel) for channel in fmt.get("background_color", [0.0, 0.0, 0.0, 0.0])]
    image = Image.new("RGBA", (width, height), tuple(background))
    draw = ImageDraw.Draw(image)
    color = tuple(int(255 * channel) for channel in fmt.get("color", [1.0, 1.0, 1.0, 1.0]))
    alignment = fmt.get("alignment", "center")
    for index, line in enumerate(lines):
        line_width = draw.textlength(line, font=font)
        words = line.split(" ")
        if alignment == "justified" and len(words) > 1 and index < len(lines) - 1 and fixed_width > 0:
            gap = (width - sum(draw.textlength(word, font=font) for word in words)) / (len(words) - 1)
            x_position = 0.0
            for word in words:
                draw.text((x_position, 2 + index * line_height), word, font=font, fill=color)
                x_position = x_position + draw.textlength(word, font=font) + gap
            continue
        if alignment == "center":
            x_position = (width - line_width) / 2
        elif alignment == "right":
            x_position = width - line_width - 2
        else:
            x_position = 2
        draw.text((x_position, 2 + index * line_height), line, font=font, fill=color)
    return np.asarray(image, dtype=np.uint8).copy()


BLEND_MODES = ("normal", "add", "subtract", "multiply", "screen", "overlay", "soft_light", "hard_light", "darken",
               "lighten", "difference", "exclusion", "color_dodge", "color_burn", "linear_burn", "linear_light",
               "divide", "average", "negation", "hue", "saturation", "color", "luminosity", "source_atop")


def _luminance(rgb: np.ndarray) -> np.ndarray:
    return (rgb[..., 0:1] * 0.3 + rgb[..., 1:2] * 0.59 + rgb[..., 2:3] * 0.11)


def blend_colors(dest: np.ndarray, src: np.ndarray, mode: str) -> np.ndarray:
    """Colore risultante per un modo di fusione (valori 0..1, dest = sotto, src = sopra)."""
    epsilon = 1e-6
    if mode == "add":
        return np.clip(dest + src, 0, 1)
    if mode == "subtract":
        return np.clip(dest - src, 0, 1)
    if mode == "multiply":
        return dest * src
    if mode == "screen":
        return 1 - (1 - dest) * (1 - src)
    if mode == "overlay":
        return np.where(dest < 0.5, 2 * dest * src, 1 - 2 * (1 - dest) * (1 - src))
    if mode == "hard_light":
        return np.where(src < 0.5, 2 * dest * src, 1 - 2 * (1 - dest) * (1 - src))
    if mode == "soft_light":
        return (1 - 2 * src) * dest * dest + 2 * src * dest
    if mode == "darken":
        return np.minimum(dest, src)
    if mode == "lighten":
        return np.maximum(dest, src)
    if mode == "difference":
        return np.abs(dest - src)
    if mode == "exclusion":
        return dest + src - 2 * dest * src
    if mode == "color_dodge":
        return np.clip(dest / np.maximum(1 - src, epsilon), 0, 1)
    if mode == "color_burn":
        return 1 - np.clip((1 - dest) / np.maximum(src, epsilon), 0, 1)
    if mode == "linear_burn":
        return np.clip(dest + src - 1, 0, 1)
    if mode == "linear_light":
        return np.clip(dest + 2 * src - 1, 0, 1)
    if mode == "divide":
        return np.clip(dest / np.maximum(src, epsilon), 0, 1)
    if mode == "average":
        return (dest + src) / 2
    if mode == "negation":
        return 1 - np.abs(1 - dest - src)
    if mode == "luminosity":
        return np.clip(src * 0 + dest + (_luminance(src) - _luminance(dest)), 0, 1)
    if mode == "color":
        return np.clip(src + (_luminance(dest) - _luminance(src)), 0, 1)
    if mode == "hue" or mode == "saturation":
        # approssimazione: tinta/saturazione dal sopra, luminanza dal sotto
        return np.clip(src + (_luminance(dest) - _luminance(src)), 0, 1)
    return src


def blend(destination: np.ndarray, source_rgb: np.ndarray, alpha: np.ndarray, mode: str) -> np.ndarray:
    dest_rgb = destination[..., :3].astype(np.float32) / 255.0
    src = source_rgb.astype(np.float32) / 255.0
    mixed = blend_colors(dest_rgb, src, mode)
    weight = alpha[..., None]
    out_rgb = dest_rgb * (1 - weight) + mixed * weight
    out_alpha = np.clip(destination[..., 3:4] / 255.0 + weight * (1 - destination[..., 3:4] / 255.0), 0, 1)
    destination[..., :3] = (out_rgb * 255).astype(np.uint8)
    destination[..., 3:4] = (out_alpha * 255).astype(np.uint8)
    return destination


class VideoCompositor(ActionHandler):
    def __init__(self, runtime: Runtime, sink: FrameSink | None = None, perspective_distance: float = 2.5):
        self.runtime = runtime
        self.sink = sink if sink is not None else MemorySink()
        self.ndi_backend = None
        self.sources: dict[str, MediaSource] = {}
        self.perspective_distance = perspective_distance
        self.rendered_stages: set = set()
        self.last_route_frames: dict = {}
        self.metrics: dict[int, dict] = {}
        self.mask_cache: dict = {}

    def install(self) -> None:
        for cue_type in (TYPE_VIDEO, TYPE_CAMERA, TYPE_TEXT):
            self.runtime.register_handler(cue_type, self)
        self.runtime.listeners.append(self._on_event)

    def _on_event(self, name: str, cue, data) -> None:
        if name == "panic_all":
            self.rendered_stages.clear()

    def _stage_mask(self, mask, width: int, height: int):
        """Maschera dello stage: immagine (ricaricata se il file cambia) o array; nero = nascosto, bianco = visibile."""
        if isinstance(mask, str):
            try:
                stamp = os.path.getmtime(mask)
            except OSError:
                return None
            cached = self.mask_cache.get(mask)
            if cached is None or cached[0] != stamp:
                image = cv2.imread(mask, cv2.IMREAD_GRAYSCALE)
                self.mask_cache[mask] = (stamp, image)
            image = self.mask_cache[mask][1]
        else:
            image = np.asarray(mask, dtype=np.uint8)
        if image is None:
            return None
        return cv2.resize(image, (width, height))

    # --- handler ---
    def _source_for(self, cue: Cue) -> MediaSource | None:
        if cue.cue_type == TYPE_TEXT:
            return None
        if cue.unique_id not in self.sources:
            if cue.cue_type == TYPE_CAMERA:
                inputs = self.runtime.workspace.patches.get("video_input", [])
                number = int(cue.params.get("video_input_patch", 1))
                entry = inputs[number - 1] if 1 <= number <= len(inputs) else {}
                if entry.get("kind", "camera") == "ndi":
                    from .ndi import NdiReceiverSource
                    self.sources[cue.unique_id] = MediaSource("", receiver=NdiReceiverSource(entry.get("source", ""), self.ndi_backend))
                else:
                    self.sources[cue.unique_id] = MediaSource("", camera_index=number - 1)
            else:
                self.sources[cue.unique_id] = MediaSource(cue.params.get("file_target", ""))
        return self.sources[cue.unique_id]

    def load(self, runtime, cue: Cue, seconds) -> None:
        self._source_for(cue)

    def stop(self, runtime, state: CueState, hard: bool) -> None:
        cue = state.cue
        if cue.params.get("hold_last_frame", False) == True and hard == False and state.action_elapsed >= \
                state.action_duration - 1e-6 and state.action_duration != math.inf:
            return
        source = self.sources.pop(cue.unique_id, None)
        if source is not None:
            source.release()

    # --- stage ---
    def stage_definition(self, number: int) -> dict:
        stages = self.runtime.workspace.patches["video_stage"]
        if 1 <= number <= len(stages):
            return stages[number - 1]
        return {"name": "Stage", "width": 1920, "height": 1080, "regions": []}

    def effective_stage(self, cue: Cue, audition_window: bool = False) -> int | None:
        """Stage in cui si disegna il cue: None se non va mostrato qui (audition: nessuna uscita o finestra audition)."""
        number = int(self.runtime.get_param(cue, "stage", 1))
        setting = self.runtime.audition_setting(cue, "video")
        if setting == "none":
            return None
        if setting == "window":
            return number if audition_window == True else None
        if audition_window == True:
            return None
        return self.runtime.routed_patch(cue, "video", number)

    def active_layers(self) -> list[tuple[Cue, float]]:
        layers = []
        for state in self.runtime.states.values():
            cue = state.cue
            if cue.cue_type not in (TYPE_VIDEO, TYPE_CAMERA, TYPE_TEXT) or state.action_running == False:
                continue
            if state.virtual == True or state.paused == True and False:
                continue
            layers.append((cue, state.action_elapsed))
        layers.sort(key=lambda item: int(self.runtime.get_param(item[0], "layer", 0)))
        return layers

    def record_metrics(self, number: int, started: float, finished: float) -> None:
        """Video Metrics (manuale 2.2): fps reale (media mobile), fps obiettivo e tempo di render per stage."""
        stage = self.stage_definition(number)
        entry = self.metrics.setdefault(number, {"fps": 0.0, "last_finished": None, "render_ms": 0.0,
                                                 "target": float(stage.get("target_fps", 60.0))})
        entry["target"] = float(stage.get("target_fps", 60.0))
        entry["render_ms"] = (finished - started) * 1000.0
        previous = entry["last_finished"]
        if previous is not None and finished - previous > 0.0 and finished - previous < 1.0:
            instant = 1.0 / (finished - previous)
            entry["fps"] = instant if entry["fps"] == 0.0 else entry["fps"] * 0.8 + instant * 0.2
        entry["last_finished"] = finished

    def render_stage(self, number: int = 1, audition_window: bool = False) -> np.ndarray:
        started = time.perf_counter()
        canvas = self._render_stage(number, audition_window)
        self.record_metrics(number, started, time.perf_counter())
        return canvas

    def _render_stage(self, number: int, audition_window: bool) -> np.ndarray:
        stage = self.stage_definition(number)
        width, height = int(stage["width"]), int(stage["height"])
        canvas = np.zeros((height, width, 4), dtype=np.uint8)
        drawn = [(cue, elapsed) for cue, elapsed in self.active_layers()
                 if self.effective_stage(cue, audition_window) == number]
        # "Keep rendering between cues": senza cue in riproduzione lo stage è trasparente (si vede il desktop),
        # a meno che l'opzione sia attiva e lo stage abbia già mostrato qualcosa (fino a Panic All)
        if len(drawn) > 0:
            self.rendered_stages.add(number)
        if len(drawn) > 0 or (stage.get("keep_rendering", False) == True and number in self.rendered_stages):
            canvas[..., 3] = 255
        for cue, elapsed in drawn:
            self._draw_layer(canvas, cue, elapsed)
        mask = stage.get("mask")
        if mask is not None and canvas[..., 3].max() > 0:
            mask_image = self._stage_mask(mask, width, height)
            if mask_image is not None:
                canvas[..., :3] = (canvas[..., :3].astype(np.float32) * (mask_image[..., None] / 255.0)).astype(np.uint8)
                canvas[..., 3] = (canvas[..., 3].astype(np.float32) * (mask_image / 255.0)).astype(np.uint8)
        return canvas

    def _layer_frame(self, cue: Cue, elapsed: float) -> np.ndarray | None:
        if cue.cue_type == TYPE_TEXT:
            return render_text(cue)
        source = self._source_for(cue)
        rate = float(self.runtime.get_param(cue, "rate", 1.0))
        return source.frame_at(float(cue.params.get("start_time", 0.0)) + elapsed * rate) if source is not None else None

    def _draw_layer(self, canvas: np.ndarray, cue: Cue, elapsed: float) -> None:
        frame = self._layer_frame(cue, elapsed)
        if frame is None:
            return
        get = lambda name, default: self.runtime.get_param(cue, name, default)
        top, bottom, left, right = [float(value) for value in get("crop", [0, 0, 0, 0])]
        height_px, width_px = frame.shape[:2]
        frame = frame[int(top):height_px - int(bottom), int(left):width_px - int(right)]
        if frame.size == 0:
            return
        effects = get("video_fx", [])
        if len(effects) > 0:
            from .videofx import apply_effects
            frame = apply_effects(frame, effects)
        stage_height, stage_width = canvas.shape[:2]
        source_height, source_width = frame.shape[:2]
        scale_x, scale_y = [float(value) for value in get("scale", [1.0, 1.0])]
        base_x = base_y = 1.0
        if get("fill_stage", True) == True:
            style = get("fill_style", "")
            if style == "":
                style = "fit" if get("preserve_aspect_ratio", True) == True else "stretch"
            if style == "fill":
                cover = max(stage_width / source_width, stage_height / source_height)
                base_x = base_y = cover
            elif style == "fit":
                fit = min(stage_width / source_width, stage_height / source_height)
                base_x = base_y = fit
            else:
                base_x, base_y = stage_width / source_width, stage_height / source_height
        draw_width = source_width * base_x * scale_x
        draw_height = source_height * base_y * scale_y
        translation_x, translation_y = [float(value) for value in get("translation", [0.0, 0.0])]
        anchor_x, anchor_y = [float(value) for value in get("anchor", [0.0, 0.0])]
        center = np.array([stage_width / 2 + translation_x, stage_height / 2 - translation_y, 0.0])
        corners = np.array([[-draw_width / 2, -draw_height / 2, 0], [draw_width / 2, -draw_height / 2, 0],
                            [draw_width / 2, draw_height / 2, 0], [-draw_width / 2, draw_height / 2, 0]], dtype=np.float64)
        pivot = np.array([anchor_x * draw_width / 2, -anchor_y * draw_height / 2, 0.0])
        rotation = quaternion_to_matrix(get("quaternion", [1.0, 0.0, 0.0, 0.0]))
        rotated = (corners - pivot) @ rotation.T + pivot
        distance = self.perspective_distance * max(stage_width, stage_height)
        projected = []
        for point in rotated:
            factor = distance / max(1.0, distance - point[2])
            projected.append([center[0] + point[0] * factor, center[1] + point[1] * factor])
        source_points = np.array([[0, 0], [source_width, 0], [source_width, source_height], [0, source_height]],
                                 dtype=np.float32)
        matrix = cv2.getPerspectiveTransform(source_points, np.array(projected, dtype=np.float32))
        flag = cv2.INTER_LINEAR if get("smooth", True) == True else cv2.INTER_NEAREST
        warped = cv2.warpPerspective(np.ascontiguousarray(frame), matrix, (stage_width, stage_height), flags=flag,
                                     borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
        alpha = (warped[..., 3].astype(np.float32) / 255.0) * float(np.clip(get("opacity", 1.0), 0.0, 1.0))
        blend(canvas, warped[..., :3], alpha, str(get("blend_mode", "normal")))

    # --- regioni, maschere, edge blend, warp, route ---
    def render_audition_windows(self) -> dict[int, np.ndarray]:
        """Immagini per le finestre audition (impostazione Video → "Redirect to Audition window"): una per stage."""
        numbers = sorted({int(self.runtime.get_param(cue, "stage", 1)) for cue, elapsed in self.active_layers()
                          if self.runtime.audition_setting(cue, "video") == "window"})
        return {number: self.render_stage(number, audition_window=True) for number in numbers}

    def render_region(self, stage_canvas: np.ndarray, region: dict) -> np.ndarray:
        x, y, width, height = [int(value) for value in region["bounds"]]
        output = stage_canvas[y:y + height, x:x + width].copy()
        blend_config = region.get("edge_blend", {})
        for edge, axis in (("left", "x"), ("right", "x"), ("top", "y"), ("bottom", "y")):
            size = int(blend_config.get(edge, 0))
            if size > 0:
                self._edge_blend(output, edge, size, float(blend_config.get("gamma", 2.2)))
        mask = region.get("mask")
        if mask is not None:
            if isinstance(mask, str):
                mask_image = cv2.imread(mask, cv2.IMREAD_GRAYSCALE)
            else:
                mask_image = np.asarray(mask, dtype=np.uint8)
            if mask_image is not None:
                mask_image = cv2.resize(mask_image, (output.shape[1], output.shape[0]))
                output[..., :3] = (output[..., :3].astype(np.float32) * (mask_image[..., None] / 255.0)).astype(np.uint8)
        warp = region.get("warp")
        if warp is not None and "points" in warp:
            output = render_warp(output, warp)
        elif warp is not None and len(warp.get("corners", [])) == 4:
            source = np.array([[0, 0], [width, 0], [width, height], [0, height]], dtype=np.float32)
            output = cv2.warpPerspective(output, cv2.getPerspectiveTransform(source, np.array(warp["corners"], dtype=np.float32)),
                                         (width, height))
        return output

    @staticmethod
    def _edge_blend(image: np.ndarray, edge: str, size: int, gamma: float) -> None:
        ramp = np.linspace(0.0, 1.0, size, dtype=np.float32) ** (1.0 / gamma)
        if edge == "left":
            image[:, :size, :3] = (image[:, :size, :3] * ramp[None, :, None]).astype(np.uint8)
        elif edge == "right":
            image[:, -size:, :3] = (image[:, -size:, :3] * ramp[::-1][None, :, None]).astype(np.uint8)
        elif edge == "top":
            image[:size, :, :3] = (image[:size, :, :3] * ramp[:, None, None]).astype(np.uint8)
        else:
            image[-size:, :, :3] = (image[-size:, :, :3] * ramp[::-1][:, None, None]).astype(np.uint8)

    @staticmethod
    def apply_route_output(frame: np.ndarray, route: dict) -> np.ndarray:
        """Rotazione (0/90/180/270), retroproiezione (specchio) e adattamento alla dimensione della route.
        scaling_mode: 0 Center (nessun ridimensionamento, ritaglio o bordi neri), 1 Fit, 2 Stretch, 3 Fill."""
        rotation = int(route.get("rotation", 0)) % 360
        if rotation in (90, 180, 270):
            frame = np.rot90(frame, k=-(rotation // 90))
        if bool(route.get("rear", False)) == True:
            frame = frame[:, ::-1]
        width = int(route.get("width", 0))
        height = int(route.get("height", 0))
        if width <= 0 or height <= 0 or (frame.shape[1] == width and frame.shape[0] == height):
            return np.ascontiguousarray(frame)
        mode = int(route.get("scaling_mode", 0))
        source_height, source_width = frame.shape[:2]
        canvas = np.zeros((height, width, 4), dtype=np.uint8)
        canvas[:, :, 3] = 255
        if mode == 2:
            return cv2.resize(np.ascontiguousarray(frame), (width, height), interpolation=cv2.INTER_LINEAR)
        if mode == 1:
            factor = min(width / source_width, height / source_height)
        elif mode == 3:
            factor = max(width / source_width, height / source_height)
        else:
            factor = 1.0
        if factor != 1.0:
            frame = cv2.resize(np.ascontiguousarray(frame), (max(1, int(round(source_width * factor))),
                                                              max(1, int(round(source_height * factor)))),
                               interpolation=cv2.INTER_LINEAR)
        scaled_height, scaled_width = frame.shape[:2]
        left = (width - scaled_width) // 2
        top = (height - scaled_height) // 2
        source_left = max(0, -left)
        source_top = max(0, -top)
        target_left = max(0, left)
        target_top = max(0, top)
        copy_width = min(scaled_width - source_left, width - target_left)
        copy_height = min(scaled_height - source_top, height - target_top)
        if copy_width > 0 and copy_height > 0:
            canvas[target_top:target_top + copy_height, target_left:target_left + copy_width] = \
                frame[source_top:source_top + copy_height, source_left:source_left + copy_width]
        return canvas

    def render_routes(self) -> dict[str, np.ndarray]:
        """Compone ogni stage una volta e invia ogni route al suo sink. Restituisce {route: frame}."""
        workspace = self.runtime.workspace
        stage_cache: dict[int, np.ndarray] = {}
        result = {}
        for route in workspace.patches["video_route"]:
            number = int(route.get("stage", 1))
            if number not in stage_cache:
                stage_cache[number] = self.render_stage(number)
            stage = self.stage_definition(number)
            region_name = route.get("region", "")
            region = next((item for item in stage.get("regions", []) if item.get("name") == region_name), None)
            if region is None:
                frame = stage_cache[number]
            else:
                frame = self.render_region(stage_cache[number], region)
            frame = self.apply_route_output(frame, route)
            result[route["name"]] = frame
            self.sink.send(route["name"], frame)
        self.last_route_frames = result
        return result
