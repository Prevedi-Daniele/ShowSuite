"""Effetti video dei cue Video/Camera/Text (manuale QLab 5.7 e Parameter Reference).

Ogni effetto ha un nome di scripting (quello del manuale) e parametri con i nomi di scripting del manuale. QLab li
implementa con i filtri Core Image di macOS: qui sono riscritti con numpy/OpenCV, quindi il risultato è SIMILE ma
non identico pixel per pixel. Sono implementati SOLO gli effetti elencati in `EFFECTS`; gli altri del manuale
(ad es. Circular Wrap come effetto a sé, Depth of Field, CMYK Halftone, Bump Linear esatto) NON sono disponibili e `add` li rifiuta.
Gli effetti sono applicati in ordine sul frame RGBA (uint8) prima della geometria del layer."""
from __future__ import annotations

import math

import cv2
import numpy as np

IDENTITY_MATRIX = {"R_R": 1.0, "G_R": 0.0, "B_R": 0.0, "A_R": 0.0, "R_Bias": 0.0,
                   "R_G": 0.0, "G_G": 1.0, "B_G": 0.0, "A_G": 0.0, "G_Bias": 0.0,
                   "R_B": 0.0, "G_B": 0.0, "B_B": 1.0, "A_B": 0.0, "B_Bias": 0.0,
                   "R_A": 0.0, "G_A": 0.0, "B_A": 0.0, "A_A": 1.0, "A_Bias": 0.0}


def _rgb_float(frame: np.ndarray) -> np.ndarray:
    return frame[..., :3].astype(np.float32) / 255.0


def _store(frame: np.ndarray, rgb: np.ndarray) -> np.ndarray:
    result = frame.copy()
    result[..., :3] = np.clip(rgb * 255.0 + 0.5, 0, 255).astype(np.uint8)
    return result


def _color_controls(frame, parameters):
    rgb = _rgb_float(frame)
    saturation = float(parameters["inputSaturation"])
    luminance = (rgb[..., 0:1] * 0.299 + rgb[..., 1:2] * 0.587 + rgb[..., 2:3] * 0.114)
    rgb = luminance + (rgb - luminance) * saturation
    rgb = (rgb - 0.5) * float(parameters["inputContrast"]) + 0.5 + float(parameters["inputBrightness"])
    angle = float(parameters["inputAngle"])
    if angle != 0.0:
        hsv = cv2.cvtColor(np.clip(rgb, 0.0, 1.0), cv2.COLOR_RGB2HSV)
        hsv[..., 0] = (hsv[..., 0] + angle) % 360.0
        rgb = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
    return _store(frame, np.clip(rgb, 0.0, 1.0))


def _exposure(frame, parameters):
    return _store(frame, np.clip(_rgb_float(frame) * (2.0 ** float(parameters["inputEV"])), 0.0, 1.0))


def _gamma(frame, parameters):
    return _store(frame, np.power(np.clip(_rgb_float(frame), 0.0, 1.0), max(0.0, float(parameters["inputPower"]))))


def _sepia_monochrome(frame, parameters):
    rgb = _rgb_float(frame)
    luminance = (rgb[..., 0:1] * 0.299 + rgb[..., 1:2] * 0.587 + rgb[..., 2:3] * 0.114)
    if int(parameters["Choose_Effect"]) == 0:
        matrix = np.array([[0.393, 0.769, 0.189], [0.349, 0.686, 0.168], [0.272, 0.534, 0.131]], dtype=np.float32)
        toned = np.clip(rgb @ matrix.T, 0.0, 1.0)
    else:
        color = np.array(parameters["inputColor"][:3], dtype=np.float32)
        toned = np.clip(luminance * color * 2.0, 0.0, 1.0)
    intensity = float(parameters["inputIntensity"])
    return _store(frame, rgb + (toned - rgb) * intensity)


def _min_max_invert(frame, parameters):
    rgb = _rgb_float(frame)
    mode = int(parameters["Choose_Effect"])
    if mode == 0:
        result = np.repeat(rgb.min(axis=2, keepdims=True), 3, axis=2)
    elif mode == 1:
        result = np.repeat(rgb.max(axis=2, keepdims=True), 3, axis=2)
    else:
        result = 1.0 - rgb
    return _store(frame, result)


def _vibrance(frame, parameters):
    rgb = _rgb_float(frame)
    amount = float(parameters["inputAmount"])
    luminance = (rgb[..., 0:1] * 0.299 + rgb[..., 1:2] * 0.587 + rgb[..., 2:3] * 0.114)
    current = rgb.max(axis=2, keepdims=True) - rgb.min(axis=2, keepdims=True)
    boost = 1.0 + amount * (1.0 - current)
    return _store(frame, np.clip(luminance + (rgb - luminance) * boost, 0.0, 1.0))


def _color_clamp(frame, parameters):
    result = frame.copy()
    for index, channel in enumerate("RGBA"):
        low = float(parameters["Min_" + channel]) * 255.0
        high = float(parameters["Max_" + channel]) * 255.0
        result[..., index] = np.clip(frame[..., index].astype(np.float32), low, max(low, high)).astype(np.uint8)
    return result


def _color_matrix(frame, parameters):
    pixels = frame.astype(np.float32) / 255.0
    result = np.zeros_like(pixels)
    for row, channel in enumerate("RGBA"):
        total = float(parameters[channel + "_Bias"])
        for column, source in enumerate("RGBA"):
            total = total + pixels[..., column] * float(parameters[source + "_" + channel])
        result[..., row] = total
    return np.clip(result * 255.0 + 0.5, 0, 255).astype(np.uint8)


def _color_threshold(frame, parameters):
    luminance = (_rgb_float(frame) @ np.array([0.299, 0.587, 0.114], dtype=np.float32))
    mask = (luminance >= float(parameters["inputThreshold"])).astype(np.float32)[..., None]
    return _store(frame, np.repeat(mask, 3, axis=2))


def _posterize(frame, parameters):
    levels = max(2.0, float(parameters["inputLevels"]))
    return _store(frame, np.floor(_rgb_float(frame) * levels) / (levels - 1.0) if levels > 1.0 else _rgb_float(frame))


def _blur(frame, parameters):
    radius = float(parameters["inputRadius"])
    if radius <= 0.0:
        return frame
    mode = int(parameters["Choose_Blur"])
    size = int(radius) * 2 + 1
    if mode == 0:
        return cv2.blur(frame, (size, size))
    if mode == 1:
        kernel = np.zeros((size, size), dtype=np.float32)
        cv2.circle(kernel, (size // 2, size // 2), max(1, int(radius)), 1.0, -1)
        return cv2.filter2D(frame, -1, kernel / kernel.sum())
    return cv2.GaussianBlur(frame, (0, 0), radius)


def _motion_blur(frame, parameters):
    radius = int(float(parameters["inputRadius"]))
    if radius <= 0:
        return frame
    size = radius * 2 + 1
    kernel = np.zeros((size, size), dtype=np.float32)
    angle = math.radians(float(parameters["inputAngle"]))
    cv2.line(kernel, (int(radius - math.cos(angle) * radius), int(radius + math.sin(angle) * radius)),
             (int(radius + math.cos(angle) * radius), int(radius - math.sin(angle) * radius)), 1.0, 1)
    return cv2.filter2D(frame, -1, kernel / kernel.sum())


def _unsharp(frame, radius: float, intensity: float):
    blurred = cv2.GaussianBlur(frame, (0, 0), max(0.1, radius))
    result = frame.copy()
    result[..., :3] = cv2.addWeighted(frame[..., :3], 1.0 + intensity, blurred[..., :3], -intensity, 0)
    return result


def _sharpen(frame, parameters):
    return _unsharp(frame, 1.0, float(parameters["inputSharpness"]))


def _unsharp_mask(frame, parameters):
    return _unsharp(frame, float(parameters["inputRadius"]), float(parameters["inputIntensity"]))


def _pixellate(frame, parameters):
    # La variante esagonale (Choose_Effect 1) è approssimata con blocchi quadrati.
    scale = max(1, int(float(parameters["inputScale"])))
    height, width = frame.shape[:2]
    small = cv2.resize(frame, (max(1, width // scale), max(1, height // scale)), interpolation=cv2.INTER_AREA)
    return cv2.resize(small, (width, height), interpolation=cv2.INTER_NEAREST)


def _mask_alpha(frame, mask: np.ndarray):
    result = frame.copy()
    result[..., 3] = (frame[..., 3].astype(np.float32) * mask).astype(np.uint8)
    return result


def _shutter(frame, parameters):
    height, width = frame.shape[:2]
    left, right = float(parameters["Left"]) * width, float(parameters["Right"]) * width
    bottom, top = float(parameters["Bottom"]) * height, float(parameters["Top"]) * height
    mask = np.zeros((height, width), dtype=np.float32)
    if int(parameters["Shape"]) == 1:
        center = (int((left + right) / 2.0), int(height - (bottom + top) / 2.0))
        axes = (max(1, int(abs(right - left) / 2.0)), max(1, int(abs(top - bottom) / 2.0)))
        cv2.ellipse(mask, center, axes, 0, 0, 360, 1.0, -1)
    else:
        mask[int(height - max(bottom, top)):int(height - min(bottom, top)), int(min(left, right)):int(max(left, right))] = 1.0
    feather = float(parameters["Feather"])
    if feather > 0.0:
        mask = cv2.GaussianBlur(mask, (0, 0), feather / 2.0)
    return _mask_alpha(frame, mask)


def _window(frame, parameters):
    height, width = frame.shape[:2]
    mask = np.zeros((height, width), dtype=np.float32)
    start_x = float(parameters["Origin_X"]) * width
    start_y = float(parameters["Origin_Y"]) * height
    end_x = start_x + float(parameters["Size_W"]) * width
    end_y = start_y + float(parameters["Size_H"]) * height
    mask[int(height - end_y):int(height - start_y), int(start_x):int(end_x)] = 1.0
    return _mask_alpha(frame, mask)


def _remap(frame, map_x: np.ndarray, map_y: np.ndarray):
    return cv2.remap(frame, map_x.astype(np.float32), map_y.astype(np.float32), cv2.INTER_LINEAR,
                     borderMode=cv2.BORDER_REFLECT)


def _polar_grid(frame, parameters):
    """Coordinate relative al centro (pixel), con il centro in _protocolInput_X/Y (0-1, Y dal basso come Core Image)."""
    height, width = frame.shape[:2]
    center_x = float(parameters["_protocolInput_X"]) * width
    center_y = (1.0 - float(parameters["_protocolInput_Y"])) * height
    grid_y, grid_x = np.mgrid[0:height, 0:width].astype(np.float32)
    return grid_x, grid_y, grid_x - center_x, grid_y - center_y, center_x, center_y


def _pinch_bump(frame, parameters):
    grid_x, grid_y, delta_x, delta_y, center_x, center_y = _polar_grid(frame, parameters)
    radius = max(1.0, float(parameters["inputRadius"]))
    distance = np.sqrt(delta_x * delta_x + delta_y * delta_y)
    inside = np.clip(distance / radius, 0.0, 1.0)
    scale = float(parameters["inputScale"])
    mode = int(parameters["Choose_Effect"])
    if mode == 0:
        factor = 1.0 + scale * (1.0 - inside) * 0.5
    elif mode == 1:
        factor = 1.0 - scale * (1.0 - inside) * 0.5
    else:
        factor = 1.0 - scale * (1.0 - inside) * 0.25
    factor = np.where(distance < radius, factor, 1.0)
    return _remap(frame, center_x + delta_x * factor, center_y + delta_y * factor)


def _twirl_vortex(frame, parameters):
    grid_x, grid_y, delta_x, delta_y, center_x, center_y = _polar_grid(frame, parameters)
    radius = max(1.0, float(parameters["inputRadius"]))
    distance = np.sqrt(delta_x * delta_x + delta_y * delta_y)
    angle = math.radians(float(parameters["inputAngle"]))
    mode = int(parameters["Choose_Effect"])
    weight = np.clip(1.0 - distance / radius, 0.0, 1.0)
    if mode == 0:
        rotation = angle * weight
    elif mode == 2:
        rotation = angle * weight * weight * 2.0
    else:
        rotation = angle * (distance / radius) * (distance < radius)
    cosine = np.cos(rotation)
    sine = np.sin(rotation)
    return _remap(frame, center_x + delta_x * cosine - delta_y * sine, center_y + delta_x * sine + delta_y * cosine)


def _circle_splash_hole(frame, parameters):
    grid_x, grid_y, delta_x, delta_y, center_x, center_y = _polar_grid(frame, parameters)
    radius = max(1.0, float(parameters["inputRadius"]))
    distance = np.sqrt(delta_x * delta_x + delta_y * delta_y) + 1e-6
    if int(parameters["Choose_Effect"]) == 0:
        factor = np.where(distance < radius, radius / distance, 1.0)
        return _remap(frame, center_x + delta_x * factor, center_y + delta_y * factor)
    result = frame.copy()
    result[distance < radius] = 0
    return result


def _kaleidoscope(frame, parameters):
    grid_x, grid_y, delta_x, delta_y, center_x, center_y = _polar_grid(frame, parameters)
    count = max(1.0, float(parameters["inputCount"]))
    sector = math.pi / count
    angle = np.arctan2(delta_y, delta_x) - math.radians(float(parameters["inputAngle"]))
    distance = np.sqrt(delta_x * delta_x + delta_y * delta_y)
    folded = np.abs(((angle + sector) % (2.0 * sector)) - sector)
    folded = folded + math.radians(float(parameters["inputAngle"]))
    return _remap(frame, center_x + distance * np.cos(folded), center_y + distance * np.sin(folded))


def _edge_work(frame, parameters):
    gray = cv2.cvtColor(frame[..., :3], cv2.COLOR_RGB2GRAY)
    radius = max(0.0, float(parameters["inputRadius"]))
    if radius > 0.0:
        gray = cv2.GaussianBlur(gray, (0, 0), radius / 2.0)
    edges = cv2.Laplacian(gray, cv2.CV_32F)
    strength = np.clip(np.abs(edges) * float(parameters["inputIntensity"]) / 32.0, 0.0, 1.0)
    result = frame.copy()
    if int(parameters["Choose_Effect"]) == 0:
        result[..., :3] = (255.0 * (1.0 - strength[..., None])).astype(np.uint8)
    else:
        result[..., :3] = (255.0 * strength[..., None]).astype(np.uint8)
    return result


def _dither(frame, parameters):
    generator = np.random.default_rng(0)
    noise = generator.uniform(-1.0, 1.0, frame.shape[:2]).astype(np.float32)[..., None]
    return _store(frame, np.clip(_rgb_float(frame) + noise * float(parameters["inputIntensity"]) / 255.0, 0.0, 1.0))


def _noise_reduction(frame, parameters):
    smoothed = cv2.bilateralFilter(np.ascontiguousarray(frame[..., :3]), 5, 20.0 + 600.0 * float(parameters["inputNoiseLevel"]), 5.0)
    result = frame.copy()
    result[..., :3] = smoothed
    return _unsharp(result, 1.5, float(parameters["inputSharpness"]) * 0.5)


def _false_color(frame, parameters):
    gray = cv2.cvtColor(frame[..., :3], cv2.COLOR_RGB2GRAY)
    colored = cv2.cvtColor(cv2.applyColorMap(gray, cv2.COLORMAP_JET), cv2.COLOR_BGR2RGB)
    result = frame.copy()
    result[..., :3] = colored
    return result


def _thermal_xray(frame, parameters):
    gray = cv2.cvtColor(frame[..., :3], cv2.COLOR_RGB2GRAY)
    result = frame.copy()
    if int(parameters["Choose_Effect"]) == 0:
        result[..., :3] = cv2.cvtColor(cv2.applyColorMap(gray, cv2.COLORMAP_INFERNO), cv2.COLOR_BGR2RGB)
    else:
        result[..., :3] = cv2.cvtColor(255 - gray, cv2.COLOR_GRAY2RGB)
        result[..., 2] = np.clip(result[..., 2].astype(np.int32) + 40, 0, 255).astype(np.uint8)
    return result


def _median_comic(frame, parameters):
    if int(parameters["Choose_Effect"]) == 0:
        result = frame.copy()
        result[..., :3] = cv2.medianBlur(np.ascontiguousarray(frame[..., :3]), 5)
        return result
    gray = cv2.cvtColor(frame[..., :3], cv2.COLOR_RGB2GRAY)
    edges = cv2.Laplacian(cv2.GaussianBlur(gray, (0, 0), 1.0), cv2.CV_32F)
    result = _posterize(frame, {"inputLevels": 5.0})
    result[..., :3][np.abs(edges) > 6.0] = 0
    return result


def _drop_shadow(frame, parameters):
    angle = math.radians(float(parameters["Angle"]))
    distance = float(parameters["Distance"])
    shift = np.float32([[1, 0, distance * math.cos(angle)], [0, 1, -distance * math.sin(angle)]])
    height, width = frame.shape[:2]
    alpha = cv2.warpAffine(np.ascontiguousarray(frame[..., 3]), shift, (width, height))
    blur_radius = float(parameters["BlurRadius"])
    if blur_radius > 0.0:
        alpha = cv2.GaussianBlur(alpha, (0, 0), blur_radius / 2.0)
    shadow_alpha = alpha.astype(np.float32) / 255.0 * float(parameters["Alpha"]) * float(parameters["inputColor"][3])
    color = np.array(parameters["inputColor"][:3], dtype=np.float32) * 255.0
    original_alpha = frame[..., 3].astype(np.float32) / 255.0
    out_alpha = original_alpha + shadow_alpha * (1.0 - original_alpha)
    safe = np.maximum(out_alpha, 1e-6)[..., None]
    rgb = (frame[..., :3].astype(np.float32) * original_alpha[..., None]
           + color * (shadow_alpha * (1.0 - original_alpha))[..., None]) / safe
    result = frame.copy()
    result[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    result[..., 3] = np.clip(out_alpha * 255.0, 0, 255).astype(np.uint8)
    return result


def _luminance(rgb: np.ndarray) -> np.ndarray:
    return rgb[..., 0:1] * 0.299 + rgb[..., 1:2] * 0.587 + rgb[..., 2:3] * 0.114


def _white_point(frame, parameters):
    white = np.maximum(np.array(parameters["inputColor"][:3], dtype=np.float32), 1e-3)
    return _store(frame, np.clip(_rgb_float(frame) / white, 0.0, 1.0))


def _highlight_shadow(frame, parameters):
    rgb = _rgb_float(frame)
    luminance = _luminance(rgb)
    radius = float(parameters["inputRadius"])
    if radius > 0.0:
        luminance = cv2.GaussianBlur(luminance[..., 0], (0, 0), radius / 2.0)[..., None]
    shadow_gain = 1.0 + float(parameters["inputShadowAmount"]) * (1.0 - luminance)
    highlight_gain = 1.0 - (1.0 - float(parameters["inputHighlightAmount"])) * luminance * 0.5
    return _store(frame, np.clip(rgb * shadow_gain * highlight_gain, 0.0, 1.0))


def _temperature_tint(frame, parameters):
    delta = (float(parameters["Target_Temperature"]) - float(parameters["Source_Temperature"])) / 8000.0
    tint = (float(parameters["Target_Tint"]) - float(parameters["Source_Tint"])) / 1000.0
    gains = np.array([1.0 + delta, 1.0 - tint, 1.0 - delta], dtype=np.float32)
    return _store(frame, np.clip(_rgb_float(frame) * gains, 0.0, 1.0))


def _tone_curve(frame, parameters):
    xs = [float(parameters["Point_%d_X" % index]) for index in range(5)]
    ys = [float(parameters["Point_%d_Y" % index]) for index in range(5)]
    order = np.argsort(xs)
    table = np.interp(np.linspace(0.0, 1.0, 256), np.array(xs)[order], np.array(ys)[order])
    result = frame.copy()
    result[..., :3] = np.clip(table * 255.0 + 0.5, 0, 255).astype(np.uint8)[frame[..., :3]]
    return result


def _spot_color(frame, parameters):
    rgb = _rgb_float(frame)
    result = rgb.copy()
    for index in (1, 2, 3):
        center = np.array(parameters["inputCenterColor%d" % index][:3], dtype=np.float32)
        replacement = np.array(parameters["inputReplacementColor%d" % index][:3], dtype=np.float32)
        closeness = float(parameters["inputCloseness%d" % index])
        if closeness <= 0.0:
            continue
        distance = np.sqrt(((rgb - center) ** 2).sum(axis=2, keepdims=True))
        weight = np.clip(1.0 - distance / max(closeness, 1e-3), 0.0, 1.0)
        weight = np.clip(weight * float(parameters["inputContrast%d" % index]), 0.0, 1.0)
        result = result * (1.0 - weight) + replacement * weight
    return _store(frame, result)


def _linear_key(frame, parameters):
    rgb = _rgb_float(frame)
    key_channel = 1 if int(parameters["inputKeyColor"]) == 0 else 2
    others = [index for index in range(3) if index != key_channel]
    dominance = rgb[..., key_channel] - np.maximum(rgb[..., others[0]], rgb[..., others[1]])
    alpha = np.clip(1.0 - (dominance - float(parameters["inputCutoff"]) * 0.1) * float(parameters["inputContrast"]), 0.0, 1.0)
    result = frame.copy()
    result[..., 3] = (frame[..., 3].astype(np.float32) * alpha).astype(np.uint8)
    return result


def _bokeh_blur(frame, parameters):
    radius = int(max(1.0, float(parameters["inputRadius"])))
    size = radius * 2 + 1
    kernel = np.zeros((size, size), dtype=np.float32)
    cv2.circle(kernel, (radius, radius), radius, 1.0, -1)
    ring = float(parameters["inputRingAmount"])
    if ring > 0.0 and radius > 2:
        inner = np.zeros_like(kernel)
        cv2.circle(inner, (radius, radius), max(1, int(radius * 0.8)), 1.0, -1)
        kernel = np.clip(kernel - inner * (1.0 - ring), 0.0, 1.0)
    kernel = kernel / kernel.sum()
    return cv2.filter2D(frame, -1, kernel, borderType=cv2.BORDER_REFLECT)


def _zoom_blur(frame, parameters):
    height, width = frame.shape[:2]
    center_x = float(parameters["_protocolInput_X"]) * width
    center_y = (1.0 - float(parameters["_protocolInput_Y"])) * height
    amount = float(parameters["inputAmount"])
    grid_y, grid_x = np.mgrid[0:height, 0:width].astype(np.float32)
    accumulated = np.zeros(frame.shape, dtype=np.float32)
    steps = 8
    for step in range(steps):
        factor = 1.0 - amount / 400.0 * step / steps
        accumulated += _remap(frame, center_x + (grid_x - center_x) * factor, center_y + (grid_y - center_y) * factor).astype(np.float32)
    return (accumulated / steps).astype(np.uint8)


def _morphology_gradient(frame, parameters):
    size = int(max(1.0, float(parameters["inputRadius"]))) * 2 + 1
    kernel = np.ones((size, size), dtype=np.uint8)
    result = frame.copy()
    result[..., :3] = cv2.morphologyEx(np.ascontiguousarray(frame[..., :3]), cv2.MORPH_GRADIENT, kernel)
    return result


def _morphology_min_max(frame, parameters):
    kernel = np.ones((int(max(1.0, float(parameters["inputHeight"]))), int(max(1.0, float(parameters["inputWidth"])))), dtype=np.uint8)
    result = frame.copy()
    operation = cv2.erode if int(parameters["Choose_Effect"]) == 0 else cv2.dilate
    result[..., :3] = operation(np.ascontiguousarray(frame[..., :3]), kernel)
    return result


def _screen(frame, parameters):
    height, width = frame.shape[:2]
    grid_y, grid_x = np.mgrid[0:height, 0:width].astype(np.float32)
    center_x = float(parameters["_protocolInput_X"]) * width
    center_y = (1.0 - float(parameters["_protocolInput_Y"])) * height
    angle = math.radians(float(parameters["inputAngle"]))
    cell = max(2.0, float(parameters["inputWidth"]))
    local_x = (grid_x - center_x) * math.cos(angle) + (grid_y - center_y) * math.sin(angle)
    local_y = -(grid_x - center_x) * math.sin(angle) + (grid_y - center_y) * math.cos(angle)
    mode = int(parameters["Choose_Effect"])
    luminance = _luminance(_rgb_float(frame))[..., 0]
    if mode == 0:
        offset_x = (local_x % cell) - cell / 2.0
        offset_y = (local_y % cell) - cell / 2.0
        pattern = np.sqrt(offset_x * offset_x + offset_y * offset_y) / (cell / 2.0)
    elif mode == 1:
        pattern = np.abs((local_y % cell) - cell / 2.0) / (cell / 2.0)
    elif mode == 2:
        pattern = np.minimum(np.abs((local_y % cell) - cell / 2.0), np.abs((local_x % cell) - cell / 2.0)) / (cell / 2.0)
    else:
        pattern = np.abs((np.sqrt(local_x * local_x + local_y * local_y) % cell) - cell / 2.0) / (cell / 2.0)
    sharpness = 1.0 + float(parameters["inputSharpness"]) * 20.0
    mask = np.clip((luminance * 1.2 - pattern * 0.6) * sharpness + 0.5, 0.0, 1.0)
    result = frame.copy()
    result[..., :3] = (mask[..., None] * 255.0).astype(np.uint8)
    return result


def _bloom_gloom(frame, parameters):
    rgb = _rgb_float(frame)
    blurred = cv2.GaussianBlur(rgb, (0, 0), max(0.1, float(parameters["inputRadius"]) / 2.0))
    intensity = float(parameters["inputIntensity"])
    if int(parameters["Choose_Effect"]) == 0:
        return _store(frame, np.clip(rgb + blurred * intensity, 0.0, 1.0))
    return _store(frame, np.clip(rgb - (1.0 - blurred) * intensity * 0.5, 0.0, 1.0))


def _photo_effects(frame, parameters):
    rgb = _rgb_float(frame)
    luminance = _luminance(rgb)
    mode = int(parameters["Choose_Effect"])
    if mode == 0:
        result = np.clip((luminance - 0.5) * 1.6 + 0.55, 0.0, 1.0) * np.array([0.95, 1.0, 1.1], dtype=np.float32)
    elif mode == 1:
        result = rgb * 0.85 + luminance * 0.15 + 0.05
    elif mode == 2:
        result = np.clip(rgb * np.array([1.1, 1.0, 0.9], dtype=np.float32) + 0.05, 0.0, 1.0)
    elif mode == 3:
        result = np.repeat(luminance, 3, axis=2)
    elif mode == 4:
        result = np.repeat(np.clip((luminance - 0.5) * 1.8 + 0.4, 0.0, 1.0), 3, axis=2)
    elif mode == 5:
        result = np.clip(rgb * np.array([0.9, 1.0, 1.15], dtype=np.float32) + np.array([0.0, 0.02, 0.05], dtype=np.float32), 0.0, 1.0)
    elif mode == 6:
        result = np.repeat(np.clip(luminance * 0.8 + 0.1, 0.0, 1.0), 3, axis=2)
    else:
        result = np.clip(rgb * np.array([1.05, 0.95, 0.85], dtype=np.float32), 0.0, 1.0)
    return _store(frame, np.clip(result, 0.0, 1.0))


def _crystallize_pointillize(frame, parameters):
    height, width = frame.shape[:2]
    radius = max(2.0, float(parameters["inputRadius"]))
    cell = int(radius)
    generator = np.random.default_rng(1)
    grid_columns = width // cell + 2
    grid_rows = height // cell + 2
    seeds_x = (np.arange(grid_columns)[None, :] + generator.uniform(0.0, 1.0, (grid_rows, grid_columns))) * cell
    seeds_y = (np.arange(grid_rows)[:, None] + generator.uniform(0.0, 1.0, (grid_rows, grid_columns))) * cell
    grid_y, grid_x = np.mgrid[0:height, 0:width]
    cell_x = (grid_x // cell).astype(np.int64)
    cell_y = (grid_y // cell).astype(np.int64)
    best_distance = np.full((height, width), 1e30, dtype=np.float32)
    best_x = np.zeros((height, width), dtype=np.int64)
    best_y = np.zeros((height, width), dtype=np.int64)
    for offset_y in (-1, 0, 1):
        for offset_x in (-1, 0, 1):
            neighbor_x = np.clip(cell_x + offset_x, 0, grid_columns - 1)
            neighbor_y = np.clip(cell_y + offset_y, 0, grid_rows - 1)
            candidate_x = seeds_x[neighbor_y, neighbor_x]
            candidate_y = seeds_y[neighbor_y, neighbor_x]
            distance = (candidate_x - grid_x) ** 2 + (candidate_y - grid_y) ** 2
            better = distance < best_distance
            best_distance = np.where(better, distance, best_distance)
            best_x = np.where(better, candidate_x.astype(np.int64), best_x)
            best_y = np.where(better, candidate_y.astype(np.int64), best_y)
    result = frame[np.clip(best_y, 0, height - 1), np.clip(best_x, 0, width - 1)]
    if int(parameters["Choose_Effect"]) == 1:
        inside = best_distance < (radius * 0.5) ** 2
        background = np.zeros_like(frame)
        background[..., 3] = frame[..., 3]
        result = np.where(inside[..., None], result, background)
    return result


def _line_overlay(frame, parameters):
    gray = cv2.cvtColor(frame[..., :3], cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    strength = np.clip(float(parameters["inputEdgeIntensity"]) * 2.0, 0.0, 1.0)
    result = frame.copy()
    result[..., :3] = (result[..., :3].astype(np.float32) * (1.0 - strength * (edges[..., None] > 0))).astype(np.uint8)
    return result


def _light_tunnel(frame, parameters):
    center = {"_protocolInput_X": parameters["Center_X"], "_protocolInput_Y": parameters["Center_Y"]}
    grid_x, grid_y, delta_x, delta_y, center_x, center_y = _polar_grid(frame, center)
    radius = max(1.0, float(parameters["inputRadius"]))
    distance = np.sqrt(delta_x * delta_x + delta_y * delta_y) + 1e-6
    angle = np.arctan2(delta_y, delta_x) + math.radians(float(parameters["inputRotation"]))
    folded = distance % radius
    return _remap(frame, center_x + folded * np.cos(angle), center_y + folded * np.sin(angle))


def _op_tile(frame, parameters):
    height, width = frame.shape[:2]
    scale = max(0.1, float(parameters["inputScale"]))
    tile_width = max(2.0, float(parameters["inputWidth"]) if float(parameters["inputWidth"]) > 1.0 else width / 2.0)
    angle = math.radians(float(parameters["inputAngle"]))
    center_x = float(parameters["_protocolInput_X"]) * width
    center_y = (1.0 - float(parameters["_protocolInput_Y"])) * height
    grid_y, grid_x = np.mgrid[0:height, 0:width].astype(np.float32)
    local_x = ((grid_x - center_x) * math.cos(angle) + (grid_y - center_y) * math.sin(angle)) / scale
    local_y = (-(grid_x - center_x) * math.sin(angle) + (grid_y - center_y) * math.cos(angle)) / scale
    return _remap(frame, center_x + (local_x % tile_width) * 1.0, center_y + (local_y % tile_width) * 1.0)


def _quad_tiles(frame, parameters):
    height, width = frame.shape[:2]
    tile = max(2.0, float(parameters["inputWidth"]) * 2.0)
    grid_y, grid_x = np.mgrid[0:height, 0:width].astype(np.float32)
    mode = int(parameters["Choose_Effect"])
    if mode == 1:
        source_x = np.abs(((grid_x + tile) % (2 * tile)) - tile)
        source_y = np.abs(((grid_y + tile) % (2 * tile)) - tile)
    elif mode == 2:
        shear = math.tan(math.radians(float(parameters["inputAcuteAngle"]) % 90.0 + 45.0 - 45.0))
        source_x = (grid_x + grid_y * shear) % tile
        source_y = grid_y % tile
    else:
        source_x = grid_x % tile
        source_y = grid_y % tile
    return _remap(frame, source_x, source_y)


def _reflected_tiles(frame, parameters):
    height, width = frame.shape[:2]
    tile = max(2.0, float(parameters["inputWidth"]) * 2.0)
    angle = math.radians(float(parameters["inputAngle"]))
    grid_y, grid_x = np.mgrid[0:height, 0:width].astype(np.float32)
    local_x = grid_x * math.cos(angle) + grid_y * math.sin(angle)
    local_y = -grid_x * math.sin(angle) + grid_y * math.cos(angle)
    folds = (2, 3, 4, 6)[int(parameters["Choose_Effect"]) % 4]
    for _ in range(folds // 2):
        local_x = np.abs(((local_x + tile) % (2 * tile)) - tile)
        local_y = np.abs(((local_y + tile) % (2 * tile)) - tile)
    return _remap(frame, local_x, local_y)


def _rotated_tiles(frame, parameters):
    height, width = frame.shape[:2]
    tile = max(2.0, float(parameters["inputWidth"]) * 2.0)
    center_x = float(parameters["_protocolInput_X"]) * width
    center_y = (1.0 - float(parameters["_protocolInput_Y"])) * height
    count = (3, 4, 6)[int(parameters["Choose_Effect"]) % 3]
    angle = math.radians(float(parameters["inputAngle"]))
    grid_y, grid_x = np.mgrid[0:height, 0:width].astype(np.float32)
    delta_x = grid_x - center_x
    delta_y = grid_y - center_y
    distance = np.sqrt(delta_x * delta_x + delta_y * delta_y)
    sector = 2.0 * math.pi / count
    theta = (np.arctan2(delta_y, delta_x) - angle) % sector
    return _remap(frame, center_x + (distance % tile) * np.cos(theta), center_y + (distance % tile) * np.sin(theta))


def _nine_part(frame, parameters, tiled: bool):
    height, width = frame.shape[:2]
    left = int(float(parameters["LL_X"]) * width)
    right = int(float(parameters["UR_X"]) * width)
    top = int((1.0 - float(parameters["UR_Y"])) * height)
    bottom = int((1.0 - float(parameters["LL_Y"])) * height)
    left, right = max(0, min(left, right)), min(width, max(left, right))
    top, bottom = max(0, min(top, bottom)), min(height, max(top, bottom))
    if right - left < 1 or bottom - top < 1:
        return frame
    grow_x = int(float(parameters["Grow_X"]))
    grow_y = int(float(parameters["Grow_Y"]))
    new_width = width
    new_height = height
    source_columns = [(0, left), (left, right), (right, width)]
    source_rows = [(0, top), (top, bottom), (bottom, height)]
    middle_width = max(1, (right - left) + grow_x)
    middle_height = max(1, (bottom - top) + grow_y)
    target_columns = [left, middle_width, width - right]
    target_rows = [top, middle_height, height - bottom]
    canvas = np.zeros((sum(target_rows), sum(target_columns), 4), dtype=np.uint8)
    y_cursor = 0
    for row_index, (row_start, row_end) in enumerate(source_rows):
        x_cursor = 0
        for column_index, (column_start, column_end) in enumerate(source_columns):
            part = frame[row_start:row_end, column_start:column_end]
            if part.size > 0:
                size = (target_columns[column_index], target_rows[row_index])
                if tiled == True and (row_index == 1 or column_index == 1):
                    repeats_y = size[1] // max(1, part.shape[0]) + 1
                    repeats_x = size[0] // max(1, part.shape[1]) + 1
                    part = np.tile(part, (repeats_y, repeats_x, 1))[:size[1], :size[0]]
                elif size[0] > 0 and size[1] > 0:
                    part = cv2.resize(part, size, interpolation=cv2.INTER_LINEAR)
                canvas[y_cursor:y_cursor + part.shape[0], x_cursor:x_cursor + part.shape[1]] = part
            x_cursor = x_cursor + target_columns[column_index]
        y_cursor = y_cursor + target_rows[row_index]
    offset_x = max(0, (canvas.shape[1] - new_width) // 2)
    offset_y = max(0, (canvas.shape[0] - new_height) // 2)
    return np.ascontiguousarray(canvas[offset_y:offset_y + new_height, offset_x:offset_x + new_width])


def _nine_part_stretched(frame, parameters):
    return _nine_part(frame, parameters, False)


def _nine_part_tiled(frame, parameters):
    return _nine_part(frame, parameters, True)


def _perspective_tile(frame, parameters):
    height, width = frame.shape[:2]
    destination = np.array([[parameters["Top_Left_X"] * width, (1.0 - parameters["Top_Left_Y"]) * height],
                            [parameters["Top_Right_X"] * width, (1.0 - parameters["Top_Right_Y"]) * height],
                            [parameters["Bottom_Right_X"] * width, (1.0 - parameters["Bottom_Right_Y"]) * height],
                            [parameters["Bottom_Left_X"] * width, (1.0 - parameters["Bottom_Left_Y"]) * height]], dtype=np.float32)
    source = np.array([[0, 0], [width, 0], [width, height], [0, height]], dtype=np.float32)
    matrix = cv2.getPerspectiveTransform(source, destination)
    return cv2.warpPerspective(frame, matrix, (width, height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)


def _keystone(frame, parameters):
    height, width = frame.shape[:2]
    destination = {}
    for name in ("UL", "UR", "LL", "LR"):
        destination[name] = [float(parameters[name + "_X"]) * width, (1.0 - float(parameters[name + "_Y"])) * height]
    matrix = cv2.getPerspectiveTransform(np.array([[0, 0], [width, 0], [0, height], [width, height]], dtype=np.float32),
                                         np.array([destination["UL"], destination["UR"], destination["LL"], destination["LR"]], dtype=np.float32))
    return cv2.warpPerspective(frame, matrix, (width, height), flags=cv2.INTER_LINEAR)


def _glass_lozenge(frame, parameters):
    height, width = frame.shape[:2]
    start = np.array([parameters["Point_0_X"] * width, (1.0 - parameters["Point_0_Y"]) * height], dtype=np.float32)
    end = np.array([parameters["Point_1_X"] * width, (1.0 - parameters["Point_1_Y"]) * height], dtype=np.float32)
    radius = max(1.0, float(parameters["inputRadius"]))
    grid_y, grid_x = np.mgrid[0:height, 0:width].astype(np.float32)
    segment = end - start
    length_squared = max(1e-6, float((segment * segment).sum()))
    parameter = np.clip(((grid_x - start[0]) * segment[0] + (grid_y - start[1]) * segment[1]) / length_squared, 0.0, 1.0)
    nearest_x = start[0] + parameter * segment[0]
    nearest_y = start[1] + parameter * segment[1]
    delta_x = grid_x - nearest_x
    delta_y = grid_y - nearest_y
    distance = np.sqrt(delta_x * delta_x + delta_y * delta_y)
    factor = np.where(distance < radius, 1.0 - float(parameters["inputRefraction"]) * 0.1 * (1.0 - distance / radius), 1.0)
    return _remap(frame, nearest_x + delta_x * factor, nearest_y + delta_y * factor)


def _droste(frame, parameters):
    height, width = frame.shape[:2]
    center_x = (float(parameters["Point_0_X"]) + float(parameters["Point_1_X"])) / 2.0 * width
    center_y = (1.0 - (float(parameters["Point_0_Y"]) + float(parameters["Point_1_Y"])) / 2.0) * height
    grid_y, grid_x = np.mgrid[0:height, 0:width].astype(np.float32)
    delta_x = grid_x - center_x
    delta_y = grid_y - center_y
    distance = np.sqrt(delta_x * delta_x + delta_y * delta_y) + 1e-6
    angle = np.arctan2(delta_y, delta_x) + math.radians(float(parameters["inputRotation"]))
    period = max(1.0, float(parameters["inputPeriodicity"]))
    folded = np.exp(np.log(distance) % math.log(1.0 + period / 10.0 + 1.0)) * float(parameters["inputZoom"] if float(parameters["inputZoom"]) > 0 else 1.0)
    return _remap(frame, center_x + folded * np.cos(angle), center_y + folded * np.sin(angle))


def _gabor_gradients(frame, parameters):
    gray = cv2.cvtColor(frame[..., :3], cv2.COLOR_RGB2GRAY).astype(np.float32)
    gradient_x = cv2.Sobel(gray, cv2.CV_32F, 1, 0)
    gradient_y = cv2.Sobel(gray, cv2.CV_32F, 0, 1)
    result = frame.copy()
    result[..., 0] = np.clip(128.0 + gradient_x / 4.0, 0, 255).astype(np.uint8)
    result[..., 1] = np.clip(128.0 + gradient_y / 4.0, 0, 255).astype(np.uint8)
    result[..., 2] = 128
    return result


def _spotlight(frame, parameters):
    height, width = frame.shape[:2]
    position_x = float(parameters["Light_Pos_X"]) * width
    position_y = (1.0 - float(parameters["Light_Pos_Y"])) * height
    point_x = float(parameters["Light_Points_X"]) * width
    point_y = (1.0 - float(parameters["Light_Points_Y"])) * height
    grid_y, grid_x = np.mgrid[0:height, 0:width].astype(np.float32)
    radius = max(1.0, math.hypot(point_x - position_x, point_y - position_y) + 1.0)
    distance = np.sqrt((grid_x - point_x) ** 2 + (grid_y - point_y) ** 2)
    concentration = max(0.05, float(parameters["inputConcentration"]))
    intensity = np.clip(1.0 - distance / (radius * 1.5), 0.0, 1.0) ** concentration
    color = np.array(parameters["inputColor"][:3], dtype=np.float32)
    lit = _rgb_float(frame) * color * float(parameters["inputBrightness"]) * 2.0 * intensity[..., None]
    return _store(frame, np.clip(lit, 0.0, 1.0))



def _depth_of_field(frame, parameters):
    height, width = frame.shape[:2]
    first_y = (1.0 - float(parameters["Point_0_Y"])) * height
    second_y = (1.0 - float(parameters["Point_1_Y"])) * height
    top, bottom = min(first_y, second_y), max(first_y, second_y)
    radius = max(0.1, float(parameters["inputRadius"]))
    blurred = cv2.GaussianBlur(frame, (0, 0), radius / 2.0)
    rows = np.arange(height, dtype=np.float32)
    distance = np.maximum(np.maximum(top - rows, rows - bottom), 0.0)
    weight = np.clip(distance / max(1.0, height * 0.25), 0.0, 1.0)[:, None, None]
    mixed = frame.astype(np.float32) * (1.0 - weight) + blurred.astype(np.float32) * weight
    return np.clip(mixed, 0, 255).astype(np.uint8)


def _cmyk_halftone(frame, parameters):
    rgb = _rgb_float(frame)
    black = 1.0 - rgb.max(axis=2, keepdims=True)
    removal = float(parameters["inputUCR"])
    cyan = (1.0 - rgb[..., 0:1] - black * removal)
    magenta = (1.0 - rgb[..., 1:2] - black * removal)
    yellow = (1.0 - rgb[..., 2:3] - black * removal)
    height, width = frame.shape[:2]
    grid_y, grid_x = np.mgrid[0:height, 0:width].astype(np.float32)
    cell = max(2.0, float(parameters["inputWidth"]))
    base = math.radians(float(parameters["inputAngle"]))
    result = np.ones((height, width, 3), dtype=np.float32)
    for channel_ink, ink_index, offset in ((cyan, 0, 15.0), (magenta, 1, 75.0), (yellow, 2, 0.0), (black, None, 45.0)):
        angle = base + math.radians(offset)
        local_x = grid_x * math.cos(angle) + grid_y * math.sin(angle)
        local_y = -grid_x * math.sin(angle) + grid_y * math.cos(angle)
        offset_x = (local_x % cell) - cell / 2.0
        offset_y = (local_y % cell) - cell / 2.0
        distance = np.sqrt(offset_x * offset_x + offset_y * offset_y) / (cell / 2.0)
        dot = (distance < np.sqrt(np.clip(channel_ink[..., 0], 0.0, 1.0))).astype(np.float32)
        if ink_index is None:
            result = result * (1.0 - dot[..., None])
        else:
            result[..., ink_index] = result[..., ink_index] * (1.0 - dot)
    return _store(frame, result)


EFFECTS = {
    "ColorControls": {"title": "Color Controls", "apply": _color_controls,
                      "parameters": {"inputBrightness": 0.0, "inputContrast": 1.0, "inputAngle": 0.0, "inputSaturation": 1.0}},
    "Exposure": {"title": "Exposure", "apply": _exposure, "parameters": {"inputEV": 0.0}},
    "Gamma": {"title": "Gamma", "apply": _gamma, "parameters": {"inputPower": 1.0}},
    "SepiaMonochrome": {"title": "Sepia / Monochrome", "apply": _sepia_monochrome,
                        "parameters": {"Choose_Effect": 0, "inputColor": [0.6, 0.45, 0.3, 1.0], "inputIntensity": 1.0}},
    "MinMaxInvert": {"title": "Min / Max / Invert", "apply": _min_max_invert, "parameters": {"Choose_Effect": 2}},
    "Vibrance": {"title": "Vibrance", "apply": _vibrance, "parameters": {"inputAmount": 0.0}},
    "ColorClamp": {"title": "Color Clamp", "apply": _color_clamp,
                   "parameters": {"Min_R": 0.0, "Max_R": 1.0, "Min_G": 0.0, "Max_G": 1.0, "Min_B": 0.0, "Max_B": 1.0,
                                  "Min_A": 0.0, "Max_A": 1.0}},
    "ColorMatrix": {"title": "Color Matrix", "apply": _color_matrix, "parameters": dict(IDENTITY_MATRIX)},
    "ColorThreshold": {"title": "Color Threshold", "apply": _color_threshold, "parameters": {"inputThreshold": 0.5}},
    "ColorPosterize": {"title": "Color Posterize", "apply": _posterize, "parameters": {"inputLevels": 6.0}},
    "BoxDiscGaussianBlur": {"title": "Box / Disc / Gaussian Blur", "apply": _blur,
                            "parameters": {"Choose_Blur": 2, "inputRadius": 10.0}},
    "MotionBlur": {"title": "Motion Blur", "apply": _motion_blur, "parameters": {"inputRadius": 20.0, "inputAngle": 0.0}},
    "SharpenLuminance": {"title": "Sharpen Luminance", "apply": _sharpen, "parameters": {"inputSharpness": 0.4}},
    "UnsharpMask": {"title": "Unsharp Mask", "apply": _unsharp_mask, "parameters": {"inputRadius": 2.5, "inputIntensity": 0.5}},
    "Pixellation": {"title": "Pixellation", "apply": _pixellate,
                    "parameters": {"Choose_Effect": 0, "_protocolInput_X": 0.5, "_protocolInput_Y": 0.5, "inputScale": 8.0}},
    "Shutter": {"title": "Shutter", "apply": _shutter,
                "parameters": {"Shape": 0, "Left": 0.0, "Right": 1.0, "Bottom": 0.0, "Top": 1.0, "Feather": 0.0}},
    "Window": {"title": "Window", "apply": _window,
               "parameters": {"Origin_X": 0.0, "Origin_Y": 0.0, "Size_W": 1.0, "Size_H": 1.0}},
    "PinchBumpDistortion": {"title": "Pinch / Bump Distortion", "apply": _pinch_bump,
                            "parameters": {"Choose_Effect": 0, "_protocolInput_X": 0.5, "_protocolInput_Y": 0.5,
                                           "inputRadius": 300.0, "inputAngle": 0.0, "inputScale": 0.5}},
    "TwirlVortexDistortion": {"title": "Twirl / Circular Wrap / Vortex", "apply": _twirl_vortex,
                              "parameters": {"Choose_Effect": 0, "_protocolInput_X": 0.5, "_protocolInput_Y": 0.5,
                                             "inputRadius": 300.0, "inputAngle": 90.0}},
    "CircleSplashHoleDistortion": {"title": "Circle Splash / Hole Distortion", "apply": _circle_splash_hole,
                                   "parameters": {"Choose_Effect": 0, "_protocolInput_X": 0.5, "_protocolInput_Y": 0.5,
                                                  "inputRadius": 150.0}},
    "Kaleidoscope": {"title": "Kaleidoscope", "apply": _kaleidoscope,
                     "parameters": {"_protocolInput_X": 0.5, "_protocolInput_Y": 0.5, "inputAngle": 0.0, "inputCount": 6.0}},
    "EdgeWork": {"title": "Edge Work", "apply": _edge_work,
                 "parameters": {"Choose_Effect": 0, "inputIntensity": 1.0, "inputRadius": 3.0}},
    "Dither": {"title": "Dither", "apply": _dither, "parameters": {"inputIntensity": 0.1}},
    "NoiseReduction": {"title": "Noise Reduction", "apply": _noise_reduction,
                       "parameters": {"inputNoiseLevel": 0.02, "inputSharpness": 0.4}},
    "FalseColor": {"title": "False Color", "apply": _false_color, "parameters": {}},
    "ThermalXRay": {"title": "Thermal / X-Ray", "apply": _thermal_xray, "parameters": {"Choose_Effect": 0}},
    "MedianComicEffect": {"title": "Median and Comic Effect", "apply": _median_comic, "parameters": {"Choose_Effect": 0}},
    "DropShadow": {"title": "Drop Shadow", "apply": _drop_shadow,
                   "parameters": {"Distance": 10.0, "Angle": -45.0, "BlurRadius": 5.0, "Alpha": 0.5,
                                  "inputColor": [0.0, 0.0, 0.0, 1.0]}},
    "WhitePoint": {"title": "White Point", "apply": _white_point, "parameters": {"inputColor": [1.0, 1.0, 1.0, 1.0]}},
    "HighlightShadow": {"title": "Highlights and Shadows", "apply": _highlight_shadow,
                        "parameters": {"inputHighlightAmount": 1.0, "inputShadowAmount": 0.0, "inputRadius": 0.0}},
    "TemperatureTint": {"title": "Temperature and Tint", "apply": _temperature_tint,
                        "parameters": {"Source_Temperature": 6500.0, "Source_Tint": 0.0,
                                       "Target_Temperature": 6500.0, "Target_Tint": 0.0}},
    "ToneCurve": {"title": "Tone Curve", "apply": _tone_curve,
                  "parameters": {"Point_0_X": 0.0, "Point_0_Y": 0.0, "Point_1_X": 0.25, "Point_1_Y": 0.25,
                                 "Point_2_X": 0.5, "Point_2_Y": 0.5, "Point_3_X": 0.75, "Point_3_Y": 0.75,
                                 "Point_4_X": 1.0, "Point_4_Y": 1.0}},
    "SpotColor": {"title": "Spot Color", "apply": _spot_color,
                  "parameters": {"inputCenterColor1": [0.0, 0.0, 0.0, 1.0], "inputReplacementColor1": [0.0, 0.0, 0.0, 1.0],
                                 "inputCloseness1": 0.0, "inputContrast1": 1.0,
                                 "inputCenterColor2": [0.0, 0.0, 0.0, 1.0], "inputReplacementColor2": [0.0, 0.0, 0.0, 1.0],
                                 "inputCloseness2": 0.0, "inputContrast2": 1.0,
                                 "inputCenterColor3": [0.0, 0.0, 0.0, 1.0], "inputReplacementColor3": [0.0, 0.0, 0.0, 1.0],
                                 "inputCloseness3": 0.0, "inputContrast3": 1.0}},
    "LinearKey": {"title": "Linear Key", "apply": _linear_key,
                  "parameters": {"inputKeyColor": 0, "inputCutoff": 1.0, "inputContrast": 2.0}},
    "BokehBlur": {"title": "Bokeh Blur", "apply": _bokeh_blur,
                  "parameters": {"inputRadius": 10.0, "inputRingAmount": 0.0, "inputRingSize": 0.1, "inputSoftness": 1.0}},
    "ZoomBlur": {"title": "Zoom Blur", "apply": _zoom_blur,
                 "parameters": {"_protocolInput_X": 0.5, "_protocolInput_Y": 0.5, "inputAmount": 20.0}},
    "MorphologyGradient": {"title": "Morphology Gradient", "apply": _morphology_gradient, "parameters": {"inputRadius": 2.0}},
    "MorphologyMinMax": {"title": "Morphology Min / Max", "apply": _morphology_min_max,
                         "parameters": {"Choose_Effect": 0, "inputWidth": 3.0, "inputHeight": 3.0}},
    "Screen": {"title": "Screen", "apply": _screen,
               "parameters": {"Choose_Effect": 0, "_protocolInput_X": 0.5, "_protocolInput_Y": 0.5, "inputAngle": 0.0,
                              "inputWidth": 6.0, "inputSharpness": 0.7}},
    "BloomGloom": {"title": "Bloom and Gloom", "apply": _bloom_gloom,
                   "parameters": {"Choose_Effect": 0, "inputRadius": 10.0, "inputIntensity": 0.5}},
    "PhotoEffects": {"title": "Photo Effects", "apply": _photo_effects, "parameters": {"Choose_Effect": 0}},
    "CrystallizePointillize": {"title": "Crystallize and Pointillize", "apply": _crystallize_pointillize,
                               "parameters": {"Choose_Effect": 0, "_protocolInput_X": 0.5, "_protocolInput_Y": 0.5,
                                              "inputRadius": 20.0}},
    "LineOverlay": {"title": "Line Overlay", "apply": _line_overlay,
                    "parameters": {"inputContrast": 1.0, "inputEdgeIntensity": 0.5, "inputThreshold": 0.1,
                                   "inputNRNoiseLevel": 0.0, "inputNRSharpness": 0.0}},
    "LightTunnel": {"title": "Light Tunnel", "apply": _light_tunnel,
                    "parameters": {"Center_X": 0.5, "Center_Y": 0.5, "inputRadius": 100.0, "inputRotation": 0.0}},
    "OpTile": {"title": "Op Tile", "apply": _op_tile,
               "parameters": {"_protocolInput_X": 0.5, "_protocolInput_Y": 0.5, "inputAngle": 0.0, "inputScale": 1.0,
                              "inputWidth": 0.0}},
    "QuadTiles": {"title": "Quad Tiles", "apply": _quad_tiles,
                  "parameters": {"Choose_Effect": 0, "_protocolInput_X": 0.5, "_protocolInput_Y": 0.5, "inputAngle": 0.0,
                                 "inputAcuteAngle": 90.0, "inputWidth": 50.0}},
    "ReflectedTiles": {"title": "Reflected Tiles", "apply": _reflected_tiles,
                       "parameters": {"Choose_Effect": 0, "_protocolInput_X": 0.5, "_protocolInput_Y": 0.5,
                                      "inputAngle": 0.0, "inputWidth": 50.0}},
    "RotatedTiles": {"title": "Rotated Tiles", "apply": _rotated_tiles,
                     "parameters": {"Choose_Effect": 0, "_protocolInput_X": 0.5, "_protocolInput_Y": 0.5,
                                    "inputAngle": 0.0, "inputWidth": 50.0}},
    "NinePartStretched": {"title": "Nine-Part Stretched", "apply": _nine_part_stretched,
                          "parameters": {"LL_X": 0.25, "LL_Y": 0.25, "UR_X": 0.75, "UR_Y": 0.75, "Grow_X": 0.0, "Grow_Y": 0.0}},
    "NinePartTiled": {"title": "Nine-Part Tiled", "apply": _nine_part_tiled,
                      "parameters": {"LL_X": 0.25, "LL_Y": 0.25, "UR_X": 0.75, "UR_Y": 0.75, "Grow_X": 0.0, "Grow_Y": 0.0,
                                     "inputFlipYTiles": 0}},
    "PerspectiveTile": {"title": "Perspective Tile", "apply": _perspective_tile,
                        "parameters": {"Bottom_Left_X": 0.0, "Bottom_Left_Y": 0.0, "Bottom_Right_X": 1.0, "Bottom_Right_Y": 0.0,
                                       "Top_Left_X": 0.0, "Top_Left_Y": 1.0, "Top_Right_X": 1.0, "Top_Right_Y": 1.0}},
    "KeystoneCorrection": {"title": "Keystone Correction", "apply": _keystone,
                           "parameters": {"Choose_Effect": 0, "UL_X": 0.0, "UL_Y": 1.0, "UR_X": 1.0, "UR_Y": 1.0,
                                          "LL_X": 0.0, "LL_Y": 0.0, "LR_X": 1.0, "LR_Y": 0.0, "inputFocalLength": 28.0}},
    "GlassLozenge": {"title": "Glass Lozenge", "apply": _glass_lozenge,
                     "parameters": {"Point_0_X": 0.3, "Point_0_Y": 0.5, "Point_1_X": 0.7, "Point_1_Y": 0.5,
                                    "inputRadius": 100.0, "inputRefraction": 1.7}},
    "Droste": {"title": "Droste", "apply": _droste,
               "parameters": {"Point_0_X": 0.25, "Point_0_Y": 0.25, "Point_1_X": 0.75, "Point_1_Y": 0.75,
                              "inputPeriodicity": 1.0, "inputStrands": 1.0, "inputZoom": 1.0, "inputRotation": 0.0}},
    "GaborGradients": {"title": "Gabor Gradients", "apply": _gabor_gradients, "parameters": {}},
    "Spotlight": {"title": "Spotlight", "apply": _spotlight,
                  "parameters": {"inputColor": [1.0, 1.0, 1.0, 1.0], "inputBrightness": 3.0, "inputConcentration": 0.1,
                                 "Light_Pos_X": 0.5, "Light_Pos_Y": 0.5, "Light_Pos_Z": 0.5,
                                 "Light_Points_X": 0.5, "Light_Points_Y": 0.5, "Light_Points_Z": 0.0}},
    "DepthOfField": {"title": "Depth of Field", "apply": _depth_of_field,
                     "parameters": {"Point_0_X": 0.0, "Point_0_Y": 0.3, "Point_1_X": 1.0, "Point_1_Y": 0.7,
                                    "inputRadius": 6.0, "inputSaturation": 1.5, "inputUnsharpMaskIntensity": 0.5,
                                    "inputUnsharpMaskRadius": 2.5}},
    "CMYKHalftone": {"title": "CMYK Halftone", "apply": _cmyk_halftone,
                     "parameters": {"_protocolInput_X": 0.5, "_protocolInput_Y": 0.5, "inputAngle": 0.0, "inputWidth": 6.0,
                                    "inputSharpness": 0.7, "inputGCR": 1.0, "inputUCR": 0.5}},
}


def new_effect(name: str) -> dict:
    if name not in EFFECTS:
        raise ValueError("effetto video non disponibile: " + name)
    return {"name": name, "enabled": True, "parameters": {key: (list(value) if isinstance(value, list) else value)
                                                          for key, value in EFFECTS[name]["parameters"].items()}}


def set_parameter(effect: dict, key: str, value) -> None:
    if key not in EFFECTS[effect["name"]]["parameters"]:
        raise ValueError("parametro sconosciuto: " + key)
    default = EFFECTS[effect["name"]]["parameters"][key]
    if isinstance(default, list):
        effect["parameters"][key] = [float(item) for item in value]
    elif isinstance(default, int):
        effect["parameters"][key] = int(value)
    else:
        effect["parameters"][key] = float(value)


def apply_effects(frame: np.ndarray, effects: list) -> np.ndarray:
    """Applica in ordine gli effetti abilitati a un frame RGBA uint8; effetti sconosciuti vengono ignorati."""
    for effect in effects:
        if effect.get("enabled", True) == False or effect.get("name") not in EFFECTS:
            continue
        parameters = dict(EFFECTS[effect["name"]]["parameters"])
        parameters.update(effect.get("parameters", {}))
        frame = EFFECTS[effect["name"]]["apply"](np.ascontiguousarray(frame), parameters)
    return frame
