from io import BytesIO

import httpx
import pytest
from conftest import JOB, PROVIDER
from fastmcp.exceptions import ToolError
from PIL import Image
from test_create import CREATE, inputs

PREP = "visualizer_prepare_render"


@pytest.mark.parametrize("provider", [None, "openai"])
async def test_prepare_and_send_the_same_upright_photo(api, monkeypatch, tmp_path, provider):
    monkeypatch.setenv("VISUALIZER_IMAGE_DIR", str(tmp_path))
    monkeypatch.setenv("VISUALIZER_OPENAI_API_KEY", PROVIDER)
    exif = Image.Exif()
    exif[274] = 6
    exif[270] = "private location"
    path = tmp_path / "private.jpg"
    Image.new("RGB", (80, 60), "red").save(path, exif=exif)
    original = path.read_bytes()
    server = api(lambda _: httpx.Response(202, json={"data": {"id": JOB, "status": "queued"}}))
    args = inputs(vehicle={"path": path.name, "prepare": True})
    result = (await server.call_tool(PREP, {"render": args["render"]})).structured_content
    assert not api.requests and path.name not in str(result)
    assert result["vehicle"]["size"] == [60, 80] and result["wheel"]["source"] == "url"
    if provider:
        args["provider"] = provider
    await server.call_tool(CREATE + "_byok" if provider else CREATE, args)
    (request,) = api.requests
    assert b"private" not in request.content and path.read_bytes() == original
    with Image.open(BytesIO(request.content[request.content.index(b"\xff\xd8") :])) as photo:
        assert photo.size == (60, 80) and not photo.getexif()
    assert list(tmp_path.iterdir()) == [path]


async def test_prepare_large_transparent_png(api, monkeypatch, tmp_path):
    monkeypatch.setenv("VISUALIZER_IMAGE_DIR", str(tmp_path))
    Image.new("RGBA", (3000, 1500), (0, 0, 0, 80)).save(tmp_path / "rim.png", compress_level=0)
    render = inputs(wheel={"path": "rim.png"})["render"]
    with pytest.raises(ToolError):
        await api(lambda _: pytest.fail()).call_tool(CREATE, inputs(wheel=render["wheel"]))
    result = (await api(lambda _: pytest.fail()).call_tool(PREP, {"render": render})).structured_content
    info = result["wheel"]
    assert info["format"] == "png" and info["size"] == [2048, 1024]
    assert info["original_bytes"] > 3_000_000 >= info["bytes"]
    assert not api.requests


@pytest.mark.parametrize("name", ["../private.jpg", "animated.webp"])
async def test_preparation_guards(api, monkeypatch, tmp_path, name):
    monkeypatch.setenv("VISUALIZER_IMAGE_DIR", str(tmp_path))
    Image.new("RGB", (20, 20), "blue").save(
        tmp_path / "animated.webp", save_all=True, append_images=[Image.new("RGB", (20, 20), "red")]
    )
    with pytest.raises(ToolError):
        await api(lambda _: pytest.fail()).call_tool(
            PREP, {"render": inputs(wheel={"path": name})["render"]}
        )
    assert not api.requests


async def test_opaque_rgba_is_jpeg_and_large_original_needs_prepare(api, monkeypatch, tmp_path):
    monkeypatch.setenv("VISUALIZER_IMAGE_DIR", str(tmp_path))
    Image.new("RGBA", (1000, 1000), (200, 150, 10, 255)).save(tmp_path / "wheel.png", compress_level=0)
    render = inputs(wheel={"path": "wheel.png"})["render"]
    server = api(lambda _: pytest.fail())
    result = (await server.call_tool(PREP, {"render": render})).structured_content
    assert result["wheel"]["format"] == "jpeg" and result["wheel"]["needs_prepare"]
    render["wheel"]["prepare"] = True
    assert not (await server.call_tool(PREP, {"render": render})).structured_content["wheel"][
        "needs_prepare"
    ]
