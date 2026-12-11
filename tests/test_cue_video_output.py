import os

import numpy as np
import pytest

from showsuite.cue.video import VideoCompositor

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def frame(width, height, color=(255, 0, 0, 255)):
    image = np.zeros((height, width, 4), dtype=np.uint8)
    image[:, :] = color
    return image


def test_rotazione_e_retroproiezione():
    image = np.zeros((2, 4, 4), dtype=np.uint8)
    image[0, 0] = (255, 0, 0, 255)
    rotated = VideoCompositor.apply_route_output(image, {"rotation": 90})
    assert rotated.shape[:2] == (4, 2) and tuple(rotated[0, 1]) == (255, 0, 0, 255)
    assert VideoCompositor.apply_route_output(image, {"rotation": 180}).shape[:2] == (2, 4)
    mirrored = VideoCompositor.apply_route_output(image, {"rear": True})
    assert tuple(mirrored[0, 3]) == (255, 0, 0, 255) and tuple(mirrored[0, 0]) == (0, 0, 0, 0)


def test_scaling_fit_fill_stretch_center_alla_dimensione_della_route():
    source = frame(200, 100)
    fit = VideoCompositor.apply_route_output(source, {"width": 100, "height": 100, "scaling_mode": 1})
    assert fit.shape[:2] == (100, 100) and tuple(fit[50, 50]) == (255, 0, 0, 255) and tuple(fit[2, 50]) == (0, 0, 0, 255)
    fill = VideoCompositor.apply_route_output(source, {"width": 100, "height": 100, "scaling_mode": 3})
    assert tuple(fill[2, 50]) == (255, 0, 0, 255) and tuple(fill[50, 2]) == (255, 0, 0, 255)
    stretch = VideoCompositor.apply_route_output(source, {"width": 50, "height": 80, "scaling_mode": 2})
    assert stretch.shape[:2] == (80, 50) and tuple(stretch[40, 25]) == (255, 0, 0, 255)
    center = VideoCompositor.apply_route_output(source, {"width": 300, "height": 200, "scaling_mode": 0})
    assert center.shape[:2] == (200, 300) and tuple(center[100, 150]) == (255, 0, 0, 255) and tuple(center[5, 5]) == (0, 0, 0, 255)
    cropped = VideoCompositor.apply_route_output(source, {"width": 100, "height": 50, "scaling_mode": 0})
    assert cropped.shape[:2] == (50, 100) and tuple(cropped[25, 50]) == (255, 0, 0, 255)


def test_senza_dimensione_il_frame_resta_com_e():
    source = frame(64, 48)
    assert VideoCompositor.apply_route_output(source, {}).shape == source.shape


def test_numero_monitor_dalla_route():
    from showsuite.ui.cue_video_output import screen_number
    assert screen_number({"output": "screen:2"}) == 2 and screen_number({"output": "Screen"}) == 1
    assert screen_number({"output": "ndi"}) is None and screen_number({"output": "screen:x"}) is None
    assert screen_number({}) is None


def test_finestre_a_schermo_intero_mostrano_il_frame_e_segnalano_monitor_mancante():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from showsuite.ui.cue_video_output import ScreenOutputs
    QApplication.instance() or QApplication([])
    outputs = ScreenOutputs()
    routes = [{"name": "Fronte", "output": "screen:1"}, {"name": "Retro", "output": "screen:9"}, {"name": "Rete", "output": "ndi"}]
    outputs.update(routes, {"Fronte": frame(32, 18, (0, 255, 0, 255)), "Retro": frame(8, 8)})
    assert list(outputs.windows) == ["Fronte"]
    image = outputs.windows["Fronte"].image
    assert image.width() == 32 and image.pixelColor(5, 5).green() == 255
    assert any("monitor 9" in text for text in outputs.errors)
    outputs.update([{"name": "Retro", "output": ""}], {})
    assert outputs.windows == {}
    outputs.close_all()


def test_route_con_rotazione_e_scala_nel_rendering_completo():
    from showsuite.cue.engine import ManualClock, Runtime
    from showsuite.cue.model import Workspace
    workspace = Workspace("V")
    workspace.patches["video_stage"] = [{"name": "S", "width": 64, "height": 32, "regions": []}]
    workspace.patches["video_route"] = [{"name": "R", "stage": 1, "region": "", "output": "", "rotation": 90}]
    compositor = VideoCompositor(Runtime(workspace, ManualClock()))
    result = compositor.render_routes()
    assert result["R"].shape[:2] == (64, 32) and compositor.last_route_frames["R"].shape[:2] == (64, 32)
