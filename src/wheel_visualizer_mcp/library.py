"""An optional private library for one local user and one Visualizer application."""

import asyncio
import hashlib
import os
import sqlite3
import stat
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Annotated

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from PIL import Image
from pydantic import Field

from .client import Visualizer, scrub
from .images import decode_jpeg, result_bytes
from .inputs import JOB_ID_PATTERN

LOCAL_READ = {"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False}
LOCAL_EDIT = {
    "readOnlyHint": False,
    "idempotentHint": False,
    "destructiveHint": True,
    "openWorldHint": False,
}
JobID = Annotated[str, Field(pattern=JOB_ID_PATTERN)]
Label = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f]+$")]


def _private(info: os.stat_result, forbidden: int = 0o077) -> bool:
    return os.name != "posix" or (info.st_uid == os.geteuid() and not info.st_mode & forbidden)


def _database_file(path: Path, create: bool) -> bool:
    if create:
        flags = os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        try:
            os.close(os.open(path, flags, 0o600))
        except FileExistsError:
            pass
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not _private(info):
        raise ToolError("Use a private database file without symlinks or extra hard links.")
    return create or info.st_size > 0


class Library:
    def __init__(self, api: Visualizer):
        self.api = api
        folder = os.getenv("VISUALIZER_DATA_DIR")
        self.root = Path(folder) if folder else None

    def folder(self, write=False):
        if not self.root or not self.root.is_absolute():
            raise ToolError("Set VISUALIZER_DATA_DIR to a dedicated absolute directory for this user.")
        if not self.api.key:
            raise ToolError("Set WHEELSIZE_API_KEY to select the application library.")
        scope = hashlib.sha256(f"{self.api.base}\0{self.api.key}".encode()).hexdigest()[:24]
        folder = self.root / scope
        try:
            for directory in (self.root, folder):
                if write:
                    directory.mkdir(mode=0o700, parents=directory == self.root, exist_ok=True)
                try:
                    info = directory.lstat()
                except FileNotFoundError:
                    break
                forbidden = 0o022 if directory == self.root else 0o077
                if not stat.S_ISDIR(info.st_mode) or not _private(info, forbidden):
                    raise ToolError("Choose a private data directory without symlinks.")
        except OSError:
            raise ToolError("Check the private data directory.") from None
        return folder

    def safe_label(self, label: str) -> str:
        text = label.strip()
        if not text or "://" in text or scrub(text, self.api.secrets) != text:
            raise ToolError("Use a short non-secret name without URLs.")
        return text

    @contextmanager
    def connection(self, write=False, existing=False):
        try:
            path = self.folder(write and not existing) / "library.sqlite3"
            if not _database_file(path, create=write and not existing):
                if existing:
                    raise ToolError("No matching local record.")
                yield None
                return
            uri = path.as_uri() + ("?mode=rw" if write else "?mode=ro")
            with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db, db:
                db.row_factory = sqlite3.Row
                if write:
                    db.execute("""CREATE TABLE IF NOT EXISTS history(
                        id TEXT PRIMARY KEY, billing TEXT, quality TEXT,
                        label TEXT DEFAULT '', favorite INTEGER DEFAULT 0,
                        created TEXT DEFAULT CURRENT_TIMESTAMP)""")
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS garage(name TEXT PRIMARY KEY, vehicle TEXT NOT NULL)"
                    )
                yield db
        except (OSError, sqlite3.Error, ValueError):
            raise ToolError("Local library unavailable. Check the private data directory.") from None

    def record(self, public_id, billing, quality):
        with self.connection(write=True) as db:
            db.execute(
                "INSERT OR IGNORE INTO history(id,billing,quality) VALUES(?,?,?)",
                (public_id, billing, quality),
            )

    async def remember(self, job, quality, byok=False):
        if self.root:
            try:
                await asyncio.to_thread(self.record, job["id"], "byok" if byok else "included", quality)
            except Exception:
                # Never lose an acknowledged paid job to a local storage failure.
                job["history_warning"] = (
                    "Job accepted. Local history unavailable. Keep this ID and do not resubmit."
                )
        return job


def register_history(mcp: FastMCP, library: Library):
    @mcp.tool(annotations=LOCAL_READ)
    def visualizer_history(
        favorites_only: bool = False,
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> dict:
        """List local job IDs newest first. Use wait or GET for current status and a fresh link."""
        with library.connection() as db:
            if db is None:
                return {"items": []}
            rows = db.execute(
                """SELECT * FROM history WHERE (?=0 OR favorite=1)
                               ORDER BY created DESC,rowid DESC LIMIT ? OFFSET ?""",
                (favorites_only, limit, offset),
            )
            return {"items": [{**row, "favorite": bool(row["favorite"])} for row in rows]}

    @mcp.tool(annotations=LOCAL_EDIT)
    def visualizer_update_history(
        public_id: JobID,
        label: Label | None = None,
        favorite: Annotated[bool | None, Field(strict=True)] = None,
        remove: Annotated[bool, Field(strict=True)] = False,
    ) -> dict:
        """Label or favorite a job. Remove only on request. Keeps the JPEG and remote job."""
        if remove == (label is not None or favorite is not None):
            raise ToolError("Choose removal alone, or change label and/or favorite.")
        if label is not None:
            label = library.safe_label(label)
        with library.connection(write=True, existing=True) as db:
            if remove:
                cursor = db.execute("DELETE FROM history WHERE id=?", (public_id,))
            else:
                cursor = db.execute(
                    """UPDATE history SET label=COALESCE(?,label),
                                    favorite=COALESCE(?,favorite) WHERE id=?""",
                    (label, favorite, public_id),
                )
            if not cursor.rowcount:
                raise ToolError("Unknown local job.")
        return {"id": public_id, "removed": remove}


def _save_copy(library: Library, public_id: str, data: bytes) -> str:
    # Publish a complete file in one step, without replacing another writer's result.
    try:
        decode_jpeg(data)
        folder = library.folder(write=True)
        target = folder / f"wheel-{public_id}.jpg"
        with tempfile.NamedTemporaryFile(dir=folder) as temp:
            temp.write(data)
            temp.flush()
            os.link(temp.name, target)
        return target.relative_to(library.root).as_posix()
    except FileExistsError:
        raise ToolError("The JPEG already exists. Kept the existing file.") from None
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ToolError("Could not verify and save the JPEG. Check the data directory.") from None


def register_export(mcp: FastMCP, library: Library):
    @mcp.tool(
        annotations={
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        }
    )
    async def visualizer_save_render(public_id: JobID) -> dict:
        """On explicit request, save a single original JPEG under VISUALIZER_DATA_DIR.
        Never overwrites a file. Only downloads an existing available job.
        """
        folder = library.folder()
        target = folder / f"wheel-{public_id}.jpg"
        try:
            target.lstat()
        except FileNotFoundError:
            pass
        except OSError:
            raise ToolError("Check the private data directory.") from None
        else:
            raise ToolError("The JPEG already exists. Kept the existing file.")
        job = await library.api.get(public_id)
        if job.get("availability") == "expired":
            raise ToolError("The JPEG has expired.")
        data = await result_bytes(library.api, job)
        name = await asyncio.to_thread(_save_copy, library, public_id, data)
        return {"id": public_id, "relative_path": name, "bytes": len(data)}
