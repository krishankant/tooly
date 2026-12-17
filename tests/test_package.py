"""kestrel-stock-mcp: the public stock server as a package anyone can install (chapter 14)."""

import json
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

pytestmark = pytest.mark.anyio
PACKAGE = Path(__file__).parents[1] / "packages" / "kestrel-stock-mcp"


def pyproject() -> dict:
    return tomllib.loads((PACKAGE / "pyproject.toml").read_text())["project"]


def test_server_json_matches_package():
    project, entry = pyproject(), json.loads((PACKAGE / "server.json").read_text())
    pypi = [p for p in entry["packages"] if p["registryType"] == "pypi"]
    assert entry["$schema"] == "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json"
    assert len(pypi) == 1 and pypi[0]["identifier"] == project["name"] == "kestrel-stock-mcp"
    assert pypi[0]["version"] == entry["version"] == project["version"]
    assert pypi[0]["registryBaseUrl"] == "https://pypi.org" and pypi[0]["transport"] == {"type": "stdio"}
    # PyPI ownership: the README (the package's PyPI description) names the server
    assert f"<!-- mcp-name: {entry['name']} -->" in (PACKAGE / "README.md").read_text()


def test_package_depends_only_on_mcp():
    project = pyproject()
    assert project["dependencies"] == ["mcp>=2.3,<3"]
    assert project["scripts"] == {"kestrel-stock-mcp": "kestrel_stock_mcp:main"}


def test_package_data_is_the_seed_stock():
    from tooly.data import stock
    data = json.loads((PACKAGE / "src" / "kestrel_stock_mcp" / "data.json").read_text())
    assert data == stock()


def test_package_does_not_import_tooly():
    source = (PACKAGE / "src" / "kestrel_stock_mcp" / "__init__.py").read_text()
    assert "tooly" not in source


async def test_package_builds_and_runs_from_wheel(tmp_path):
    uv = shutil.which("uv")
    build = subprocess.run([uv, "build", "--offline", "--wheel", str(PACKAGE), "--out-dir", str(tmp_path)],
                           capture_output=True, text=True, timeout=120)
    assert build.returncode == 0, build.stderr
    wheel = next(tmp_path.glob("kestrel_stock_mcp-*.whl"))
    params = StdioServerParameters(command=uv, args=["tool", "run", "--offline", "--isolated", "--from", str(wheel),
                                                     "kestrel-stock-mcp"])
    async with Client(params) as client:
        names = sorted(t.name for t in (await client.list_tools()).tools)
        found = await client.call_tool("search", {"text": "tent"})
    assert names == ["search", "stock_level"]
    assert "TEN-RDG2: Ridge 2 tent, $249.00, 4 in stock" in found.content[0].text
