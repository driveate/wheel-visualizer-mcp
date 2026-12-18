"""Read only opt-in local photos. Never send client filenames as upload names."""

import io
import os
import stat
from pathlib import Path

from fastmcp.exceptions import ToolError
from PIL import Image

MAX_BYTES = 3_000_000
MAX_PIXELS = 50_000_000
FORMATS = {"PNG": "png", "JPEG": "jpeg", "WEBP": "webp"}


def _read(root: Path, path: Path) -> bytes:
    if path.is_absolute() or ".." in path.parts or not path.name:
        raise ValueError
    if os.open not in os.supports_dir_fd:
        target = (root / path).resolve(strict=True)
        if not target.is_relative_to(root) or not target.is_file():
            raise ValueError
        with target.open("rb") as stream:
            return stream.read(MAX_BYTES + 1)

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
            return stream.read(MAX_BYTES + 1)
    finally:
        os.close(directory)


def upload(path: str, kind: str) -> tuple[str, bytes, str]:
    folder = os.getenv("VISUALIZER_IMAGE_DIR")
    if not folder or not Path(folder).is_absolute():
        raise ToolError("Set VISUALIZER_IMAGE_DIR to an absolute, dedicated photo directory or use URLs.")
    try:
        data = _read(Path(folder).resolve(strict=True), Path(path))
        if len(data) > MAX_BYTES:
            raise ValueError
        with Image.open(io.BytesIO(data), formats=list(FORMATS)) as image:
            if image.width * image.height > MAX_PIXELS:
                raise ValueError
            fmt = FORMATS[image.format]
            image.load()
    except (OSError, ValueError, RuntimeError, SyntaxError, Image.DecompressionBombError):
        raise ToolError(
            f"Check the {kind} image in VISUALIZER_IMAGE_DIR. Use a relative path to a "
            "JPEG, PNG or WebP file up to 3 MB and 50 megapixels."
        ) from None
    return f"{kind}.{fmt}", data, f"image/{fmt}"
