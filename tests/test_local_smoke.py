"""Exercise the local acceptance script through stdio and a loopback demo."""

import asyncio
import io
import json
import sys
from http.client import parse_headers

import local_smoke
import pytest
from conftest import JOB
from PIL import Image

OBJECT = "/v2/visualizer/objects/c2lnbmVkLXRva2VuXw==.0123abcdef/"
STATUS = f"/v2/visualizer/renders/{JOB}/?user_key=demo-key"
BOOTSTRAP = "/v2/visualizer/openapi/"


@pytest.fixture
async def demo(monkeypatch):
    job = {
        "id": JOB,
        "status": "succeeded",
        "availability": "available",
        "image_url": OBJECT,
        "billing_mode": "byok",
        "quality": "full",
    }
    requests = []
    jpeg = io.BytesIO()
    Image.new("RGB", (12, 8)).save(jpeg, "JPEG")

    async def handle(reader, writer):
        method, path, _ = (await reader.readline()).decode().split()
        headers = parse_headers(io.BytesIO(await reader.readuntil(b"\r\n\r\n")))
        requests.append((method, path))
        status, extra = "200 OK", ""
        if path == BOOTSTRAP:
            extra = "Set-Cookie: csrftoken=test-cookie; Path=/\r\n"
        if method == "POST":
            await reader.readexactly(int(headers["Content-Length"]))
            status = "202 Accepted"
        body = jpeg.getvalue() if path == OBJECT else json.dumps({"data": job}).encode()
        writer.write(
            f"HTTP/1.1 {status}\r\n{extra}Connection: close\r\nContent-Length: {len(body)}\r\n\r\n".encode()
            + body
        )
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    async with await asyncio.start_server(handle, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        monkeypatch.setattr(local_smoke, "ORIGIN", f"http://127.0.0.1:{port}")
        monkeypatch.setattr(sys, "argv", ["local_smoke.py", "--job-id", JOB])
        yield job, requests


async def test_existing_job_downloads_signed_jpeg_without_creating_or_bootstrapping(demo, capfd):
    _, requests = demo
    await local_smoke.main()
    assert requests == [("GET", STATUS), ("GET", OBJECT)]
    output = capfd.readouterr()
    assert "JPEG (12, 8)" in output.out
    assert OBJECT not in output.out + output.err


@pytest.mark.parametrize(
    ("update", "reason"),
    [
        ({"availability": "expired"}, "expired"),
        ({"status": "processing"}, "processing"),
        ({"status": "failed"}, "failed"),
        ({"image_url": "https://127.0.0.1:1/result.jpg"}, "local JPEG"),
    ],
)
async def test_no_replacement_or_external_download(demo, update, reason):
    job, requests = demo
    job.update(update)
    with pytest.raises(RuntimeError, match=reason):
        await local_smoke.main()
    assert requests == [("GET", STATUS)]


@pytest.mark.parametrize(
    "args",
    [
        ["--images", ".", "--wheel", "rim.jpg"],
        ["--accept-one-paid-render"],
        ["--job-id", JOB, "--byok", "openai"],
        ["--job-id", JOB, "--images", ".", "--wheel", "rim.jpg", "--accept-one-paid-render"],
    ],
)
async def test_reject_ambiguous_or_incomplete_payment_options(demo, monkeypatch, args):
    _, requests = demo
    monkeypatch.setattr(sys, "argv", ["local_smoke.py", *args])
    with pytest.raises(SystemExit) as exc:
        await local_smoke.main()
    assert exc.value.code == 2
    assert not requests


@pytest.mark.parametrize("billing", ["included", "byok"])
async def test_explicit_creation_still_sends_one_post_to_demo(demo, monkeypatch, tmp_path, billing):
    job, requests = demo
    job.update(quality="economy", billing_mode=billing)
    Image.new("RGB", (12, 8)).save(tmp_path / "rim.jpg")
    args = ["local_smoke.py", "--accept-one-paid-render", "--images", str(tmp_path), "--wheel", "rim.jpg"]
    route = "/v2/visualizer/renders/"
    if billing == "byok":
        args.extend(["--byok", "openai"])
        monkeypatch.setenv("VISUALIZER_OPENAI_API_KEY", "fake-test-only")
        route = "/v2/visualizer/byok/renders/"
    monkeypatch.setattr(sys, "argv", args)
    monkeypatch.setattr(local_smoke, "POLL_SECONDS", 0)
    await local_smoke.main()
    assert requests == [
        ("GET", BOOTSTRAP),
        ("POST", route + "?user_key=demo-key"),
        ("GET", STATUS),
        ("GET", OBJECT),
    ]


async def test_chat_preview_with_installed_cli(demo, capfd):
    import base64

    from PIL import Image

    _, requests = demo
    async with local_smoke.demo_client() as client:
        result = await client.call_tool("visualizer_wait_for_render", {"public_id": JOB})
    assert requests == [("GET", STATUS), ("GET", OBJECT)]
    text, picture = result.content
    assert OBJECT in text.text and result.structured_content["preview"] == "included"
    assert picture.mime_type == "image/jpeg"
    with Image.open(io.BytesIO(base64.b64decode(picture.data))) as jpeg:
        jpeg.load()
        assert jpeg.size == (12, 8)
    assert OBJECT not in capfd.readouterr().err


async def test_before_and_after_in_chat(demo, tmp_path):
    import base64

    _, requests = demo
    Image.new("RGB", (100, 70), "green").save(tmp_path / "car.jpg")
    async with local_smoke.demo_client(VISUALIZER_IMAGE_DIR=str(tmp_path)) as client:
        result = await client.call_tool(
            "visualizer_compare_renders", {"public_ids": [JOB], "original_path": "car.jpg"}
        )
    assert requests == [("GET", STATUS), ("GET", OBJECT)]
    assert result.structured_content["tiles"][1]["number"] == 1
    with Image.open(io.BytesIO(base64.b64decode(result.content[1].data))) as sheet:
        assert sheet.format == "JPEG"
        sheet.load()


async def test_store_to_garage_and_export_across_stdio_restart(demo, tmp_path):
    job, requests = demo
    job.update(quality="economy", billing_mode="included")
    profile = tmp_path / "profile"
    vehicle = {"make": "audi", "model": "q8", "year": 2021}
    env = {"VISUALIZER_DATA_DIR": str(profile)}
    async with local_smoke.demo_client(**env, VISUALIZER_LOCAL_CSRF_TOKEN="test-cookie") as client:
        await client.call_tool(
            "visualizer_update_garage", {"action": "add", "name": "Моя машина", "vehicle": vehicle}
        )
        car = await client.call_tool("visualizer_garage", {"name": "Моя машина"})
        selection = await client.call_tool(
            "visualizer_select_product",
            {
                "product_url": "https://shop.example.org/wheels?id=42",
                "variants": [{"title": "Rim", "image_url": "https://img.example.org/rim.jpg"}],
            },
        )
        assert not requests
        render = {
            "vehicle": car.structured_content["vehicle"],
            "wheel": selection.structured_content["wheel"],
        }
        result = await client.call_tool(
            "visualizer_create_render", {"idempotency_key": "loopback-attempt", "render": render}
        )
        assert result.structured_content["id"] == JOB
        await client.call_tool("visualizer_update_history", {"public_id": JOB, "favorite": True})

    async with local_smoke.demo_client(**env) as client:
        favorites = await client.call_tool("visualizer_history", {"favorites_only": True})
        (item,) = favorites.structured_content["items"]
        assert item["id"] == JOB and item["favorite"] and item["quality"] == "economy"
        saved = await client.call_tool("visualizer_save_render", {"public_id": item["id"]})
        output = profile / saved.structured_content["relative_path"]
        with Image.open(output) as jpeg:
            assert jpeg.size == (12, 8)
            jpeg.verify()
        await client.call_tool("visualizer_update_history", {"public_id": JOB, "remove": True})
        assert output.is_file()
    assert requests == [
        ("POST", "/v2/visualizer/renders/?user_key=demo-key"),
        ("GET", STATUS),
        ("GET", OBJECT),
    ]
