"""Warping a griglia di una regione video: perspective, linear, bezier (capitolo Warping Tab del manuale QLab 5).

region["warp"] = {"type": "perspective" | "linear" | "bezier", "splits": [colonne, righe], "points": [[x, y], ...]}
I punti sono in pixel di destinazione (coordinate della regione), in ordine di riga.
Perspective e linear: (colonne + 1) * (righe + 1) punti. Bezier: (3 * colonne + 1) * (3 * righe + 1) punti.
Approssimazioni dichiarate: la superficie Bezier viene tassellata e resa come mesh lineare di triangoli (non e' una
resa per-pixel esatta); nessun punto "collegato" tra regioni.
"""
from __future__ import annotations

import cv2
import numpy as np

WARP_TYPES = ("perspective", "linear", "bezier")
MAXIMUM_SPLITS = 32
BEZIER_SUBDIVISIONS = 8


def grid_shape(warp_type: str, splits: list[int]) -> tuple[int, int]:
    """Numero di (colonne, righe) di punti di controllo."""
    columns, rows = int(splits[0]), int(splits[1])
    if warp_type == "bezier":
        return 3 * columns + 1, 3 * rows + 1
    return columns + 1, rows + 1


def default_points(warp_type: str, splits: list[int], width: int, height: int) -> list[list[float]]:
    """Griglia regolare che coincide con la regione (reset "Size of Route"/identita')."""
    point_columns, point_rows = grid_shape(warp_type, splits)
    points = []
    for row in range(point_rows):
        for column in range(point_columns):
            points.append([width * column / (point_columns - 1), height * row / (point_rows - 1)])
    return points


def new_warp(warp_type: str, splits: list[int], width: int, height: int) -> dict:
    splits = [max(1, min(MAXIMUM_SPLITS, int(splits[0]))), max(1, min(MAXIMUM_SPLITS, int(splits[1])))]
    return {"type": warp_type, "splits": splits, "points": default_points(warp_type, splits, width, height)}


def change_splits(warp: dict, new_splits: list[int], width: int, height: int) -> dict:
    """Cambia le suddivisioni: la griglia viene ricreata ad identita' (i punti spostati vanno persi)."""
    return new_warp(str(warp.get("type", "perspective")), new_splits, width, height)


def change_type(warp: dict, new_type: str, width: int, height: int) -> dict:
    return new_warp(new_type, list(warp.get("splits", [1, 1])), width, height)


def is_valid(warp: dict) -> bool:
    if not isinstance(warp, dict) or warp.get("type") not in WARP_TYPES:
        return False
    splits = warp.get("splits", [])
    if len(splits) != 2 or min(splits) < 1 or max(splits) > MAXIMUM_SPLITS:
        return False
    point_columns, point_rows = grid_shape(warp["type"], splits)
    return len(warp.get("points", [])) == point_columns * point_rows


def _bernstein(parameter: float) -> np.ndarray:
    inverse = 1.0 - parameter
    return np.array([inverse ** 3, 3 * inverse ** 2 * parameter, 3 * inverse * parameter ** 2, parameter ** 3])


def bezier_mesh(points: np.ndarray, splits: list[int]) -> np.ndarray:
    """Tassella la superficie Bezier. points: (righe_punti, colonne_punti, 2). Ritorna (righe_mesh, colonne_mesh, 2)."""
    columns, rows = int(splits[0]), int(splits[1])
    steps = BEZIER_SUBDIVISIONS
    mesh = np.zeros((rows * steps + 1, columns * steps + 1, 2), dtype=np.float32)
    for patch_row in range(rows):
        for patch_column in range(columns):
            patch = points[patch_row * 3:patch_row * 3 + 4, patch_column * 3:patch_column * 3 + 4]
            for step_row in range(steps + 1):
                weights_row = _bernstein(step_row / steps)
                for step_column in range(steps + 1):
                    weights_column = _bernstein(step_column / steps)
                    value = np.einsum("i,j,ijk->k", weights_row, weights_column, patch)
                    mesh[patch_row * steps + step_row, patch_column * steps + step_column] = value
    return mesh


def _source_grid(rows: int, columns: int, width: int, height: int) -> np.ndarray:
    grid = np.zeros((rows, columns, 2), dtype=np.float32)
    for row in range(rows):
        for column in range(columns):
            grid[row, column] = [width * column / (columns - 1), height * row / (rows - 1)]
    return grid


def _paste(output: np.ndarray, warped: np.ndarray, polygon: np.ndarray) -> None:
    mask = np.zeros(output.shape[:2], dtype=np.uint8)
    cv2.fillConvexPoly(mask, np.round(polygon).astype(np.int32), 255)
    output[mask > 0] = warped[mask > 0]


def _render_triangle(image: np.ndarray, output: np.ndarray, source: np.ndarray, destination: np.ndarray) -> None:
    matrix = cv2.getAffineTransform(source.astype(np.float32), destination.astype(np.float32))
    warped = cv2.warpAffine(image, matrix, (output.shape[1], output.shape[0]), flags=cv2.INTER_LINEAR)
    _paste(output, warped, destination)


def render_warp(image: np.ndarray, warp: dict) -> np.ndarray:
    """Applica il warp all'immagine (stessa dimensione in uscita). Warp non valido: immagine invariata."""
    if is_valid(warp) == False:
        return image
    height, width = image.shape[:2]
    splits = [int(warp["splits"][0]), int(warp["splits"][1])]
    point_columns, point_rows = grid_shape(warp["type"], splits)
    destination = np.array(warp["points"], dtype=np.float32).reshape(point_rows, point_columns, 2)
    output = np.zeros_like(image)
    if warp["type"] == "bezier":
        destination = bezier_mesh(destination, splits)
    mesh_rows, mesh_columns = destination.shape[0], destination.shape[1]
    source = _source_grid(mesh_rows, mesh_columns, width, height)
    for row in range(mesh_rows - 1):
        for column in range(mesh_columns - 1):
            source_quad = np.array([source[row, column], source[row, column + 1],
                                    source[row + 1, column + 1], source[row + 1, column]], dtype=np.float32)
            destination_quad = np.array([destination[row, column], destination[row, column + 1],
                                         destination[row + 1, column + 1], destination[row + 1, column]], dtype=np.float32)
            if warp["type"] == "perspective":
                matrix = cv2.getPerspectiveTransform(source_quad, destination_quad)
                warped = cv2.warpPerspective(image, matrix, (width, height), flags=cv2.INTER_LINEAR)
                _paste(output, warped, destination_quad)
            else:
                _render_triangle(image, output, source_quad[[0, 1, 2]], destination_quad[[0, 1, 2]])
                _render_triangle(image, output, source_quad[[0, 2, 3]], destination_quad[[0, 2, 3]])
    return output
