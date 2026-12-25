"""bridge.py — Conexión con el plugin Ruby de SketchUp (TCP local o HTTP+token).

Transporte TCP (predeterminado, JSON-lines por socket persistente):

    → {"id": 1, "command": "add_box", "args": {...}}
    ← {"id": 1, "ok": true, "result": {...}}
    ← {"progress": {"step": 1, "total": 5, ...}}   (v1.4, si se pidió)

Transporte HTTP (v1.4, para usar el plugin desde otra máquina de la LAN):

    POST /command  (Authorization: Bearer <token>)
    → body JSON {"id", "command", "args", "progress"}
    ← 200 application/x-ndjson (chunked): líneas {"progress": ...} y, al
      final, {"id": ..., "ok": ..., "result"/"error"}

El bridge mantiene correlación de respuestas por id, reconexión automática
(TCP), notificaciones de progreso vía callback y un heartbeat opcional que
detecta caídas de SketchUp entre comandos (ping cada N segundos).
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import threading
import time
from typing import Any, Callable

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9871
DEFAULT_TIMEOUT = 30.0
DEFAULT_HEARTBEAT_INTERVAL = 15.0

ProgressCallback = Callable[[dict[str, Any]], None]


class BridgeError(RuntimeError):
    """Error devuelto por el plugin de SketchUp o de la conexión."""


class _ConnectionLost(BridgeError):
    """Interna: el socket murió de verdad (es lo único que se reintenta)."""


class SketchupBridge:
    """Cliente thread-safe del servidor del plugin SketchUp (TCP o HTTP)."""

    def __init__(
        self,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        timeout: float = DEFAULT_TIMEOUT,
        transport: str = "tcp",
        token: str | None = None,
        heartbeat_interval: float | None = None,
    ) -> None:
        if transport not in ("tcp", "http"):
            raise ValueError(f"Transporte inválido: {transport!r} (usa 'tcp' o 'http')")
        self.host = host
        self.port = port
        self.timeout = timeout
        self.transport = transport
        self.token = token
        # Heartbeat: None → default (15 s); 0 → desactivado.
        if heartbeat_interval is None:
            heartbeat_interval = DEFAULT_HEARTBEAT_INTERVAL
        self.heartbeat_interval = float(heartbeat_interval)
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._id = 0
        self._hb_id = 0
        self._hb_thread: threading.Thread | None = None
        self._last_pong: float | None = None
        self._dropouts = 0
        self._requests = 0

    # ------------------------------------------------------------------
    # Configuración por variables de entorno
    # ------------------------------------------------------------------

    def apply_env(self) -> None:
        """Aplica SKETCHUP_MCP_HOST/PORT/TRANSPORT/TOKEN/HEARTBEAT si están."""
        host = os.environ.get("SKETCHUP_MCP_HOST")
        if host:
            self.host = host
        port = os.environ.get("SKETCHUP_MCP_PORT")
        if port:
            try:
                self.port = int(port)
            except ValueError:
                pass
        transport = os.environ.get("SKETCHUP_MCP_TRANSPORT", "").lower()
        if transport in ("tcp", "http"):
            self.transport = transport
        token = os.environ.get("SKETCHUP_MCP_TOKEN")
        if token:
            self.token = token
        heartbeat = os.environ.get("SKETCHUP_MCP_HEARTBEAT")
        if heartbeat is not None:
            try:
                self.heartbeat_interval = float(heartbeat)
            except ValueError:
                pass

    # ------------------------------------------------------------------
    # Estado
    # ------------------------------------------------------------------

    def connect(self) -> None:
        """Abre la conexión si no está abierta (lanza BridgeError si falla)."""
        with self._lock:
            self._connect_locked()

    def _connect_locked(self) -> None:
        if self.transport == "http":
            self._http_health_probe()
            self._start_heartbeat()
            return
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
        self._start_heartbeat()

    def close(self) -> None:
        with self._lock:
            self._close_locked()

    def _close_locked(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def is_connected(self) -> bool:
        """True si hay socket TCP vivo (o el último probe HTTP fue OK)."""
        if self.transport == "http":
            return self._last_pong is not None
        return self._sock is not None

    def status(self) -> dict[str, Any]:
        """Diagnóstico del bridge (lo expone la herramienta get_bridge_status)."""
        return {
            "transport": self.transport,
            "host": self.host,
            "port": self.port,
            "connected": self.is_connected(),
            "last_pong": self._last_pong,
            "last_pong_seconds_ago": (
                round(time.time() - self._last_pong, 1) if self._last_pong else None
            ),
            "dropouts_detected": self._dropouts,
            "requests_sent": self._requests,
            "heartbeat_interval": self.heartbeat_interval or 0,
            "token_set": bool(self.token),
        }

    # ------------------------------------------------------------------
    # Llamada de comando
    # ------------------------------------------------------------------

    def call(self, command: str, args: dict[str, Any] | None = None,
             timeout: float | None = None,
             on_progress: ProgressCallback | None = None) -> Any:
        """Envía un comando y espera su respuesta.

        Devuelve el campo `result` si ok=true; lanza BridgeError si ok=false
        o si hay un problema de conexión (con reintento de reconexión).

        on_progress: callback que recibe cada notificación {"step", "total",
        "command", "percent"} que el plugin emite durante operaciones largas
        (solo si el comando lo soporta, p. ej. batch).
        """
        payload_args = args or {}
        with self._lock:
            self._requests += 1
            for attempt in (1, 2):
                self._connect_locked()
                self._id += 1
                request_id = self._id
                if self.transport == "http":
                    try:
                        return self._call_http_locked(
                            command, payload_args, request_id,
                            timeout or self.timeout, on_progress,
                        )
                    except BridgeError:
                        raise
                    except OSError as exc:
                        if attempt == 2:
                            raise BridgeError(
                                f"Conexión HTTP perdida con SketchUp al ejecutar "
                                f"'{command}': {exc}"
                            ) from exc
                        time.sleep(0.3)
                        continue
                line = json.dumps(
                    {"id": request_id, "command": command, "args": payload_args,
                     "progress": on_progress is not None},
                    ensure_ascii=False,
                )
                try:
                    assert self._sock is not None
                    self._sock.settimeout(timeout or self.timeout)
                    self._sock.sendall((line + "\n").encode("utf-8"))
                    while True:
                        response_line = self._sock_file_readline()
                        data = self._parse_line(response_line, command)
                        if "progress" in data and "id" not in data:
                            if on_progress is not None:
                                on_progress(data["progress"])
                            continue
                        break
                except (OSError, _ConnectionLost):
                    self._close_locked()
                    if attempt == 2:
                        raise BridgeError(
                            f"Conexión perdida con SketchUp al ejecutar '{command}'."
                        )
                    time.sleep(0.3)
                    continue
                # La validación de la respuesta va FUERA del try: un error
                # lógico (ok=false) no debe disparar la reconexión.
                return self._parse_response(data, request_id, command)
        raise BridgeError(f"Respuesta no recibida para '{command}'.")

    # ------------------------------------------------------------------
    # Transporte TCP
    # ------------------------------------------------------------------

    def _sock_file_readline(self) -> str:
        """Lee una línea del socket (acumula bytes hasta \\n)."""
        assert self._sock is not None
        chunks = bytearray()
        while True:
            byte = self._sock.recv(1)
            if not byte:
                raise _ConnectionLost("SketchUp cerró la conexión.")
            if byte == b"\n":
                if chunks:
                    return chunks.decode("utf-8", errors="replace")
                continue
            chunks += byte
            if len(chunks) > 10 * 1024 * 1024:  # 10 MB de seguridad
                raise BridgeError("Respuesta de SketchUp demasiado grande.")

    def _parse_line(self, line: str, command: str) -> dict[str, Any]:
        try:
            data = json.loads(line)
        except json.JSONDecodeError as exc:
            raise BridgeError(
                f"Respuesta no-JSON de SketchUp para '{command}': {line[:200]}"
            ) from exc
        if not isinstance(data, dict):
            raise BridgeError(
                f"Respuesta inesperada de SketchUp para '{command}': {line[:200]}"
            )
        return data

    def _parse_response(self, data: dict[str, Any], request_id: int,
                        command: str) -> Any:
        if data.get("id") != request_id:
            raise BridgeError(
                f"Respuesta desincronizada para '{command}' "
                f"(esperaba id={request_id}, llegó id={data.get('id')})."
            )
        if data.get("ok"):
            self._last_pong = time.time()
            return data.get("result")
        message = data.get("error", "Error desconocido en SketchUp")
        backtrace = data.get("backtrace") or []
        suffix = ("\n" + "\n".join(backtrace[:3])) if backtrace else ""
        raise BridgeError(f"[{command}] {message}{suffix}")

    # ------------------------------------------------------------------
    # Transporte HTTP (LAN con token)
    # ------------------------------------------------------------------

    def _http_health_probe(self, timeout: float = 5.0) -> None:
        """GET /health: comprobación de vida sin token."""
        try:
            conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
            conn.request("GET", "/health")
            resp = conn.getresponse()
            body = resp.read()
            conn.close()
        except OSError as exc:
            self._last_pong = None
            raise BridgeError(
                f"No se pudo conectar con el servidor HTTP de SketchUp en "
                f"http://{self.host}:{self.port}. Comprueba que el servidor "
                "HTTP (LAN) está activo en el plugin (Extensiones → SketchUp "
                f"MCP → Servidor HTTP (LAN)). Detalle: {exc}"
            ) from exc
        if resp.status != 200:
            self._last_pong = None
            raise BridgeError(
                f"El servidor HTTP de SketchUp respondió {resp.status}: "
                f"{body.decode('utf-8', 'replace')[:200]}"
            )
        self._last_pong = time.time()

    def _call_http_locked(self, command: str, args: dict[str, Any],
                          request_id: int, timeout: float,
                          on_progress: ProgressCallback | None) -> Any:
        payload = json.dumps(
            {"id": request_id, "command": command, "args": args,
             "progress": on_progress is not None},
            ensure_ascii=False,
        ).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/x-ndjson",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        try:
            conn.request("POST", "/command", body=payload, headers=headers)
            resp = conn.getresponse()
            if resp.status != 200:
                body = resp.read().decode("utf-8", "replace")[:300]
                if resp.status == 401:
                    raise BridgeError(
                        "Token rechazado por el servidor HTTP de SketchUp "
                        "(401). Revisa el token (SKETCHUP_MCP_TOKEN) y el "
                        "configurado en el plugin."
                    )
                raise BridgeError(
                    f"HTTP {resp.status} de SketchUp para '{command}': {body}"
                )
            # Respuesta ndjson en streaming: líneas de progreso y, al final,
            # la respuesta con id (decodificación de chunks automática).
            buf = b""
            while True:
                chunk = resp.read1(65536)
                if not chunk:
                    raise BridgeError(
                        "El servidor HTTP de SketchUp cerró la conexión antes "
                        f"de responder a '{command}'."
                    )
                buf += chunk
                while b"\n" in buf:
                    raw, buf = buf.split(b"\n", 1)
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    data = self._parse_line(line, command)
                    if "progress" in data and "id" not in data:
                        if on_progress is not None:
                            on_progress(data["progress"])
                        continue
                    return self._parse_response(data, request_id, command)
        finally:
            try:
                conn.close()
            except OSError:
                pass

    # ------------------------------------------------------------------
    # Heartbeat (v1.4): ping periódico para detectar caídas entre comandos
    # ------------------------------------------------------------------

    def _start_heartbeat(self) -> None:
        if self.heartbeat_interval <= 0:
            return
        if self._hb_thread is not None and self._hb_thread.is_alive():
            return
        self._hb_thread = threading.Thread(
            target=self._heartbeat_loop, daemon=True, name="sketchup-mcp-heartbeat"
        )
        self._hb_thread.start()

    def _heartbeat_loop(self) -> None:
        while self.heartbeat_interval > 0:
            time.sleep(self.heartbeat_interval)
            if self.heartbeat_interval <= 0:
                break
            # Nunca bloquea a una llamada en curso: si el lock está ocupado,
            # se salta este latido.
            if not self._lock.acquire(blocking=False):
                continue
            try:
                if self.transport == "http":
                    self._http_health_probe(timeout=5.0)
                elif self._sock is not None:
                    self._heartbeat_ping_locked()
            except BridgeError:
                # SketchUp se cerró o se descolgó: soltar el socket para que
                # la próxima llamada reconecte desde cero.
                if self.transport == "tcp":
                    self._close_locked()
                self._dropouts += 1
            except Exception:
                # Cualquier otra cosa (p. ej. servidor deteniéndose): salir.
                break
            finally:
                self._lock.release()

    def _heartbeat_ping_locked(self) -> None:
        assert self._sock is not None
        self._hb_id -= 1
        request_id = self._hb_id
        line = json.dumps(
            {"id": request_id, "command": "ping", "args": {}}, ensure_ascii=False
        )
        self._sock.settimeout(5.0)
        self._sock.sendall((line + "\n").encode("utf-8"))
        response = self._sock_file_readline()
        data = self._parse_line(response, "ping")
        self._parse_response(data, request_id, "ping")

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
