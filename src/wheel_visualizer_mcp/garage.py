"""Named vehicle inputs in the operator-enabled local library."""

import sqlite3
from typing import Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import TypeAdapter

from .client import scrub
from .inputs import CatalogVehicle, LocalPhoto
from .library import LOCAL_EDIT, LOCAL_READ, Label, Library
from .uploads import photo

Vehicle = CatalogVehicle | LocalPhoto
VEHICLE = TypeAdapter(Vehicle)


def checked_vehicle(library: Library, vehicle: Vehicle):
    payload = vehicle.model_dump(exclude_defaults=True)
    if scrub(payload, library.api.secrets) != payload:
        raise ToolError("Use a short vehicle reference without secrets.")
    if isinstance(vehicle, LocalPhoto):
        photo(vehicle.path, "vehicle", vehicle.prepare)
    return payload


def register_garage(mcp: FastMCP, library: Library):
    @mcp.tool(annotations=LOCAL_READ)
    def visualizer_garage(name: Label | None = None) -> dict:
        """List saved car names or load one validated vehicle for render.vehicle. No API request."""
        if name is not None:
            name = library.safe_label(name)
        with library.connection() as db:
            has_garage = (
                db is not None
                and db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='garage'"
                ).fetchone()
            )
            if name is None:
                return {
                    "vehicles": []
                    if not has_garage
                    else [row[0] for row in db.execute("SELECT name FROM garage ORDER BY name")]
                }
            row = (
                db.execute("SELECT vehicle FROM garage WHERE name=?", (name,)).fetchone()
                if has_garage
                else None
            )
            if not row:
                raise ToolError(
                    "Unknown garage name. List the garage without a name to see available cars."
                )
            vehicle = VEHICLE.validate_json(row[0])
        return {"name": name, "vehicle": checked_vehicle(library, vehicle)}

    @mcp.tool(annotations=LOCAL_EDIT)
    def visualizer_update_garage(
        action: Literal["add", "rename", "remove"],
        name: Label,
        vehicle: Vehicle | None = None,
        new_name: Label | None = None,
    ) -> dict:
        """Add a catalog car or local photo reference, rename it or remove it on request.
        Add takes vehicle. Rename takes new_name. Never copies or deletes photo files.
        """
        library.folder()
        name = library.safe_label(name)
        if (vehicle is not None) != (action == "add") or (new_name is not None) != (action == "rename"):
            raise ToolError("Supply vehicle only for add and new_name only for rename.")
        if vehicle is not None:
            checked_vehicle(library, vehicle)
        if new_name is not None:
            new_name = library.safe_label(new_name)
        with library.connection(write=True, existing=action != "add") as db:
            try:
                if action == "add":
                    cursor = db.execute(
                        "INSERT INTO garage VALUES (?,?)",
                        (name, vehicle.model_dump_json(exclude_defaults=True)),
                    )
                elif action == "rename":
                    cursor = db.execute("UPDATE garage SET name=? WHERE name=?", (new_name, name))
                else:
                    cursor = db.execute("DELETE FROM garage WHERE name=?", (name,))
                if not cursor.rowcount:
                    raise ToolError("Unknown garage name.")
            except sqlite3.IntegrityError:
                raise ToolError("That garage name is in use. Choose another.") from None
        return {"name": new_name or name, "action": action}
