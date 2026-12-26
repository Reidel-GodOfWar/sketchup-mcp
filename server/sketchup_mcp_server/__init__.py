"""sketchup_mcp_server — Servidor MCP que expone SketchUp a clientes IA.

Arquitectura:
    Cliente IA (Claude Desktop, opencode, ...)
        ↕ MCP (stdio / HTTP-SSE)
    Este servidor (FastMCP, Python 3.10+)
        ↕ TCP JSON-lines en 127.0.0.1:9871 (local)
        ↕ o HTTP con token (v1.4, para controlar SketchUp desde la LAN)
    Plugin Ruby dentro de SketchUp (sketchup_mcp.rb + server.rb + http_server.rb)
        ↕ SketchUp Ruby API (hilo principal)

Licencia MIT.
"""

from .bridge import SketchupBridge, BridgeError

__version__ = "1.10.0"
__all__ = ["SketchupBridge", "BridgeError"]
