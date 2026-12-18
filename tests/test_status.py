import logging

import httpx
import pytest
from conftest import JOB, KEY

GET = "visualizer_get_render"


@pytest.mark.parametrize("availability", ["available", "expired", "unavailable"])
async def test_success_is_distinct_from_availability(api, caplog, availability):
    caplog.set_level(logging.DEBUG)
    result_url = "/v2/visualizer/objects/c2lnbmVkLXRva2VuXw==.0123abcdef/"
    server = api(
        lambda _: httpx.Response(
            200,
            json={
                "data": {
                    "id": JOB,
                    "status": "succeeded",
                    "availability": availability,
                    "image_url": result_url,
                    "billing_mode": "included",
                    "generation_model": "gpt-image-2.5-flare",
                    "estimated_generation_usd": "0.078400",
                    "internal": "do not forward",
                }
            },
        )
    )
    result = (await server.call_tool(GET, {"public_id": JOB})).structured_content
    (req,) = api.requests
    assert req.method == "GET" and req.url.path == f"/v2/visualizer/renders/{JOB}/"
    assert req.url.params == httpx.QueryParams(user_key=KEY)
    assert "X-Provider-API-Key" not in req.headers
    assert result["status"] == "succeeded" and result["availability"] == availability
    assert result["estimated_generation_usd"] == "0.078400"
    assert "internal" not in result
    if availability == "available":
        assert result["image_url"] == "https://api.example.test" + result_url
    else:
        assert result["image_url"] is None
    assert KEY not in caplog.text


@pytest.mark.parametrize("status", ["failed", "processing", "queued"])
async def test_status_and_validation(api, status):
    data = (
        {
            "id": JOB,
            "status": status,
            "prompt_validation": {"status": "rejected", "reason": "plate"},
            "error": {"code": "INVALID_INPUT", "message": "Check the instructions."},
        }
        if status == "failed"
        else {"id": JOB, "status": status}
    )
    server = api(lambda _: httpx.Response(200, json={"data": data}))
    result = (await server.call_tool(GET, {"public_id": JOB})).structured_content
    assert result["status"] == status
    if status == "failed":
        assert result["prompt_validation"]["reason"] == "plate"
        assert result["error"]["message"] == "Check the instructions."


@pytest.mark.parametrize("code", [301, 403, 404, 429, 503])
async def test_unsafe_errors_are_not_forwarded(api, code, caplog):
    from fastmcp.exceptions import ToolError

    server = api(
        lambda _: httpx.Response(code, text=f"Error {KEY}", headers={"Location": "https://other.test"})
    )
    with pytest.raises(ToolError, match=str(code)) as error:
        await server.call_tool(GET, {"public_id": JOB})
    assert len(api.requests) == 1
    assert KEY not in str(error.value) + caplog.text


async def test_key_in_failed_message_is_hidden(api):
    server = api(
        lambda _: httpx.Response(
            200,
            json={
                "data": {
                    "id": JOB,
                    "status": "failed",
                    "error": {"code": "PROVIDER_ERROR", "message": f"Error {KEY}"},
                }
            },
        )
    )
    result = await server.call_tool(GET, {"public_id": JOB})
    assert KEY not in str(result.structured_content)


async def test_secrets_crossing_truncation_boundary_are_removed_first(api):
    message = "x" * 493 + KEY
    server = api(
        lambda _: httpx.Response(
            200,
            json={
                "data": {
                    "id": JOB,
                    "status": "failed",
                    "error": {"code": "PROVIDER_ERROR", "message": message},
                }
            },
        )
    )
    result = (await server.call_tool(GET, {"public_id": JOB})).structured_content
    assert result["error"]["message"] == "[redacted]"


@pytest.mark.parametrize("bad_id", ["../openapi", "a#b", "by-idempotency", "x" * 22 + "\n"])
async def test_invalid_job_id_never_reaches_api(api, bad_id):
    from fastmcp.exceptions import ValidationError

    with pytest.raises(ValidationError):
        await api(lambda _: pytest.fail("Unexpected GET")).call_tool(GET, {"public_id": bad_id})
    assert not api.requests


@pytest.mark.parametrize(
    "link",
    [
        "/v2/visualizer/objects/../../private",
        "/v2/visualizer/objects/%2e%2e/admin",
        "http://images.example.org/test.jpg",
        "https://user:pass@images.example.org/a.jpg",
        "//other.test",
    ],
)
async def test_do_not_offer_invalid_download_links(api, link):
    server = api(
        lambda _: httpx.Response(
            200,
            json={
                "data": {"id": JOB, "status": "succeeded", "availability": "available", "image_url": link}
            },
        )
    )
    result = (await server.call_tool(GET, {"public_id": JOB})).structured_content
    assert result["image_url"] is None


async def test_preserve_presigned_url(api):
    link = "https://demo.s3.amazonaws.com/renders/w.jpg?X-Amz-Credential=x%2Fabc&X-Amz-Signature=abcdef"
    server = api(
        lambda _: httpx.Response(
            200,
            json={
                "data": {"id": JOB, "status": "succeeded", "availability": "available", "image_url": link}
            },
        )
    )
    result = (await server.call_tool(GET, {"public_id": JOB})).structured_content
    assert result["image_url"] == link
