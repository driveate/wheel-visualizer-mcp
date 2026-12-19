import asyncio

import httpx
import pytest
from conftest import JOB
from fastmcp import Client
from fastmcp.exceptions import ToolError, ValidationError

WAIT = "visualizer_wait_for_render"
ARGS = {"public_id": JOB}


@pytest.mark.parametrize("status, availability", [("failed", None), ("succeeded", "expired")])
async def test_wait_returns_terminal_job_without_downloading_or_recreating(api, status, availability):
    job = {"id": JOB, "status": status, "availability": availability}
    server = api(lambda _: httpx.Response(200, json={"data": job}))
    result = (await server.call_tool(WAIT, ARGS)).structured_content
    assert result["id"] == JOB and result["status"] == status
    assert result["availability"] == availability and not result["timed_out"]
    (req,) = api.requests
    assert req.method == "GET" and "X-Provider-API-Key" not in req.headers


async def test_wait_reports_transitions_and_stops_at_completion(api):
    statuses = iter(["queued", "processing", "succeeded"])
    server = api(lambda _: httpx.Response(200, json={"data": {"id": JOB, "status": next(statuses)}}))
    updates = []

    async def report(progress, total, message):
        updates.append(message)

    async with Client(server) as client:
        job = (await client.call_tool(WAIT, ARGS, progress_handler=report)).structured_content
    assert job["status"] == "succeeded" and not job["timed_out"]
    assert updates == ["queued", "processing", "succeeded"]
    assert [req.method for req in api.requests] == ["GET"] * 3


async def test_resume_after_wait_budget(api):
    server = api(lambda _: httpx.Response(200, json={"data": {"id": JOB, "status": "processing"}}))
    job = (await server.call_tool(WAIT, {**ARGS, "timeout_seconds": 1})).structured_content
    assert job["timed_out"] and job["id"] == JOB and job["status"] == "processing"
    assert len(api.requests) == 1


async def test_hung_get_is_bounded(monkeypatch):
    from wheel_visualizer_mcp.server import create_server

    monkeypatch.setenv("WHEELSIZE_API_KEY", "test-app")
    monkeypatch.setenv("VISUALIZER_API_BASE_URL", "https://mock.example.test")

    async def hung(request):
        await asyncio.sleep(15)

    server = create_server(transport=httpx.MockTransport(hung))
    async with asyncio.timeout(3):
        job = (await server.call_tool(WAIT, {**ARGS, "timeout_seconds": 1})).structured_content
    assert job["timed_out"] and job["id"] == JOB and job["status"] is None


@pytest.mark.parametrize(
    "invalid", [{"timeout_seconds": 0}, {"timeout_seconds": 121}, {"public_id": "bad"}]
)
async def test_wait_rejects_invalid_inputs(api, invalid):
    with pytest.raises(ValidationError):
        await api(lambda _: pytest.fail("Unexpected GET")).call_tool(WAIT, {**ARGS, **invalid})
    assert not api.requests


async def test_wait_stops_on_wrong_id(api):
    with pytest.raises(ToolError, match="different job ID"):
        await api(
            lambda _: httpx.Response(200, json={"data": {"id": "z" * 22, "status": "queued"}})
        ).call_tool(WAIT, ARGS)
    assert len(api.requests) == 1
