"""Follow an existing render using the caller's time budget."""

import asyncio
import json

from fastmcp import Context
from fastmcp.exceptions import ToolError
from fastmcp.tools import ToolResult
from fastmcp.utilities.types import Image

from .client import Visualizer
from .images import encode_jpeg, result_image


async def wait_for_job(api: Visualizer, public_id: str, deadline: float, ctx: Context) -> dict:
    job = {"id": public_id, "status": None, "image_url": None}
    transitions = 0
    try:
        async with asyncio.timeout_at(deadline):
            while True:
                previous = job["status"]
                job = await api.get(public_id)
                if job["status"] != previous:
                    transitions += 1
                    await ctx.report_progress(transitions, message=job["status"])
                if job["status"] in ("failed", "succeeded"):
                    return {**job, "timed_out": False}
                await asyncio.sleep(3)
    except TimeoutError:
        return {**job, "timed_out": True}


async def wait_result(
    api: Visualizer, public_id: str, deadline: float, ctx: Context, preview: bool
) -> ToolResult:
    job = await wait_for_job(api, public_id, deadline, ctx)
    blocks = []
    job["preview"] = "skipped"
    if preview and job.get("image_url") and not job["timed_out"]:
        try:
            async with asyncio.timeout_at(deadline):
                thumb = await result_image(api, job, 1024)
                data = await asyncio.to_thread(encode_jpeg, thumb)
                blocks.append(Image(data=data, format="jpeg"))
                job["preview"] = "included"
        except (ToolError, TimeoutError):
            job["preview"] = "unavailable"
    return ToolResult(content=[json.dumps(job, ensure_ascii=False), *blocks], structured_content=job)
