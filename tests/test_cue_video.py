import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from showsuite.cue.engine import ManualClock, Runtime
from showsuite.cue.model import TYPE_FADE, TYPE_TEXT, TYPE_VIDEO, Workspace
from showsuite.cue.video import MemorySink, VideoCompositor, euler_to_quaternion, quaternion_to_matrix


def setup(tmp_path, color=(255, 0, 0), size=(100, 200)):
    path = str(tmp_path / "img.png")
    image = np.zeros((size[0], size[1], 3), dtype=np.uint8)
    image[:] = (color[2], color[1], color[0])
    cv2.imwrite(path, image)
    workspace = Workspace("V")
    workspace.patches["video_stage"] = [{"name": "Main", "width": 400, "height": 200, "regions": [
        {"name": "Sinistra", "bounds": [0, 0, 200, 200]}, {"name": "Destra", "bounds": [200, 0, 200, 200],
                                                           "edge_blend": {"left": 50, "gamma": 1.0}}]}]
    workspace.patches["video_route"] = [{"name": "Proiettore1", "stage": 1, "region": "Sinistra"},
                                        {"name": "Proiettore2", "stage": 1, "region": "Destra"}]
    runtime = Runtime(workspace, ManualClock())
    sink = MemorySink()
    compositor = VideoCompositor(runtime, sink)
    compositor.install()
    cue = workspace.new_cue(TYPE_VIDEO)
    cue.params["file_target"] = path
    return workspace, runtime, compositor, sink, cue


def test_fill_stage_con_aspect_e_regioni(tmp_path):
    workspace, runtime, compositor, sink, cue = setup(tmp_path)
    runtime.start_cue(cue)
    frames = compositor.render_routes()
    left = frames["Proiettore1"]
    assert left.shape == (200, 200, 4)
    # immagine 200x100 -> fit in stage 400x200 => 400x200 scalata 2x: piena. Rosso ovunque
    assert tuple(left[100, 100, :3]) == (255, 0, 0)
    right = frames["Proiettore2"]
    assert right[100, 5, 0] < 40 and right[100, 150, 0] == 255
    assert "Proiettore2" in sink.frames


def test_traslazione_scala_opacita_e_layer(tmp_path):
    workspace, runtime, compositor, sink, cue = setup(tmp_path)
    cue.params.update({"fill_stage": False, "scale": [0.5, 0.5], "translation": [100.0, 0.0], "opacity": 0.5})
    runtime.start_cue(cue)
    stage = compositor.render_stage()
    assert stage[100, 100, 0] == 0
    assert 120 <= stage[100, 300, 0] <= 135
    top = workspace.new_cue(TYPE_VIDEO)
    top.params.update(cue.params)
    top.params.update({"layer": 5, "opacity": 1.0, "translation": [100.0, 0.0]})
    runtime.start_cue(top)
    stage = compositor.render_stage()
    assert stage[100, 300, 0] == 255


def test_rotazione_z_e_quaternione():
    quaternion = euler_to_quaternion(0, 0, 90)
    matrix = quaternion_to_matrix(quaternion)
    assert matrix @ np.array([1, 0, 0]) == pytest.approx([0, 1, 0], abs=1e-6)


def test_fade_opacita_dal_fade_cue(tmp_path):
    workspace, runtime, compositor, sink, cue = setup(tmp_path)
    fade = workspace.new_cue(TYPE_FADE)
    fade.target_id = cue.unique_id
    fade.params.update({"do_opacity": True, "opacity": 0.0, "curve": {"type": "linear", "intensity": 0.5, "rising": [], "falling": []}})
    fade.duration = 2.0
    runtime.start_cue(cue)
    runtime.start_cue(fade)
    runtime.advance(1.0)
    assert 100 <= compositor.render_stage()[100, 100, 0] <= 155
    runtime.advance(1.5)
    assert compositor.render_stage()[100, 100, 0] == 0


def test_maschera_e_testo(tmp_path):
    workspace, runtime, compositor, sink, cue = setup(tmp_path)
    workspace.patches["video_stage"][0]["regions"][0]["mask"] = np.zeros((10, 10), dtype=np.uint8)
    runtime.start_cue(cue)
    assert compositor.render_routes()["Proiettore1"][100, 100, 0] == 0
    text = workspace.new_cue(TYPE_TEXT)
    text.params["text"] = "CIAO"
    runtime.start_cue(text)
    stage = compositor.render_stage()
    assert stage[..., 1].max() > 0


def test_warp_prospettico_della_regione(tmp_path):
    workspace, runtime, compositor, sink, cue = setup(tmp_path)
    workspace.patches["video_stage"][0]["regions"][0]["warp"] = {"corners": [[50, 0], [150, 0], [200, 200], [0, 200]]}
    runtime.start_cue(cue)
    frame = compositor.render_routes()["Proiettore1"]
    assert frame[5, 10, 0] == 0 and frame[190, 10, 0] == 255


def test_stile_fill_copre_lo_stage_mentre_fit_no(tmp_path):
    workspace, runtime, compositor, sink, cue = setup(tmp_path, size=(200, 100))
    cue.params["fill_style"] = "fit"
    runtime.start_cue(cue)
    fitted = compositor.render_stage(1)
    assert fitted[100, 20, 0] == 0
    cue.params["fill_style"] = "fill"
    covered = compositor.render_stage(1)
    assert tuple(covered[100, 20, :3]) == (255, 0, 0)


def test_maschera_di_stage_e_keep_rendering(tmp_path):
    workspace, runtime, compositor, sink, cue = setup(tmp_path)
    stage = workspace.patches["video_stage"][0]
    # senza cue in riproduzione lo stage è trasparente
    assert compositor.render_stage(1)[100, 100, 3] == 0
    mask = np.zeros((200, 400), dtype=np.uint8)
    mask[:, 200:] = 255
    stage["mask"] = mask
    runtime.start_cue(cue)
    shown = compositor.render_stage(1)
    assert shown[100, 100, 0] == 0 and shown[100, 300, 0] == 255
    runtime.stop_cue(cue)
    runtime.update()
    stage["mask"] = None
    assert compositor.render_stage(1)[100, 100, 3] == 0
    stage["keep_rendering"] = True
    assert compositor.render_stage(1)[100, 100, 3] == 255
    runtime.panic_all()
    assert compositor.render_stage(1)[100, 100, 3] == 0


def test_testo_allineamento_larghezza_fissa_sfondo_e_interlinea():
    from showsuite.cue.video import render_text
    workspace = Workspace("T")
    cue = workspace.new_cue(TYPE_TEXT)
    cue.params["text"] = "Ciao"
    cue.params["format"]["font_size"] = 40.0
    cue.params["fixed_width"] = 400
    cue.params["format"]["background_color"] = [0.0, 0.0, 1.0, 1.0]
    images = {}
    for alignment in ("left", "center", "right"):
        cue.params["format"]["alignment"] = alignment
        images[alignment] = render_text(cue)
        assert images[alignment].shape[1] == 400
        assert tuple(images[alignment][0, 399]) == (0, 0, 255, 255)

    def first_white_column(image):
        return int(np.argmax((image[..., 0] > 200).any(axis=0)))
    assert first_white_column(images["left"]) < first_white_column(images["center"]) < first_white_column(images["right"])
    cue.params["text"] = "uno due tre quattro cinque sei sette otto nove dieci"
    wrapped = render_text(cue)
    cue.params["fixed_width"] = 0
    single = render_text(cue)
    assert wrapped.shape[0] > single.shape[0] and single.shape[1] > 400
    cue.params["format"]["line_spacing"] = 2.0
    cue.params["text"] = "a\nb"
    spaced = render_text(cue)
    cue.params["format"]["line_spacing"] = 1.0
    assert spaced.shape[0] > render_text(cue).shape[0]


def test_video_metrics_fps_target_e_colore():
    from showsuite.ui.cue_status import VideoMetricsTab, metric_color
    assert metric_color(60.0, 60.0) == "" and metric_color(50.0, 60.0) == "#ff9f0a" and metric_color(40.0, 60.0) == "#ff3b30"
    workspace = Workspace()
    runtime = Runtime(workspace, ManualClock())
    compositor = VideoCompositor(runtime, MemorySink())
    compositor.record_metrics(1, 0.0, 0.010)
    compositor.record_metrics(1, 0.016, 0.026)
    entry = compositor.metrics[1]
    assert entry["render_ms"] == pytest.approx(10.0) and entry["fps"] == pytest.approx(1.0 / 0.016)
    compositor.render_stage(1)
    assert compositor.metrics[1]["render_ms"] >= 0.0
    tab = VideoMetricsTab(lambda: compositor.metrics)
    tab.refresh()
    assert tab.table.rowCount() == 1 and tab.table.item(0, 0).text() == "Stage 1"
