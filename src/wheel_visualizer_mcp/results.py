"""Follow an existing render using the caller's time budget."""

import asyncio

from fastmcp import Context

from .client import Visualizer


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
