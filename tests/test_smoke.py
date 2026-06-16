"""Smoke tests for chrome-bridge-mcp.

These do **not** connect to a real browser. They verify:
  - Pure imports succeed
  - The bundled extension dir contains all required files
  - cli.main() handles --help / where-extension / ensure-config without errors
"""

from __future__ import annotations

import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

import pytest


def test_imports():
    import chrome_bridge  # noqa: F401
    import chrome_bridge.driver  # noqa: F401
    import chrome_bridge.simphtml  # noqa: F401
    import chrome_bridge.cli  # noqa: F401


def test_extension_files_present():
    from chrome_bridge.cli import EXT_DIR
    expected = {
        "manifest.json",
        "background.js",
        "content.js",
        "disable_dialogs.js",
        "popup.html",
        "popup.js",
        "_config.template.js",
    }
    found = {p.name for p in EXT_DIR.iterdir() if p.is_file()}
    missing = expected - found
    assert not missing, f"missing extension files: {missing}"


def test_manifest_is_valid_json():
    from chrome_bridge.cli import EXT_DIR
    data = json.loads((EXT_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert data["name"] == "Chrome Bridge MCP"
    # MV3 + the permission set GA's bridge relies on
    assert data["manifest_version"] == 3
    for needed in ("debugger", "scripting", "declarativeNetRequest"):
        assert needed in data["permissions"], f"manifest missing permission: {needed}"


def test_where_extension_prints_real_dir(capsys):
    from chrome_bridge import cli
    rc = cli.main(["where-extension"])
    captured = capsys.readouterr()
    assert rc == 0
    assert Path(captured.out.strip()).is_dir()


def test_ensure_config_writes_file(tmp_path, monkeypatch):
    """Re-target EXT_DIR to a temp dir so the test never touches the install."""
    from chrome_bridge import cli, mcp_server
    template = tmp_path / "_config.template.js"
    template.write_text("const TID = '__CBM_PLACEHOLDER__';\n")
    monkeypatch.setattr(cli, "EXT_DIR", tmp_path)
    monkeypatch.setattr(mcp_server, "EXT_DIR", tmp_path)
    monkeypatch.setattr(mcp_server, "CONFIG_TEMPLATE", template)
    monkeypatch.setattr(mcp_server, "CONFIG_FILE", tmp_path / "config.js")

    rc = cli.main(["ensure-config"])
    assert rc == 0
    cfg = (tmp_path / "config.js").read_text()
    assert cfg.startswith("const TID = '__cbm_") and cfg.rstrip().endswith("';")


def test_help_does_not_crash():
    from chrome_bridge import cli
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0


def test_skill_present():
    """The bundled SKILL.md should be findable from the package layout."""
    from chrome_bridge.cli import _skill_source_dir
    src = _skill_source_dir()
    assert src is not None and src.is_dir(), "bundled skills/chrome-bridge not found"
    assert (src / "SKILL.md").is_file()
