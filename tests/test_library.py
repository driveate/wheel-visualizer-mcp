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
