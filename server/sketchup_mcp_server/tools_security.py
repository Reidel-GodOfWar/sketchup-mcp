"""tools_security.py — Herramientas de auditoría de v1.6 (Security Foundation).

get_audit_log lee el registro de auditoría del plugin (con la cadena de
hashes verificada en cada lectura); export_audit_log lo vuelca a un
archivo JSON. Ambas exigen que el CLIENTE MCP tenga el permiso
security.manage (perfil admin) — el plugin lo comprueba en Ruby antes de
despachar; la capa Python no es la frontera de seguridad.
"""

from __future__ import annotations

from typing import Any

from .bridge import bridge
from .core import mcp


@mcp.tool
def get_audit_log(limit: int = 200, event: str | None = None,
                 since: str | None = None) -> dict[str, Any]:
    """Consulta el registro de auditoría de seguridad del plugin (v1.6).

    Devuelve eventos estructurados y verificados (se valida la cadena de
    hashes del registro en cada lectura): autenticaciones aceptadas o
    rechazadas, comandos ejecutados con su cliente/permiso/duración,
    denegaciones, cambios de configuración de seguridad, uso de
    execute_ruby y accesos a archivos rechazados. NUNCA contiene secretos
    ni tokens (el registro los filtra al escribir).

    Requiere que el cliente MCP actual tenga el permiso security.manage
    (perfil admin); en caso contrario el plugin responde con un error
    "Permiso 'security.manage' requerido".

    Args:
        limit: máximo de eventos a devolver (1-5000; por defecto 200, los
            más recientes en orden cronológico).
        event: filtra por tipo de evento, p. ej. 'auth.rejected',
            'cmd.ok', 'cmd.denied', 'auth.legacy', 'ruby.executed',
            'sec.config', 'file.denied'.
        since: solo eventos con marca de tiempo ISO-8601 >= este valor
            (p. ej. '2026-12-26T10:00:00Z').
    """
    args: dict[str, Any] = {"limit": int(limit)}
    if event:
        args["event"] = event
    if since:
        args["since"] = since
    return bridge.call("get_audit_log", args)


@mcp.tool
def export_audit_log(path: str, overwrite: bool = False) -> dict[str, Any]:
    """Exporta el registro de auditoría completo del plugin a un JSON.

    Escribe un objeto {v, exported_at, chain_valid, events} con TODOS los
    eventos en orden cronológico (además de chain_valid, el resultado de
    verificar la cadena de hashes completa). La ruta debe estar dentro de
    las raíces de exportación configuradas en el plugin (por defecto la
    carpeta del usuario y las temporales); los archivos existentes solo se
    sobrescriben con overwrite=true y requieren el permiso
    files.overwrite.

    Args:
        path: ruta absoluta del archivo JSON a crear.
        overwrite: autoriza sobrescribir si el archivo ya existe.
    """
    return bridge.call("export_audit_log", {"path": path,
                                            "overwrite": bool(overwrite)})
