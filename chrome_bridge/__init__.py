"""chrome-bridge-mcp — drive a real Chrome session over MCP.

Public API: ``TMWebDriver`` (low-level), ``simphtml`` (DOM simplification).
Most users invoke the package via the ``chrome-bridge-mcp`` console script.
"""

__version__ = "0.1.0"

from .driver import TMWebDriver  # noqa: F401
from . import simphtml  # noqa: F401
