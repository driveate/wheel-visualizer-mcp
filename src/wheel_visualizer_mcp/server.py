from importlib.metadata import version
from typing import Annotated

import httpx
from fastmcp import FastMCP
from pydantic import Field

from .client import Visualizer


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

    return mcp


def main():
    create_server().run(transport="stdio", show_banner=False)
