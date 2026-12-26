"""__main__.py — Punto de entrada: python -m sketchup_mcp_server"""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__
from .bridge import DEFAULT_HOST, DEFAULT_PORT, bridge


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
        "--sketchup-host", default=DEFAULT_HOST,
        help=(f"Host del plugin de SketchUp (por defecto {DEFAULT_HOST}; "
              "usa la IP del equipo con SketchUp para LAN)."),
    )
    parser.add_argument(
        "--sketchup-port", type=int, default=DEFAULT_PORT,
        help=f"Puerto del plugin de SketchUp (por defecto {DEFAULT_PORT}).",
    )
    parser.add_argument(
        "--sketchup-transport", choices=["tcp", "http"], default="tcp",
        help="Transporte hacia el plugin: tcp local (por defecto) o http "
        "(LAN con token; requiere el servidor HTTP activo en el plugin).",
    )
    parser.add_argument(
        "--sketchup-token", default=None,
        help="Token del servidor HTTP del plugin (o variable "
        "SKETCHUP_MCP_TOKEN).",
    )
    parser.add_argument(
        "--sketchup-client-id", default=None,
        help="Id del cliente MCP registrado en el plugin (v1.6, protocolo "
        "autenticado; o variable SKETCHUP_MCP_CLIENT_ID). Se crea desde "
        "el menú Seguridad y clientes de SketchUp.",
    )
    parser.add_argument(
        "--sketchup-secret", default=None,
        help="Secreto hexadecimal del cliente MCP (v1.6; o variable "
        "SKETCHUP_MCP_SECRET). Nunca viaja por la red: firma el "
        "desafío HMAC-SHA256 del handshake.",
    )
    parser.add_argument(
        "--sketchup-tls", action="store_true",
        help="Usar HTTPS (TLS) para el transporte http hacia el plugin "
        "(requiere «Activar HTTPS» en el plugin; o variable "
        "SKETCHUP_MCP_TLS=1).",
    )
    parser.add_argument(
        "--sketchup-cafile", default=None,
        help="Certificado .crt del plugin copiado a este equipo, para "
        "verificación TLS estricta (o variable SKETCHUP_MCP_CAFILE). "
        "Sin él se confía en el certificado autofirmado (LAN de "
        "confianza; el token sigue siendo obligatorio).",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)

    # Configuración del bridge hacia el plugin de SketchUp. Prioridad:
    # argumentos de línea de comandos > variables de entorno
    # (SKETCHUP_MCP_HOST/PORT/TRANSPORT/TOKEN/HEARTBEAT) > valores por
    # defecto (TCP en 127.0.0.1:9871).
    bridge.apply_env()

    if args.sketchup_host != DEFAULT_HOST:
        bridge.host = args.sketchup_host
    if args.sketchup_port != DEFAULT_PORT:
        bridge.port = args.sketchup_port
    if args.sketchup_transport != "tcp":
        bridge.transport = args.sketchup_transport
    if args.sketchup_token:
        bridge.token = args.sketchup_token
    if args.sketchup_client_id:
        bridge.client_id = args.sketchup_client_id
    if args.sketchup_secret:
        bridge.secret = args.sketchup_secret
    if args.sketchup_tls:
        bridge.use_tls = True
    if args.sketchup_cafile:
        bridge.cafile = args.sketchup_cafile

    # Importar los módulos de herramientas registra las herramientas en mcp.
    from . import tools_geometry  # noqa: F401
    from . import tools_scene  # noqa: F401
    from . import tools_extras  # noqa: F401
    from . import tools_v12  # noqa: F401
    from . import tools_booleans  # noqa: F401
    from . import tools_templates  # noqa: F401
    from . import tools_models  # noqa: F401
    from . import tools_v15  # noqa: F401
    from . import tools_security  # noqa: F401
    from . import tools_measurements  # noqa: F401
    from . import tools_qto  # noqa: F401
    from . import tools_architectural  # noqa: F401
    from . import tools_audit  # noqa: F401
    from . import tools_revisions  # noqa: F401
    from . import tools_systems  # noqa: F401
    from . import tools_docs  # noqa: F401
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
