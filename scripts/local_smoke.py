"""Opt-in Economy acceptance via the installed CLI and local Docker demo only."""

import argparse
import asyncio
import io
import os
import shutil
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from PIL import Image

ORIGIN = "http://127.0.0.1:8099"


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--wheel", required=True)
    parser.add_argument("--vehicle", help="Relative photo path. Omit for a catalog Audi Q8.")
    parser.add_argument("--byok", choices=["openai", "gemini"])
    parser.add_argument("--accept-one-paid-render", action="store_true", required=True)
    options = parser.parse_args()

    env = {
        "WHEELSIZE_API_KEY": "demo-key",
        "VISUALIZER_API_BASE_URL": ORIGIN,
        "VISUALIZER_IMAGE_DIR": str(options.images.resolve(strict=True)),
    }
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
    async with Client(StdioTransport(shutil.which("wheel-visualizer-mcp"), [], env=env)) as client:
        job = (await client.call_tool(create, args)).structured_content
        print("Job", job["id"], job["billing_mode"], "reused", job["reused"], flush=True)
        assert not job["reused"]
        for _ in range(45):
            await asyncio.sleep(4)
            job = (
                await client.call_tool("visualizer_get_render", {"public_id": job["id"]})
            ).structured_content
            if job["status"] in ("failed", "succeeded"):
                break
        if job["status"] != "succeeded":
            raise RuntimeError((job["status"], job.get("error")))
        assert job["availability"] == "available" and job["quality"] == "economy"
        assert job["billing_mode"] == ("byok" if options.byok else "included")
        link = job["image_url"]
        assert urlsplit(link).netloc == urlsplit(ORIGIN).netloc
        async with httpx.AsyncClient(trust_env=False) as download:
            response = await download.get(link)
            assert response.status_code == 200
            with Image.open(io.BytesIO(response.content)) as image:
                assert image.format == "JPEG"
                image.load()
                print(image.format, image.size, job["generation_model"], job["estimated_generation_usd"])


if __name__ == "__main__":
    asyncio.run(main())
