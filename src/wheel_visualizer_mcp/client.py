"""Public Visualizer endpoints. Return only the fields used by the MCP tools."""

import asyncio
import logging
import os
import re
from urllib.parse import unquote_plus

import httpx
from fastmcp.exceptions import ToolError

from .inputs import JOB_ID_PATTERN, Render

# httpx logs the complete URL (including user_key) at INFO.
logging.getLogger("httpx").addFilter(lambda record: "user_key=" not in record.getMessage())

FIELDS = (
    "id",
    "status",
    "billing_mode",
    "provider",
    "provider_model",
    "generation_model",
    "estimated_generation_usd",
    "availability",
    "expires_at",
    "quality",
    "created_at",
    "finished_at",
)


OBJECT_PATH = re.compile(r"/v2/visualizer/objects/[A-Za-z0-9_-]+={0,2}(?:[.][A-Za-z0-9_-]+)?/?")


def download_link(link: str, base: str) -> str | None:
    """Keep signed HTTPS links intact. Local storage emits one signed path segment."""
    if OBJECT_PATH.fullmatch(link):
        return base + link
    try:
        url = httpx.URL(link)
    except httpx.InvalidURL:
        return None
    if url.scheme == "https" and url.host and not url.userinfo and not any(c.isspace() for c in link):
        return link
    return None


def project(data: dict, base: str) -> dict:
    result = {k: data[k] for k in FIELDS if k in data and not isinstance(data[k], (dict, list))}
    for key in ("photo_validation", "wheel_validation", "prompt_validation", "error"):
        block = data.get(key)
        if isinstance(block, dict):
            fields = ("code", "message") if key == "error" else ("status", "reason")
            result[key] = {k: block[k] for k in fields if isinstance(block.get(k), str)}
    result["image_url"] = None
    link = data.get("image_url")
    if data["status"] == "succeeded" and data.get("availability") == "available" and isinstance(link, str):
        result["image_url"] = download_link(link, base)
    return result


def scrub(value, secrets: tuple[str, ...], field: str = ""):
    if isinstance(value, dict):
        return {k: scrub(v, secrets, k) for k, v in value.items()}
    if isinstance(value, str):
        if any(key and (key in value or key in unquote_plus(value)) for key in secrets):
            return "[redacted]"
        # Check the original string before truncating so partial keys cannot leak.
        if field != "image_url":
            return value[:500]
    return value


def read_job(response: httpx.Response, base: str) -> dict:
    code = response.status_code
    if code not in (200, 202):
        hint = {
            400: "Check the image inputs, vehicle identifiers and options.",
            401: "Check the Wheel Size key.",
            403: "Check Wheel Size access and application plan.",
            404: "Check the job ID and application.",
            409: "The attempt key already identifies a different request.",
            429: "Check account limits and active jobs.",
        }.get(code, "Unexpected gateway response.")
        raise ToolError(f"Visualizer HTTP {code}. {hint}")
    try:
        data = response.json()["data"]
        if re.fullmatch(JOB_ID_PATTERN, data["id"]) and data["status"] in (
            "queued",
            "processing",
            "succeeded",
            "failed",
        ):
            return project(data, base)
    except (ValueError, KeyError, TypeError):
        pass
    raise ToolError("Invalid Visualizer response.")


class Visualizer:
    def __init__(self, transport: httpx.AsyncBaseTransport | None):
        self.base = os.getenv("VISUALIZER_API_BASE_URL", "https://api.wheel-size.com").rstrip("/")
        self.key = os.getenv("WHEELSIZE_API_KEY", "").strip()
        self.transport = transport
        self.providers = {
            provider: os.getenv(f"VISUALIZER_{provider.upper()}_API_KEY", "").strip()
            for provider in ("openai", "gemini")
        }
        self.demo_csrf = os.getenv("VISUALIZER_LOCAL_CSRF_TOKEN", "")
        self.secrets = (self.key, self.demo_csrf, *self.providers.values())

    def client(self) -> httpx.AsyncClient:
        if not self.key:
            raise ToolError("Set WHEELSIZE_API_KEY for an application with Visualizer access.")
        try:
            origin = httpx.URL(self.base)
        except httpx.InvalidURL:
            raise ToolError("Check VISUALIZER_API_BASE_URL.") from None
        local = origin.scheme == "http" and origin.host in ("localhost", "127.0.0.1", "::1")
        if (
            (origin.scheme != "https" and not local)
            or not origin.host
            or origin.userinfo
            or (origin.path != "/" or origin.fragment or origin.query)
        ):
            raise ToolError("Use a trusted HTTPS origin for VISUALIZER_API_BASE_URL or HTTP loopback.")
        return httpx.AsyncClient(
            base_url=self.base,
            transport=self.transport,
            trust_env=False,
            timeout=30,
            follow_redirects=False,
        )

    async def get(self, public_id: str) -> dict:
        if not re.fullmatch(JOB_ID_PATTERN, public_id):
            raise ToolError("Use the job ID from the create response.")
        try:
            async with self.client() as client:
                response = await client.get(
                    f"/v2/visualizer/renders/{public_id}/", params={"user_key": self.key}
                )
        except (httpx.HTTPError, httpx.InvalidURL):
            raise ToolError("Could not reach Visualizer. Check the service or network.") from None
        job = read_job(response, self.base)
        if job["id"] != public_id:
            raise ToolError("Visualizer returned a different job ID.")
        return scrub(job, self.secrets)

    async def create(
        self, attempt: str, render: Render, provider: str | None = None, provider_model: str | None = None
    ) -> dict:
        headers = {"Idempotency-Key": attempt}
        route = "/v2/visualizer/renders/"
        if provider:
            key = self.providers[provider]
            if not key or not key.isascii() or not key.isprintable():
                raise ToolError(f"Set VISUALIZER_{provider.upper()}_API_KEY for BYOK. No request sent.")
            route = "/v2/visualizer/byok/renders/"
            headers["X-Provider-API-Key"] = key
        payload, files = await asyncio.to_thread(render.payload)
        if provider:
            payload["provider"] = provider
            if provider_model:
                payload["provider_model"] = provider_model
        body = {"data": payload, "files": files} if files else {"json": payload}
        async with self.client() as client:
            if self.key == "demo-key" and client.base_url.host in ("localhost", "127.0.0.1", "::1"):
                # Test harness supplies the local DEBUG cookie. No discovery call here.
                if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", self.demo_csrf):
                    raise ToolError("Use the local smoke script to initialize the demo CSRF token.")
                client.cookies.set("csrftoken", self.demo_csrf)
                headers["X-CSRFToken"] = self.demo_csrf
            try:
                response = await client.post(route, params={"user_key": self.key}, headers=headers, **body)
                job = read_job(response, self.base)
            except (httpx.HTTPError, httpx.InvalidURL, ToolError) as exc:
                reason = str(exc) if isinstance(exc, ToolError) else "Delivery unknown."
                raise ToolError(
                    f"{reason} This POST may have used quota. Do not retry automatically. "
                    "If the reply was lost, contact support with Idempotency-Key "
                    f"{scrub(attempt, self.secrets)}. Confirm any new quota-consuming attempt "
                    "with the user and use a fresh attempt ID."
                ) from None
        job.update(idempotency_key=attempt, reused=response.status_code == 200)
        return scrub(job, self.secrets)
