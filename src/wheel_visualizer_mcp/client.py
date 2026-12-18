"""Public Visualizer endpoints. Return only the fields used by the MCP tools."""

import logging
import os
from urllib.parse import unquote_plus, urljoin, urlsplit

import httpx
from fastmcp.exceptions import ToolError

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


def project(data: dict, base: str) -> dict:
    result = {k: data[k] for k in FIELDS if k in data and not isinstance(data[k], (dict, list))}
    for key in ("photo_validation", "wheel_validation", "prompt_validation", "error"):
        block = data.get(key)
        if isinstance(block, dict):
            fields = ("code", "message") if key == "error" else ("status", "reason")
            result[key] = {k: block[k][:500] for k in fields if isinstance(block.get(k), str)}
    result["image_url"] = None
    link = data.get("image_url")
    if data["status"] == "succeeded" and data.get("availability") == "available" and isinstance(link, str):
        if link.startswith("/v2/visualizer/objects/"):
            link = urljoin(base, link)
        if link.startswith(("https://", "http://")):
            result["image_url"] = link
    return result


def scrub(value, secrets: tuple[str, ...]):
    if isinstance(value, dict):
        return {k: scrub(v, secrets) for k, v in value.items()}
    if isinstance(value, str):
        if any(key and (key in value or key in unquote_plus(value)) for key in secrets):
            return "[redacted]"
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
        if isinstance(data["id"], str) and data["status"] in (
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

    async def get(self, public_id: str) -> dict:
        if not self.key:
            raise ToolError("Set WHEELSIZE_API_KEY for an application with Visualizer access.")
        origin = urlsplit(self.base)
        if origin.scheme != "https" and origin.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ToolError("Use HTTPS for VISUALIZER_API_BASE_URL outside localhost.")
        try:
            async with httpx.AsyncClient(
                base_url=self.base, transport=self.transport, trust_env=False, timeout=30
            ) as client:
                response = await client.get(
                    f"/v2/visualizer/renders/{public_id}/", params={"user_key": self.key}
                )
        except (httpx.HTTPError, httpx.InvalidURL):
            raise ToolError("Could not reach Visualizer. Check the service or network.") from None
        job = read_job(response, self.base)
        if job["id"] != public_id:
            raise ToolError("Visualizer returned a different job ID.")
        return scrub(job, (self.key,))
