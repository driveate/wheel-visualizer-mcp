"""Select structured product facts supplied by a browser-capable host. No network I/O."""

from typing import Annotated
from urllib.parse import urldefrag

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import AfterValidator, Field, HttpUrl

from .client import Visualizer, scrub
from .inputs import Input, PhotoURL

PublicURL = Annotated[str, AfterValidator(PhotoURL.public_url)]
Fact = Annotated[str, Field(min_length=1, max_length=120, pattern=r"^[^<>\x00-\x1f]+$")]
REQUIRED_RIM = ("bolt_pattern", "rim_diameter", "rim_width")


class Variant(Input):
    title: Fact
    sku: Fact | None = None
    finish: Fact | None = None
    price: Fact | None = None
    image_url: PublicURL | None = None
    bolt_pattern: Annotated[str, Field(pattern=r"^[0-9]{1,2}x[0-9]{2,3}(?:[.][0-9]+)?$")] | None = None
    rim_diameter: float | None = Field(None, ge=8, le=26)
    rim_width: float | None = Field(None, ge=2, le=14)
    rim_offset: int | None = Field(None, ge=-150, le=150)
    cb: float | None = Field(None, ge=52.1, le=225)


def canonical(url: str) -> str:
    return urldefrag(str(HttpUrl(url))).url


def register_shop(mcp: FastMCP, api: Visualizer):
    @mcp.tool(annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False})
    def visualizer_select_product(
        product_url: PublicURL,
        variants: Annotated[list[Variant], Field(min_length=1, max_length=20)],
        option: Annotated[int | None, Field(strict=True, ge=1)] = None,
        photo_verified: Annotated[bool, Field(strict=True)] = False,
    ) -> dict:
        """Check browser-supplied wheel variants locally. Pass only facts from the selected listing.
        Numbers start at 1. Confirm shared images before setting photo_verified. No fetching or purchases.
        A ready result supplies a candidate wheel photo, never a fitment verdict or authority to create.
        """
        facts = [item.model_dump(exclude_none=True) for item in variants]
        values = [product_url, *(v for row in facts for v in row.values() if isinstance(v, str))]
        if any(scrub(v, api.secrets, "image_url") != v for v in values):
            raise ToolError("Remove credentials from product data.")
        choices = [
            {"number": i, **{k: v for k, v in row.items() if k != "image_url"}}
            for i, row in enumerate(facts, 1)
        ]
        if option is None and len(choices) > 1:
            return {"state": "choose_variant", "options": choices, "product_url": product_url}
        index = (option or 1) - 1
        if index >= len(choices):
            raise ToolError("Select one of the numbered variants.")
        row = choices[index]
        rim = {k: row[k] for k in (*REQUIRED_RIM, "rim_offset", "cb") if k in row}
        result = {
            "selection": row,
            "product_url": product_url,
            "rim": rim,
            "missing_rim_fields": [k for k in REQUIRED_RIM if k not in rim],
        }
        image = variants[index].image_url
        if not image or canonical(image) == canonical(product_url):
            return {**result, "state": "need_photo"}
        if not photo_verified and any(
            j != index and v.image_url and canonical(v.image_url) == canonical(image)
            for j, v in enumerate(variants)
        ):
            return {**result, "state": "verify_photo"}
        return {**result, "state": "ready", "wheel": {"url": image}}
