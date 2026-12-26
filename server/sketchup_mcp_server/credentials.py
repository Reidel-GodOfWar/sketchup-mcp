"""credentials.py — Descubrimiento local de credenciales del plugin (v1.6.2).

Caso que resuelve: el usuario instala el .rbz nuevo, el plugin crea su
cliente ``default`` en ``clients.json``… y nadie copia el secreto a las
variables de entorno del cliente MCP. Hasta v1.6.1 eso bloqueaba TODA
herramienta con «no tiene credenciales», incluso en el caso local típico
(servidor y SketchUp en la misma máquina, mismo usuario del sistema).

Desde v1.6.2, cuando el bridge no tiene credenciales configuradas
(busca antes: argumentos, ``SKETCHUP_MCP_CLIENT_ID``/``_SECRET``) lee el
almacén del plugin en este equipo y usa su primer cliente ``default``
activo.

Seguridad: ``clients.json`` tiene permisos 0600 y vive en el perfil del
mismo usuario que ejecuta este proceso; leerlo no otorga nada que un
proceso local del usuario ya no pudiera hacer. El secreto sigue SIN
viajar nunca: solo firma el desafío HMAC-SHA256 del handshake.

Orden de búsqueda (la primera coincidencia gana):

1. ``$SKETCHUP_MCP_SECURITY_DIR/clients.json`` — usado por los tests
   (mock de SketchUp) y para instalaciones con rutas personalizadas.
2. Windows: ``%APPDATA%/SketchUp/SketchUp 202*/SketchUp/sketchup_mcp/security/clients.json``
3. macOS: ``~/Library/Application Support/SketchUp 202*/SketchUp/sketchup_mcp/security/clients.json``
4. Fallback del plugin cuando ``Sketchup.support_path`` no está disponible
   o está vacío (p. ej. SketchUp 2024 en Windows, issue #4): ``~/.sketchup_mcp/security/clients.json``

(En Linux no existe SketchUp de escritorio; el punto 1 cubre CI/desarrollo.)

Dentro del almacén se prefiere el cliente ``default``; si no existe, el
primer cliente no revocado con secreto hexadecimal válido.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

#: Nombre del almacén escrito por el plugin (plugin/sketchup_mcp/security.rb).
CLIENTS_FILE = "clients.json"
#: Longitud del secreto generado por el plugin (32 bytes en hex).
SECRET_HEX_LEN = 64


def _valid_secret(secret: object) -> bool:
    """True si parece un secreto hexadecimal del plugin (64 chars hex)."""
    if not isinstance(secret, str) or len(secret) != SECRET_HEX_LEN:
        return False
    try:
        bytes.fromhex(secret)
    except ValueError:
        return False
    return True


def _candidate_dirs() -> list[Path]:
    """Directorios de seguridad donde buscar el almacén, por prioridad.

    Las versiones de SketchUp (2024, 2025, …) se ordenan de la más nueva
    a la más antigua: con varias instaladas manda la más reciente.
    """
    dirs: list[Path] = []

    # 1) Directorio explícito (tests con el mock, o instalaciones raras).
    env_dir = os.environ.get("SKETCHUP_MCP_SECURITY_DIR", "")
    if env_dir:
        dirs.append(Path(env_dir))

    # 2) Windows: %APPDATA%\SketchUp\SketchUp 202*\SketchUp\sketchup_mcp\security
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        try:
            found = sorted(
                Path(appdata, "SketchUp").glob(
                    "SketchUp 202*/SketchUp/sketchup_mcp/security"),
                key=lambda p: p.parts,
                reverse=True,
            )
            dirs.extend(found)
        except OSError:
            pass

    # 3) macOS: ~/Library/Application Support/SketchUp 202*/...
    try:
        found = sorted(
            Path.home().glob(
                "Library/Application Support/SketchUp 202*/"
                "SketchUp/sketchup_mcp/security"),
            key=lambda p: p.parts,
            reverse=True,
        )
        dirs.extend(found)
    except OSError:
        pass

    # 4) Fallback del plugin cuando Sketchup.support_path no está disponible
    #    o está vacío (p. ej. SketchUp 2024, issue #4): ~/.sketchup_mcp/security.
    #    Es el mismo almacén que escribe plugin/sketchup_mcp/security.rb
    #    (base_dir) en ese caso.
    try:
        home_fallback = Path.home() / ".sketchup_mcp" / "security"
        if home_fallback.is_dir():
            dirs.append(home_fallback)
    except OSError:
        pass

    return dirs


def _pick_client(clients: list) -> tuple[str, str] | None:
    """Elige 'default' o el primer cliente activo con secreto válido."""
    active = [
        c for c in clients
        if isinstance(c, dict) and not c.get("revoked")
    ]
    chosen = next(
        (c for c in active if c.get("id") == "default"),
        active[0] if active else None,
    )
    if not isinstance(chosen, dict):
        return None
    cid, secret = chosen.get("id"), chosen.get("secret")
    if isinstance(cid, str) and cid and _valid_secret(secret):
        return cid, str(secret)
    return None


def discover_local_credentials() -> tuple[str, str] | None:
    """(client_id, secret) del almacén local del plugin, o None.

    Best-effort: cualquier problema (archivo ausente, JSON roto, formato
    inesperado) devuelve None — el bridge entonces reporta el error de
    configuración con instrucciones. Nunca lanza.
    """
    for directory in _candidate_dirs():
        path = directory / CLIENTS_FILE
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        clients = data.get("clients")
        if not isinstance(clients, list):
            continue
        found = _pick_client(clients)
        if found:
            return found
    return None
