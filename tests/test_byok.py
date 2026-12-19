import json
import logging

import httpx
import pytest
from conftest import JOB, KEY, PROVIDER
from fastmcp.exceptions import ToolError, ValidationError
from test_create import CREATE, inputs

BYOK = CREATE + "_byok"


@pytest.mark.parametrize("provider", ["openai", "gemini"])
async def test_billing_and_provider_keys_are_isolated(api, monkeypatch, caplog, provider):
    caplog.set_level(logging.DEBUG)
    other_key = "other-08569"
    for p in ("openai", "gemini"):
        monkeypatch.setenv(f"VISUALIZER_{p.upper()}_API_KEY", PROVIDER if provider == p else other_key)
    server = api(
        lambda _: httpx.Response(
            200,
            json={
                "data": {
                    "id": JOB,
                    "status": "failed",
                    "error": {"message": f"{KEY} {PROVIDER} {other_key}"},
                }
            },
        )
    )
    result = await server.call_tool(BYOK, {**inputs(), "provider": provider, "provider_model": "model-2.1"})
    await server.call_tool("visualizer_get_render", {"public_id": JOB})
    await server.call_tool(CREATE, inputs())
    create, status, included = api.requests
    assert create.url.path == "/v2/visualizer/byok/renders/"
    assert create.headers["X-Provider-API-Key"] == PROVIDER
    assert create.headers["Idempotency-Key"] == inputs()["idempotency_key"]
    assert create.url.params["user_key"] == KEY
    data = json.loads(create.content)
    assert data["provider"] == provider and data["provider_model"] == "model-2.1"
    for req in (status, included):
        assert "X-Provider-API-Key" not in req.headers
    for key in (PROVIDER, other_key, KEY):
        assert key not in str(result.structured_content) + str(create.content) + caplog.text


async def test_no_fallback_without_provider_key(api):
    server = api(lambda _: pytest.fail("Unexpected request"))
    with pytest.raises(ToolError, match="VISUALIZER_GEMINI_API_KEY"):
        await server.call_tool(BYOK, {**inputs(), "provider": "gemini"})
    assert not api.requests


@pytest.mark.parametrize(
    "extra",
    [
        {"provider": "other"},
        {"provider_model": "/bad"},
        {"provider_model": "a" * 129},
        {"provider_key": "never"},
    ],
)
async def test_reject_key_or_invalid_model_in_arguments(api, extra):
    server = api(lambda _: pytest.fail("Unexpected request"))
    with pytest.raises(ValidationError):
        await server.call_tool(BYOK, {**inputs(), "provider": "openai", **extra})
    assert not api.requests


async def test_full_selection_keeps_billing_and_requires_explicit_creation(api, monkeypatch):
    from fastmcp import Client

    monkeypatch.setenv("VISUALIZER_OPENAI_API_KEY", PROVIDER)
    server = api(lambda _: httpx.Response(202, json={"data": {"id": JOB, "status": "queued"}}))
    async with Client(server) as client:
        await client.get_prompt("select_full", {})
        args = inputs(quality="full", custom_instructions="Satin bronze")
        await client.call_tool("visualizer_prepare_render", {"render": args["render"]})
        assert not api.requests
        await client.call_tool(BYOK, {**args, "provider": "openai", "idempotency_key": "full-choice-2"})
    (request,) = api.requests
    assert request.url.path == "/v2/visualizer/byok/renders/"
    assert request.headers["Idempotency-Key"] == "full-choice-2"
    assert request.headers["X-Provider-API-Key"] == PROVIDER
    assert json.loads(request.content)["quality"] == "full"
