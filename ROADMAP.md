# ROADMAP — SketchUp MCP

**Hoja de ruta técnica y funcional**
**Documento:** 2.0.0 (revisión reanclada; fusiona la propuesta 1.0.0 con el registro histórico del repositorio)
**Línea base:** SketchUp MCP **v1.5.0** (commit e31b814, 2026-12-25)
**Estado:** Propuesta de evolución
**Idioma del proyecto:** español para documentación, interacción y comentarios nuevos

---

## 0. Registro de revisión 2.0.0 (correcciones sobre la propuesta 1.0.0)

La propuesta original de este documento estaba anclada a la v1.4.0 y asumía
que la v1.5.0 sería la fase *Security Foundation*. La validación contra el
repositorio real demuestra que **la v1.5.0 ya está publicada con otro
contenido** (panel de estado, cancelación cooperativa y HTTPS/TLS para la
LAN), por lo que esta revisión:

1. **Reancla la línea base a v1.5.0** y corrige las cifras verificadas
   automáticamente contra el código: **90 herramientas MCP**, **87 comandos
   Ruby**, **211 tests Python + 50 tests Ruby** en verde (CI).
2. **Renumera las fases** para no colisionar con la versión ya liberada:

   | Propuesta 1.0.0 | Esta revisión | Contenido |
   |---|---|---|
   | v1.4.1 | **v1.5.1** | Integridad y correcciones críticas |
   | v1.5.0 Security Foundation | **v1.6.0** | Autenticación, permisos, Ruby gate, auditoría |
   | v1.6.0 Measurement Engine | **v1.7.0** | Motor de mediciones |
   | v1.7.0 Quantity Takeoff | **v1.8.0** | Reglas y cantidades |
   | v1.8.0 Advanced Modeling & Quality | **v1.9.0** | Modelado arquitectónico y calidad |
   | v1.9.0 Professional Workflow | **v1.10.0** | Flujos profesionales |

3. **Valida cada limitación heredada de la propuesta original contra el
   código vigente** (ver §3.1): varios hallazgos siguen abiertos, otros
   quedaron parcialmente resueltos por la v1.4/v1.5 reales y se marcan como
   tales para no duplicar trabajo.
4. Conserva los criterios de aceptación de cada fase y el registro
   histórico de lo publicado (§2), que hasta ahora vivía en este mismo
   archivo.

Las cifras y el estado de cada ítem deben re-verificarse contra el código en
cada fase (ver `AGENTS.md`, regla 3.2).

---

## 1. Visión del producto

SketchUp MCP evolucionará desde un puente MCP para automatización de SketchUp hacia una **plataforma profesional de modelado, análisis geométrico, mediciones y cuantificación de proyectos**, controlada mediante clientes de inteligencia artificial compatibles con MCP.

La evolución se apoyará en cuatro pilares:

1. **Modelado y edición fiable:** crear, modificar, organizar y validar geometría en una instancia real de SketchUp.
2. **Mediciones y cantidades:** extraer magnitudes geométricas verificables, clasificar entidades y calcular cantidades mediante reglas transparentes y configurables.
3. **Seguridad proporcionada:** autenticar clientes, autorizar herramientas, proteger documentos y archivos, y mantener capacidades avanzadas bajo control explícito del propietario.
4. **Automatización interoperable:** exponer herramientas MCP bien descritas, composables, idempotentes cuando proceda y compatibles con distintos clientes.

### 1.1. Principios rectores

- **Evolución incremental:** no reescribir el producto completo ni introducir refactorizaciones masivas sin una necesidad demostrada.
- **Compatibilidad deliberada:** conservar los contratos existentes cuando sea seguro. Los cambios incompatibles deben tener migración, documentación y pruebas.
- **Seguridad sin fricción innecesaria:** las operaciones ordinarias autorizadas no deben exigir confirmaciones repetitivas. Las acciones destructivas, de alto impacto o de ejecución de código sí requieren controles adecuados.
- **Geometría verificable:** una operación que SketchUp acepta no se considera correcta hasta comprobar las invariantes que correspondan.
- **Mediciones trazables:** cada cantidad debe identificar su origen, fórmula, unidad, clasificación, exclusiones y nivel de confianza.
- **No inventar datos técnicos:** no incluir como universales rendimientos, precios, dosificaciones, cuantías de acero ni normas de consumo. Deben ser datos configurados y versionados por el usuario o por fuentes verificables.
- **Separación de responsabilidades:** Ruby trabaja con la API y el modelo vivo; Python coordina MCP, reglas, perfiles y reportes; la autorización se aplica en el lado de SketchUp, no solo en el wrapper MCP.
- **Pruebas antes de publicar:** mocks y pruebas unitarias son necesarios, pero no sustituyen las pruebas de integración con SketchUp real.

---

## 2. Historial publicado (registro de versiones)

Resumen condensado; el detalle completo vive en `CHANGELOG.md`.

### v1.7.0 (2026-12-26) — Measurement Engine (Fase 2)

Nueve herramientas MCP (101 en total) con el contrato de medición §11.2:
`measure_entity` · `measure_selection` · `measure_geometry` ·
`get_model_measurements` · `validate_measurements` · `classify_entity` ·
`set_entity_metadata` · `get_entity_metadata` ·
`find_unclassified_entities`. Extracción en Ruby con transformaciones
acumuladas a coordenadas globales, unidades unificadas (mm/cm/m/in/ft +
ám2/ft³ derivadas, cálculo en pulgadas con redondeo solo al final),
volumen certificado SOLO con cáscara cerrada (divergencia sobre la
malla triangulada; no manifold nunca se presenta como volumen),
clasificación con diccionario `skmcp_measure` y sugerencias por nombre
que jamás se autoaplican, permiso nuevo `measurements.manage`
(modelador/editor/admin) y corpus geométrico §11.5 verificado (30 tests
Ruby + 12 E2E MCP). v1.6.1/1.6.2 por delante: fastmcp 4.1.8 y
autodescubrimiento de credenciales locales.

### v1.10.1 (2026-12-27) — correcciones del issue #4 + CI verde

Compatibilidad real con SketchUp Pro 2024/Windows (issue #4): el servidor
Python descubre credenciales también en `~/.sketchup_mcp/security`, el
poller cede el GVL (sleep de 1 ms; ping real 0,2–0,3 s), el walk de
`ComponentInstance` pasa por `definition.entities` (mock fiel a la API
real) y `_pytest` entra en el extra ifc (CI rojo de v1.10.0). Suite
completa verde: **514 Python + 160 Ruby**.

### v1.10.0 (2026-12-26) — Professional Workflow (Fase 5)

Revisiones comparables y reproducibles (almacén de disco local con hash
de CONTENIDO verificado en cada lectura; duplicados detectados), informe
de cambios por partida/planta/zona con cambios de reglas declarados
(§8.7), sistemas constructivos como batch atómico con `$ref`+`path`,
asistente de documentación que ensambla sin inventar («No disponible»
declarado) y validación IFC REAL ejecutada (plan §5 de
docs/INTEROPERABILIDAD.md: lector independiente IfcOpenShell, matriz 13/13,
mapeo `schema_validated`). Doce herramientas MCP nuevas (**145 en
total**) y panel de administración de solo lectura sin secretos.

### v1.9.0 (2026-12-26) — Advanced Modeling & Quality (Fase 4)

Modelado arquitectónico con contratos verificados (muros, aberturas,
escaleras, habitaciones, niveles, patrones) y clasificación v1.7
heredada; motor booleano HÍBRIDO (auto/native/csg con fallback
reportado y matriz de capacidades viva); auditorías de solo lectura
certificadas (`model_modified=false`) y `repair_model` con
previsualización separada de la autorización. Veintitrés herramientas
MCP nuevas (133 en total) y 122 comandos Ruby.

### v1.8.0 (2026-12-26) — Quantity Takeoff (Fase 3)

Motor de reglas DECLARATIVO sin `eval`/`exec` (ADR-006: árboles
const/param/metric/qty/op con validación estática), perfiles versionados
con autoría, tipos de cantidad separados (geométrica/derivada/estimación/
compra), partidas con trazabilidad completa (entity_refs, params_used con
procedencia), exportación reproducible Excel/CSV/JSON y comparación de
snapshots que distingue cambios de reglas de cambios geométricos (§8.7).
Nueve herramientas MCP nuevas (110 en total).

### v1.6.x (2026-12-26) — Security Foundation + usabilidad

Autenticación HMAC de sesión, autorización central por tabla de
permisos, auditoría JSONL con cadena de hashes, política de archivos,
`execute_ruby` deshabilitado por defecto, cadena de suministro (fastmcp
4.1.8, CI sin ignorancias) y configuración cero en local.

### v1.5.1 (2026-12-26) — integridad y correcciones críticas (Fase 0)

Ciclo de vida de documentos sin pérdida de trabajo: `new_model`/
`open_model` rechazan descartar cambios sin guardar salvo
`discard_changes=true` (y detectan también los modelos SIN ruta guardada,
regresión corregida); `save_model` sin ruta nunca abre diálogos (error
accionable pidiendo `save_model_as`). Booleanas: `strict_validation`
activado por defecto — manifold/volumen verificados antes de borrar los
operandos; si falla, abort atómico y operandos intactos; campos aditivos
`validated`/`validation_errors`/`originals_preserved`. Hardening HTTP:
máximo de clientes simultáneos, timeout de lectura (IO#timeout,
anti-slowloris), techo de cabeceras y de peticiones por conexión, rechazo
de `Transfer-Encoding` y validación de `Host` (anti DNS rebinding, falla
cerrado, configurable). 23 tests E2E nuevos (211 → 234 Python).

### v1.5.0 (2026-12-25) — panel de estado, cancelación cooperativa, HTTPS

Panel de estado (HtmlDialog con log de eventos en vivo, botón Cancelar,
herramienta `show_status_panel`); cancelación cooperativa (`{"cancel": id}`
en TCP y `POST /cancel` en HTTP, reversión atómica con `abort_operation`,
herramienta `cancel_operation`); HTTPS/TLS real para la LAN (certificado
autofirmado RSA-2048 con SAN, `--sketchup-tls`/`--sketchup-cafile` en el
bridge); registro de eventos (`SketchupMCP.event_log`, ring buffer de 200);
PyPI listo. 15 tests E2E Python (196→211) y 15 Ruby (35→50).

### v1.4.0 (2026-12-25) — progreso MCP, heartbeat, HTTP LAN, multi-modelo

Notificaciones de progreso por paso de batch; heartbeat con reconexión;
transporte HTTP con token (SHA-256, no arranca sin token) para LAN;
`list_models`/`activate_model`/`close_model` (protege cambios sin guardar)
y diagnóstico (`get_server_status`/`get_bridge_status`); motor booleano con
fusión coplanaria y aceleración para caras curvas densas; recetas Ruby.

### v1.3.0 (2026-12-25) — booleanas, plantillas, `$ref`

Motor CSG completo en Ruby puro (`solid_ops.rb`; la Ruby API no expone los
Solid Tools): `boolean_union`/`boolean_subtract`/`boolean_intersect`;
plantillas paramétricas (`build_from_template`, 8 plantillas); placeholders
`{"$ref": N}` en batch. 82 comandos Ruby.

### v1.2.0 (2026-12-25) — todo el corto plazo

Matrices de copias, selección avanzada, cotas, planos de sección,
estilos/sombras, biblioteca de componentes, paginación, fix UTF-8. 78
herramientas MCP.

### v1.1.0 — correcciones y primeras herramientas de flujo

Fixes (`get_camera`, `redo`, `new_model`, `undo/redo` multiplataforma);
`follow_me`, `run_batch` atómico, recursos y prompts MCP, CI en GitHub
Actions.

---

## 3. Línea base v1.5.0 (contenido real verificado)

- Extensión Ruby (plugin/) y servidor MCP Python (server/), versión sincronizada 1.5.0.
- Transporte TCP local (127.0.0.1) y transporte HTTP(S) opcional para LAN con token obligatorio.
- **90 herramientas MCP** (`@mcp.tool`) y **87 comandos Ruby** registrados.
- Geometría, transformaciones, grupos, componentes, materiales, capas, estilos, sombras, escenas, cotas, secciones.
- Matrices, selección avanzada, biblioteca de componentes, plantillas paramétricas, paginación.
- `run_batch` atómico con `$ref` y notificaciones de progreso.
- Motor booleano CSG propio (Ruby puro) con fusión coplanaria y cancelación cooperativa.
- Cancelación de operaciones largas con reversión atómica (`abort_operation`).
- Panel de estado (HtmlDialog) + log de eventos en memoria (200 eventos).
- HTTPS/TLS autofirmado opcional para el transporte LAN; token SHA-256 obligatorio.
- Multi-modelo con limitaciones documentadas; `close_model` protege cambios sin guardar.
- `execute_ruby` (eval directo, documentado como "poder total, usar con cuidado").
- Pruebas: **234 Python + 50 Ruby** (CI: unittest + Ruby puro + empaquetado RBZ + sintaxis).

### 3.1. Deuda técnica priorizada (validada contra el código e31b814)

La propuesta 1.0.0 listaba once limitaciones heredadas de v1.4.0. Esta es su
validación contra la v1.5.0 real, con evidencia de archivo y fase objetivo:

| # | Hallazgo | Validación en v1.5.0 (evidencia) | Estado | Fase |
|---|---|---|---|---|
| 1 | `execute_ruby` sin puerta de autorización | `commands_scene.rb:395` — `eval(code, TOPLEVEL_BINDING)` sin preferencia, permiso ni activación local | **Resuelto en v1.6.0** (doble puerta, permiso `ruby.execute`, deshabilitado por defecto) | v1.6.0 |
| 2 | TCP local sin autenticación | `server.rb` acepta cualquier conexión en 127.0.0.1 y despacha comandos sin credencial | **Resuelto en v1.6.0** (protocolo v2 con handshake HMAC-SHA256) | v1.6.0 |
| 3 | HTTP LAN con Bearer sobre HTTP plano | Token obligatorio (no arranca sin él) y TLS autofirmado opcional desde v1.5; sin TLS sigue siendo observable/alterable | Parcial | v1.6.0 |
| 4 | Sin política central de permisos | No existe sistema de permisos por cliente/comando; la autorización no se evalúa en Ruby | **Resuelto en v1.6.0** (autorización central en Ruby, también por paso de batch) | v1.6.0 |
| 5 | Sin auditoría estructurada | `SketchupMCP.event_log` (200 eventos, solo memoria, sin integridad ni rotación persistente) | **Resuelto en v1.6.0** (JSONL persistente con cadena de hashes y rotación) | v1.6.0 |
| 6 | Límites insuficientes del servidor HTTP | Existen: body 10 MB, línea de cabecera 16 KB, timeout de comando 300 s. Faltan: límite de clientes simultáneos, timeout de lectura de línea/cabeceras, límite de número de cabeceras, validación de `Host` (anti DNS rebinding), rechazo explícito de Transfer-Encoding | **Resuelto en v1.5.1** | — |
| 7 | Ciclo de vida de documentos sin política de guardado | `close_model` protege cambios sin guardar (v1.4). PERO: `new_model`/`open_model` descartan cambios sin guardar sin confirmación previa; la detección `modified? && !path.empty?` no cubre documentos sin ruta guardada; `save_model` sin ruta abre un `UI.savepanel` (diálogo bloqueante en el hilo principal) | **Resuelto en v1.5.1** | — |
| 8 | Booleanas sin preservar operandos hasta validar | `commands_booleans.rb`: los originales se borran tras reconstruir, aunque el resultado sea no-manifold o degenerado (`keep_originals` es opcional, no política por defecto) | **Resuelto en v1.5.1** | — |
| 9 | Dependencia Python con límite inferior abierto | `requirements.txt`/`pyproject.toml`: `fastmcp>=2.0.0`, sin lockfile ni auditoría automática | **Resuelto en v1.6.1** (pin `fastmcp==4.1.8`, Dependabot + pip-audit en CI) | v1.6.0 |
| 10 | Sin motor de mediciones / Quantity Takeoff | No existe módulo de mediciones ni reglas de cantidades | **Resuelto** (v1.7.0 mediciones + v1.8.0 cantidades) | v1.7.0+ |
| 11 | Cifras de documentación desincronizadas | Verificado en esta revisión: 90 herramientas MCP, 87 comandos Ruby, 211+50 tests. Mantener el conteo automático/verificado en cada release | Verificado (proceso continuo) | — |

Ningún ítem de la propuesta original resultó falso; tres quedaron
parcialmente resueltos por las v1.4/v1.5 reales y no deben re-implementarse
desde cero, sino completarse.

---

## 4. Estrategia de versionado

Se mantendrá SemVer (`MAJOR.MINOR.PATCH`) y la misma versión lógica en los componentes distribuibles.

- **PATCH:** correcciones, endurecimiento interno, regresiones y cambios compatibles sin nuevas capacidades principales.
- **MINOR:** capacidades MCP nuevas y compatibles, nuevos módulos y ampliaciones funcionales.
- **MAJOR:** cambios incompatibles de protocolo, contratos o comportamiento que requieran migración explícita.

### 4.1. Secuencia reanclada

| Versión | Nombre | Objetivo principal | Estado |
|---|---|---|---|
| 1.5.1 | Integrity & Safety Fixes | Documentos sin pérdida de datos, booleanas seguras, límites del servidor HTTP | **Hecho** (2026-12-26) |
| 1.6.0 | Security Foundation | Autenticación, permisos, Ruby gate, auditoría, hardening, cadena de suministro | **Hecho** (2026-12-26) |
| 1.7.0 | Measurement Engine | Extracción geométrica, unidades, clasificación y mediciones | **Hecho** (2026-12-26) |
| 1.8.0 | Quantity Takeoff | Reglas, perfiles, cantidades e informes | **Hecho** (2026-12-26) |
| 1.9.0 | Advanced Modeling & Quality | Herramientas arquitectónicas, validación y motor booleano híbrido | **Hecho** (2026-12-26) |
| 1.10.0 | Professional Workflow | Revisiones comparables, sistemas constructivos, documentación e interop honesta | **Hecho** (2026-12-26) |
| 1.10.1 | Correcciones issue #4 + CI | Credenciales en `~/.sketchup_mcp`, GVL del poller, walk de instancias; CI verde | **Hecho** (2026-12-27) |

La secuencia es una propuesta. Una versión no se publica por haber llegado a una fecha, sino al superar sus criterios de aceptación.

### 4.2. Sincronización de versiones

Antes de etiquetar una versión, localizar y actualizar **todos** los puntos de versión reales del repositorio (verificados en esta línea base):

- `plugin/sketchup_mcp.rb` — constante `VERSION`.
- `server/sketchup_mcp_server/__init__.py` — `__version__`.
- `server/pyproject.toml` — `version` del paquete.
- `scripts/build_rbz.sh` — variable `VERSION` del paquete RBZ.
- `README.md`, `docs/HERRAMIENTAS.md` y `CHANGELOG.md`.
- Tests que verifiquen la versión (si se añaden).

No se debe asumir que los nombres o rutas siguen siendo idénticos: comprobar primero la estructura vigente.

---

## 5. Fase 0 — v1.5.1: integridad y correcciones críticas

**Objetivo:** evitar pérdida de trabajo y asegurar que las operaciones existentes fallen de manera segura.

### 5.0.1. Ciclo de vida de documentos

Hallazgos concretos a corregir (validados en `commands_scene.rb`):

- `new_model` y `open_model` descartan cambios sin guardar y solo lo informan **después** (`had_unsaved_changes`). Además, la detección `modified? && !path.empty?` **no detecta** un documento nuevo con cambios no guardados y sin ruta.
- `save_model` sin ruta guardada abre un `UI.savepanel`: un diálogo modal desde una llamada remota bloquearía el hilo principal (el mismo interbloqueo corregido en el ping de menú de la v1.5).
- `close_model` ya protege correctamente (conservar).

Política a implementar:

- Detectar correctamente documentos modificados, **incluidos los que todavía no tienen ruta guardada** (`model.modified?`).
- `new_model`/`open_model` deben rechazar ejecutarse con un documento modificado salvo confirmación explícita del cliente (`discard_changes: true`), con un error accionable que indique cómo guardar o descartar.
- `save_model` sin ruta nunca debe abrir diálogos: devolver un error accionable indicando `save_model_as` con ruta explícita.
- Mantener la operación pendiente hasta respuesta del hilo principal y devolver un resultado inequívoco: ejecutado, rechazado o cancelado.
- Pruebas para: modelo nuevo, modelo existente, documento sin ruta, cambios sin guardar, descarte autorizado y error de guardado.

### 5.0.2. Transacciones y operaciones booleanas

- En `boolean_union`/`boolean_subtract`/`boolean_intersect`: **validar el resultado antes de borrar los operandos**.
- Validación mínima por defecto (`strict_validation`, activada): resultado manifold cuando la operación parte de sólidos manifold, volumen no nulo (salvo intersecciones legítimamente pequeñas), sin caras que no se pudieron reconstruir.
- Si la validación falla con `strict_validation` activado: abortar la operación completa (`abort_operation` en dispatch) y conservar los operandos intactos.
- Con `strict_validation: false` (escape explícito): conservar resultado **y** operandos, reportando `validated: false` y los errores como advertencias.
- Respuestas con campos aditivos `validated`, `validation_errors` y `originals_preserved`, sin romper los campos existentes (`originals_erased`, `manifold`, `volume`, `warnings`).
- Pruebas de rollback real (vía mock con `abort_operation`), no solo la respuesta del mock.

### 5.0.3. Servidor HTTP: límites y transporte

Completar el hardening del servidor HTTP (los límites de body/línea ya existen):

- Límite de **clientes simultáneos** (rechazo o cierre inmediato más allá del máximo).
- **Timeout de lectura** de primera línea y cabeceras (IO#timeout cuando esté disponible, Ruby >= 3.2): un cliente lento no puede retener un hilo indefinidamente.
- Límite de **número de cabeceras** por petición.
- Límite de peticiones por conexión keep-alive.
- Rechazo explícito de `Transfer-Encoding` (solo se soporta `Content-Length`).
- **Validación de `Host`** contra una lista permitida (hostname, localhost, IPs locales) como protección frente a DNS rebinding; configurable para desactivarla conscientemente.
- El binding LAN sigue siendo activación explícita con token; documentar que el valor por defecto de `http_bind` es `0.0.0.0` y que solo se activa manualmente.
- Pruebas: conexiones lentas, cuerpos incompletos, cabeceras enormes o numerosas, exceso de clientes, `Host` ausente/ajeno.

### 5.0.4. Regresión, empaquetado y documentación

- Confirmar cifras reales de herramientas, comandos y pruebas (conteo automático cuando sea posible).
- Añadir pruebas de regresión para los fallos corregidos.
- Verificar que el RBZ contiene exactamente los archivos requeridos.
- Documentar los cambios de comportamiento (protecciones de documentos, validación de booleanas) en CHANGELOG y `docs/HERRAMIENTAS.md`.

### Criterios de aceptación de v1.5.1 — VERIFICADOS (2026-12-26)

- No se pierde un documento modificado por una operación de ciclo de vida sin autorización explícita del cliente — **OK**: `new_model`/`open_model` fallan con error accionable salvo `discard_changes=true` (tests `TestDocumentLifecycle`, incluida la regresión del modelo sin ruta).
- Ninguna booleana destructiva elimina operandos si el resultado falla la validación exigida — **OK**: unión tangente por arista revierte todo y conserva operandos (tests `TestBooleanValidation`, con escape `strict_validation=false` documentado).
- El servidor HTTP rechaza o cierra conexiones lentas, excesivas o con `Host` ajeno — **OK**: tests `TestHttpHardening` (slowloris, exceso de cabeceras, límite de clientes, `Host` ausente/ajeno, `Transfer-Encoding`).
- Las operaciones existentes conservan sus contratos (campos aditivos) y superan la regresión — **OK**: suite completa 234 Python + 50 Ruby en verde; los `setUp` que usaban `new_model` como reset destructivo ahora descartan explícitamente.
- El paquete se construye y la suite completa pasa — **OK localmente** (RBZ empaquetado con `scripts/build_rbz.sh`; la CI de GitHub lo confirma al publicar).

Pendiente de v1.5.1 que NO se ejecutó en este entorno: pruebas en SketchUp
real (2024/2026, Windows) de instalación limpia y actualización; el mock
cubre el ciclo completo pero no sustituye el smoke test real (AGENTS §14.5).

---

## 6. Fase 1 — v1.6.0: Security Foundation

**Objetivo:** incorporar seguridad por defecto sin inutilizar las capacidades legítimas del producto.

### 6.1. Protocolo autenticado

- Diseñar una versión de protocolo autenticada, versionada y documentada.
- Generar secretos criptográficamente seguros de 256 bits.
- Mantener credenciales independientes por cliente.
- Autenticación mutua por desafío-respuesta HMAC-SHA256 con nonces nuevos; comparación en tiempo constante.
- Secuencia por sesión y autenticación de cada mensaje para impedir repetición o modificación.
- Rechazar nonces reutilizados, sesiones caducadas y versiones desconocidas.
- No registrar nunca tokens, pruebas HMAC ni claves de sesión.
- Primitivas criptográficas mantenidas (`openssl` de la stdlib Ruby ya se usa para TLS); no inventar algoritmos propios.
- Validar disponibilidad de las primitivas en el Ruby integrado de SketchUp 2024+ (documentar versión real).

### 6.2. Migración del transporte TCP

- Mantener host/puerto local y la experiencia de configuración en lo posible.
- El nuevo protocolo debe exigir autenticación también en loopback (hoy `server.rb` acepta cualquier proceso local).
- Modo legado, si se necesita, opt-in, temporal, limitado a loopback, visible, registrado y desactivado por defecto.
- No reactivar automáticamente modo sin autenticación tras actualización o corrupción de preferencias.
- Entregar configuración actualizada para clientes MCP y guía de migración.

### 6.3. Credenciales y clientes

- Identificador estable por cliente; crear, consultar metadatos, revocar y regenerar.
- Mostrar el secreto solo al crearlo o bajo revelado local explícito.
- Guardar secretos en directorio de datos de usuario (no en el código ni en logs), con escritura atómica y permisos restrictivos.
- Fallo cerrado si un archivo de seguridad está corrupto.
- Documentar copias de seguridad y recuperación de credenciales.

### 6.4. Autorización centralizada

Implementar autorización dentro de Ruby, antes de despachar cada comando (`Commands.dispatch`); la capa Python puede ocultar herramientas por comodidad, pero no es la frontera de seguridad.

Permisos iniciales propuestos:

- `model.read` · `entity.read` · `geometry.create` · `geometry.modify` · `geometry.delete` · `geometry.boolean` · `scene.manage` · `materials.manage` · `measurements.read` · `measurements.manage` · `takeoff.calculate` · `files.read` · `files.export` · `files.overwrite` · `model.lifecycle` · `ruby.execute` · `security.manage`

Cada comando registrará metadatos: permiso requerido, nivel de riesgo, reversibilidad, impacto externo y política de confirmación. La autorización de `batch` debe comprobar **cada** comando contenido en el lote.

### 6.5. Perfiles predefinidos

- **Observador:** lectura, inspección, mediciones y capturas autorizadas.
- **Modelador:** lectura, creación, transformación, organización y booleanas validadas.
- **Editor de proyectos:** incluye eliminación, guardado, exportación y ciclo de vida, sujeto a las políticas configuradas.
- **Administrador/desarrollador:** gestión de seguridad y capacidades avanzadas.

Los perfiles serán conjuntos de permisos configurables, no roles rígidos.

### 6.6. `execute_ruby`

- Conservar la herramienta por compatibilidad, pero colocarla detrás del permiso `ruby.execute` y desactivada por defecto en instalaciones nuevas.
- Al migrar desde versiones anteriores, no asumir consentimiento permanente: dejarla deshabilitada salvo decisión explícita local.
- Preferencia corrupta, ausente o no booleana → fallo cerrado.
- Activación desde la UI local de SketchUp con advertencia y confirmación; separar habilitación global del permiso del cliente concreto.
- Auditar cada llamada sin almacenar código sensible por defecto; recetas predefinidas como alternativa segura.
- No presentar listas negras de expresiones como sandbox; no prometer que un timeout detiene código arbitrario.
- Revisar la política de distribución (Extension Warehouse) sobre `eval` antes de publicar el modo desarrollador en un RBZ de producción (ver `docs/EXTENSION_WAREHOUSE.md`).

### 6.7. HTTP LAN, DNS rebinding y transporte cifrado

- Mantener loopback como valor predeterminado; LAN sigue siendo activación explícita.
- Para LAN exigir autenticación y advertencia de transporte; TLS ya existe (v1.5) — documentar la verificación estricta con `SKETCHUP_MCP_CAFILE` como opción recomendada y mejorar la guía.
- Validar `Host` (base v1.5.1) y mantener validación de `Origin` cuando exista cliente web; no confiar en `Origin` como autenticación.
- CORS deshabilitado por defecto (política actual: sin cabeceras CORS).
- Límites de frecuencia, clientes y solicitudes (completar los de v1.5.1).

### 6.8. Archivos y acciones destructivas

- Definir raíces permitidas de lectura y exportación; canonicalizar rutas y comprobar symlinks antes de operar; rechazar traversal.
- Separar `files.export` de `files.overwrite`; exigir política de sobrescritura explícita.
- Proteger ciclo de vida de documentos (hecho en v1.5.1 para descartes; mantener).
- Confirmación única por operación compuesta, no por cada entidad.

### 6.9. Registro de auditoría

Extender el `event_log` actual (memoria, 200 eventos) hacia un registro estructurado y persistente:

- Eventos: autenticación aceptada/rechazada, cliente y sesión, herramienta y permiso evaluado, resultado, duración, elementos afectados, operaciones destructivas y confirmaciones, cambios de configuración de seguridad, uso de `execute_ruby`.
- Formato estructurado y versionado, rotación y límite de almacenamiento.
- Sin secretos, tokens, claves, contenido de archivos ni código sensible completo.
- Integridad mediante cadena de hashes, sin afirmar inviolabilidad frente a un administrador del sistema.
- Exportación con filtros.

### 6.10. Cadena de suministro

- Crear lockfile para dependencias Python (`fastmcp>=2.0.0` hoy está abierto: fijar versión concreta).
- Auditoría automática de dependencias (pip-audit o equivalente en CI).
- Dependabot/Renovate o mecanismo equivalente.
- SBOM en releases; validar contenidos y hashes del RBZ.

### Criterios de aceptación de v1.6.0

- Ningún transporte acepta comandos anónimos por defecto.
- Cada cliente tiene identidad y permisos verificables.
- Los comandos son autorizados también dentro de lotes.
- `execute_ruby` está deshabilitado por defecto y tiene activación local explícita.
- La corrupción de configuración de seguridad no abre permisos.
- El acceso LAN advierte correctamente sobre cifrado y requiere controles explícitos.
- Las operaciones de archivos aplican políticas de rutas y confirmación.
- Los eventos principales quedan auditados sin filtrar secretos.
- Existe guía de migración de clientes desde el protocolo sin autenticar.

---



**Verificación (2026-12-26, v1.6.0 publicada):** TODOS los criterios
superados y comprobados por la suite (263 tests Python + 78 Ruby):

- Ningún transporte acepta comandos anónimos por defecto — TCP v2 con
  handshake HMAC-SHA256; HTTP exige token + cliente vinculado (403 con
  explicación si falta); modo legado OPT-IN, registrado (`auth.legacy`)
  y desactivado por defecto (test: `test_v1_line_without_auth_is_rejected`,
  `test_legacy_*`).
- Cada cliente tiene identidad y permisos verificables — `clients.json`
  0600 con revocación en caliente; permisos evaluados en Ruby
  (`test_observador_can_read_but_not_create`, `test_admin_reads_audit...`).
- Los comandos son autorizados también dentro de lotes —
  `test_batch_authorizes_every_step`.
- `execute_ruby` deshabilitado por defecto y con activación local
  explícita — doble puerta + auditoría del hash
  (`test_execute_ruby_denied_by_default`, `TestRubyGateE2E`).
- La corrupción de configuración de seguridad no abre permisos — store
  corrupto → nadie autentica; preferencias estrictas (`tcp_auth_mode`,
  `ruby_execute_enabled?`; `test_security_v16.rb`).
- El acceso LAN advierte correctamente y requiere controles explícitos —
  token + TLS recomendado con advertencia + Host validado (v1.5.1) +
  identidad vinculada con perfil editor por defecto.
- Las operaciones de archivos aplican políticas de rutas y confirmación —
  raíces, traversal/symlinks, `overwrite:true` + `files.overwrite`
  (`TestFilePolicyE2E`).
- Los eventos principales quedan auditados sin filtrar secretos — cadena
  verificada en cada lectura; test que busca los secretos y NO los
  encuentra (`test_admin_reads_audit_with_valid_chain`).
- Existe guía de migración — `docs/MIGRACION_V160.md` (secciones 1-8 con
  síntoma/causa/arreglo).

Resuelto en v1.6.1 (Dependabot, PR #3): salto directo a fastmcp 4.1.8,
que cierra GHSA-7xgj-8392-5q4r. La adaptación de structuredContent
prevista resultó innecesaria: una sonda del cable verificó `content` y
`structuredContent` idénticos entre 3.2.0 y 4.1.8 (ver
`docs/SEGURIDAD.md` §7 y CHANGELOG 1.6.1).

## 7. Fase 2 — v1.7.0: Measurement Engine

**Objetivo:** convertir la geometría de SketchUp en mediciones exactas, trazables y reutilizables.

### 7.1. Extracción geométrica en Ruby

Extractor dentro de SketchUp que entregue al servidor Python datos compactos y tipados. Debe soportar:

- Caras planas y curvas según la representación geométrica de SketchUp.
- Aristas y curvas; grupos y componentes anidados; transformaciones acumuladas hasta coordenadas globales.
- Instancias repetidas, sin confundir definición con instancia.
- Entidades ocultas y etiquetas/capas, con filtros explícitos.
- Material de cara frontal y posterior.
- Identificadores persistentes cuando la API lo permita (`persistent_id`).
- Grupos/componentes sólidos y estado manifold.
- Caras con agujeros y geometría no sólida.

No enviar toda la malla al cliente IA por defecto: el plugin calcula agregados y devuelve registros compactos. La extracción detallada queda para diagnósticos.

### 7.2. Magnitudes iniciales

- Longitud de aristas, curvas y trayectorias.
- Área de caras y superficies; área agrupada por material y por cara frontal/posterior.
- Perímetros; volumen de sólidos válidos; dimensiones de caja envolvente.
- Elevaciones y cotas; recuento de entidades e instancias.
- Áreas y volúmenes por grupos, componentes, etiquetas, materiales y zonas.

### 7.3. Unidades y precisión

- Unificar conversiones con `core.py` (que hoy convierte `unit` → pulgadas) y con `Commands#to_meters` del plugin.
- Aceptar unidades explícitas: mm, cm, m, in, ft y unidades de área/volumen derivadas.
- Incluir unidad original, unidad devuelta, precisión y método de cálculo.
- Evitar redondear antes de acumular; tolerancias geométricas por operación y escala.
- Pruebas de conversiones y errores de redondeo.

### 7.4. Clasificación y metadatos

Diccionarios de atributos de SketchUp con: clasificación (`wall`, `floor`, `roof`, `door`, `window`, `beam`, `column`, etc.), disciplina, nivel, zona, sistema constructivo, inclusión en mediciones, estado de revisión, procedencia y fecha.

Herramientas de asignación manual, clasificación por lote, reglas por nombres/etiquetas y sugerencias de IA (nunca confirmación silenciosa de una inferencia ambigua).

### 7.5. Mediciones arquitectónicas

- Habitaciones: área de suelo, perímetro, altura y volumen cuando sea fiable.
- Muros: longitud, altura, espesor, área bruta, huecos, área neta y volumen.
- Pavimentos: área bruta y neta. Cubiertas: superficie y proyección horizontal separadas.
- Fachadas: área por orientación y material. Puertas/ventanas: recuento y dimensiones.
- Columnas/vigas/losas: dimensiones, superficies y volúmenes.
- Escaleras: ancho, huella, contrahuella, número de peldaños y desarrollo.

### 7.6. Reglas de medición

Cada regla debe indicar: nombre y versión, tipo de entidad admitida, magnitud de origen, filtros y exclusiones, fórmula o procedimiento, unidad de entrada y salida, redondeo, tolerancia, supuestos y nivel de confianza.

### 7.7. Herramientas MCP iniciales

`measure_entity` · `measure_selection` · `measure_geometry` · `get_model_measurements` · `classify_entity` · `set_entity_metadata` · `get_entity_metadata` · `find_unclassified_entities` · `validate_measurements`

Antes de registrarlos, comprobar que no exista una herramienta equivalente (el catálogo actual ya expone `get_entity_info` con área/longitud de entidades individuales) y definir su contrato exacto con pruebas del ciclo MCP completo.

### Criterios de aceptación de v1.7.0 — VERIFICADOS (2026-12-26)

- Las mediciones básicas coinciden con modelos geométricos de referencia dentro de tolerancias documentados (corpus §11.2).
- Transformaciones y anidamientos se calculan correctamente.
- Instancias repetidas se cuentan correctamente.
- Geometría no manifold no se presenta como volumen exacto certificado.
- Cada resultado contiene identificadores y procedencia suficientes.
- Las reglas de clasificación no dependen solo del nombre visual.

Verificación: `tests/test_measurements.rb` (30 tests: corpus §11.5
completo con valores analíticos — cubo 1 m³/6 m², pavimento 20 m², muro
2,25 m³, abertura neta=bruta−hueco, escala ×2 → volumen ×8, 11
instancias, anidamiento con transformación compuesta, no manifold,
agujero, ocultas, materiales opuestos, duplicadas; unidades con
familias mm/cm/m/in/ft y política de redondeo) y
`tests/test_e2e_v17.py` (12 tests E2E: ciclo MCP stdio completo con las
nueve herramientas, contrato §11.2 por el cable, paginación,
clasificación con procedencia, validación y permisos). Los agregados se
calculan en Ruby (§11.6: nada de malla por el cable). `get_entity_info`
se conserva como inspección rápida; las herramientas de medición usan
el contrato completo con unidades (§7.7: comprobado el solapamiento
antes de registrar).

---

## 8. Fase 3 — v1.8.0: Quantity Takeoff

**Objetivo:** calcular cantidades constructivas y generar informes profesionales a partir de mediciones validadas.

### 8.1. Motor de reglas

- Motor declarativo de reglas, nunca `eval`/`exec` de Python ni de Ruby.
- Operaciones matemáticas controladas y funciones explícitamente permitidas; validación de tipos, unidades y referencias.
- Detección de fórmulas cíclicas, división por cero y unidades incompatibles.
- Reglas y perfiles versionados; importar/exportar; registrar fuente, fecha, autor y observaciones de cada parámetro.

### 8.2. Tipos de cantidades

1. **Geométrica exacta:** extraída del modelo con método conocido.
2. **Derivada:** calculada a partir de mediciones exactas mediante una regla.
3. **Estimación:** requiere supuestos no contenidos en el modelo.
4. **Cantidad de compra:** incluye cortes, mermas, envases, redondeos o reglas comerciales.

No presentar estimaciones o cantidades de compra como mediciones geométricas.

### 8.3. Perfiles iniciales

Arquitectura · Albañilería · Hormigón/estructura · Encofrado · Pavimentos y revestimientos · Pintura e impermeabilización · Carpintería y equipamiento · Instalaciones · Presupuesto y análisis de precios.

### 8.4. Partidas iniciales

- Superficie neta/bruta de muros; bloques/ladrillos según formato y junta configurados.
- Morteros según dosificación definida por el usuario; pinturas según rendimiento, manos y desperdicio configurados.
- Hormigón según volumen geométrico y factor configurable; encofrado según superficies y reglas del perfil.
- Pavimentos con recortes/desperdicios; longitudes de rodapié, canalizaciones y tuberías.
- Recuentos de carpintería, aparatos y accesorios.
- Acero solo con despiece modelado o regla explícita aprobada; nunca cuantías normativas automáticas.

### 8.5. Deducciones y encuentros

- Deducir aberturas mediante referencias a entidades y reglas parametrizadas.
- Evitar doble deducción cuando el muro ya esté modelado sin el hueco.
- Tratar intersecciones según reglas explícitas; separar cantidades brutas, deducciones y netas.
- Detectar duplicidades por instancias, componentes o geometría superpuesta.

### 8.6. Informes

- Resumen por disciplina, planta y zona; desglose por partida; mediciones de origen.
- Fórmulas, parámetros, supuestos y advertencias; referencias a entidades SketchUp.
- Excel, CSV y JSON; PDF técnico cuando la infraestructura de reportes lo permita.

### 8.7. Comparación de cantidades

- Comparar dos snapshots de medición: entidades nuevas, eliminadas y modificadas.
- Comparar por identificador persistente y clasificación; diferencias absolutas y porcentuales.
- Identificar cambios de reglas o parámetros para no atribuirlos a modificaciones geométricas.

### Criterios de aceptación de v1.8.0

- Fórmulas deterministas, versionadas y probadas.
- Cada cantidad rastreable hasta sus entidades de origen y regla.
- Informes con supuestos y advertencias; el usuario personaliza reglas sin editar código.
- Sin precios ni normas como datos universales sin fuente y vigencia.
- Informes reproducibles con el mismo modelo, reglas y parámetros.

**Verificación (2026-12-26, v1.8.0 publicada):** todos los criterios
superados y comprobados por la suite (374 tests Python + 109 Ruby):

- Motor declarativo sin `eval`/`exec` (ADR-006 Aceptada): fórmulas como
  árboles `const/param/metric/qty/op` whitelisted con validación estática
  de unidades, ciclos (DFS), división por cero y divisas; perfiles
  versionados con autoría y parámetros con fuente-autor-fecha (tests
  `test_qto_engine.py`, 36).
- Trazabilidad completa: cada partida lleva `entity_refs` (persistent_id),
  `basis` (reglas base), `params_used` con procedencia y `formula_text`;
  herencia de clasificación/metadatos del contenedor más cercano y
  anti-doble-cómputo de volúmenes/recuentos (tests de snapshot del motor
  + E2E con muro 5×3×0,15 m certificado 2,25 m³ del corpus §11.5).
- Tipos de cantidad separados (§8.2): `geometric_exact` solo como métrica
  desnuda; estimadas/compra siempre etiquetadas; parámetros sin fuente o
  sin valor OMITEN la partida con advertencia (nunca 0 inventado); acero
  solo con despiece modelado (§8.4, doble guardia longitud + peso lineal).
- Sin precios universales: el perfil de presupuesto declara precios SIN
  valor por defecto y los costes se omiten hasta que el usuario aporta
  precio con fuente y vigencia (test `test_costes_omitidos_sin_precio`).
- Reproducibilidad: hashes SHA-256 canónicos de snapshot/perfil/parámetros;
  mismo informe → mismos bytes CSV/JSON/XLSX (tests de exportación);
  la comparación de snapshots distingue cambios de reglas de cambios
  geométricos vía qto_context (§8.7).
- El usuario personaliza sin editar código: `create_qto_profile` valida y
  versiona reglas propias (E2E con perfil de coste en CUP); exportación
  por `write_report_file` con raíces auditadas, sobrescritura explícita
  y permiso `files.export` (E2E negativos incluidos).

---

## 9. Fase 4 — v1.9.0: Advanced Modeling & Quality

**Objetivo:** elevar la capacidad de modelado arquitectónico y el control de calidad.

### 9.1. Herramientas arquitectónicas

`create_wall` · `create_floor` · `create_roof` · `create_opening` · `create_staircase` · `create_beam` · `create_column` · `create_slab` · `create_room` · `create_grid` · `create_building_level` · `create_array_pattern`

Cada herramienta con contrato paramétrico claro, unidades explícitas, validación, agrupación, metadatos y resultado verificable. Antes de duplicar, comparar con las plantillas paramétricas existentes (`build_from_template`: casa, edificio, mesa, silla, escalera, valla, estantería, marco).

### 9.2. Motor booleano híbrido

- Investigar y probar las operaciones nativas disponibles en la Ruby API de las versiones soportadas (hoy el motor es CSG propio porque la API no expone Solid Tools; re-verificar en cada versión).
- Matriz de capacidades por versión, tipo de entidad y operación.
- Comparar motor nativo y CSG propio con corpus de modelos de referencia; elegir por fiabilidad demostrada.
- Mantener `solid_ops.rb` como fallback mientras aporte valor; todos los resultados con las mismas invariantes (que ya incluyen manifold/volumen desde v1.5.1).
- Conservar operandos hasta aceptar el resultado.

### 9.3. Auditoría y reparación geométrica

`validate_model` · `validate_solids` · `find_open_edges` · `find_duplicate_geometry` · `find_unclassified_entities` · `find_unused_components` · `find_unassigned_materials` · `inspect_model_structure` · `analyze_model_complexity` · `preview_operation` · `repair_model`

`repair_model` propone cambios y los ejecuta solo tras validar alcance, reversibilidad y autorización. Las auditorías no modifican el modelo por defecto.

### Criterios de aceptación de v1.9.0

- Herramientas arquitectónicas generan grupos y metadatos consistentes.
- El motor booleano supera un corpus de regresión documentado.
- Las reparaciones tienen previsualización o resumen del alcance.
- Las auditorías no modifican el modelo por defecto.

**Verificación (2026-12-26, v1.9.0 publicada):** todos los criterios
superados con pruebas. Metadatos consistentes: cada herramienta
arquitectónica clasifica su grupo v1.7 (`source: tool:<nombre>`,
`review_state: confirmed`) y las piezas entran en
`get_model_measurements` SIN pasos extra (E2E `test_e2e_v19.py`:
muro 2,25 m³ del corpus §11.5, abertura verificada 0,27 m³,
escalera `expected_volume` == medido, habitación sin esquinas
duplicadas, patrones que heredan la clase, datum excluido). Corpus de
regresión del motor híbrido: `tests/test_solid_ops_v19.rb`, 12 casos
documentados en `docs/MOTOR_BOOLEANO.md` (auto/native/csg, fallback
reportado, operandos intactos ante fallo, matriz de capacidades viva).
Previsualización: `repair_model` sin `authorize=true` devuelve
EXACTAMENTE el plan de `preview_operation` (E2E). Solo lectura: todas
las auditorías certifican `model_modified=false` (26 tests Ruby + E2E),
incluida la severidad `info` para datum/marcadores `include=false`.

---

## 10. Fase 5 — v1.10.0: Professional Workflow

**Objetivo:** mejorar la continuidad del trabajo profesional, la revisión y la interoperabilidad.

- Historial de revisiones de mediciones y cantidades; snapshots reproducibles.
- Comparación de revisiones de modelo y reglas; informe de cambios por planta, zona y partida.
- Bibliotecas de sistemas constructivos y reglas; plantillas profesionales adicionales.
- Asistente de documentación de proyecto.
- Integración de formatos y esquemas abiertos según capacidad comprobada.
- Investigación de interoperabilidad IFC y clasificación alineada con estándares, sin prometer compatibilidad BIM antes de validarla.
- posible interfaz HTML de administración: hoy existe el panel de estado (v1.5); extenderlo hacia conexiones, clientes, permisos, logs y trabajos.

### Criterios de aceptación de v1.10.0

- Informes de revisiones comparables y reproducibles.
- Datos del modelo y de medición conservan referencias y procedencia.
- Las funciones nuevas no requieren un servicio externo obligatorio.
- La operación habitual sigue siendo posible en instalaciones locales.

**Verificación (2026-12-26, v1.10.0 publicada):** todos los criterios
superados con pruebas. Revisiones comparables y reproducibles: el
almacén persiste en disco local con escritura atómica y hash de
CONTENIDO verificado en cada lectura (corruptas → rechazadas y
marcadas); `compare_revisions` exige la misma base de unidades,
distingue cambios de reglas de cambios geométricos (§8.7) y produce el
informe por partida/planta/zona determinista (mismo contenido →
mismo hash; test_e2e_v110: 2,43 m³ de muro con puerta y dos ventanas
certificados al 1e-3). Referencias y procedencia: cada revisión
incrusta snapshot completo + informe con hashes de snapshot/perfil/
parámetros, la documentación cita sus fuentes por sección y el
diccionario de clasificación viaja con el mapeo IFC `schema_validated`
(plan §5 de docs/INTEROPERABILIDAD.md EJECUTADO: lector independiente
IfcOpenShell, matriz 13/13, cantidades contra plantillas oficiales
IFC4, agregación por IfcBuildingStorey, PSets §8.1, evidencia
reproducible byte a byte en tests/fixtures/ifc_validation/; el flujo
SketchUp Pro sigue sin probar). Sin servicios externos: IfcOpenShell
es dependencia opcional LOCAL (extra [ifc]), SKETCHUP_MCP_REVISIONS_DIR +
directorio local del perfil; test interop dedicado (sin http/https en
lo probado). Operación local intacta: la suite completa (509 Python +
todas las Ruby) pasa en local con mock, sin red.

---

## 11. Contratos, pruebas y calidad

### 11.1. Catálogo funcional consolidado

**Se conservan y refuerzan** (existente, 90 herramientas): geometría y transformaciones; grupos, componentes, materiales y capas; escenas, cámara, sombras y estilos; matrices; selección; cotas y secciones; import/export; biblioteca de componentes; `run_batch` con `$ref`; plantillas paramétricas; heartbeat y diagnóstico; booleanas; panel y cancelación.

**Nuevas familias MCP:**

| Familia | Alcance |
|---|---|
| Seguridad | Estado de sesión, permisos efectivos y diagnóstico no sensible |
| Arquitectura | Muros, habitaciones, niveles, losas, cubiertas y aberturas |
| Mediciones | Longitudes, áreas, perímetros, dimensiones, volúmenes y recuentos |
| Clasificación | Clases, niveles, zonas, disciplinas y metadatos |
| Cantidades | Reglas, perfiles, partidas, deducciones y desperdicios |
| Calidad | Validaciones, problemas, previsualización y reparación aprobada |
| Informes | Excel, CSV, JSON, PDF y comparativas |

No eliminar una herramienta por duplicidad sin comprobar clientes y contratos; preferir deprecación documentada.

### 11.2. Contrato mínimo de medición (ilustrativo, no congelado)

```json
{
  "measurement_id": "measurement-identifier",
  "entity_ref": { "model_id": "model-identifier", "persistent_id": "persistent-entity-id", "instance_path": [] },
  "classification": "wall",
  "metric": "area_net",
  "value": 12.5,
  "unit": "m2",
  "method": "face_area_minus_openings",
  "status": "derived",
  "confidence": "verified_with_model_rules",
  "rule_id": "wall_net_area_v1",
  "warnings": []
}
```

Trazabilidad obligatoria: entidades medidas, recorrido de grupos/componentes, transformaciones aplicadas, filtros, unidades y precisión, reglas y versiones, exclusiones/deducciones y advertencias.

### 11.3. Identidad de entidades

- Investigar y usar `persistent_id` cuando esté disponible; representar rutas de instancias anidadas.
- No depender exclusivamente de `entityID` entre sesiones (hoy todas las herramientas usan `entityID`).
- Conservar adaptadores para referencias históricas; validar existencia antes de operar.

### 11.4. Capas de pruebas

1. **Unitarias:** Python, Ruby puro, fórmulas, unidades, HMAC, autorización, límites y validadores.
2. **Integración:** protocolo, bridge, registro MCP, herramientas y errores.
3. **Mock de SketchUp** (`tests/sketchup_mock.rb`): el plugin real contra una API simulada; documentar diferencias frente a SketchUp real.
4. **SketchUp real:** smoke tests en las versiones declaradas (hoy ninguna prueba real: los 514+160 tests son mock/Ruby puro).
5. **Corpus geométrico:** modelos y operaciones booleanas de referencia.
6. **Aceptación de medición:** geometría con resultado esperado conocido (tabla siguiente).
7. **Regresión de archivos:** abrir, guardar, cerrar, reabrir y exportar.
8. **Seguridad negativa:** sin autorización, replay, límites, rutas y corrupción de preferencias.

### 11.5. Corpus inicial de mediciones

| Caso | Resultado esperado |
|---|---|
| Cubo 1 × 1 × 1 m | Volumen 1 m³; área superficial 6 m² |
| Pavimento 5 × 4 m | Área 20 m² |
| Muro sólido 5 × 3 × 0,15 m | Volumen 2,25 m³ |
| Muro con abertura | Área neta = bruta − abertura según regla |
| Componente con escala | Medida en coordenadas globales correcta |
| Diez instancias de componente | Diez instancias cuantificadas cuando el perfil lo indique |
| Grupo anidado | Transformación compuesta correcta |
| Sólido no manifold | No emitir volumen certificado |
| Cara con agujero | Área neta correcta según soporte de API |
| Entidad oculta | Inclusión/exclusión según filtro explícito |
| Caras con materiales opuestos | Separación de superficies por lado/material |
| Geometría duplicada | Advertencia de duplicidad; no deduplicar silenciosamente |

### 11.6. Rendimiento

- Agregados geométricos en Ruby antes de transferir; paginación de entidades (ya existe en `list_entities`); cancelación cooperativa (ya existe desde v1.5).
- Emitir progreso significativo; medir con modelos de referencia de tamaño creciente.
- Umbrales basados en benchmark real (existe el precedente del motor booleano: 21× en v1.4).

---

## 12. Seguridad transversal

La seguridad no es una fase que se termina y se olvida:

1. Cada herramienta tiene un permiso y nivel de riesgo documentados.
2. La autorización se ejecuta en Ruby antes del comando.
3. `batch` verifica los permisos de cada paso.
4. Los datos de entrada se validan en Python y de nuevo en Ruby cuando Ruby modifica el modelo.
5. Nunca se interpolan argumentos externos dentro de código ejecutable.
6. `execute_ruby` permanece desactivado por defecto (desde v1.6.0).
7. Nunca se registran secretos ni tokens.
8. Las operaciones destructivas verifican alcance y estado del documento (desde v1.5.1).
9. Los archivos se restringen a raíces autorizadas y se protegen contra traversal/symlinks (desde v1.6.0).
10. LAN no equivale a red confiable; HTTP sin TLS no es un transporte privado.
11. Las preferencias de seguridad corruptas deben fallar cerrado.
12. El mock no es evidencia suficiente para aceptar un control de seguridad.

### 12.1. Modelo de amenazas mínimo

Proceso local no autorizado en el puerto TCP (hoy posible) · cliente con token robado · cliente autenticado sin permisos · prompt injection · argumentos malformados · solicitudes lentas o excesivas (mitigado en v1.5.1) · repetición de mensajes capturados · token o configuración corruptos · rutas manipuladas · error que deja geometría parcial (mitigado con abort atómico) · desconexión del cliente durante proceso · operación larga bloqueante (mitigado con cancelación cooperativa).

### 12.2. Mínimo privilegio sin fricción

- Lecturas autorizadas sin confirmación; creación/modificación ordinaria sin diálogos si el perfil lo permite.
- Borrado masivo, cierre con cambios, sobrescritura y Ruby arbitrario requieren controles adicionales.
- Una confirmación por operación compuesta, no por cada paso.
- Políticas adaptables por cliente y proyecto.

---

## 13. Política de compatibilidad

- Mantener compatibilidad con SketchUp 2024+ solo mientras las pruebas reales lo acrediten; el README declara Pro 2024+ y el mock simula 2026.0.
- No declarar soporte de plataformas adicionales solo porque la sintaxis Ruby sea portable.
- Mantener las configuraciones de clientes (`clients/*.json`) y documentar cambios de protocolo.
- Protocolo versionado con migración segura; nombres y argumentos MCP estables salvo razón de seguridad o corrección (las protecciones de v1.5.1 son aditivas en respuesta y rompen solo el caso destructivo anterior, documentado en CHANGELOG).
- Deprecación con alias y versión de retirada cuando un contrato cambie.
- No eliminar `execute_ruby`; función avanzada autorizada y desactivada por defecto desde v1.6.0.
- No garantizar equivalencia entre versiones de la Ruby API sin matriz de capacidades y pruebas.

---

## 14. Criterios generales de publicación

Una versión no está lista hasta que:

- Se cumplen los criterios específicos de la fase.
- Unitarias, integración y regresión pasan (hoy: 514 Python + 160 Ruby en CI).
- Los cambios de seguridad tienen pruebas negativas.
- No existen errores críticos abiertos de la versión.
- La documentación refleja el comportamiento real.
- La cifra de herramientas, comandos y pruebas se obtiene automáticamente o se verifica.
- La versión está sincronizada en plugin, servidor, RBZ y docs (§4.2).
- Se genera y valida el RBZ (`scripts/build_rbz.sh`).
- CHANGELOG describe cambios, correcciones, riesgos y migración.
- Se verifica instalación limpia y actualización desde la versión anterior.
- Existe una forma documentada de volver a la versión anterior.

---

## 15. Decisiones que requieren evidencia antes de adoptarse

1. **Motor booleano nativo frente a CSG propio:** comprobar disponibilidad y calidad en SketchUp 2024/2026 (la API no expone Solid Tools hoy).
2. **TLS en el plugin frente a proxy/túnel:** TLS propio ya existe (v1.5); evaluar CA gestionada frente a autofirmada.
3. **Almacenamiento de tokens:** archivo protegido por ACL frente a almacén del SO frente a credenciales por cliente.
4. **Persistencia de snapshots de medición:** dentro del `.skp`, archivo externo o ambos.
5. **Formato de reglas:** JSON/YAML declarativo con evaluador restringido; nunca `eval`.
6. **Exportación XLSX/PDF:** dependencias mantenidas, tamaño razonable y licencia compatible.
7. **IFC/BIM:** alcance mínimo y pruebas antes de anunciar compatibilidad.
8. **Ruby arbitrario en distribución:** política de Extension Warehouse sobre `eval` antes de publicar el modo desarrollador.

---

## 16. Referencias técnicas

- Repositorio del producto: <https://github.com/Reidel-GodOfWar/sketchup-mcp>
- Etiqueta de línea base: <https://github.com/Reidel-GodOfWar/sketchup-mcp/releases/tag/v1.5.0>
- Arquitectura API SketchUp: <https://ruby.sketchup.com/>
- Documentación de extensiones SketchUp: <https://developer.sketchup.com/>
- Especificación MCP: <https://modelcontextprotocol.io/specification/>
- Proyecto comparativo zinin: <https://github.com/zinin/sketchup-mcp2>
- Proyecto de origen mhyrr: <https://github.com/mhyrr/sketchup-mcp>
- Internas: `AGENTS.md` · `docs/ARQUITECTURA.md` · `docs/HERRAMIENTAS.md` · `docs/RECETAS_RUBY.md` · `docs/EXTENSION_WAREHOUSE.md` · `docs/PUBLICAR_PYPI.md`

Las referencias externas deben comprobarse de nuevo al implementar cada fase.

---

## 17. Registro de decisiones (ADR)

| ID | Decisión | Motivo | Estado |
|---|---|---|---|
| ADR-001 | Evolucionar desde la línea base publicada sin reescritura total | Preservar trabajo validado y reducir regresiones | Aceptada |
| ADR-002 | Autorización central en Ruby | El wrapper MCP no es una frontera de seguridad suficiente | **Aceptada (v1.6.0)** |
| ADR-003 | `execute_ruby` deshabilitado por defecto | Ejecución arbitraria en el proceso SketchUp | **Aceptada (v1.6.0)** |
| ADR-004 | HMAC y credenciales por cliente | Identidad y revocación individual | **Aceptada (v1.6.0)** |
| ADR-005 | Mediciones trazables con origen geométrico | Confianza y auditoría de cantidades | **Aceptada (v1.7.0)** |
| ADR-006 | Reglas declarativas, no `eval` | Evitar ejecución de fórmulas arbitrarias | **Aceptada (v1.8.0)** |
| ADR-007 | CSG validado y operandos preservados | Evitar pérdida de geometría | **Aceptada (v1.5.1)** |
| ADR-008 | Fases separadas de seguridad, medición y QTO | Reducir complejidad y aislar regresiones | Aceptada |
| ADR-009 | Reanclar y renumerar el roadmap tras la v1.5.0 publicada | La v1.5.0 ya existía con otro contenido; evitar colisión de versiones | **Aceptada (rev. 2.0.0)** |
| ADR-010 | Protección de documentos y validación de booleanas como PATCH v1.5.1 | Son correcciones compatibles de seguridad/integridad, no capacidades nuevas | **Aceptada (v1.5.1)** |
