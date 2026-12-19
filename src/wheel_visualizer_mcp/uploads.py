"""Read only opt-in local photos. Never send client filenames as upload names."""

import io
import os
import stat
from pathlib import Path

from fastmcp.exceptions import ToolError
from PIL import Image, ImageOps

MAX_SOURCE_BYTES = 25_000_000
MAX_BYTES = 3_000_000
MAX_PIXELS = 50_000_000
FORMATS = {"PNG": "png", "JPEG": "jpeg", "WEBP": "webp"}


def _read(root: Path, path: Path, limit: int) -> bytes:
    if path.anchor or ".." in path.parts or not path.name:
        raise ValueError
    if os.open not in os.supports_dir_fd:
        target = (root / path).resolve(strict=True)
        if not target.is_relative_to(root) or not target.is_file():
            raise ValueError
        with target.open("rb") as stream:
            return stream.read(limit + 1)

    # Anchor each lookup to the previous directory descriptor. A symlink
    # swap after validation cannot redirect a later open outside the root.
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError
            return stream.read(limit + 1)
    finally:
        os.close(directory)


def _optimize(image: Image.Image) -> tuple[bytes, str]:
    ImageOps.exif_transpose(image, in_place=True)
    alpha = "A" in image.getbands() or "transparency" in image.info
    image = image.convert("RGBA" if alpha else "RGB")
    if alpha and image.getchannel("A").getextrema()[0] == 255:
        image = image.convert("RGB")
        alpha = False
    image.info.clear()
    image.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
    fmt = "png" if alpha else "jpeg"
    for edge in (2048, 1600, 1280, 960, 720):
        resized = image.copy()
        resized.thumbnail((edge, edge), Image.Resampling.LANCZOS)
        output = io.BytesIO()
        resized.save(output, format=fmt, quality=88)
        if output.tell() <= MAX_BYTES:
            return output.getvalue(), fmt
    raise ToolError("Choose a smaller photo.")


def photo(path: str, kind: str, prepare: bool) -> tuple[bytes, str, dict]:
    folder = os.getenv("VISUALIZER_IMAGE_DIR")
    if not folder or not Path(folder).is_absolute():
        raise ToolError("Set VISUALIZER_IMAGE_DIR to an absolute, dedicated photo directory or use URLs.")
    limit = MAX_SOURCE_BYTES if prepare else MAX_BYTES
    try:
        data = _read(Path(folder).resolve(strict=True), Path(path), limit)
        if len(data) > limit:
            raise ValueError
        with Image.open(io.BytesIO(data), formats=list(FORMATS)) as image:
            if image.width * image.height > MAX_PIXELS:
                raise ValueError
            if getattr(image, "is_animated", False):
                raise ToolError("Choose a still image instead of an animation.")
            fmt = FORMATS[image.format]
            info = {"source": "local", "original_bytes": len(data), "original_size": list(image.size)}
            if prepare:
                data, fmt = _optimize(image)
                with Image.open(io.BytesIO(data)) as prepared:
                    info.update(size=list(prepared.size), format=fmt, bytes=len(data))
            else:
                image.load()
            return data, fmt, info
    except (OSError, ValueError, RuntimeError, SyntaxError, Image.DecompressionBombError):
        raise ToolError(
            f"Check the {kind} image in VISUALIZER_IMAGE_DIR. Use a relative path to a "
            f"JPEG, PNG or WebP file up to {limit // 1_000_000} MB and 50 megapixels."
        ) from None


def upload(path: str, kind: str, prepare: bool = False) -> tuple[str, bytes, str]:
    data, fmt, _ = photo(path, kind, prepare)
    return f"{kind}.{fmt}", data, f"image/{fmt}"
