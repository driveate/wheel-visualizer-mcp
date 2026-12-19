import base64
import io
import logging

import httpx
import pytest
from conftest import JOB, KEY
from PIL import Image
from test_wait import ARGS, WAIT

OBJECT = "/v2/visualizer/objects/eHl6Xw==.fake/"
S3 = "https://demo.s3.eu-west-1.amazonaws.com/renders/test.jpg?X-Amz-Signature=privatevalue"


def jpeg():
    data = io.BytesIO()
    Image.new("RGB", (1536, 1024), "blue").save(data, "JPEG")
    return data.getvalue()


def ready(link=OBJECT, job_id=JOB):
    return httpx.Response(
        200,
        json={
            "data": {"id": job_id, "status": "succeeded", "availability": "available", "image_url": link}
        },
    )


@pytest.mark.parametrize("link", [OBJECT, S3])
async def test_inline_and_link(api, link, caplog):
    caplog.set_level(logging.DEBUG)
    responses = iter([ready(link), httpx.Response(200, content=jpeg())])
    result = await api(lambda _: next(responses)).call_tool(WAIT, ARGS)
    assert result.structured_content["preview"] == "included"
    assert len(result.content) == 2 and result.content[0].type == "text"
    image = result.content[1]
    assert image.mime_type == "image/jpeg"
    with Image.open(io.BytesIO(base64.b64decode(image.data))) as thumb:
        assert thumb.width == 1024 and thumb.format == "JPEG"
    status, download = api.requests
    assert status.method == download.method == "GET"
    assert str(download.url) == result.structured_content["image_url"]
    assert link in result.content[0].text
    assert KEY not in str(download.url) + str(download.headers)
    assert "X-Provider-API-Key" not in download.headers
    assert link not in caplog.text


@pytest.mark.parametrize(
    "link,enabled",
    [
        (S3, False),
        ("https://untrusted.example.test/r.jpg", True),
        ("https://demo.s3.amazonaws.com.evil.test/file?X-Amz-Signature=test", True),
    ],
)
async def test_no_arbitrary_download(api, link, enabled):
    job = (
        await api(lambda _: ready(link)).call_tool(WAIT, {**ARGS, "include_preview": enabled})
    ).structured_content
    assert job["status"] == "succeeded" and job["preview"] != "included"
    assert len(api.requests) == 1


@pytest.mark.parametrize(
    "download",
    [
        httpx.Response(302, headers={"Location": "https://other.test/"}),
        httpx.Response(200, content=b"corrupt"),
        httpx.Response(200, content=b"x" * 12_000_001),
    ],
)
async def test_failed_preview_keeps_job(api, download):
    responses = iter([ready(), download])
    job = (await api(lambda _: next(responses)).call_tool(WAIT, ARGS)).structured_content
    assert job["status"] == "succeeded" and job["preview"] == "unavailable"
    assert job["image_url"].endswith(OBJECT) and len(api.requests) == 2


async def test_reject_over_limit_header_before_reading(api):
    consumed = []

    async def stream():
        consumed.append(True)
        yield jpeg()

    responses = iter(
        [ready(), httpx.Response(200, headers={"Content-Length": "12000001"}, content=stream())]
    )
    result = await api(lambda _: next(responses)).call_tool(WAIT, ARGS)
    assert not consumed
    assert result.structured_content["preview"] == "unavailable"
