import json

import httpx
import pytest
from conftest import JOB, KEY
from fastmcp.exceptions import ToolError

CREATE = "visualizer_create_render"
WHEEL = {"url": "https://images.example.org/rim.jpg"}
CAR = {"make": "audi", "model": "q8", "generation": "991d912445", "body": "5a23ed9882", "color": "blue"}
ATTEMPT = "try-on.15:blue_12"


def inputs(vehicle=CAR, wheel=WHEEL, **options):
    return {"idempotency_key": ATTEMPT, "render": {"vehicle": vehicle, "wheel": wheel, **options}}


@pytest.mark.parametrize("code", [200, 202])
async def test_catalog_create_and_reuse(api, code):
    server = api(
        lambda _: httpx.Response(
            code,
            headers={"X-Render-Reuse": "content"} if code == 200 else {},
            json={"data": {"id": JOB, "billing_mode": "included", "status": "queued"}},
        )
    )
    result = (await server.call_tool(CREATE, inputs(custom_instructions="Satin black."))).structured_content
    (req,) = api.requests
    assert req.method == "POST" and req.url.path == "/v2/visualizer/renders/"
    assert req.url.params["user_key"] == KEY
    assert req.headers["Idempotency-Key"] == ATTEMPT
    assert "X-Provider-API-Key" not in req.headers
    assert json.loads(req.content) == {
        **CAR,
        "wheel_image_url": WHEEL["url"],
        "quality": "economy",
        "custom_instructions": "Satin black.",
    }
    assert result["id"] == JOB and result["status"] == "queued"
    assert result["reused"] is (code == 200)
    assert result["idempotency_key"] == ATTEMPT


@pytest.mark.parametrize("failure", ["timeout", 429, 503, 307, 200])
async def test_do_not_spend_a_second_request_on_error(api, failure):
    def handle(request):
        if failure == "timeout":
            raise httpx.ReadTimeout(str(request.url))
        return httpx.Response(failure, text=KEY, headers={"Location": "https://other.test/"})

    with pytest.raises(ToolError, match=ATTEMPT) as exc:
        await api(handle).call_tool(CREATE, inputs())
    assert "quota" in str(exc.value) and KEY not in str(exc.value)
    assert len(api.requests) == 1


@pytest.mark.parametrize("local", ["wheel", "vehicle", "both"])
async def test_file_and_url_inputs(api, tmp_path, monkeypatch, local):
    from PIL import Image

    monkeypatch.setenv("VISUALIZER_IMAGE_DIR", str(tmp_path))
    Image.new("RGB", (12, 12)).save(tmp_path / "private-name.png")
    file = {"path": "private-name.png"}
    photo = {"url": "https://images.example.org/car.jpg"}
    server = api(lambda _: httpx.Response(202, json={"data": {"id": JOB, "status": "queued"}}))
    await server.call_tool(
        CREATE,
        inputs(
            vehicle=photo if local == "wheel" else file,
            wheel=WHEEL if local == "vehicle" else file,
            force_regenerate=True,
        ),
    )
    (req,) = api.requests
    assert req.headers["content-type"].startswith("multipart/form-data")
    assert b"private-name" not in req.content
    assert (tmp_path / "private-name.png").read_bytes() in req.content
    for kind in ("vehicle", "wheel"):
        suffix = "" if local in (kind, "both") else "_url"
        assert f'name="{kind}_image{suffix}"'.encode() in req.content
    assert b'force_regenerate"\r\n\r\ntrue' in req.content


@pytest.mark.parametrize("path", ["../secret.png", "/etc/hosts", "linked.png", "fake.png", "big.jpg"])
async def test_local_files_confined_before_post(api, tmp_path, monkeypatch, path):
    from PIL import Image

    root = tmp_path / "uploads"
    root.mkdir()
    monkeypatch.setenv("VISUALIZER_IMAGE_DIR", str(root))
    Image.new("RGB", (3, 3)).save(tmp_path / "secret.png")
    (root / "linked.png").symlink_to(tmp_path / "secret.png")
    (root / "fake.png").write_text("not an image")
    (root / "big.jpg").write_bytes(b"x" * 3_000_001)
    server = api(lambda _: pytest.fail("Unexpected POST"))
    with pytest.raises(ToolError):
        await server.call_tool(CREATE, inputs(wheel={"path": path}))
    assert not api.requests


@pytest.mark.parametrize(
    "vehicle",
    [
        {**CAR, "year": 2019},
        {"make": "audi", "model": "q8"},
        {**CAR, **WHEEL},
        {**WHEEL, "color": "red"},
        {"url": "file:///etc/passwd"},
        {"url": "https://username:password@images.example.org/car.jpg"},
        {"url": "http://127.0.0.1/private"},
        {"url": "http://localhost/private"},
    ],
)
async def test_conflicting_or_invalid_vehicle_never_dispatched(api, vehicle):
    from fastmcp.exceptions import ValidationError

    server = api(lambda _: pytest.fail("Unexpected POST"))
    with pytest.raises((ToolError, ValidationError)):
        await server.call_tool(CREATE, inputs(vehicle=vehicle))
    assert not api.requests


async def test_local_debug_csrf_for_docker(api, monkeypatch):
    monkeypatch.setenv("VISUALIZER_API_BASE_URL", "http://127.0.0.1:8099")
    monkeypatch.setenv("WHEELSIZE_API_KEY", "demo-key")

    monkeypatch.setenv("VISUALIZER_LOCAL_CSRF_TOKEN", "test-token")

    def debug(request):
        assert request.method == "POST"
        assert request.headers["X-CSRFToken"] == "test-token"
        assert request.headers["Cookie"] == "csrftoken=test-token"
        assert request.url.params["user_key"] == "demo-key"
        return httpx.Response(202, json={"data": {"id": JOB, "status": "queued"}})

    await api(debug).call_tool(CREATE, inputs())
    assert len(api.requests) == 1


@pytest.mark.parametrize("job_id", ["", "by-idempotency", "../not-an-id"])
async def test_unusable_id_is_a_lost_post_response(api, job_id):
    server = api(lambda _: httpx.Response(202, json={"data": {"id": job_id, "status": "queued"}}))
    with pytest.raises(ToolError, match=ATTEMPT):
        await server.call_tool(CREATE, inputs())
    assert len(api.requests) == 1


async def test_photo_urls_preserve_signed_strings_and_full_quality(api):
    vehicle = {"url": "https://example.org/test.jpg?x=abc%2Fdef%3D&y=A+B"}
    server = api(lambda _: httpx.Response(202, json={"data": {"id": JOB, "status": "queued"}}))
    await server.call_tool(CREATE, inputs(vehicle=vehicle, quality="full"))
    (req,) = api.requests
    assert json.loads(req.content) == {
        "vehicle_image_url": vehicle["url"],
        "wheel_image_url": WHEEL["url"],
        "quality": "full",
    }


async def test_year_and_optional_catalog_fields(api):
    car = {
        "make": "audi",
        "model": "q8",
        "year": 2019,
        "modification": "m1",
        "region": "eudm",
        "angle": "side",
    }
    server = api(lambda _: httpx.Response(202, json={"data": {"id": JOB, "status": "queued"}}))
    await server.call_tool(CREATE, inputs(vehicle=car, custom_instructions="A" * 500))
    (req,) = api.requests
    assert json.loads(req.content) == {
        **car,
        "wheel_image_url": WHEEL["url"],
        "quality": "economy",
        "custom_instructions": "A" * 500,
    }


@pytest.mark.parametrize(
    "options",
    [{"custom_instructions": "a" * 501}, {"force_regenerate": "false"}, {"custom_instructions": "A\x00B"}],
)
async def test_invalid_styling_or_regeneration_flag(api, options):
    from fastmcp.exceptions import ValidationError

    server = api(lambda _: pytest.fail("Unexpected POST"))
    with pytest.raises(ValidationError):
        await server.call_tool(CREATE, inputs(**options))
    assert not api.requests


async def test_missing_credentials_and_disabled_uploads(api, monkeypatch):
    server = api(lambda _: pytest.fail("Unexpected POST"))
    with pytest.raises(ToolError, match="VISUALIZER_IMAGE_DIR"):
        await server.call_tool(CREATE, inputs(wheel={"path": "file.jpg"}))
    monkeypatch.delenv("WHEELSIZE_API_KEY")
    server = api(lambda _: pytest.fail("Unexpected POST"))
    with pytest.raises(ToolError, match="WHEELSIZE_API_KEY"):
        await server.call_tool(CREATE, inputs())
    assert not api.requests


async def test_malformed_body_still_reports_attempt_and_quota(api):
    server = api(
        lambda _: httpx.Response(
            202, headers={"Content-Type": "application/json; charset=bogus"}, content=b'{ "data":'
        )
    )
    with pytest.raises(ToolError, match=ATTEMPT) as exc:
        await server.call_tool(CREATE, inputs())
    assert "quota" in str(exc.value)
    assert len(api.requests) == 1
