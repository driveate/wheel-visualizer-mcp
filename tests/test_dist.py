"""Check privacy even in a source tree with no Git ignore rules."""

import shutil
import subprocess
import tarfile
import zipfile

import check_dist
import pytest


def test_build_excludes_private_files_without_git(tmp_path):
    for name in ("pyproject.toml", "README.md"):
        shutil.copyfile(check_dist.ROOT / name, tmp_path / name)
    package = tmp_path / "src/wheel_visualizer_mcp"
    package.mkdir(parents=True)
    (package / "__init__.py").touch()
    for folder in (tmp_path / "personal" / "app", package):
        folder.mkdir(parents=True, exist_ok=True)
        for name in (
            "library.sqlite3",
            "library.sqlite3-wal",
            "library.sqlite3-shm",
            "library.sqlite3-journal",
            "wheel-example.jpg",
            "private.txt",
        ):
            (folder / name).write_bytes(b"private")

    # Build both directly from the checkout, including the wheel without an intermediate sdist.
    subprocess.run(["uv", "build", "--offline", "--sdist", "--wheel"], cwd=tmp_path, check=True)
    dist = tmp_path / "dist"
    with tarfile.open(next(dist.glob("*.tar.gz"))) as source:
        names = source.getnames()
    with zipfile.ZipFile(next(dist.glob("*.whl"))) as wheel:
        assert "wheel_visualizer_mcp/__init__.py" in wheel.namelist()
        names += wheel.namelist()
    assert not [n for n in names if n.endswith((".jpg", "private.txt")) or ".sqlite3" in n]


def test_verifier_rejects_extra_library_even_if_builder_includes_it(tmp_path, monkeypatch):
    monkeypatch.setattr(check_dist, "DIST", tmp_path)
    subprocess.run(["uv", "build", "--offline", "--out-dir", tmp_path], cwd=check_dist.ROOT, check=True)
    check_dist.check_archives()

    archive = next(tmp_path.glob("*.tar.gz"))
    original = archive.rename(tmp_path / "original.tar.gz")
    with tarfile.open(original) as src, tarfile.open(archive, "w:gz") as dst:
        for member in src:
            dst.addfile(member, src.extractfile(member))
        stem = archive.name.removesuffix(".tar.gz")
        dst.addfile(tarfile.TarInfo(f"{stem}/profile/app/library.sqlite3"))
    with pytest.raises(SystemExit, match="Unexpected source archive entry"):
        check_dist.check_archives()
