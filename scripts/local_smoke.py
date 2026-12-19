"""Verify an existing result or create one Economy render on the local Docker demo."""

import argparse
import asyncio
import io
import os
import shutil
import uuid
from pathlib import Path

import httpx
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from fastmcp.exceptions import ToolError
from PIL import Image

ORIGIN = "http://127.0.0.1:8099"
POLL_SECONDS = 4


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--job-id", help="Check a job once and decode its JPEG. GET only.")
    mode.add_argument("--accept-one-paid-render", action="store_true", help="Authorize one new job.")
    parser.add_argument("--images", type=Path)
    parser.add_argument("--wheel")
    parser.add_argument("--vehicle", help="Relative photo path. Omit for a catalog Audi Q8.")
    parser.add_argument("--byok", choices=["openai", "gemini"])
    options = parser.parse_args()
    if options.accept_one_paid_render:
        if not options.images or not options.wheel:
            parser.error("--accept-one-paid-render requires --images and --wheel")
    elif any(v is not None for v in (options.images, options.wheel, options.vehicle, options.byok)):
        parser.error("--job-id cannot be combined with creation options")
    return options


def demo_client(**settings):
    env = {"WHEELSIZE_API_KEY": "demo-key", "VISUALIZER_API_BASE_URL": ORIGIN, **settings}
    return Client(StdioTransport(shutil.which("wheel-visualizer-mcp"), [], env=env))


async def get_job(client, job_id):
    return (await client.call_tool("visualizer_get_render", {"public_id": job_id})).structured_content


async def create_and_wait(options):
    env = {"VISUALIZER_IMAGE_DIR": str(options.images.resolve(strict=True))}
    async with httpx.AsyncClient(trust_env=False) as demo:
        bootstrap = await demo.get(f"{ORIGIN}/v2/visualizer/openapi/")
        bootstrap.raise_for_status()
        env["VISUALIZER_LOCAL_CSRF_TOKEN"] = demo.cookies["csrftoken"]
    vehicle = {"make": "audi", "model": "q8", "generation": "991d912445", "body": "5a23ed9882"}
    if options.vehicle:
        vehicle = {"path": options.vehicle}
    attempt = str(uuid.uuid4())
    args = {
        "idempotency_key": attempt,
        "render": {
            "wheel": {"path": options.wheel},
            "vehicle": vehicle,
            "quality": "economy",
            "force_regenerate": True,
        },
    }
    create = "visualizer_create_render"
    if options.byok:
        name = f"VISUALIZER_{options.byok.upper()}_API_KEY"
        env[name] = os.environ[name]
        args["provider"] = options.byok
        create += "_byok"

    print("Attempt", attempt, flush=True)
    async with demo_client(**env) as client:
        job = (await client.call_tool(create, args)).structured_content
        print("Job", job["id"], job["billing_mode"], "reused", job["reused"], flush=True)
        if job["reused"]:
            raise RuntimeError("Expected a fresh job, got a reused result.")
        for _ in range(45):
            await asyncio.sleep(POLL_SECONDS)
            job = await get_job(client, job["id"])
            if job["status"] in ("failed", "succeeded"):
                break
        return job


async def main():
    options = parse_args()
    if options.accept_one_paid_render:
        job = await create_and_wait(options)
    else:
        async with demo_client() as client:
            job = await get_job(client, options.job_id)
    if job["status"] != "succeeded":
        raise RuntimeError(f"Job {job['id']} is {job['status']}.")
    if job.get("availability") != "available":
        raise RuntimeError(f"JPEG for job {job['id']} is {job.get('availability', 'unavailable')}.")
    if options.accept_one_paid_render:
        expected = "byok" if options.byok else "included"
        if job.get("quality") != "economy" or job.get("billing_mode") != expected:
            raise RuntimeError(f"Expected an Economy job with {expected} billing.")
    link = job.get("image_url")
    if not link or not link.startswith(f"{ORIGIN}/v2/visualizer/objects/"):
        raise RuntimeError("Missing or unexpected local JPEG link.")
    async with httpx.AsyncClient(trust_env=False) as download:
        response = await download.get(link)
        if response.status_code != 200:
            raise RuntimeError(f"JPEG download returned HTTP {response.status_code}.")
        with Image.open(io.BytesIO(response.content)) as image:
            if image.format != "JPEG":
                raise RuntimeError("Expected a JPEG result.")
            image.load()
            print(
                image.format,
                image.size,
                job.get("generation_model") or "unknown model",
                job.get("estimated_generation_usd") or "no estimate",
            )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (RuntimeError, ToolError) as exc:
        raise SystemExit(str(exc)) from None
