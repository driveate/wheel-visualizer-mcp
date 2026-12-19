import httpx
import pytest
from conftest import JOB, KEY, PROVIDER
from fastmcp.exceptions import ToolError
from test_create import CREATE, inputs

HISTORY = "visualizer_history"
EDIT = "visualizer_update_history"


def created(_):
    return httpx.Response(202, json={"data": {"id": JOB, "billing_mode": "included", "status": "queued"}})


async def call(server, name, **kwargs):
    return (await server.call_tool(name, kwargs)).structured_content


async def test_local_history_disabled(api):
    server = api(created)
    with pytest.raises(ToolError, match="VISUALIZER_DATA_DIR"):
        await call(server, HISTORY)
    assert not api.requests


async def test_local_history_survives_restart_and_filters(api, monkeypatch, tmp_path):
    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VISUALIZER_OPENAI_API_KEY", PROVIDER)
    server = api(created)
    assert not (await call(server, HISTORY))["items"] and not list(tmp_path.iterdir())
    result = await call(
        server, CREATE, **inputs(wheel={"url": "https://images.example.org/wheel?secret=test"})
    )
    assert result["id"] == JOB
    server = api(created)
    assert not (await call(server, HISTORY, favorites_only=True))["items"]
    await call(server, EDIT, public_id=JOB, label="Бронза", favorite=True)
    (item,) = (await call(server, HISTORY, favorites_only=True))["items"]
    assert item["id"] == JOB and item["label"] == "Бронза" and item["favorite"]
    for file in tmp_path.rglob("*"):
        if file.is_file():
            for private in (KEY, PROVIDER, "secret=test"):
                assert private.encode() not in file.read_bytes()
    monkeypatch.setenv("WHEELSIZE_API_KEY", "another")
    assert (await call(api(created), HISTORY))["items"] == []
    await call(server, EDIT, public_id=JOB, remove=True)
    assert (await call(server, HISTORY))["items"] == []
    assert len(api.requests) == 1


async def test_disk_error_keeps_paid_job(api, monkeypatch, tmp_path):
    bad = tmp_path / "existing"
    bad.write_text("protected")
    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(bad))
    job = await call(api(created), CREATE, **inputs())
    assert len(api.requests) == 1 and job["id"] == JOB and job["history_warning"]
    assert bad.read_text() == "protected"


SAVE = "visualizer_save_render"


async def test_save_original_once_without_overwrite(api, monkeypatch, tmp_path):
    from test_preview import jpeg, ready

    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(tmp_path))
    data = jpeg()
    responses = iter([ready(), httpx.Response(200, content=data)])
    server = api(lambda _: next(responses))
    result = await call(server, SAVE, public_id=JOB)
    path = tmp_path / result["relative_path"]
    assert path.read_bytes() == data
    path.write_bytes(b"existing file")
    with pytest.raises(ToolError, match="already"):
        await call(server, SAVE, public_id=JOB)
    assert path.read_bytes() == b"existing file" and len(api.requests) == 2
    assert all(r.method == "GET" for r in api.requests)


async def test_save_disabled_never_downloads(api):
    with pytest.raises(ToolError, match="VISUALIZER_DATA_DIR"):
        await call(api(created), SAVE, public_id=JOB)
    assert not api.requests


async def test_expired_does_not_write(api, monkeypatch, tmp_path):
    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(tmp_path))
    server = api(
        lambda _: httpx.Response(
            200, json={"data": {"id": JOB, "status": "succeeded", "availability": "expired"}}
        )
    )
    with pytest.raises(ToolError, match="expired"):
        await call(server, SAVE, public_id=JOB)
    assert len(api.requests) == 1 and not list(tmp_path.rglob("*.jpg"))
