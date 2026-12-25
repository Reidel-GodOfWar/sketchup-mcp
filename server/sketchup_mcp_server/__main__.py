"""__main__.py — Punto de entrada: python -m sketchup_mcp_server"""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .bridge import DEFAULT_PORT, bridge


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sketchup-mcp-server",
        description="Servidor MCP (Model Context Protocol) para SketchUp Pro.",
    )
    parser.add_argument(
        "--transport", choices=["stdio", "http", "sse"], default="stdio",
        help="Transporte MCP: stdio (por defecto), http o sse.",
    )
    parser.add_argument(
        "--host", default="127.0.0.1",
        help="Host para http/sse (por defecto 127.0.0.1).",
    )
    parser.add_argument(
        "--port", type=int, default=8000,
        help="Puerto HTTP/SSE del servidor MCP (por defecto 8000).",
    )
    parser.add_argument(
        "--sketchup-port", type=int, default=DEFAULT_PORT,
        help=f"Puerto TCP del plugin de SketchUp (por defecto {DEFAULT_PORT}).",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)

    # Apuntar el bridge al puerto del plugin indicado (argumento o variable
    # de entorno SKETCHUP_MCP_PORT, usada por los configs de los clientes).
    import os

    env_port = os.environ.get("SKETCHUP_MCP_PORT")
    port = args.sketchup_port
    if env_port and args.sketchup_port == DEFAULT_PORT:
        try:
            port = int(env_port)
        except ValueError:
            print(
                f"SKETCHUP_MCP_PORT inválida: {env_port!r}; se usa {DEFAULT_PORT}.",
                file=sys.stderr,
            )
    if port != DEFAULT_PORT:
        bridge.port = port

    # Importar los módulos de herramientas registra las herramientas en mcp.
    from . import tools_geometry  # noqa: F401
    from . import tools_scene  # noqa: F401
    from . import tools_extras  # noqa: F401
    from . import tools_v12  # noqa: F401
    from . import tools_booleans  # noqa: F401
    from . import tools_templates  # noqa: F401
    from .core import mcp

    if args.transport == "stdio":
        mcp.run()  # transporte stdio por defecto de FastMCP
        return 0
    if args.transport in ("http", "sse"):
        mcp.run(
            transport="http" if args.transport == "http" else "sse",
            host=args.host,
            port=args.port,
        )
        return 0
    print(f"Transporte no soportado: {args.transport}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
