"""bridge.py — Conexión TCP JSON-lines con el plugin Ruby de SketchUp.

Protocolo (una línea JSON por petición, una línea JSON por respuesta):

    → {"id": 1, "command": "add_box", "args": {...}}
    ← {"id": 1, "ok": true, "result": {...}}
    ← {"id": 1, "ok": false, "error": "...", "backtrace": [...]}

El bridge mantiene un único socket persistente con reconexión automática
y correlación de respuestas por id creciente.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from typing import Any

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9871
DEFAULT_TIMEOUT = 30.0


class BridgeError(RuntimeError):
    """Error devuelto por el plugin de SketchUp o de la conexión."""


class SketchupBridge:
    """Cliente TCP thread-safe del servidor del plugin SketchUp."""

    def __init__(
        self,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._id = 0

    # ------------------------------------------------------------------
    # Ciclo de vida del socket
    # ------------------------------------------------------------------

    def connect(self) -> None:
        """Abre la conexión si no está abierta (lanza BridgeError si falla)."""
        with self._lock:
            self._connect_locked()

    def _connect_locked(self) -> None:
        if self._sock is not None:
            return
        try:
            sock = socket.create_connection((self.host, self.port), timeout=5.0)
        except OSError as exc:
            raise BridgeError(
                f"No se pudo conectar con SketchUp en {self.host}:{self.port}. "
                "Comprueba que SketchUp está abierto y el plugin iniciado "
                "(Extensiones → SketchUp MCP → Iniciar servidor MCP). "
                f"Detalle: {exc}"
            ) from exc
        sock.settimeout(self.timeout)
        self._sock = sock

    def close(self) -> None:
        with self._lock:
            if self._sock is not None:
                try:
                    self._sock.close()
                except OSError:
                    pass
                self._sock = None

    def is_connected(self) -> bool:
        return self._sock is not None

    # ------------------------------------------------------------------
    # Llamada de comando
    # ------------------------------------------------------------------

    def call(self, command: str, args: dict[str, Any] | None = None,
             timeout: float | None = None) -> Any:
        """Envía un comando y espera su respuesta.

        Devuelve el campo `result` si ok=true; lanza BridgeError si ok=false
        o si hay un problema de conexión (con reintento de reconexión).
        """
        payload_args = args or {}
        with self._lock:
            for attempt in (1, 2):
                self._connect_locked()
                self._id += 1
                request_id = self._id
                line = json.dumps(
                    {"id": request_id, "command": command, "args": payload_args},
                    ensure_ascii=False,
                )
                try:
                    self._sock.settimeout(timeout or self.timeout)
                    self._sock.sendall((line + "\n").encode("utf-8"))
                    response_line = self._sock_file_readline()
                except (OSError, BridgeError):
                    self.close()
                    if attempt == 2:
                        raise BridgeError(
                            f"Conexión perdida con SketchUp al ejecutar '{command}'."
                        )
                    time.sleep(0.3)
                    continue
                return self._parse_response(response_line, request_id, command)
        raise BridgeError(f"Respuesta no recibida para '{command}'.")

    def _sock_file_readline(self) -> str:
        """Lee una línea del socket (acumula bytes hasta \\n)."""
        assert self._sock is not None
        chunks = bytearray()
        while True:
            byte = self._sock.recv(1)
            if not byte:
                raise BridgeError("SketchUp cerró la conexión.")
            if byte == b"\n":
                if chunks:
                    return chunks.decode("utf-8", errors="replace")
                continue
            chunks += byte
            if len(chunks) > 10 * 1024 * 1024:  # 10 MB de seguridad
                raise BridgeError("Respuesta de SketchUp demasiado grande.")

    def _parse_response(self, line: str, request_id: int, command: str) -> Any:
        try:
            data = json.loads(line)
        except json.JSONDecodeError as exc:
            raise BridgeError(
                f"Respuesta no-JSON de SketchUp para '{command}': {line[:200]}"
            ) from exc
        if data.get("id") != request_id:
            raise BridgeError(
                f"Respuesta desincronizada para '{command}' "
                f"(esperaba id={request_id}, llegó id={data.get('id')})."
            )
        if data.get("ok"):
            return data.get("result")
        message = data.get("error", "Error desconocido en SketchUp")
        backtrace = data.get("backtrace") or []
        suffix = ("\n" + "\n".join(backtrace[:3])) if backtrace else ""
        raise BridgeError(f"[{command}] {message}{suffix}")

    # ------------------------------------------------------------------
    # Comodidad
    # ------------------------------------------------------------------

    def ping(self) -> float:
        """Latencia de ida y vuelta en segundos."""
        t0 = time.perf_counter()
        self.call("ping", timeout=5.0)
        return time.perf_counter() - t0


# Instancia compartida por todas las herramientas MCP.
bridge = SketchupBridge()
