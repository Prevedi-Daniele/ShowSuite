"""Curve di fade condivise da Fade cue, Light cue e Network cue (fade 1D/2D).

Le formule di S-curve e parametrica sono approssimazioni: il manuale non le specifica (SPEC-audio-video-light §D.2)."""
from __future__ import annotations

import math

CURVE_TYPES = ("s_curve", "linear", "custom", "parametric")


def linear(position: float) -> float:
    return position


def s_curve(position: float) -> float:
    """Ease-in/ease-out (smootherstep)."""
    return position * position * position * (position * (position * 6.0 - 15.0) + 10.0)


def parametric(position: float, intensity: float) -> float:
    """intensity 0 = lineare; 1 = equal power (seno quarto d'onda); valori intermedi per miscela."""
    equal_power = math.sin(position * math.pi / 2.0)
    return (1.0 - intensity) * position + intensity * equal_power


def custom(position: float, points: list) -> float:
    """Interpolazione lineare tra punti (x, y) ordinati con x in 0..1."""
    if len(points) == 0:
        return position
    ordered = sorted(points, key=lambda point: point[0])
    if position <= ordered[0][0]:
        return ordered[0][1]
    for index in range(1, len(ordered)):
        left = ordered[index - 1]
        right = ordered[index]
        if position <= right[0]:
            span = right[0] - left[0]
            if span <= 0:
                return right[1]
            return left[1] + (right[1] - left[1]) * (position - left[0]) / span
    return ordered[-1][1]


def default_curve() -> dict:
    return {"type": "s_curve", "intensity": 0.5, "rising": [[0.0, 0.0], [1.0, 1.0]], "falling": [[0.0, 0.0], [1.0, 1.0]]}


def evaluate(curve: dict | None, position: float, rising: bool = True) -> float:
    """Valore 0..1 della curva alla posizione 0..1. Rising/falling scelgono il ramo per le curve custom."""
    if position <= 0.0:
        return 0.0
    if position >= 1.0:
        return 1.0
    if curve is None:
        return s_curve(position)
    kind = curve.get("type", "s_curve")
    if kind == "linear":
        return linear(position)
    if kind == "parametric":
        return parametric(position, float(curve.get("intensity", 0.5)))
    if kind == "custom":
        branch = "rising" if rising == True else "falling"
        return custom(position, curve.get(branch, [[0.0, 0.0], [1.0, 1.0]]))
    return s_curve(position)


def interpolate(start: float, end: float, position: float, curve: dict | None) -> float:
    shaped = evaluate(curve, position, end >= start)
    return start + (end - start) * shaped


def slerp(first: list, second: list, position: float) -> list:
    """Interpolazione sferica tra quaternioni (usata per la rotazione 3D dei Fade video)."""
    dot = sum(a * b for a, b in zip(first, second))
    other = list(second)
    if dot < 0.0:
        other = [-value for value in other]
        dot = -dot
    if dot > 0.9995:
        mixed = [a + position * (b - a) for a, b in zip(first, other)]
    else:
        theta = math.acos(dot)
        sin_theta = math.sin(theta)
        weight_first = math.sin((1.0 - position) * theta) / sin_theta
        weight_second = math.sin(position * theta) / sin_theta
        mixed = [weight_first * a + weight_second * b for a, b in zip(first, other)]
    length = math.sqrt(sum(value * value for value in mixed))
    if length == 0.0:
        return list(first)
    return [value / length for value in mixed]


def _catmull_rom_points(points: list, samples_per_span: int = 16) -> list:
    if len(points) < 3:
        return [list(point) for point in points]
    dense = []
    for index in range(len(points) - 1):
        before = points[max(0, index - 1)]
        start = points[index]
        end = points[index + 1]
        after = points[min(len(points) - 1, index + 2)]
        for step in range(samples_per_span):
            amount = step / samples_per_span
            squared = amount * amount
            cubed = squared * amount
            dense.append([0.5 * ((2.0 * start[axis]) + (end[axis] - before[axis]) * amount
                                 + (2.0 * before[axis] - 5.0 * start[axis] + 4.0 * end[axis] - after[axis]) * squared
                                 + (3.0 * start[axis] - before[axis] - 3.0 * end[axis] + after[axis]) * cubed)
                          for axis in range(2)])
    dense.append(list(points[-1]))
    return dense


def path_position(points: list, fraction: float, smooth: bool = False) -> list:
    """Punto lungo un percorso 2D a velocità costante (lunghezza d'arco); smooth = curva Catmull-Rom."""
    if len(points) == 0:
        return [0.0, 0.0]
    if len(points) == 1:
        return [float(points[0][0]), float(points[0][1])]
    line = _catmull_rom_points(points) if smooth == True else [list(point) for point in points]
    lengths = []
    total = 0.0
    for index in range(len(line) - 1):
        total = total + math.hypot(line[index + 1][0] - line[index][0], line[index + 1][1] - line[index][1])
        lengths.append(total)
    if total <= 0.0:
        return [float(line[0][0]), float(line[0][1])]
    wanted = max(0.0, min(1.0, fraction)) * total
    previous_total = 0.0
    for index, reached in enumerate(lengths):
        if wanted <= reached or index == len(lengths) - 1:
            span = reached - previous_total
            amount = 0.0 if span <= 0.0 else (wanted - previous_total) / span
            amount = max(0.0, min(1.0, amount))
            return [line[index][axis] + (line[index + 1][axis] - line[index][axis]) * amount for axis in range(2)]
        previous_total = reached
    return [float(line[-1][0]), float(line[-1][1])]
