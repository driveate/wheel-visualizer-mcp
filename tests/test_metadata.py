"""Check the two distribution manifests against the project and the pinned Registry schema."""

import json
import tomllib
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[1]


def test_registry_schema():
    server = json.loads((ROOT / "server.json").read_text())
    schema = json.loads((ROOT / "tests/registry/server.schema.json").read_text())
    assert server["$schema"] == schema["$id"]
    jsonschema.validate(server, schema)


def test_project_and_manifest_identity():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    manifest = json.loads((ROOT / "manifest.json").read_text())
    server = json.loads((ROOT / "server.json").read_text())
    (package,) = server["packages"]
    assert package["registryType"] == "pypi"
    assert package["transport"]["type"] == "stdio"
    assert project["name"] == manifest["name"] == package["identifier"]
    assert project["version"] == manifest["version"] == server["version"] == package["version"]
    assert project["urls"]["Repository"] == manifest["repository"] == server["repository"]["url"]
    assert f"<!-- mcp-name: {server['name']} -->" in (ROOT / project["readme"]).read_text()
