"""Long-running master daemon. Optional — most users don't need it.

When run, this process owns ports ``CHROME_BRIDGE_PORT`` (default 18765, the
WebSocket the extension connects to) and ``CHROME_BRIDGE_PORT+1`` (the HTTP
``/link`` endpoint other MCP clients use to forward execute_js calls).

Run via ``chrome-bridge-daemon`` after ``pipx install chrome-bridge-mcp``.
"""

from __future__ import annotations

import os
import signal
import sys
import time

from .driver import TMWebDriver


def main() -> None:
    port = int(os.environ.get("CHROME_BRIDGE_PORT", "18765"))
    driver = TMWebDriver(host="127.0.0.1", port=port)
    if driver.is_remote:
        print(
            f"[chrome-bridge-daemon] another master is already listening on "
            f"127.0.0.1:{port + 1}; nothing to do.",
            file=sys.stderr,
        )
        sys.exit(0)
    print(
        f"[chrome-bridge-daemon] WS=ws://127.0.0.1:{port}  HTTP=http://127.0.0.1:{port + 1}",
        flush=True,
    )
    print("[chrome-bridge-daemon] press Ctrl-C to stop.", flush=True)
    try:
        signal.pause()
    except AttributeError:  # Windows: signal.pause() is unavailable
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
