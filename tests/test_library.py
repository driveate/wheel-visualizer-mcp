import httpx
import pytest
from conftest import JOB, KEY, PROVIDER
from fastmcp.exceptions import ToolError
from test_create import CREATE, inputs

HISTORY = "visualizer_history"
EDIT = "visualizer_update_history"


def created(_):
    return httpx.Response(202, json={"data": {"id": JOB, "billing_mode": "included", "status": "queued"}})


async def call(server, tool_name, **kwargs):
    return (await server.call_tool(tool_name, kwargs)).structured_content


async def test_local_history_disabled(api):
    server = api(created)
    with pytest.raises(ToolError, match="VISUALIZER_DATA_DIR"):
        await call(server, HISTORY)
    assert not api.requests


async def test_local_history_survives_restart_and_filters(api, monkeypatch, tmp_path):
    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VISUALIZER_OPENAI_API_KEY", PROVIDER)
    server = api(created)
    assert not (await call(server, HISTORY))["items"] and not list(tmp_path.iterdir())
    result = await call(
        server, CREATE, **inputs(wheel={"url": "https://images.example.org/wheel?secret=test"})
    )
    assert result["id"] == JOB
    server = api(created)
    assert not (await call(server, HISTORY, favorites_only=True))["items"]
    await call(server, EDIT, public_id=JOB, label="Бронза", favorite=True)
    (item,) = (await call(server, HISTORY, favorites_only=True))["items"]
    assert item["id"] == JOB and item["label"] == "Бронза" and item["favorite"]
    for file in tmp_path.rglob("*"):
        if file.is_file():
            for private in (KEY, PROVIDER, "secret=test"):
                assert private.encode() not in file.read_bytes()
    monkeypatch.setenv("WHEELSIZE_API_KEY", "another")
    assert (await call(api(created), HISTORY))["items"] == []
    await call(server, EDIT, public_id=JOB, remove=True)
    assert (await call(server, HISTORY))["items"] == []
    assert len(api.requests) == 1


async def test_disk_error_keeps_paid_job(api, monkeypatch, tmp_path):
    bad = tmp_path / "existing"
    bad.write_text("protected")
    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(bad))
    job = await call(api(created), CREATE, **inputs())
    assert len(api.requests) == 1 and job["id"] == JOB and job["history_warning"]
    assert bad.read_text() == "protected"


SAVE = "visualizer_save_render"


async def test_save_original_once_without_overwrite(api, monkeypatch, tmp_path):
    from test_preview import jpeg, ready

    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(tmp_path))
    data = jpeg()
    responses = iter([ready(), httpx.Response(200, content=data)])
    server = api(lambda _: next(responses))
    result = await call(server, SAVE, public_id=JOB)
    path = tmp_path / result["relative_path"]
    assert path.read_bytes() == data
    path.write_bytes(b"existing file")
    with pytest.raises(ToolError, match="already"):
        await call(server, SAVE, public_id=JOB)
    assert path.read_bytes() == b"existing file" and len(api.requests) == 2
    assert all(r.method == "GET" for r in api.requests)


async def test_save_disabled_never_downloads(api):
    with pytest.raises(ToolError, match="VISUALIZER_DATA_DIR"):
        await call(api(created), SAVE, public_id=JOB)
    assert not api.requests


async def test_expired_does_not_write(api, monkeypatch, tmp_path):
    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(tmp_path))
    server = api(
        lambda _: httpx.Response(
            200, json={"data": {"id": JOB, "status": "succeeded", "availability": "expired"}}
        )
    )
    with pytest.raises(ToolError, match="expired"):
        await call(server, SAVE, public_id=JOB)
    assert len(api.requests) == 1 and not list(tmp_path.rglob("*.jpg"))


GARAGE = "visualizer_garage"
CHANGE = "visualizer_update_garage"


async def test_named_car_round_trip_to_create(api, tmp_path, monkeypatch):
    from test_create import CAR

    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(tmp_path))
    server = api(created)
    assert (await call(server, GARAGE))["vehicles"] == []
    await call(server, CHANGE, action="add", name="Ауди", vehicle=CAR)
    await call(server, CHANGE, action="rename", name="Ауди", new_name="Моя машина")
    record = await call(api(created), GARAGE, name="Моя машина")
    assert record["vehicle"] == CAR and not api.requests
    await call(server, CREATE, **inputs(vehicle=record["vehicle"]))
    await call(server, CHANGE, action="remove", name="Моя машина")
    assert (await call(server, GARAGE))["vehicles"] == [] and len(api.requests) == 1


async def test_garage_confines_photos_and_does_not_copy(api, tmp_path, monkeypatch):
    from fastmcp.exceptions import ValidationError
    from PIL import Image

    images = tmp_path / "input"
    images.mkdir()
    Image.new("RGB", (90, 60)).save(images / "car.jpg")
    data = tmp_path / "data"
    monkeypatch.setenv("VISUALIZER_IMAGE_DIR", str(images))
    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(data))
    server = api(created)
    for bad in ({"path": "../test.jpg"}, {"url": "https://example.org/photo.jpg"}):
        with pytest.raises((ToolError, ValidationError)):
            await call(server, CHANGE, action="add", name="Test", vehicle=bad)
    await call(server, CHANGE, action="add", name="Test", vehicle={"path": "car.jpg"})
    with pytest.raises(ToolError):
        await call(server, CHANGE, action="add", name="Test", vehicle={"path": "car.jpg"})
    assert not list(data.rglob("*.jpg"))
    (images / "car.jpg").unlink()
    with pytest.raises(ToolError):
        await call(server, GARAGE, name="Test")
    assert not api.requests


async def test_history_recovery_and_no_files_for_missing_job(api, monkeypatch, tmp_path):
    root = tmp_path / "profile" / "data"
    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(root))
    server = api(created)
    with pytest.raises(ToolError):
        await call(server, EDIT, public_id=JOB, favorite=True)
    assert not root.exists()
    result = await call(server, CREATE, **inputs())
    assert "history_warning" not in result
    (database,) = root.rglob("*.sqlite3")
    database.write_bytes(b"")
    assert (await call(server, HISTORY))["items"] == []


async def test_garage_name_normalized_before_any_lookup(api, monkeypatch, tmp_path):
    from test_create import CAR

    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(tmp_path))
    server = api(created)
    with pytest.raises(ToolError, match="URLs"):
        await call(server, GARAGE, name="https://example.org")
    await call(server, CHANGE, action="add", name="Test", vehicle=CAR)
    assert (await call(server, GARAGE, name=" Test "))["name"] == "Test"
    assert not api.requests


async def test_reading_history_only_library_is_side_effect_free(api, monkeypatch, tmp_path):
    import sqlite3
    from contextlib import closing

    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(tmp_path))
    server = api(created)
    await call(server, CREATE, **inputs())
    (database,) = tmp_path.rglob("*.sqlite3")
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("DROP TABLE garage")
    previous = database.read_bytes()
    assert await call(server, GARAGE) == {"vehicles": []}
    assert database.read_bytes() == previous
    assert (await call(server, HISTORY))["items"][0]["id"] == JOB


async def test_export_rejects_file_as_library_before_download(api, monkeypatch, tmp_path):
    root = tmp_path / "data"
    root.write_text("keep")
    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(root))
    with pytest.raises(ToolError, match="directory"):
        await call(api(created), SAVE, public_id=JOB)
    assert not api.requests and root.read_text() == "keep"


async def test_shared_writable_library_does_not_accept_data(api, monkeypatch, tmp_path):
    import os

    if os.name != "posix":
        pytest.skip("POSIX permissions")
    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(tmp_path))
    tmp_path.chmod(0o777)
    server = api(created)
    with pytest.raises(ToolError, match="private"):
        await call(server, HISTORY)
    result = await call(server, CREATE, **inputs())
    assert result["id"] == JOB and result["history_warning"]
    assert len(api.requests) == 1 and not list(tmp_path.iterdir())


@pytest.mark.parametrize("link", ["symlink", "hardlink"])
async def test_external_database_links_never_touched(api, monkeypatch, tmp_path, link):
    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(tmp_path / "data"))
    server = api(created)
    await call(server, CREATE, **inputs())
    (database,) = tmp_path.rglob("*.sqlite3")
    outside = database.rename(tmp_path / "keep.db")
    previous = outside.read_bytes()
    if link == "symlink":
        database.symlink_to(outside)
    else:
        database.hardlink_to(outside)
    with pytest.raises(ToolError):
        await call(server, EDIT, public_id=JOB, label="new")
    assert outside.read_bytes() == previous


@pytest.mark.parametrize("inaccessible", ["parent", "scope"])
async def test_losing_library_access_does_not_expose_paths_or_download(
    api, monkeypatch, tmp_path, inaccessible
):
    import os

    if os.name != "posix" or os.geteuid() == 0:
        pytest.skip("Requires POSIX permissions for an unprivileged user")
    root = tmp_path / "private" / "library"
    monkeypatch.setenv("VISUALIZER_DATA_DIR", str(root))
    server = api(created)
    await call(server, CREATE, **inputs())
    folder = root.parent if inaccessible == "parent" else next(root.iterdir())
    mode = folder.stat().st_mode
    folder.chmod(0)
    try:
        with pytest.raises(ToolError, match="directory") as error:
            await call(server, SAVE, public_id=JOB)
        assert str(folder) not in str(error.value)
        assert len(api.requests) == 1
    finally:
        folder.chmod(mode)
