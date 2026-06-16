"""``chrome-bridge-mcp`` console entry point.

Subcommands
-----------
- (none)            run as MCP server over stdio (default; for Claude Code etc.)
- ``mcp``           explicit alias for the default
- ``daemon``        run the long-lived master that owns ports 18765/18766
- ``where-extension`` print the absolute path of the bundled Chrome extension
- ``install-skill`` copy the bundled SKILL.md into a target skills directory
- ``ensure-config`` write extension/config.js with a randomized TID (idempotent)
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parent
EXT_DIR = PKG_DIR / "extension"


def _skill_source_dir() -> Path | None:
    """Return the bundled skills/chrome-bridge directory, or None if missing.

    pyproject installs ``skills/`` as package_data; we look both inside the
    package directory (wheel install) and one level up (editable install).
    """
    here = PKG_DIR / "skills" / "chrome-bridge"
    if here.is_dir():
        return here
    repo = PKG_DIR.parent / "skills" / "chrome-bridge"
    if repo.is_dir():
        return repo
    return None


def _cmd_where_extension(_args) -> int:
    print(EXT_DIR)
    return 0


def _cmd_ensure_config(_args) -> int:
    from .mcp_server import _ensure_extension_config
    _ensure_extension_config()
    cfg = EXT_DIR / "config.js"
    if cfg.exists():
        print(cfg)
        return 0
    print("[chrome-bridge] failed to write extension/config.js", file=sys.stderr)
    return 1


def _cmd_install_skill(args) -> int:
    src = _skill_source_dir()
    if src is None:
        print("[chrome-bridge] cannot find bundled SKILL.md; reinstall the package.", file=sys.stderr)
        return 1
    target = Path(os.path.expanduser(args.target)).resolve()
    target.mkdir(parents=True, exist_ok=True)
    dest = target / "chrome-bridge"
    if dest.exists():
        if not args.force:
            print(f"[chrome-bridge] {dest} already exists. re-run with --force to overwrite.",
                  file=sys.stderr)
            return 1
        shutil.rmtree(dest)
    shutil.copytree(src, dest)
    print(f"[chrome-bridge] installed skill to {dest}")
    return 0


def _cmd_daemon(_args) -> int:
    from . import daemon
    daemon.main()
    return 0


def _cmd_mcp(_args) -> int:
    from . import mcp_server
    mcp_server.serve()
    return 0


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="chrome-bridge-mcp",
        description="MCP bridge to a real Chrome session (extracted from GenericAgent).",
    )
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("mcp", help="run MCP server over stdio (default if no subcommand)")
    sub.add_parser("daemon", help="run the long-lived master process")
    sub.add_parser("where-extension", help="print path to the bundled Chrome extension")
    sub.add_parser("ensure-config", help="generate extension/config.js with a randomized TID")

    inst = sub.add_parser("install-skill", help="copy bundled SKILL.md into a skills directory")
    inst.add_argument("--target", required=True,
                      help="parent dir, e.g. ~/.claude/skills or ~/.claude-internal/skills")
    inst.add_argument("--force", action="store_true", help="overwrite existing chrome-bridge folder")

    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    handlers = {
        None: _cmd_mcp,
        "mcp": _cmd_mcp,
        "daemon": _cmd_daemon,
        "where-extension": _cmd_where_extension,
        "ensure-config": _cmd_ensure_config,
        "install-skill": _cmd_install_skill,
    }
    return handlers[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
