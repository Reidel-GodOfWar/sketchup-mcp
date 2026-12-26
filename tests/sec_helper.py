"""sec_helper.py — Utilidades de seguridad para los tests E2E (v1.6).

El protocolo TCP del plugin exige autenticación desde la v1.6: cada mock
arranca con su PROPIO directorio de credenciales (SKETCHUP_MCP_SECURITY_DIR)
y este helper deja listas en el entorno las credenciales del cliente
'default' que el plugin crea en el primer arranque. Los SketchupBridge de
los tests las toman de SKETCHUP_MCP_CLIENT_ID/SECRET automáticamente.

También expone handshake() para los tests que hablan el protocolo crudo
con sockets (challenge-response HMAC-SHA256 + MAC por mensaje).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import socket
import tempfile
import time

SESSION_LABEL = b"skmcp-session-v2"


def _plugin_version() -> str:
    """Versión del plugin leída de su fuente única (plugin/sketchup_mcp.rb),
    igual que scripts/build_rbz.sh: así ningún test de get_versions se
    desincroniza en cada bump (v1.10.1)."""
    import re
    tests_dir = os.path.dirname(os.path.abspath(__file__))
    src = open(os.path.join(os.path.dirname(tests_dir), "plugin",
                            "sketchup_mcp.rb"), encoding="utf-8").read()
    match = re.search(r"VERSION\s*=\s*'([^']+)'\.freeze", src)
    if not match:
        raise AssertionError("no se pudo leer VERSION del plugin")
    return match.group(1)


#: Versión sincronizada del repo (plugin == servidor == empaquetado).
PLUGIN_VERSION = _plugin_version()


def prepare_security_env(tag: str) -> str:
    """Crea un directorio de seguridad aislado y lo deja en os.environ.

    El mock que arranque DESPUÉS con env=os.environ heredará este
    directorio (crea allí su cliente 'default'); los bridges construidos
    después leerán las credenciales del mismo entorno.
    """
    sec_dir = tempfile.mkdtemp(prefix=f"skmcp-sec-{tag}-")
    os.environ["SKETCHUP_MCP_SECURITY_DIR"] = sec_dir
    return sec_dir


def default_credentials(sec_dir: str, timeout: float = 10.0) -> tuple[str, str]:
    """Lee (client_id, secret) del cliente 'default' creado por el mock.

    Espera a que exista clients.json (el mock lo crea en el arranque).
    """
    path = os.path.join(sec_dir, "clients.json")
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for client in data["clients"]:
                if not client.get("revoked"):
                    os.environ["SKETCHUP_MCP_CLIENT_ID"] = client["id"]
                    os.environ["SKETCHUP_MCP_SECRET"] = client["secret"]
                    return client["id"], client["secret"]
        except (OSError, KeyError, ValueError, json.JSONDecodeError):
            time.sleep(0.1)
    raise RuntimeError(f"El mock no creó credenciales en {sec_dir}")


def _readline(sock: socket.socket, timeout: float = 10.0) -> dict:
    sock.settimeout(timeout)
    buf = bytearray()
    while True:
        byte = sock.recv(1)
        if not byte:
            raise ConnectionError("El servidor cerró la conexión.")
        if byte == b"\n":
            return json.loads(buf.decode("utf-8"))
        buf += byte


def _hmac_hex(key: bytes, message: str) -> str:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).hexdigest()


def handshake(sock: socket.socket, client_id: str, secret_hex: str,
              client_id_override: str | None = None) -> bytes:
    """Handshake v2 completo sobre un socket crudo; devuelve la clave.

    client_id_override permite probar rechazos (cliente desconocido, etc.)
    sin tocar las credenciales reales.
    """
    secret_bytes = bytes.fromhex(secret_hex)
    sock.sendall((json.dumps(
        {"hello": {"version": 2,
                   "client_id": client_id_override or client_id}}
    ) + "\n").encode("utf-8"))
    challenge = _readline(sock)
    if "auth_error" in challenge:
        return challenge  # type: ignore[return-value]
    server_nonce = challenge["auth_challenge"]["nonce"]
    client_nonce = hashlib.sha256(
        f"nonce-{time.time()}-{id(sock)}".encode()
    ).hexdigest()
    mac = _hmac_hex(secret_bytes, server_nonce + client_nonce)
    sock.sendall((json.dumps(
        {"auth_response": {"nonce": client_nonce, "mac": mac}}
    ) + "\n").encode("utf-8"))
    verdict = _readline(sock)
    if "auth_error" in verdict:
        return verdict  # type: ignore[return-value]
    assert "auth_ok" in verdict, f"handshake sin auth_ok: {verdict}"
    return hmac.new(
        secret_bytes,
        (server_nonce + client_nonce).encode("utf-8") + SESSION_LABEL,
        hashlib.sha256,
    ).digest()


def command_line(session_key: bytes, seq: int, request_id: int, command: str,
                 args: dict, progress: bool = False) -> bytes:
    """Construye una línea de comando v2 firmada (args como JSON crudo)."""
    args_json = json.dumps(args, ensure_ascii=False)
    mac = _hmac_hex(session_key, f"cmd|{seq}|{request_id}|{command}|{args_json}")
    return (json.dumps({"id": request_id, "seq": seq, "command": command,
                        "args": args_json, "mac": mac,
                        "progress": progress}) + "\n").encode("utf-8")


def cancel_line(session_key: bytes, seq: int, request_id: int) -> bytes:
    """Construye una línea de cancelación v2 firmada."""
    mac = _hmac_hex(session_key, f"cancel|{seq}|{request_id}")
    return (json.dumps({"cancel": request_id, "seq": seq, "mac": mac})
            + "\n").encode("utf-8")
