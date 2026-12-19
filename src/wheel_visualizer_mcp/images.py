"""Bounded downloads of service-produced JPEGs only. Never fetch customer input URLs."""

import asyncio
import io
import re
from contextlib import nullcontext

import httpx
from fastmcp.exceptions import ToolError
from PIL import Image

from .client import OBJECT_PATH, Visualizer

MAX_DOWNLOAD = 12_000_000
S3_HOST = re.compile(r"(?:[a-z0-9.-]+\.)?s3(?:[.-][a-z0-9-]+)?\.amazonaws\.com")


def trusted_object(link: str, base: str) -> bool:
    if link.startswith(base + "/") and OBJECT_PATH.fullmatch(link[len(base) :]):
        return True
    try:
        url = httpx.URL(link)
        return (
            url.scheme == "https"
            and not url.userinfo
            and url.port is None
            and bool(S3_HOST.fullmatch(url.host))
            and bool(url.params.get("X-Amz-Signature") or url.params.get("Signature"))
        )
    except httpx.InvalidURL:
        return False


async def _download(api: Visualizer, link: str) -> bytes:
    # Use a bare transport. No client credentials, cookies, redirect handling or URL logging.
    manager = nullcontext(api.transport) if api.transport else httpx.AsyncHTTPTransport(trust_env=False)
    async with manager as transport:
        request = httpx.Request(
            "GET", link, headers={"Accept": "image/jpeg", "Accept-Encoding": "identity"}
        )
        response = await transport.handle_async_request(request)
        try:
            if (
                response.status_code != 200
                or response.headers.get("content-encoding", "identity") != "identity"
            ):
                raise ValueError
            length = response.headers.get("content-length")
            if length is not None and not 0 <= int(length) <= MAX_DOWNLOAD:
                raise ValueError
            data = bytearray()
            async for chunk in response.aiter_bytes():
                if len(data) + len(chunk) > MAX_DOWNLOAD:
                    raise ValueError
                data.extend(chunk)
            return bytes(data)
        finally:
            await response.aclose()


def decode_jpeg(data: bytes, edge: int | None = None) -> Image.Image:
    with Image.open(io.BytesIO(data), formats=["JPEG"]) as image:
        if image.width * image.height > 25_000_000:
            raise ValueError
        if edge:
            image.thumbnail((edge, edge), Image.Resampling.LANCZOS)
        return image.convert("RGB")


def encode_jpeg(image: Image.Image) -> bytes:
    data = io.BytesIO()
    image.save(data, format="JPEG", quality=86)
    return data.getvalue()


async def result_bytes(api: Visualizer, job: dict) -> bytes:
    link = job.get("image_url")
    if (
        not isinstance(link, str)
        or job.get("availability") != "available"
        or not trusted_object(link, api.base)
    ):
        raise ToolError("No supported JPEG available for this job.")
    try:
        async with asyncio.timeout(10):
            return await _download(api, link)
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError):
        raise ToolError("Could not download the JPEG. Refresh the job by ID.") from None


async def result_image(api: Visualizer, job: dict, edge: int) -> Image.Image:
    data = await result_bytes(api, job)
    try:
        return await asyncio.to_thread(decode_jpeg, data, edge)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ToolError("The downloaded result is not a usable JPEG.") from None
