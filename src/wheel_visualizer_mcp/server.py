from importlib.metadata import version
from typing import Annotated, Literal

import httpx
from fastmcp import FastMCP
from pydantic import Field

from .client import Visualizer
from .inputs import Attempt, Render

PAID = {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False, "openWorldHint": True}


def create_server(*, transport: httpx.AsyncBaseTransport | None = None) -> FastMCP:
    api = Visualizer(transport)
    mcp = FastMCP("wheel-visualizer-mcp", version=version("wheel-visualizer-mcp"), mask_error_details=True)

    @mcp.tool(annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": True})
    async def visualizer_get_render(
        public_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{22}$", description="Job ID from create")],
    ) -> dict:
        """Check one job. Wait a few seconds before polling queued or processing jobs again.
        Use image_url only while available. A successful job can expire. GET refreshes valid links.
        """
        return await api.get(public_id)

    @mcp.tool(annotations=PAID)
    async def visualizer_create_render(idempotency_key: Attempt, render: Render) -> dict:
        """Create one preview on the Wheel Size plan, only on explicit request.
        Each admitted POST including reuse consumes quota. Save the attempt ID first.
        Never retry automatically. Use visualizer_get_render with the returned id.
        """
        return await api.create(idempotency_key, render)

    @mcp.tool(annotations=PAID)
    async def visualizer_create_render_byok(
        idempotency_key: Attempt,
        render: Render,
        provider: Literal["openai", "gemini"],
        provider_model: Annotated[str | None, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")] = None,
    ) -> dict:
        """Create one preview billed to the user's provider. Use only on explicit BYOK request.
        Provider keys come from server configuration. Never ask for keys in chat.
        Save the attempt ID first. Each admitted POST costs quota. Never retry or switch billing
        automatically. Use visualizer_get_render with the returned id.
        """
        return await api.create(idempotency_key, render, provider, provider_model)

    return mcp


def main():
    create_server().run(transport="stdio", show_banner=False)
