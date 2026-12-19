"""Typed MCP inputs and mapping onto the public Visualizer request."""

from ipaddress import ip_address
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, field_validator, model_validator

from .uploads import MAX_BYTES, photo, upload

JOB_ID_PATTERN = r"^[A-Za-z0-9_-]{22}$"
Slug = Annotated[str, Field(pattern=r"^[a-z0-9_-]{1,100}$")]
Attempt = Annotated[
    str,
    Field(
        pattern=r"^[A-Za-z0-9._:-]{1,128}$",
        description="Unique non-secret attempt ID, e.g. a UUID. Save it before calling. Never auto-retry.",
    ),
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class PhotoURL(Input):
    url: str = Field(description="Public HTTP(S) URL of a JPEG, PNG or WebP photo.")

    @field_validator("url")
    @classmethod
    def public_url(cls, value: str) -> str:
        parsed = TypeAdapter(HttpUrl).validate_python(value)
        if parsed.username or parsed.password or any(c.isspace() for c in value):
            raise ValueError("Use an HTTP(S) image link without credentials or spaces.")
        host = (parsed.host or "").strip("[]").rstrip(".")
        try:
            address = ip_address(host)
        except ValueError:
            if "." not in host or host.endswith((".localhost", ".local")):
                raise ValueError("Use a public hostname.") from None
        else:
            if not address.is_global or address.is_multicast:
                raise ValueError("Use a public IP address.")
        return value  # Keep signed query strings byte-for-byte.


class LocalPhoto(Input):
    prepare: bool = Field(False, description="Rotate, resize and strip metadata in memory before upload")

    path: str = Field(
        min_length=1, description="Relative to VISUALIZER_IMAGE_DIR. Only use authorized photos."
    )


class CatalogVehicle(Input):
    """Use slugs from Wheel Fitment. Choose a year or a generation. Specify body for ambiguous matches."""

    make: Slug
    model: Slug
    generation: Slug | None = None
    year: int | None = Field(default=None, ge=1900, le=2100)
    region: Slug | None = None
    modification: Slug | None = None
    body: Slug | None = None
    color: (
        Literal[
            "white", "black", "silver", "gray", "red", "blue", "green", "brown", "beige", "yellow", "orange"
        ]
        | None
    ) = None
    angle: Literal["front_three_quarter", "side", "rear_three_quarter"] | None = None

    @model_validator(mode="after")
    def one_identifier(self) -> Self:
        if (self.generation is None) == (self.year is None):
            raise ValueError("Choose exactly one of year or generation.")
        return self


class Render(Input):
    wheel: PhotoURL | LocalPhoto
    vehicle: CatalogVehicle | PhotoURL | LocalPhoto
    quality: Literal["economy", "full"] = "economy"
    custom_instructions: str | None = Field(
        None,
        max_length=500,
        pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f\x7f\uFFFE\uFFFF]*$",
        description="Optional styling preferences.",
    )
    force_regenerate: bool = Field(
        False, description="Only for a requested fresh generation with a new ID."
    )

    def preflight(self) -> dict:
        report = {"quality": self.quality, "submitted": False}
        for kind, source in (("wheel", self.wheel), ("vehicle", self.vehicle)):
            if isinstance(source, LocalPhoto):
                _, _, info = photo(source.path, kind, True)
                report[kind] = {
                    **info,
                    "prepare_on_create": source.prepare,
                    "needs_prepare": not source.prepare and info["original_bytes"] > MAX_BYTES,
                }
            elif isinstance(source, PhotoURL):
                report[kind] = {"source": "url", "downloaded": False}
            else:
                report[kind] = {"source": "catalog", "verified": False}
        return report

    def payload(self) -> tuple[dict, dict]:
        data = self.model_dump(exclude={"wheel", "vehicle"}, exclude_none=True)
        if not self.force_regenerate:
            data.pop("force_regenerate")
        files = {}
        for kind, source in (("wheel", self.wheel), ("vehicle", self.vehicle)):
            if isinstance(source, CatalogVehicle):
                data.update(source.model_dump(exclude_none=True))
            elif isinstance(source, PhotoURL):
                data[f"{kind}_image_url"] = source.url
            else:
                files[f"{kind}_image"] = upload(source.path, kind, source.prepare)
        return data, files
