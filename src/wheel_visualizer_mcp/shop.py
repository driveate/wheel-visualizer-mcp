"""Select structured product facts supplied by a browser-capable host. No network I/O."""

import re
import unicodedata
from typing import Annotated
from urllib.parse import parse_qsl, urlencode, urlsplit

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import AfterValidator, Field, HttpUrl

from .client import Visualizer, scrub
from .inputs import Input, PhotoURL

PublicURL = Annotated[str, AfterValidator(PhotoURL.public_url)]
REQUIRED_RIM = ("bolt_pattern", "rim_diameter", "rim_width", "rim_offset", "cb")
PRODUCT_IDS = {"id", "product_id", "productid", "item_id", "sku", "variant", "variant_id"}


def plain_text(value: str) -> str:
    # Unicode category escapes in JSON Schema patterns break some MCP clients.
    if any(unicodedata.category(char) in {"Cc", "Cf"} for char in value):
        raise ValueError("Use plain product text without control or formatting characters.")
    return value


Fact = Annotated[str, Field(min_length=1, max_length=120, pattern=r"^[^<>]+$"), AfterValidator(plain_text)]


class Variant(Input):
    title: Fact
    sku: Fact | None = None
    finish: Fact | None = None
    price: Fact | None = None
    image_url: PublicURL | None = None
    bolt_pattern: (
        Annotated[
            str,
            Field(
                description="Bolt count x PCD in millimeters",
                pattern=r"^[0-9]{1,2}[xX×][0-9]{2,3}(?:[.][0-9]+)?$",
            ),
            AfterValidator(lambda value: value.lower().replace("×", "x")),
        ]
        | None
    ) = None
    rim_diameter: float | None = Field(None, ge=8, le=26)
    rim_width: float | None = Field(None, ge=2, le=14)
    rim_offset: int | None = Field(None, ge=-150, le=150)
    cb: float | None = Field(None, ge=52.1, le=225)


def canonical(url: str) -> str:
    parts = urlsplit(str(HttpUrl(url)))
    return parts._replace(query="", fragment="", path=parts.path.rstrip("/")).geturl()


def product_link(url: str) -> str:
    parts = urlsplit(str(HttpUrl(url)))
    identifiers = [
        (name, value)
        for name, value in parse_qsl(parts.query)
        if name.lower() in PRODUCT_IDS and re.fullmatch(r"[A-Za-z0-9._-]{1,80}", value)
    ]
    return parts._replace(query=urlencode(identifiers), fragment="").geturl()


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
        page = product_link(product_url)
        page_path = canonical(product_url)
        choices = []
        for i, row in enumerate(facts, 1):
            if "image_url" in row and canonical(row["image_url"]) == page_path:
                del row["image_url"]
            choices.append({"number": i, **row})
        if option is None and len(choices) > 1:
            return {"state": "choose_variant", "options": choices, "product_url": page}
        index = (option or 1) - 1
        if index >= len(choices):
            raise ToolError("Select one of the numbered variants.")
        row = choices[index]
        image = row.pop("image_url", None)
        rim = {k: row[k] for k in REQUIRED_RIM if k in row}
        missing = [k for k in REQUIRED_RIM if k not in rim]
        result = {
            "selection": row,
            "product_url": page,
            "rim": rim,
            "missing_rim_fields": missing,
            "rim_data_complete": not missing,
        }
        if not image:
            return {**result, "state": "need_photo"}
        shared = [
            j + 1
            for j, v in enumerate(variants)
            if j != index and v.image_url and canonical(v.image_url) == canonical(image)
        ]
        if shared and not photo_verified:
            return {**result, "state": "verify_photo", "candidate_photo": image, "shared_with": shared}
        return {**result, "state": "ready", "wheel": {"url": image}}
