"""Exercise the local acceptance script through stdio and a loopback demo."""

import asyncio
import io
import json
import os
import sys
from http.client import parse_headers
from urllib.parse import parse_qs, urlsplit

import local_smoke
import pytest
from conftest import JOB
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from PIL import Image

OBJECT = "/v2/visualizer/objects/c2lnbmVkLXRva2VuXw==.0123abcdef/"
STATUS = f"/v2/visualizer/renders/{JOB}/?user_key=demo-key"
BOOTSTRAP = "/v2/visualizer/openapi/"
FITMENT = "/v2/by_rim/search/modifications/"


@pytest.fixture
def submissions():
    return []


@pytest.fixture
async def demo(monkeypatch, submissions):
    job = {
        "id": JOB,
        "status": "succeeded",
        "availability": "available",
        "image_url": OBJECT,
        "billing_mode": "byok",
        "quality": "full",
    }
    requests = []
    accepted = {}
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
            payload = await reader.readexactly(int(headers["Content-Length"]))
            submissions.append((path, headers, payload))
            accepted[job["id"]] = job.copy()
            status = "202 Accepted"
        job_id = path.partition("?")[0].rstrip("/").split("/")[-1]
        current = accepted.get(job_id, job) if method == "GET" else job
        body = jpeg.getvalue() if path == OBJECT else json.dumps({"data": current}).encode()
        if urlsplit(path).path == FITMENT:
            body = b'{"data": [], "meta": {"count": 0}}'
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


async def test_second_economy_tile_to_full_keeps_sources_and_payer(demo, submissions, tmp_path):
    job, requests = demo
    Image.new("RGB", (100, 70), "blue").save(tmp_path / "original.jpg")
    env = {
        "VISUALIZER_IMAGE_DIR": str(tmp_path),
        "VISUALIZER_OPENAI_API_KEY": "fake-test-only",
        "VISUALIZER_LOCAL_CSRF_TOKEN": "test-cookie",
    }
    create = "visualizer_create_render_byok"
    originals = {}
    async with local_smoke.demo_client(**env) as client:
        await client.get_prompt("compare_wheels", {})
        for name, public_id in (("Black", JOB), ("Bronze", "B" * 22)):
            job.update(id=public_id, quality="economy")
            args = {
                "idempotency_key": f"economy-{name}",
                "provider": "openai",
                "provider_model": "test-model",
                "render": {
                    "wheel": {"url": f"https://images.example.org/{name}.jpg"},
                    "vehicle": {"url": "https://images.example.org/car.jpg"},
                    "custom_instructions": f"Satin {name}",
                },
            }
            created = await client.call_tool(create, args)
            originals[created.structured_content["id"]] = args

        comparison = await client.call_tool(
            "visualizer_compare_renders",
            {"public_ids": list(originals), "labels": ["Black", "Bronze"], "original_path": "original.jpg"},
        )
        before, first, second = comparison.structured_content["tiles"]
        assert "number" not in before and first["number"] == 1
        assert second == {"number": 2, "label": "Bronze", "quality": "economy", "id": "B" * 22}
        await client.get_prompt("select_full", {})
        selected = originals[second["id"]]
        render = {**selected["render"], "quality": "full"}
        await client.call_tool("visualizer_prepare_render", {"render": render})
        assert [method for method, _ in requests] == ["POST", "POST", "GET", "GET", "GET", "GET"]

        job.update(id="C" * 22, quality="full")
        full = await client.call_tool(create, {**selected, "idempotency_key": "full-2", "render": render})
        assert full.structured_content["id"] == "C" * 22

    assert len(submissions) == 3
    assert len({headers["Idempotency-Key"] for _, headers, _ in submissions}) == 3
    for path, headers, _ in submissions:
        assert path == "/v2/visualizer/byok/renders/?user_key=demo-key"
        assert headers["X-Provider-API-Key"] == "fake-test-only"
    black, bronze, full = [json.loads(body) for _, _, body in submissions]
    assert black["quality"] == bronze["quality"] == "economy"
    assert bronze["wheel_image_url"].endswith("/Bronze.jpg")
    assert full == {**bronze, "quality": "full"}


async def test_store_inspection_and_fitment_before_explicit_preview(demo, submissions):
    job, requests = demo
    job.update(quality="economy", billing_mode="included")
    car = {"make": "audi", "model": "q8", "year": 2021}
    product = {
        "product_url": "https://shop.example.org/wheels?id=42",
        "variants": [
            {"title": "Rim", "sku": "BK", "image_url": "https://img.example.org/black.jpg"},
            {
                "title": "Rim",
                "sku": "BR",
                "image_url": "https://img.example.org/bronze.jpg",
                "bolt_pattern": "5x112",
                "rim_width": 8,
                "rim_diameter": 19,
                "rim_offset": 35,
                "cb": 66.6,
            },
        ],
    }
    async with local_smoke.demo_client(VISUALIZER_LOCAL_CSRF_TOKEN="test-cookie") as client:
        await client.get_prompt("wheel_from_store", {})
        choose = await client.call_tool("visualizer_select_product", product)
        assert choose.structured_content["state"] == "choose_variant"
        result = await client.call_tool("visualizer_select_product", {**product, "option": 2})
        choice = result.structured_content
        assert choice["rim_data_complete"] and choice["selection"]["sku"] == "BR"
        assert choice["rim"] == {
            "bolt_pattern": "5x112",
            "rim_width": 8,
            "rim_diameter": 19,
            "rim_offset": 35,
            "cb": 66.6,
        }
        assert not requests

        # The host connects a separate Fitment process only on a compatibility question.
        if cli := os.getenv("VISUALIZER_TEST_FITMENT_CLI"):
            await client.get_prompt("check_fitment_and_try", {})
            env = {"WHEELSIZE_API_KEY": "demo-key", "API_BASE_URL": local_smoke.ORIGIN}
            async with Client(StdioTransport(cli, [], env=env)) as fitment:
                reply = await fitment.call_tool(
                    "ws_check_rim_fitment_for_vehicle", {**car, "region": ["eudm"], **choice["rim"]}
                )
            assert json.loads(reply.content[0].text)["results"] == []
            ((method, url),) = requests
            assert method == "GET" and urlsplit(url).path == FITMENT
            query = parse_qs(urlsplit(url).query)
            assert query["bolt_pattern"] == ["5x112"] and query["region"] == ["eudm"]
            for field in ("rim_width", "rim_diameter", "rim_offset", "cb"):
                assert float(query[field][0]) == choice["rim"][field]

        # The user now asks for one illustration, even without a catalog match.
        render = {"vehicle": car, "wheel": choice["wheel"]}
        await client.call_tool("visualizer_prepare_render", {"render": render})
        assert not submissions
        created = await client.call_tool(
            "visualizer_create_render", {"render": render, "idempotency_key": "store-bronze"}
        )
        preview = await client.call_tool(
            "visualizer_wait_for_render", {"public_id": created.structured_content["id"]}
        )
        assert preview.structured_content["preview"] == "included"
    ((path, _, payload),) = submissions
    assert path == "/v2/visualizer/renders/?user_key=demo-key"
    assert json.loads(payload) == {
        **car,
        "wheel_image_url": "https://img.example.org/bronze.jpg",
        "quality": "economy",
    }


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
        preview = await client.call_tool("visualizer_wait_for_render", {"public_id": item["id"]})
        assert preview.structured_content["preview"] == "included"
        assert [method for method, _ in requests] == ["POST", "GET", "GET"]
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
        ("GET", STATUS),
        ("GET", OBJECT),
    ]
