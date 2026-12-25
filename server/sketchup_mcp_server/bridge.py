"""bridge.py — Conexión con el plugin Ruby de SketchUp (TCP local o HTTP+token).

Transporte TCP (v1.6: protocolo autenticado, JSON-lines por socket):

    → {"hello": {"version": 2, "client_id": "..."}}
    ← {"auth_challenge": {"session_id", "nonce", "version"}}
    → {"auth_response": {"nonce", "mac"}}         (HMAC-SHA256 del secreto)
    ← {"auth_ok": {"session_id", "client_id", "profile", "permissions"}}
    → {"id": 1, "seq": n, "command": "add_box",
    │    "args": "<json crudo>", "mac": "<hmac de sesión>"}
    → {"cancel": 1, "seq": m, "mac": "..."}      (cancelación firmada)
    ← {"id": 1, "ok": true, "result": {...}}
    ← {"progress": {...}}                           (si se pidió)

    El secreto NUNCA viaja: firma el desafío (HMAC-SHA256) y deriva la
    clave de sesión; cada mensaje lleva secuencia monotónica + MAC, lo
    que impide repetición o modificación. Sesión caducada → el bridge
    rehace el handshake y reintenta una vez.

Transporte HTTP (v1.4, para usar el plugin desde otra máquina de la LAN):

    POST /command  (Authorization: Bearer <token>)
    → body JSON {"id", "command", "args", "progress"}
    ← 200 application/x-ndjson (chunked): líneas {"progress": ...} y, al
      final, {"id": ..., "ok": ..., "result"/"error"}
    POST /cancel   (v1.5) → body JSON {"id": <id del comando en curso>

Transporte HTTPS (v1.5): mismo HTTP pero con TLS usando el certificado
autofirmado generado por el plugin (Activar HTTPS en el menú). Con
SKETCHUP_MCP_CAFILE (o --sketchup-cafile) se verifica contra el .crt
copiado desde el equipo con SketchUp; sin CA, se confía en el certificado
(bearer token sigue siendo obligatorio en el servidor).

El bridge mantiene correlación de respuestas por id, reconexión automática
(TCP), notificaciones de progreso vía callback, un heartbeat opcional que
detecta caídas de SketchUp entre comandos (ping cada N segundos) y
cancelación cooperativa de la operación en curso (v1.5).
"""

from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import secrets
import socket
import ssl
import threading
import time
from typing import Any, Callable

from .credentials import discover_local_credentials

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9871
DEFAULT_TIMEOUT = 30.0
DEFAULT_HEARTBEAT_INTERVAL = 15.0
PROTOCOL_VERSION = 2
SESSION_LABEL = b"skmcp-session-v2"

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
        use_tls: bool = False,
        cafile: str | None = None,
        client_id: str | None = None,
        secret: str | None = None,
    ) -> None:
        if transport not in ("tcp", "http"):
            raise ValueError(f"Transporte inválido: {transport!r} (usa 'tcp' o 'http')")
        self.host = host
        self.port = port
        self.timeout = timeout
        self.transport = transport
        self.token = token
        # v1.6: identidad del cliente para el protocolo autenticado del
        # TCP (challenge-response HMAC-SHA256). Por defecto, del entorno
        # SKETCHUP_MCP_CLIENT_ID / SKETCHUP_MCP_SECRET (creados por el
        # usuario en el menú Seguridad y clientes del plugin).
        self.client_id = client_id or os.environ.get("SKETCHUP_MCP_CLIENT_ID")
        self.secret = secret or os.environ.get("SKETCHUP_MCP_SECRET")
        # v1.5: TLS para el transporte HTTP (LAN). cafile = certificado
        # autofirmado del plugin copiado a este equipo (verificación
        # estricta); sin cafile se confía en el certificado (LAN de
        # confianza — el token sigue protegiendo /command).
        self.use_tls = bool(use_tls)
        self.cafile = cafile
        self._ssl_context: ssl.SSLContext | None = None
        # Sesión autenticada del protocolo v2 (clave + secuencia).
        self._session_key: bytes | None = None
        self._session_id: str | None = None
        self._session_profile: str | None = None
        self._seq = 0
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
        # v1.5: comando en curso (para cancel_inflight). Escrito bajo lock;
        # leído sin lock desde el hilo que cancela (best-effort).
        self._current_id: int | None = None
        self._current_command: str | None = None

    # ------------------------------------------------------------------
    # Configuración por variables de entorno
    # ------------------------------------------------------------------

    def apply_env(self) -> None:
        """Aplica SKETCHUP_MCP_HOST/PORT/TRANSPORT/TOKEN/HEARTBEAT/TLS/CAFILE
        y las credenciales v1.6 CLIENT_ID/SECRET."""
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
        client_id = os.environ.get("SKETCHUP_MCP_CLIENT_ID")
        if client_id:
            self.client_id = client_id
        secret = os.environ.get("SKETCHUP_MCP_SECRET")
        if secret:
            self.secret = secret
        heartbeat = os.environ.get("SKETCHUP_MCP_HEARTBEAT")
        if heartbeat is not None:
            try:
                self.heartbeat_interval = float(heartbeat)
            except ValueError:
                pass
        if os.environ.get("SKETCHUP_MCP_TLS", "").strip().lower() in (
            "1", "true", "yes", "on"
        ):
            self.use_tls = True
        cafile = os.environ.get("SKETCHUP_MCP_CAFILE")
        if cafile:
            self.cafile = cafile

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
        # v1.6: el TCP exige el handshake autenticado antes de comandos.
        self._handshake_locked()
        self._start_heartbeat()

    # ------------------------------------------------------------------
    # Protocolo autenticado v2 (v1.6)
    # ------------------------------------------------------------------

    def _handshake_locked(self) -> None:
        """Handshake challenge-response HMAC-SHA256 (v2).

        Firmas con el secreto del cliente el desafío del servidor y deriva
        la clave de sesión. El secreto nunca se transmite. Requerido en
        TODO servidor v1.6+; el modo legado sin autenticar es opt-in del
        usuario en el plugin.
        """
        assert self._sock is not None
        if not self.client_id or not self.secret:
            # v1.6.2: sin credenciales configuradas, se intenta el almacén
            # local del plugin (clients.json del mismo usuario). Hace
            # "instalar y funcionar" otra vez en el caso local típico;
            # lo configurado explícitamente (argumentos/entorno) SIEMPRE
            # gana, y el secreto sigue sin viajar (firma HMAC).
            discovered = discover_local_credentials()
            if discovered:
                self.client_id, self.secret = discovered
        if not self.client_id or not self.secret:
            self._sock = None
            raise BridgeError(
                "El plugin de SketchUp exige autenticación desde la v1.6 "
                "(protocolo TCP v2) y este cliente no tiene credenciales. "
                "Se buscó el almacén local del plugin (clients.json) sin "
                "éxito. En SketchUp: Extensiones → SketchUp MCP → Seguridad "
                "y clientes → Ver credenciales de un cliente..., y configura "
                "aquí SKETCHUP_MCP_CLIENT_ID y SKETCHUP_MCP_SECRET (o los "
                "argumentos --sketchup-client-id/--sketchup-secret); si el "
                "servidor corre en la misma máquina que SketchUp, basta con "
                "dejar que el servidor encuentre clients.json solo. Guía "
                "completa: docs/MIGRACION_V160.md del repositorio."
            )
        try:
            secret_bytes = bytes.fromhex(self.secret)
        except ValueError as exc:
            self._sock = None
            raise BridgeError(
                "SKETCHUP_MCP_SECRET no es un secreto hexadecimal válido "
                "(64 caracteres). Vuelve a copiarlo desde el menú Seguridad "
                "y clientes del plugin."
            ) from exc
        hello = {"hello": {"version": PROTOCOL_VERSION, "client_id": self.client_id}}
        self._sock.sendall((json.dumps(hello) + "\n").encode("utf-8"))
        challenge = self._read_auth_line()
        if "auth_error" in challenge:
            self._sock = None
            err = challenge["auth_error"]
            raise BridgeError(
                f"SketchUp rechazó la autenticación ({err.get('code')}): "
                f"{err.get('error')}"
            )
        if "auth_challenge" not in challenge:
            self._sock = None
            raise BridgeError(
                f"Respuesta inesperada del servidor de SketchUp (se esperaba "
                f"auth_challenge): {str(challenge)[:200]}. ¿El plugin es de "
                "una versión anterior a la 1.6.0? Actualízalo con el .rbz "
                "de la última Release."
            )
        server_nonce = challenge["auth_challenge"]["nonce"]
        client_nonce = secrets.token_hex(16)
        mac = hmac.new(
            secret_bytes, (server_nonce + client_nonce).encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        response = {"auth_response": {"nonce": client_nonce, "mac": mac}}
        self._sock.sendall((json.dumps(response) + "\n").encode("utf-8"))
        verdict = self._read_auth_line()
        if "auth_ok" not in verdict:
            self._sock = None
            if "auth_error" in verdict:
                err = verdict["auth_error"]
                raise BridgeError(
                    f"Autenticación rechazada por SketchUp ({err.get('code')}): "
                    f"{err.get('error')}"
                )
            raise BridgeError(
                f"Respuesta inesperada durante el handshake: {str(verdict)[:200]}"
            )
        self._session_key = hmac.new(
            secret_bytes,
            (server_nonce + client_nonce).encode("utf-8") + SESSION_LABEL,
            hashlib.sha256,
        ).digest()
        self._session_id = verdict["auth_ok"].get("session_id")
        self._session_profile = verdict["auth_ok"].get("profile")
        self._seq = 0

    def _read_auth_line(self) -> dict[str, Any]:
        """Lee una línea del socket durante el handshake (con timeout corto)."""
        assert self._sock is not None
        self._sock.settimeout(10.0)
        try:
            return self._parse_line(self._sock_file_readline(), "handshake")
        except (OSError, _ConnectionLost) as exc:
            raise BridgeError(
                f"Conexión perdida durante el handshake con SketchUp: {exc}"
            ) from exc
        finally:
            try:
                self._sock.settimeout(self.timeout)
            except OSError:
                pass

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def _message_mac(self, seq: int, request_id: int, command: str,
                     args_json: str) -> str:
        assert self._session_key is not None
        return hmac.new(
            self._session_key,
            f"cmd|{seq}|{request_id}|{command}|{args_json}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def _cancel_mac(self, seq: int, request_id: int) -> str:
        assert self._session_key is not None
        return hmac.new(
            self._session_key,
            f"cancel|{seq}|{request_id}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def close(self) -> None:
        with self._lock:
            self._close_locked()

    def _close_locked(self) -> None:
        self._session_key = None
        self._session_id = None
        self._session_profile = None
        self._seq = 0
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
            "transport": self.transport + ("s" if self.use_tls else ""),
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
            "tls": self.use_tls,
            "tls_cafile": self.cafile,
            "current_command": self._current_command,
            # v1.6: identidad y sesión del protocolo autenticado.
            "client_id": self.client_id,
            "authenticated": self._session_key is not None,
            "session_profile": self._session_profile,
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
            try:
                for attempt in (1, 2):
                    self._connect_locked()
                    self._id += 1
                    request_id = self._id
                    self._current_id = request_id
                    self._current_command = command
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
                    # v1.6: mensaje del protocolo autenticado. Los args
                    # viajan como cadena JSON cruda y el MAC cubre los bytes
                    # exactos (sin ambigüedad de serialización entre lenguajes).
                    args_json = json.dumps(payload_args, ensure_ascii=False)
                    seq = self._next_seq()
                    line = json.dumps(
                        {"id": request_id, "seq": seq, "command": command,
                         "args": args_json,
                         "mac": self._message_mac(seq, request_id, command, args_json),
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
                    # v1.6: sesión caducada (timeout de inactividad o secuencia
                    # desincronizada): rehacer el handshake y reintentar una vez.
                    if data.get("session_expired"):
                        self._close_locked()
                        if attempt == 1:
                            continue
                        raise BridgeError(
                            f"La sesión con SketchUp caducó al ejecutar '{command}' "
                            "y no se pudo reautenticar."
                        )
                    # La validación de la respuesta va FUERA del try: un error
                    # lógico (ok=false) no debe disparar la reconexión.
                    return self._parse_response(data, request_id, command)
            finally:
                self._current_id = None
                self._current_command = None
        raise BridgeError(f"Respuesta no recibida para '{command}'.")

    # ------------------------------------------------------------------
    # Cancelación cooperativa (v1.5)
    # ------------------------------------------------------------------

    def cancel_inflight(self) -> dict[str, Any]:
        """Pide al plugin que cancele la operación en curso. NO bloquea.

        Puede llamarse desde otro hilo mientras `call` está esperando la
        respuesta (el lock no se toma): envía {"cancel": id} por el socket
        TCP en vuelo o hace POST /cancel en el transporte HTTP. El plugin la
        comprueba entre pasos del batch y en los bucles del motor booleano,
        revierte el modelo con abort_operation y responde {cancelled: true}.
        """
        rid = self._current_id
        command = self._current_command
        if rid is None:
            return {
                "cancelled": False,
                "reason": "No hay ninguna operación en curso en el puente.",
            }
        sent = False
        detail: str | None = None
        if self.transport == "tcp":
            sock = self._sock
            if sock is not None:
                try:
                    # v1.6: cancelación firmada con la clave de sesión
                    # (una línea {"cancel": id} anónima ya no se acepta).
                    seq = self._seq + 1
                    line = json.dumps(
                        {"cancel": rid, "seq": seq, "mac": self._cancel_mac(seq, rid)},
                        ensure_ascii=False,
                    )
                    sock.sendall((line + "\n").encode("utf-8"))
                    self._seq = seq
                    sent = True
                except (OSError, AssertionError) as exc:
                    detail = str(exc)
        else:
            try:
                payload = json.dumps({"id": rid}, ensure_ascii=False).encode("utf-8")
                headers = {"Content-Type": "application/json"}
                if self.token:
                    headers["Authorization"] = f"Bearer {self.token}"
                conn = self._http_connection(timeout=5.0)
                try:
                    conn.request("POST", "/cancel", body=payload, headers=headers)
                    resp = conn.getresponse()
                    resp.read()
                    sent = resp.status == 200
                    if not sent:
                        detail = f"HTTP {resp.status}"
                finally:
                    try:
                        conn.close()
                    except OSError:
                        pass
            except (OSError, BridgeError) as exc:
                detail = str(exc)
        if sent:
            return {
                "cancelled": True,
                "request_id": rid,
                "command": command,
                "note": "Cancelación solicitada; el plugin la aplica en el "
                        "próximo punto de comprobación (entre pasos de un batch "
                        "o en el motor booleano) y revierte el modelo.",
            }
        return {
            "cancelled": False,
            "request_id": rid,
            "command": command,
            "reason": f"No se pudo enviar la cancelación: {detail or 'sin conexión'}.",
        }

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

    def _http_connection(self, timeout: float) -> http.client.HTTPConnection:
        """Conexión HTTP(S) al plugin: HTTPS con contexto TLS si use_tls."""
        if not self.use_tls:
            return http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        if self._ssl_context is None:
            self._ssl_context = self._build_ssl_context()
        return http.client.HTTPSConnection(
            self.host, self.port, timeout=timeout, context=self._ssl_context
        )

    def _build_ssl_context(self) -> ssl.SSLContext:
        if self.cafile:
            # Verificación estricta contra el certificado del plugin (copia
            # del .crt generado en el equipo con SketchUp).
            return ssl.create_default_context(cafile=self.cafile)
        # Certificado autofirmado sin CA conocida (LAN de confianza): no se
        # verifica la cadena, pero el token sigue siendo obligatorio.
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx

    def _http_health_probe(self, timeout: float = 5.0) -> None:
        """GET /health: comprobación de vida sin token."""
        scheme = "https" if self.use_tls else "http"
        try:
            conn = self._http_connection(timeout=timeout)
            conn.request("GET", "/health")
            resp = conn.getresponse()
            body = resp.read()
            conn.close()
        except (OSError, ssl.SSLError) as exc:
            self._last_pong = None
            raise BridgeError(
                f"No se pudo conectar con el servidor HTTP de SketchUp en "
                f"{scheme}://{self.host}:{self.port}. Comprueba que el servidor "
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
        conn = self._http_connection(timeout=timeout)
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
        # v1.6: el ping del heartbeat usa el mismo formato firmado que
        # cualquier otro comando (consume secuencia y verifica la sesión).
        seq = self._next_seq()
        line = json.dumps(
            {"id": request_id, "seq": seq, "command": "ping", "args": "{}",
             "mac": self._message_mac(seq, request_id, "ping", "{}")},
            ensure_ascii=False,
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
