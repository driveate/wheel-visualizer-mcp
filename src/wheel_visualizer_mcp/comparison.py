"""Compose a private, in-memory comparison of existing renders."""

import asyncio
import io
from typing import Annotated

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.tools import ToolResult
from fastmcp.utilities.types import Image as MCPImage
from PIL import Image, ImageDraw, ImageFont
from pydantic import Field

from .client import Visualizer, scrub
from .images import encode_jpeg, result_image
from .inputs import JOB_ID_PATTERN
from .uploads import photo


def original(path: str) -> Image.Image:
    data, _, _ = photo(path, "vehicle", True)
    with Image.open(io.BytesIO(data)) as image:
        if "A" in image.getbands():
            base = Image.new("RGB", image.size, "#202b37")
            base.paste(image, mask=image.getchannel("A"))
            return base
        return image.convert("RGB")


def caption_font():
    for face in ("DejaVuSans.ttf", "Arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"):
        try:
            return ImageFont.truetype(face, 23)
        except OSError:
            pass
    return ImageFont.load_default(size=23)


def sheet(photos, tiles):
    cols = 3 if len(photos) == 3 else 2
    width = 512 if cols == 3 else 768
    height = width * 2 // 3
    spacing = 12
    row = height + 60
    canvas = Image.new(
        "RGB",
        (cols * (width + spacing) + spacing, row * ((len(photos) + cols - 1) // cols) + spacing),
        "#111820",
    )
    draw = ImageDraw.Draw(canvas)
    font = caption_font()
    for i, (image, tile) in enumerate(zip(photos, tiles, strict=True)):
        x = spacing + (i % cols) * (width + spacing)
        y = spacing + (i // cols) * row
        draw.rectangle((x, y, x + width - 1, y + height - 1), fill="#202b37")
        image.thumbnail((width, height), Image.Resampling.LANCZOS)
        canvas.paste(image, (x + (width - image.width) // 2, y + (height - image.height) // 2))
        number = tile.get("number")
        caption = tile["label"]
        if number:
            draw.rounded_rectangle((x, y + height + 9, x + 34, y + height + 41), 7, fill="#9df4ca")
            draw.text((x + 17, y + height + 25), str(number), fill="#10252a", font=font, anchor="mm")
            x += 46
        suffix = ""
        if tile.get("quality") in ("economy", "full"):
            suffix = "  /  " + tile["quality"].title()
        while draw.textlength(caption + suffix, font=font) > width - 56:
            caption = caption[:-2] + "…"
        draw.text((x, y + height + 24), caption + suffix, fill="white", font=font, anchor="lm")
    return encode_jpeg(canvas)


def register_comparison(mcp: FastMCP, api: Visualizer):
    @mcp.tool(annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": True})
    async def visualizer_compare_renders(
        public_ids: Annotated[
            list[Annotated[str, Field(pattern=JOB_ID_PATTERN)]], Field(min_length=1, max_length=3)
        ],
        labels: Annotated[
            list[Annotated[str, Field(min_length=1, max_length=36, pattern=r"^[^\x00-\x1f]+$")]],
            Field(max_length=3),
        ]
        | None = None,
        original_path: str | None = None,
    ) -> ToolResult:
        """Compare 2–3 completed variants of one car, or 1–3 with an approved local original.
        Provide short non-secret labels in the same order. Numbering excludes the original. No creation.
        """
        if len(set(public_ids)) != len(public_ids) or (len(public_ids) == 1 and not original_path):
            raise ToolError("Use distinct jobs and at least two images including the optional original.")
        if labels is not None and len(labels) != len(public_ids):
            raise ToolError("Provide one label per job.")
        photos = []
        tiles = []
        if original_path:
            photos.append(await asyncio.to_thread(original, original_path))
            tiles.append({"label": "Original"})
        for n, public_id in enumerate(public_ids, 1):
            try:
                job = await api.get(public_id)
            except ToolError as error:
                raise ToolError(f"Option {n}. {error}") from None
            if job["status"] != "succeeded" or job.get("availability") != "available":
                state = job["status"] if job["status"] != "succeeded" else job.get("availability")
                state = state if state in ("failed", "queued", "processing", "expired") else "unavailable"
                raise ToolError(f"Option {n} is {state}. Use available results only.")
            try:
                photos.append(await result_image(api, job, 1024))
            except ToolError:
                raise ToolError(f"Option {n} has no usable JPEG. Refresh the job by ID.") from None
            label = scrub(labels[n - 1], api.secrets) if labels else f"Option {n}"
            tiles.append({"number": n, "id": public_id, "label": label, "quality": job.get("quality")})
        data = await asyncio.to_thread(sheet, photos, tiles)
        legend = "\n".join(f"{t.get('number', '–')}  {t['label']}" for t in tiles)
        return ToolResult(
            content=[legend, MCPImage(data=data, format="jpeg")], structured_content={"tiles": tiles}
        )
