import numpy as np

from showsuite.cue import warp


def make_image():
    image = np.zeros((40, 80, 4), dtype=np.uint8)
    image[..., :3] = 200
    image[..., 3] = 255
    return image


def test_grid_shape():
    assert warp.grid_shape("linear", [2, 3]) == (3, 4)
    assert warp.grid_shape("bezier", [2, 3]) == (7, 10)


def test_default_points():
    points = warp.default_points("linear", [1, 1], 80, 40)
    assert points == [[0, 0], [80, 0], [0, 40], [80, 40]]


def test_new_warp_clamps_splits():
    result = warp.new_warp("linear", [100, 0], 80, 40)
    assert result["splits"] == [32, 1]


def test_change_splits_and_type():
    result = warp.new_warp("linear", [1, 1], 80, 40)
    assert warp.change_splits(result, [2, 2], 80, 40)["splits"] == [2, 2]
    assert warp.change_type(result, "bezier", 80, 40)["type"] == "bezier"
    assert len(warp.change_type(result, "bezier", 80, 40)["points"]) == 16


def test_is_valid():
    assert warp.is_valid(warp.new_warp("bezier", [2, 1], 80, 40)) == True
    assert warp.is_valid({"type": "linear", "splits": [1, 1], "points": []}) == False
    assert warp.is_valid({"type": "x"}) == False


def test_bernstein_sums_to_one():
    assert abs(float(warp._bernstein(0.3).sum()) - 1.0) < 1e-6


def test_bezier_mesh_identity_corners():
    config = warp.new_warp("bezier", [1, 1], 80, 40)
    points = np.array(config["points"], dtype=np.float32).reshape(4, 4, 2)
    mesh = warp.bezier_mesh(points, [1, 1])
    assert np.allclose(mesh[0, 0], [0, 0]) and np.allclose(mesh[-1, -1], [80, 40])


def test_source_grid():
    grid = warp._source_grid(2, 3, 80, 40)
    assert grid[1, 2].tolist() == [80, 40]


def test_identity_keeps_image():
    image = make_image()
    for warp_type in warp.WARP_TYPES:
        result = warp.render_warp(image, warp.new_warp(warp_type, [2, 2], 80, 40))
        assert result[20, 40, 0] == 200


def test_linear_moves_corner():
    image = make_image()
    config = warp.new_warp("linear", [1, 1], 80, 40)
    config["points"][3] = [40, 20]
    result = warp.render_warp(image, config)
    assert result[35, 70, 3] == 0 and result[5, 5, 3] == 255


def test_perspective_shrinks():
    image = make_image()
    config = warp.new_warp("perspective", [1, 1], 80, 40)
    config["points"][1] = [40, 10]
    config["points"][3] = [40, 30]
    result = warp.render_warp(image, config)
    assert result[20, 70, 3] == 0 and result[20, 20, 3] == 255


def test_invalid_returns_same():
    image = make_image()
    assert warp.render_warp(image, {"type": "x"}) is image


def test_render_paste_and_triangle():
    image = make_image()
    output = np.zeros_like(image)
    warp._render_triangle(image, output, np.array([[0, 0], [80, 0], [0, 40]]), np.array([[0, 0], [80, 0], [0, 40]]))
    assert output[5, 5, 3] == 255 and output[38, 78, 3] == 0
