"""Check the sdist and run stdio tests against a fresh installation of the built wheel."""

import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from email.parser import BytesParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def check_metadata(content, project):
    metadata = BytesParser().parsebytes(content, headersonly=True)
    for field in ("name", "version"):
        if metadata[field] != project[field]:
            raise SystemExit(f"Unexpected distribution {field}: {metadata[field]}")


def check_archives():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    package = project["name"].replace("-", "_")
    stem = f"{package}-{project['version']}"
    wheel = DIST / f"{stem}-py3-none-any.whl"
    source = ROOT / "src"
    modules = {p.relative_to(source).as_posix(): p.read_bytes() for p in (source / package).rglob("*.py")}
    info = f"{stem}.dist-info"
    with zipfile.ZipFile(wheel) as archive:
        expected = set(modules) | {
            f"{info}/{f}" for f in ("METADATA", "WHEEL", "RECORD", "entry_points.txt")
        }
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise SystemExit("Duplicate files in wheel.")
        if set(names) != expected:
            raise SystemExit(f"Unexpected wheel contents: {set(names) ^ expected}")
        if bad_file := archive.testzip():
            raise SystemExit(f"Corrupt wheel file: {bad_file}")
        check_metadata(archive.read(f"{info}/METADATA"), project)
        for name, data in modules.items():
            if archive.read(name) != data:
                raise SystemExit(f"Outdated wheel file: {name}")

    with tarfile.open(DIST / f"{stem}.tar.gz") as archive:
        seen = set()
        for member in archive:
            path = Path(member.name)
            if (
                not member.isfile()
                or path in seen
                or not path.is_relative_to(stem)
                or {"..", "dist", ".venv", ".git", "__pycache__"}.intersection(path.parts)
                or path.name.lower().startswith(".env")
                or path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".log", ".pyc", ".pem", ".key"}
            ):
                raise SystemExit(f"Unexpected source archive entry: {path}")
            seen.add(path)
        check_metadata(archive.extractfile(f"{stem}/PKG-INFO").read(), project)
        required = [
            "pyproject.toml",
            "README.md",
            "server.json",
            "manifest.json",
            "uv.lock",
            "scripts/local_smoke.py",
            "scripts/check_dist.py",
            "tests/registry/server.schema.json",
            "tests/registry/LICENSE",
        ]
        for name in [*required, *(f"src/{m}" for m in modules)]:
            if archive.extractfile(f"{stem}/{name}").read() != (ROOT / name).read_bytes():
                raise SystemExit(f"Outdated source archive entry: {name}")
    return wheel


def check_installed_cli(wheel):
    # Keep pytest in the developer environment. The server gets only wheel dependencies.
    with tempfile.TemporaryDirectory() as tmp:
        venv = Path(tmp) / "venv"
        subprocess.run(["uv", "venv", "--python", sys.executable, venv], check=True)
        bin_dir = venv / ("Scripts" if os.name == "nt" else "bin")
        print(f"Checking {wheel.name} with Python {sys.version.split()[0]}", flush=True)
        subprocess.run(
            ["uv", "pip", "install", "--quiet", "--python", bin_dir / "python", wheel], check=True
        )
        if not shutil.which("wheel-visualizer-mcp", path=str(bin_dir)):
            raise SystemExit("The wheel did not install the wheel-visualizer-mcp command.")
        env = {**os.environ, "PATH": str(bin_dir) + os.pathsep + os.defpath, "VIRTUAL_ENV": str(venv)}
        env.pop("PYTHONPATH", None)
        tests = [ROOT / "tests" / name for name in ("test_stdio.py", "test_local_smoke.py")]
        subprocess.run([sys.executable, "-I", "-m", "pytest", "-q", *tests], cwd=tmp, env=env, check=True)


if __name__ == "__main__":
    check_installed_cli(check_archives())
