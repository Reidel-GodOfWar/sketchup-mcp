"""sketchup_mcp_server — Servidor MCP que expone SketchUp a clientes IA.

Arquitectura:
    Cliente IA (Claude Desktop, opencode, ...)
        ↕ MCP (stdio / HTTP-SSE)
    Este servidor (FastMCP, Python 3.10+)
        ↕ TCP JSON-lines en 127.0.0.1:9871
    Plugin Ruby dentro de SketchUp (sketchup_mcp.rb + server.rb)
        ↕ SketchUp Ruby API (hilo principal)

Licencia MIT.
"""

from .bridge import SketchupBridge, BridgeError

__version__ = "1.0.0"
__all__ = ["SketchupBridge", "BridgeError"]
