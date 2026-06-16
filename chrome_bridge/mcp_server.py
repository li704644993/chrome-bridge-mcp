"""MCP server exposing 5 thin tools that operate the user's real Chrome.

Design notes
------------
- Lazily build ``TMWebDriver`` on the first tool call so that ``--help`` /
  introspection commands stay fast and never bind ports.
- If port 18766 is already in use we let ``TMWebDriver`` flip into
  ``is_remote=True`` and forward over HTTP. That happens whenever a second MCP
  client connects after the first one — see ``driver.py``.
- The five tools mirror GenericAgent's ``web_scan`` / ``web_execute_js`` plus
  three convenience wrappers: ``list_tabs``, ``web_cdp``, ``web_screenshot``.
"""

from __future__ import annotations

import base64
import json
import os
import random
import sys
import time
import webbrowser
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import simphtml
from .driver import TMWebDriver

EXT_DIR = Path(__file__).resolve().parent / "extension"
CONFIG_TEMPLATE = EXT_DIR / "_config.template.js"
CONFIG_FILE = EXT_DIR / "config.js"

mcp = FastMCP("chrome-bridge")
_driver: TMWebDriver | None = None


# --------------------------------------------------------------------- helpers
def _ensure_extension_config() -> None:
    """Generate a randomized ``config.js`` next to the extension on first run.

    The Chrome extension reads ``const TID = '__cbm_xxxxxx';`` from this file at
    load time. The id is the DOM marker the content script's MutationObserver
    listens for, so it must exist for the legacy TID command channel to work.
    Generated lazily so ``pip install`` / ``--help`` don't write into the
    install location.
    """
    if CONFIG_FILE.exists():
        return
    if not CONFIG_TEMPLATE.exists():
        return  # extension dir not packaged correctly; let other layers complain
    tid = f"__cbm_{random.randint(0, 0xFFFFFF):06x}"
    CONFIG_FILE.write_text(f"const TID = '{tid}';\n", encoding="utf-8")
    print(f"[chrome-bridge] generated extension/config.js with TID {tid}", file=sys.stderr)


def _ensure_driver() -> TMWebDriver:
    global _driver
    if _driver is not None:
        return _driver
    _ensure_extension_config()
    _driver = TMWebDriver()
    # Wait briefly for the extension to register at least one tab. This mirrors
    # GenericAgent's ga.first_init_driver(): if nothing connects within ~10s we
    # try to nudge the user by opening example.com (about:blank tabs do not
    # load extensions, so we need a real http page).
    for i in range(7):
        time.sleep(2)
        if _driver.get_all_sessions():
            break
        if i == 4 and not _driver.is_remote:
            try:
                webbrowser.open("https://example.com")
            except Exception:
                pass
    return _driver


def _format_tabs(driver: TMWebDriver) -> list[dict[str, Any]]:
    out = []
    for sess in driver.get_all_sessions():
        sess = dict(sess)
        sess.pop("connected_at", None)
        sess.pop("type", None)
        url = sess.get("url", "")
        if len(url) > 80:
            sess["url"] = url[:77] + "..."
        out.append(sess)
    return out


# ----------------------------------------------------------------------- tools
@mcp.tool()
def list_tabs() -> dict[str, Any]:
    """List the user's currently open Chrome tabs.

    Returns ``{"tabs": [{"id", "url", "title"}, ...], "active_tab"}``.
    Cheap (no DOM fetch); use this before ``web_scan`` / ``web_execute_js`` to
    find the right ``tab_id``. ``active_tab`` reflects which tab subsequent
    calls default to when ``tab_id`` is omitted.
    """
    d = _ensure_driver()
    tabs = _format_tabs(d)
    return {"tabs": tabs, "active_tab": d.default_session_id, "count": len(tabs)}


@mcp.tool()
def web_scan(
    tab_id: str | None = None,
    text_only: bool = False,
    tabs_only: bool = False,
    max_chars: int = 35000,
) -> dict[str, Any]:
    """Get a token-efficient simplified view of the active page.

    Args:
        tab_id: Optional Chrome tab id (string). Switches the default tab.
        text_only: Return plain text instead of simplified HTML.
        tabs_only: Skip page fetching; return only the tab list. Cheapest mode.
        max_chars: Truncation budget for the simplified content.

    The HTML view filters hidden / floating / overlay-covered elements, hoists
    fixed dialogs, transcludes same-origin iframes and Shadow DOM, and rewrites
    long src/href to ``__url__``. Use ``web_execute_js`` for anything that
    isn't visible in this view (sidebars, off-screen lists, tracking pixels).
    """
    d = _ensure_driver()
    if tab_id:
        d.default_session_id = tab_id
    tabs = _format_tabs(d)
    if not tabs:
        return {"status": "error", "msg": "no Chrome tab is connected; "
                "load the chrome-bridge extension and open a normal http(s) page"}
    out: dict[str, Any] = {
        "status": "success",
        "tabs": tabs,
        "active_tab": d.default_session_id,
        "tabs_count": len(tabs),
    }
    if tabs_only:
        return out
    out["content"] = simphtml.get_html(d, cutlist=True, maxchars=max_chars, text_only=text_only)
    return out


@mcp.tool()
def web_execute_js(
    script: str,
    tab_id: str | None = None,
    no_monitor: bool = False,
) -> dict[str, Any]:
    """Run JavaScript inside the page and capture changes.

    Args:
        script: JS source. The last expression auto-returns; you may also write
            ``return ...`` or ``await`` directly. Alternatively pass a JSON
            string like ``{"cmd":"cdp","method":"Page.reload"}`` to invoke the
            extension's command-channel routes (``cookies / tabs / cdp / batch
            / management / contentSettings``).
        tab_id: Optional tab id to switch to before executing.
        no_monitor: If true, skip the before/after DOM diff + transient text
            capture. Use for read-only probes — saves ~2-3s.

    Returns ``status``, ``js_return``, optional ``diff`` (DOM change summary),
    ``transients`` (toast / async messages that briefly appeared), ``newTabs``
    (any popups the script triggered), ``error`` if it threw, and ``reloaded``
    if the page navigated mid-call.
    """
    d = _ensure_driver()
    if tab_id:
        d.default_session_id = tab_id
    if not d.get_all_sessions():
        return {"status": "error", "msg": "no Chrome tab is connected"}
    return simphtml.execute_js_rich(script, d, no_monitor=no_monitor)


@mcp.tool()
def web_cdp(
    method: str,
    params: dict[str, Any] | None = None,
    tab_id: str | None = None,
) -> dict[str, Any]:
    """Send a single Chrome DevTools Protocol command (escape hatch).

    Wraps ``web_execute_js`` with the ``{"cmd":"cdp", method, params, tabId}``
    JSON envelope so you don't have to escape strings yourself.

    Useful CDP methods:
      - ``Page.captureScreenshot {format, captureBeyondViewport, clip}``
      - ``Input.dispatchMouseEvent {type, x, y, button}`` (use the
        mouseMoved → mousePressed → mouseReleased sequence for trusted clicks)
      - ``DOM.getDocument {depth: -1, pierce: true}`` to traverse Closed Shadow
      - ``Page.bringToFront`` (required before releasing autofill values)
      - ``Network.enable`` / ``Console.enable`` (keeps state inside one
        attach; use ``web_execute_js`` with ``{"cmd":"batch", commands:[...]}``
        for multi-step CDP flows)
    """
    d = _ensure_driver()
    sid = tab_id or d.default_session_id
    if sid is None:
        return {"status": "error", "msg": "no active tab"}
    payload = json.dumps({
        "cmd": "cdp",
        "method": method,
        "params": params or {},
        "tabId": int(sid),
    })
    try:
        return d.execute_js(payload)
    except Exception as exc:
        return {"status": "error", "msg": str(exc)}


@mcp.tool()
def web_screenshot(
    tab_id: str | None = None,
    full_page: bool = False,
    image_format: str = "png",
    save_path: str | None = None,
) -> dict[str, Any]:
    """Capture a screenshot via CDP ``Page.captureScreenshot``.

    Args:
        tab_id: Optional tab id.
        full_page: If true, set ``captureBeyondViewport=true`` to grab the
            whole scroll height (multi-screen pages).
        image_format: ``png`` (default) or ``jpeg``.
        save_path: If given, decode base64 and write the bytes to disk.

    Returns ``{path, bytes, format}`` when ``save_path`` is set; otherwise
    returns the raw base64 in ``data`` (large — prefer save_path for big
    pages or for any image you intend to look at more than once).
    """
    d = _ensure_driver()
    sid = tab_id or d.default_session_id
    if sid is None:
        return {"status": "error", "msg": "no active tab"}
    fmt = "jpeg" if image_format.lower() in ("jpg", "jpeg") else "png"
    params: dict[str, Any] = {"format": fmt}
    if full_page:
        params["captureBeyondViewport"] = True
    payload = json.dumps({
        "cmd": "cdp",
        "method": "Page.captureScreenshot",
        "params": params,
        "tabId": int(sid),
    })
    try:
        result = d.execute_js(payload)
    except Exception as exc:
        return {"status": "error", "msg": str(exc)}
    # The extension's CDP route returns the raw devtools result, with `data`
    # being a base64 PNG/JPEG string nested under either `data` or `result`.
    raw = result
    if isinstance(raw, dict) and "data" in raw and isinstance(raw["data"], dict):
        raw = raw["data"]
    b64 = (raw or {}).get("data") if isinstance(raw, dict) else None
    if not b64 or not isinstance(b64, str):
        return {"status": "error", "msg": "captureScreenshot returned no data",
                "raw": result}
    if save_path:
        path = os.path.abspath(os.path.expanduser(save_path))
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        try:
            data = base64.b64decode(b64)
        except Exception as exc:
            return {"status": "error", "msg": f"base64 decode failed: {exc}"}
        with open(path, "wb") as f:
            f.write(data)
        return {"status": "success", "path": path, "bytes": len(data), "format": fmt}
    return {"status": "success", "format": fmt, "data": b64,
            "hint": "pass save_path to write to disk; base64 payloads waste tokens"}


# ----------------------------------------------------------------------- entry
def serve() -> None:
    """Run the MCP server over stdio. Invoked by ``chrome-bridge-mcp``."""
    mcp.run()


if __name__ == "__main__":
    serve()
