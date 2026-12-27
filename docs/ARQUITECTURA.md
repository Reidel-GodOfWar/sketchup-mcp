# Arquitectura de SketchUp MCP

## Visión general

El sistema tiene tres procesos que colaboran:

```
┌────────────────┐  MCP (stdio / HTTP)  ┌─────────────────┐  TCP 127.0.0.1:9871  ┌──────────────────────┐
│ Cliente IA     │ ◄──────────────────► │ Servidor MCP    │ ◄──────────────────► │ SketchUp Pro         │
│ (Claude, ...)  │     JSON-RPC 2.0     │ (FastMCP, Py)   │    JSON-lines        │ + plugin Ruby        │
└────────────────┘                      └─────────────────┘                      └──────────────────────┘
```

## 1. Plugin Ruby (dentro de SketchUp)

**Archivos** (`plugin/`):

| Archivo | Responsabilidad |
| --- | --- |
| `sketchup_mcp.rb` | Punto de entrada; define `loaded?`/`mark_loaded!` y **después** registra la extensión (el registro carga `main.rb` de forma síncrona mientras este módulo aún se define — issue #1) |
| `sketchup_mcp/main.rb` | Menú *Extensiones → SketchUp MCP* (incluye el submenú HTTP LAN), arranque idempotente, ajustes persistentes |
| `sketchup_mcp/server.rb` | Servidor TCP: hilos lectores + cola compartida + poller del hilo principal; emisión de progreso |
| `sketchup_mcp/http_server.rb` | v1.4: servidor HTTP con token para LAN (health/command, ndjson chunked) |
| `sketchup_mcp/json_min.rb` | Parser/serializador JSON propio (el Ruby de Windows no incluye `json`) |
| `sketchup_mcp/commands.rb` | Registro de comandos + utilidades + comandos de contexto |
| `sketchup_mcp/commands_geometry.rb` | Dibujo, primitivas, transformaciones |
| `sketchup_mcp/commands_scene.rb` | Capas, materiales, componentes, cámara, escenas, archivos, Ruby |
| `sketchup_mcp/commands_extras.rb` | v1.1.0: follow me, visibilidad/nombres, versiones y batch atómico (con progreso desde v1.4) |
| `sketchup_mcp/commands_v12.rb` / `commands_booleans.rb` | v1.2.0 (matrices, selección, cotas...) / v1.3.0 (booleanas) |
| `sketchup_mcp/solid_ops.rb` | Motor CSG en Ruby puro: cortes, clasificación por paridad de rayos, fusión coplanaria y aceleración por bboxes (v1.4) |
| `sketchup_mcp/commands_models.rb` | v1.4: multi-modelo y estado del servidor |
| `sketchup_mcp/measurements.rb` | v1.7: motor de mediciones en Ruby puro — unidades (familias mm/cm/m/in/ft con redondeo solo al final), geometría (área Newell con agujeros, triangulación abanico/ear-clip, volumen por divergencia con verificación manifold de cáscara), adaptadores de la API con `respond_to?` (funciona igual contra el mock) y extracción con transformaciones acumuladas + rutas de instancia |
| `sketchup_mcp/commands_measurements.rb` | v1.7: los 9 comandos de medición/clasificación sobre el motor (contratos §7.7), paginación tipo `list_entities` y auditoría `measurement.*` |

### El problema del threading de SketchUp

La API Ruby de SketchUp **no es thread-safe**: solo el hilo principal puede
tocar el modelo. Un `TCPServer` bloqueante en el hilo principal congelaría
la interfaz. Solución adoptada:

```
[Hilo lector]  accept() → gets() → parse JSON → Queue.push(Request)
                                                  │
[Hilo principal] UI.start_timer(50ms) → Queue.pop → dispatch()
                → model.start_operation → comando → commit_operation
                → socket.puts(respuesta JSON)
```

- Los hilos de lectura **nunca** tocan el modelo: solo encolan.
- El poller (timer repetitivo de 50 ms) procesa la cola completa en el hilo
  principal, dentro de operaciones deshacibles (`start_operation` /
  `commit_operation` / `abort_operation` en error).
- Los sockets se guardan en una lista sincronizada para cerrarlos limpiamente
  al detener el servidor.

### Protocolo TCP (JSON-lines)

Una petición por línea, una respuesta por línea:

```json
→ {"id": 1, "command": "add_box", "args": {"origin": {"x":0,"y":0,"z":0}, "width": 196.9, ...}}
← {"id": 1, "ok": true, "result": {"type": "face", "id": 1042}}
← {"id": 1, "ok": false, "error": "ArgumentError: Falta el argumento 'origin'", "backtrace": ["..."]}
```

- `id`: correlación petición↔respuesta (el bridge Python lo verifica).
- `command`: nombre registrado en `Commands.register`.
- `args`: objeto JSON plano; cada comando valida sus propios argumentos.
- Errores de Ruby se capturan con `backtrace` acortado (6 frames).
- Desde v1.1.0 existe `batch`: varios comandos dentro de la MISMA operación
  deshacible; si uno falla, `abort_operation` revierte todo el lote.
- Desde v1.4, una petión con `"progress": true` puede recibir antes de la
  respuesta líneas de **notificación de progreso** (sin `id`):

```json
→ {"id": 2, "command": "batch", "args": {...}, "progress": true}
← {"progress": {"step": 1, "total": 4, "command": "add_box", "percent": 0.0}}
← {"progress": {"step": 2, "total": 4, "command": "draw_face", "percent": 25.0}}
← {"id": 2, "ok": true, "result": {"executed": 4, ...}}
```

El bridge las reenvía como notificaciones MCP (`notifications/progress`
con el `progressToken` del cliente y mensajes de logging). Los clientes que
no enviaron `progressToken` no reciben nada distinto.

### Transporte HTTP con token (v1.4, LAN)

`http_server.rb` añade un segundo transporte para controlar SketchUp desde
otra máquina de la red: `GET /health` (vida, sin token) y `POST /command`
con `Authorization: Bearer <token>` (o `X-SketchUp-Token`), cuerpo
`{"id", "command", "args", "progress"}` y respuesta `application/x-ndjson`
con `Transfer-Encoding: chunked` (una línea JSON por chunk: progresos y,
  al final, la respuesta con `id`). Sin token configurado el servidor no
  arranca; la comparación es por digest SHA-256.

Los dos servidores (TCP y HTTP) desembocan en la MISMA cola de comandos
(`Server.queue`), de modo que todo se sigue ejecutando en el hilo
principal de SketchUp a través del poller — la API Ruby no es thread-safe
y ningún hilo de red toca el modelo. El `Request` lleva un *sink* (el
socket TCP o un adaptador que encola chunks HTTP) al que se escriben
respuestas y progresos.

### Por qué un JSON propio

El Ruby empaquetado con SketchUp en Windows es una build reducida sin la
librería estándar `json`. `json_min.rb` implementa parser (con escapes
`\uXXXX` y pares sustitutos UTF-16) y generador suficientes para el protocolo.

## 2. Servidor MCP (Python)

**Archivos** (`server/sketchup_mcp_server/`):

| Archivo | Responsabilidad |
| --- | --- |
| `__main__.py` | CLI (`python -m sketchup_mcp_server`), transporte stdio/HTTP/SSE, configuración del bridge (args + `SKETCHUP_MCP_*`) |
| `bridge.py` | Cliente TCP/HTTP: socket persistente, reintento, correlación por id, progreso y heartbeat |
| `core.py` | Instancia `FastMCP`, conversión de unidades (m/cm/mm/ft/in → pulgadas) |
| `tools_geometry.py` | Herramientas MCP de dibujo/geometría |
| `tools_scene.py` | Herramientas MCP de escena/gestión |
| `tools_extras.py` | v1.1.0: herramientas nuevas + recursos y prompts MCP |
| `tools_v12.py` / `tools_booleans.py` / `tools_templates.py` | v1.2.0 / v1.3.0 (matrices, estilos... / booleanas / plantillas) |
| `tools_models.py` | v1.4: multi-modelo y diagnóstico |
| `tools_measurements.py` | v1.7: las nueve herramientas del motor de mediciones (medición, clasificación y validación) |
| `tools_qto.py` | v1.8: las nueve herramientas de cantidades (perfiles, snapshots, comparación, informe y exportación) |
| `qto_engine.py` | v1.8: motor declarativo de reglas ADR-006 — árboles de expresión sin `eval`, álgebra dimensional (L/M/moneda), ciclos, tipos de cantidad, procedencia, determinismo |
| `qto_profiles.py` | v1.8: los 9 perfiles integrados versionados (§8.3/§8.4) |
| `qto_export.py` | v1.8: exportadores CSV/JSON/XLSX sin dependencias (SpreadsheetML mínimo con ZIP determinista) |
| `qto_revisions.py` | v1.10: almacén de revisiones persistente (JSON por revisión, escritura atómica, hash de contenido verificado) + comparación por partida/planta/zona con herencia v1.7 y atribución de cambios de reglas (§8.7) |
| `qto_compare.py` | v1.10: comparación de revisiones de REGLAS (partidas, parámetros con procedencia, compatibilidad de re-ejecución) |
| `construction_systems.py` | v1.10: biblioteca declarativa de sistemas constructivos (expansión a batch atómico con `$ref`+`path`) |
| `doc_engine.py` | v1.10: ensamblado puro de la documentación de proyecto (nada se inventa: lo que falta se declara) |
| `interop.py` | v1.10: diccionario de datos de la clasificación (JSON abierto) + mapeo IFC4 `schema_validated` (plan §5 de docs/INTEROPERABILIDAD.md) + estado honesto de interoperabilidad |
| `ifc_validation.py` | v1.10: validación REAL del mapeo IFC4 (plan §5): snapshot → IFC4 escrito con IfcOpenShell (opcional) → lectura independiente → reglas EXPRESS, matriz 13/13, cantidades contra plantillas oficiales, agregación por plantas y PSets §8.1; determinista (GlobalIds UUIDv5) |
| `tools_revisions.py` / `tools_systems.py` / `tools_docs.py` | v1.10: las doce herramientas MCP de revisiones, sistemas, documentación e interoperabilidad |
| `templates.py` | Definición de las plantillas paramétricas (expansión a batch) |

### Bridge TCP/HTTP

- Un único lock (`threading.Lock`) serializa las llamadas hacia SketchUp
  (los clientes MCP pueden ser concurrentes).
- Reconexión automática (un reintento) si la conexión se perdió; los
  errores lógicos (`ok: false`) NO reconectan, solo se propagan.
- **Heartbeat** (v1.4): hilo demonio que hace ping cada 15 s con try-lock
  (nunca compite con llamadas en curso); si SketchUp no responde, cierra
  el socket para forzar reconexión y cuenta la caída
  (`get_bridge_status`). `SKETCHUP_MCP_HEARTBEAT=0` lo desactiva.
- **Progreso** (v1.4): `call(..., on_progress=...)` recibe las líneas
  `{"progress": ...}` del plugin; `run_batch` las convierte en
  notificaciones MCP de progreso/logging.
- En transporte HTTP cada llamada es un `POST /command` con Bearer token;
  `/health` sirve de probe de conexión.

### Unidades

SketchUp usa **pulgadas** internamente. Cada herramienta acepta `unit` y el
servidor convierte antes de enviar (`unit_factor` en `core.py`):
`1 m = 1000/25.4 in`, `1 ft = 12 in`, etc. Los ángulos siempre van en
radianes y las normales/ejes no se escalan.

## 3. Tests (`tests/`)

| Archivo | Qué cubre |
| --- | --- |
| `sketchup_mock.rb` | Mock completo de la SketchUp API (Geom, Model, Entities, UI...) que carga el **plugin real** y sirve el protocolo por TCP |
| `test_bridge.py` | Bridge contra un servidor falso: éxitos, errores, desincronización, rechazo de conexión, reconexión; conversión de unidades |
| `test_e2e_protocol.py` | 14 tests E2E Python↔mock: ping, contexto, geometría, errores de argumentos, capas, Ruby |
| `test_mcp_stdio.py` | Ciclo MCP completo real: initialize → tools/list → tools/call (incl. unidades y propagación de errores) |
| `test_plugin_load.py` | Regresión del issue #1 (carga síncrona del plugin e idempotencia) |
| `test_e2e_extras.py` | v1.1.0: fixes (get_camera/redo/new_model) y comandos nuevos (batch, follow me...) |
| `test_mcp_extras.py` | v1.1.0 a nivel MCP: herramientas nuevas, screenshot base64, recursos y prompts |

El mock es clave: permite validar el **código Ruby real del plugin** (no una
copia) fuera de Windows/SketchUp, en CI.

## Decisiones de diseño (y por qué)

1. **TCP local en lugar de stdio directo en Ruby**: SketchUp no puede ceder
   stdio a un proceso hijo de forma fiable; el socket local es el patrón
   habitual en puentes de este tipo y funciona en ambas plataformas.
2. **TCP local en 127.0.0.1 y autenticado (v1.6.0)**: el transporte TCP exige
   handshake HMAC-SHA256 (protocolo v2, sesión firmada por mensaje); la LAN
   solo se activa manualmente por HTTP con token y TLS recomendado (v1.4/v1.5).
   No existe superficie de comandos anónima: todo transporte exige identidad
   verificada.
3. **145 herramientas en vez de una mega-herramienta**: los modelos eligen
   mejor entre herramientas con contrato claro (JSON Schema autogenerado por
   FastMCP desde los type hints).
4. **`execute_ruby` como válvula de escape**: cubre el 100% de la API sin
   inflar el número de herramientas; documentado como uso avanzado.
5. **FastMCP**: genera los schemas, la validación y el transporte con poco
   código; es el SDK de referencia del ecosistema MCP en Python.

## Extensión del sistema

- **Nuevo comando Ruby**: `Commands.register('mi_comando') { |args| ... }` en
  `commands_*.rb` + herramienta Python con `@mcp.tool` que llame al bridge
  (+ entrada en `PERMISSION_TABLE` de `security.rb`: sin entrada, el
  despachador rechaza el comando por desconocido — fail closed).
- **Nueva regla de cantidades**: edita un perfil (get_qto_profile →
  create_qto_profile con versión nueva): fórmulas como árboles JSON con
  nodos whitelisted; nunca código. `validate_qto_profile` explica cada
  problema antes de ejecutar.
- **Nuevo cliente IA**: copia `clients/generic_mcp_config.json` y adapta el
  nombre del ejecutable (`python`) si hace falta la ruta completa.
- **Cambiar el puerto**: menú del plugin (persiste con `Sketchup.write_default`)
  y variable `SKETCHUP_MCP_PORT` en la config del cliente.
