import base64
from io import BytesIO

import httpx
import pytest
from conftest import JOB
from fastmcp.exceptions import ToolError, ValidationError
from PIL import Image
from test_preview import OBJECT, jpeg, ready

COMPARE = "visualizer_compare_renders"
OTHER = "b" * 22


def respond(req):
    if req.url.path.startswith("/v2/visualizer/objects/"):
        return httpx.Response(200, content=jpeg())
    return ready(job_id=req.url.path.strip("/").split("/")[-1])


async def test_order_and_contact_sheet(api):
    result = await api(respond).call_tool(
        COMPARE, {"public_ids": [OTHER, JOB], "labels": ["Бронза", "Black"]}
    )
    tiles = result.structured_content["tiles"]
    assert [t["id"] for t in tiles] == [OTHER, JOB] and tiles[0]["label"] == "Бронза"
    assert OBJECT not in str(tiles) and len(api.requests) == 4
    assert all(r.method == "GET" for r in api.requests)
    with Image.open(BytesIO(base64.b64decode(result.content[1].data))) as sheet:
        assert sheet.format == "JPEG" and sheet.width > sheet.height
        sheet.load()


@pytest.mark.parametrize("ids", [[JOB], [JOB, JOB], [JOB, OTHER, "c" * 22, "d" * 22]])
async def test_comparison_requires_distinct_options(api, ids):
    with pytest.raises((ToolError, ValidationError)):
        await api(respond).call_tool(COMPARE, {"public_ids": ids})
    assert not api.requests


async def test_expired_comparison_reports_slot(api):
    server = api(
        lambda _: httpx.Response(
            200, json={"data": {"id": JOB, "status": "succeeded", "availability": "expired"}}
        )
    )
    with pytest.raises(ToolError, match="1.*expired"):
        await server.call_tool(COMPARE, {"public_ids": [JOB, OTHER]})
    assert len(api.requests) == 1


async def test_unknown_comparison_reports_slot_without_echoing_upstream_body(api):
    def response(req):
        if OTHER in req.url.path:
            return httpx.Response(404, text="private upstream message")
        return respond(req)

    with pytest.raises(ToolError, match="Option 2.*404") as error:
        await api(response).call_tool(COMPARE, {"public_ids": [JOB, OTHER]})
    assert "private" not in str(error.value)
    assert [req.method for req in api.requests] == ["GET", "GET", "GET"]


async def test_transparent_original_uses_same_background(api, monkeypatch, tmp_path):
    monkeypatch.setenv("VISUALIZER_IMAGE_DIR", str(tmp_path))
    Image.new("RGBA", (300, 200), (255, 0, 0, 0)).save(tmp_path / "original.png")
    result = await api(respond).call_tool(COMPARE, {"public_ids": [JOB], "original_path": "original.png"})
    with Image.open(BytesIO(base64.b64decode(result.content[1].data))) as sheet:
        assert sheet.getpixel((390, 255))[0] < 50
