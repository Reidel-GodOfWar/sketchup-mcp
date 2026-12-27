# Changelog

Formato: [Keep a Changelog](https://keepachangelog.com/es/1.1.0/); versionado
semántico. Este proyecto sincroniza la versión entre plugin, servidor y
empaquetado.

## [Sin publicar]

### Añadido

- **Prompt de autoconexión para agentes de IA**
  (`clients/PROMPT_CONEXION_IA.md`): prompt listo para copiar/pegar que el
  usuario entrega a su agente de IDE (opencode, Claude Code, Cursor,
  Windsurf, VS Code Copilot, Zed, Continue…) para que el propio agente
  consulte la última release, descargue los artefactos, instale el `.whl`,
  escriba su configuración MCP con el formato correcto de cada cliente
  (`mcpServers`, `mcp.servers`, `context_servers`, `servers`…) y verifique
  (ping, `get_versions`, cubo de prueba) — pidiendo al usuario solo los
  pasos que requieren la GUI de SketchUp, sin inventar secretos jamás.

### Documentación

- `README.md` (sección Instalación, reordenada en 5 pasos: Descargar →
  Plugin → Servidor → Conectar → Verificar): eliminada la referencia
  obsoleta a `sketchup_mcp_plugin-1.5.0.rbz` (ahora se enlaza a la última
  release); añadida la instalación del servidor desde el `.whl` de la
  release **sin clonar el repo** (PyPI sigue sin publicarse) con
  verificación `--version`; el flujo local queda sin credenciales
  (v1.6.2+) y las credenciales solo se citan para otra máquina u otro
  perfil; tabla de archivo de configuración por cliente con ejemplos de
  `clients/`; enlace al prompt de autoconexión como «atajo».
- `clients/README.md`: el ejemplo de opencode usa ahora el formato vigente
  (`opencode.json`, `mcp.servers.<nombre>` con `$schema` de
  opencode.ai), coincidente con `clients/opencode_config.json`; nota del
  wheel de la release como alternativa a clonar; enlace al prompt de
  autoconexión.

## [1.10.1] — 2026-12-27

Correcciones de compatibilidad real y de la puerta de publicación,
reportadas contra v1.10.0 en **issue #4** (SketchUp Pro 2024
`24.0.484`, Ruby `3.2.2`, Windows 11): sin cambios de contrato — las
herramientas afectadas pasan de error a resultado y ninguna respuesta
válida cambia. Instalable encima de v1.10.0.

### Corregido

- **Descubrimiento de credenciales con `support_path` vacío (issue #4,
  problema 1).** `plugin/sketchup_mcp/security.rb` escribe `clients.json`
  en `~/.sketchup_mcp/security` cuando `Sketchup.support_path` no está
  disponible o está vacío (SketchUp 2024 en Windows), pero
  `server/sketchup_mcp_server/credentials.py::_candidate_dirs()` no
  buscaba ahí: sin `SKETCHUP_MCP_SECURITY_DIR`, el servidor MCP fallaba
  con «no tiene credenciales» aunque el plugin hubiera creado el
  almacén. Añadido ese fallback como cuarto candidato (prioridad baja:
  `$SKETCHUP_MCP_SECURITY_DIR`, `%APPDATA%` y macOS siguen ganando;
  solo entra si el directorio existe). 5 tests nuevos en
  `test_credentials.py` (descubrimiento en el fallback, prioridad del
  env dir, misma validación de JSON/secretos) y `Path.home()` parcheado
  a un directorio temporal en los tests que asumen «nada más
  encontrable», para que el almacén real del desarrollador no
  contamine los resultados.

- **Poller y GVL: handshake/ping de 3–35 s (issue #4, problema 2).** El
  hilo principal de SketchUp retiene el GVL mientras está ocioso y el
  callback del poller (`UI.start_timer(0.05, true) { process_queue }`)
  era Ruby puro que nunca lo liberaba: los hilos lectores TCP quedaban
  sin turno durante segundos y `hello`/`auth_response`/`ping` excedían
  los timeouts del bridge (10 s / 5 s). El callback ahora duerme 1 ms
  antes de despachar: cede el GVL y el ping real baja a 0.2–0.3 s
  (verificado por el reportero en SketchUp real; en mock el sleep es
  inocuo). Test Ruby nuevo que captura el callback del poller y exige
  el ≥1 ms por vuelta: quitar el `sleep` rompe el test. (El efecto real
  sobre el GVL solo es observable en SketchUp.)

- **`Sketchup::ComponentInstance` no responde a `#entities` (issue #4,
  problema 3).** `Measurements::Extract.walk` hacía
  `container.entities` para grupos E instancias; en SketchUp real las
  instancias no responden a `#entities` (sus hijos viven en
  `definition.entities`), así que `get_model_measurements` y cualquier
  comando que recorra un subárbol con instancias (`measure_geometry`,
  `validate_measurements`, `validate_solids`, …) lanzaban
  `NoMethodError … undefined method 'entities' for
  #<Sketchup::ComponentInstance>`. El mock fingía `#entities` en
  `MockComponentInstance` y por eso la suite no lo detectó. Corregido
  el `walk` con el helper público `Measurements::Api.container_entities`
  y el **mock corregido** para dejar de fingir la API inexistente — lo
  que destapó y permitió corregir el mismo patrón en:
  `solid_ops.rb#extract_faces` (booleanas y auditorías con instancias),
  `commands_audit.rb` (`audit_walk`, `inspect_model_structure`,
  `audit_solid`), `commands.rb` (`get_entity_info`;
  `walk_entities`/`find_entity`, que además no descendía al interior de
  componentes en SketchUp real pese a prometer «cualquier nivel») y
  `commands_geometry.rb` (`get_model_stats::total_nested`). Tests Ruby
  nuevos: guardián del mock (la instancia SIN `#entities`) y regresión
  de medición sobre instancia recién colocada.

### CI / publicación

- **CI rojo en `main` desde v1.10.0 (reproducido localmente).** La
  suite de CI instala `ifcopenshell` y por eso ejecuta
  `test_ifc_validation.py`; el ejecutor de reglas EXPRESS de
  IfcOpenShell reescribe aserciones con `_pytest` en runtime y moría
  con `ModuleNotFoundError: No module named '_pytest'` (localmente,
  sin `ifcopenshell`, esos tests se saltan: verde local, rojo en CI).
  Corregido: `pytest` pasa a formar parte del extra `ifc`
  (`pip install 'sketchup-mcp-server[ifc]'`) y de las dependencias de
  CI y Release; `ifc_validation.py` convierte ese error críptico en un
  mensaje accionable en español con las instrucciones de instalación.

### Documentación

- `docs/SEGURIDAD.md` §2: el autodescubrimiento documenta el fallback
  `~/.sketchup_mcp/security` del plugin.
- `README.md` y `ROADMAP.md` §4.1: conteos de tests y registro de la
  versión. Suite: **514 tests Python** y **160 tests Ruby** en verde.

## [1.10.0] — 2026-12-26

Professional Workflow (ROADMAP Fase 5): continuidad del trabajo
profesional, revisiones comparables e interoperabilidad honesta con
validación IFC REAL (plan §5 de docs/INTEROPERABILIDAD.md). Doce
herramientas MCP nuevas (145 en total) y una extensión del protocolo de
batch (`$ref` con `path`) que permite componer sistemas constructivos
completos en un solo paso de deshacer. La suite crece a 509 tests de
Python y 10 tests Ruby nuevos del panel de administración.

### Añadido

- **Historial de revisiones persistente** (`qto_revisions.py` +
  `tools_revisions.py`, ROADMAP §10): `save_revision` congela el
  estado del proyecto —snapshot de medición v1.7 COMPLETO y, opcionalmente,
  informe de cantidades v1.8 con sus hashes— en un almacén de disco
  local (JSON por revisión, escritura atómica, `SKETCHUP_MCP_REVISIONS_DIR`
  o `~/.sketchup_mcp/revisions`). `revision_hash` se calcula SOBRE EL
  CONTENIDO (nombre/autor/fecha fuera): dos revisiones del mismo estado
  dan el mismo hash → `save_revision` detecta el duplicado y lo reporta
  en lugar de fingir un avance. La lectura VERIFICA el hash de cada
  archivo: una revisión corrupta o manipulada se rechaza con error
  claro y en `list_revisions` se marca `unreadable` (no se oculta).

- **Informe de cambios por partida, planta y zona** (criterio §10):
  `compare_revisions` combina las tres vistas del cambio — partidas
  (diferencias absolutas y porcentuales por `rule_id`, omitidas
  tratadas como ausentes), piezas por (planta, zona) con deltas de
  área/volumen/longitud y herencia v1.7 de metadatos al contenedor,
  y la geometría por entidad de §8.7 —. Si el perfil o los parámetros
  cambiaron entre revisiones, `rule_changes` lo declara ANTES de
  interpretar el resto y ninguna advertencia de §8.7 falta. Comparar
  revisiones con BASES de unidades distintas está PROHIBIDO (se
  rechaza con mensaje accionable), igual que comparar una revisión
  consigo misma.

- **Exportación de revisiones** (`export_revision_report`): dossier de
  una revisión o informe de cambios en Markdown, JSON o CSV; inline
  (con SHA-256) o escrito por el plugin bajo la política de archivos
  v1.6 (raíces autorizadas, anti traversal/symlinks, sobrescritura
  solo con `overwrite=true` y permiso `files.overwrite`). El whitelist
  de `write_report_file` admite `.md` (texto inerte, nunca ejecutable).

- **Comparación de revisiones de REGLAS** (`qto_compare.py` +
  `compare_qto_profiles`): partidas añadidas/eliminadas/cambiadas
  (fórmula, unidad, tipo, ámbito), parámetros con cambios de VALOR y
  de PROCEDENCIA (fuente/autor/fecha: §8.1 — un precio que cambia de
  fuente es un cambio de regla aunque el número coincida) y el
  veredicto `compatible` para re-ejecutar informes de la revisión
  antigua del perfil (detecta métricas nuevas exigidas por las
  fórmulas). Ambos perfiles pasan por `validate_profile`: no se
  compara basura.

- **Biblioteca de sistemas constructivos** (`construction_systems.py` +
  `tools_systems.py`): `muro_aberturas` (muro con puerta centrada y N
  ventanas repartidas PROPORCIONALMENTE entre los tramos libres del
  vano —nunca solapan la puerta—), `habitacion_matriz` (habitación
  completa: 4 muros, suelo opcional, puerta frontal y ventanas en el
  muro izquierdo), `forjado_vigado` (losa + 4 vigas de borde acortadas
  al hueco interior) y `estructura_plantas` (niveles con capa
  `N1 (+x,xx m)` + losa por planta a su elevación exacta). Cada
  sistema: parámetros con rangos accionables (rango del catálogo en
  metros, valores del usuario en la unidad pedida: 500 cm == 5 m),
  enlace DECLARATIVO al perfil de partidas recomendado y a los
  parámetros que el usuario debe aportar CON FUENTE. Orden de corte
  con fundamento geométrico: ventanas primero, puerta al final (su
  arranque en el suelo parte el contorno de la cara).

- **Extensión de batch `$ref` + `path`** (`commands_extras.rb`):
  `{"$ref": N, "path": "entity"}` referencia el muro que devuelve
  `create_wall`, `{"$ref": N, "path": "walls.0"}` un muro del array de
  `create_room`; la forma corta `{"$ref": N}` es idéntica a v1.3. Rutas
  inexistentes fallan con las claves disponibles del resultado
  (mensaje accionable). `walk_result_path` recorre hashes (symbol o
  string) e índices de array. ATRIBUCIÓN: cada `create_opening`
  RECREA el muro al certificar la resta; los sistemas encadenan cada
  abertura con el muro renovado del paso anterior.

- **Asistente de documentación de proyecto** (`doc_engine.py` +
  `generate_project_documentation`): ensambla un informe Markdown
  reproducible con diez secciones + anexo (objeto, modelo,
  mediciones, partidas con omitidas declaradas, historial de
  revisiones, comparación, clasificación, auditoría de solo lectura,
  trazabilidad con hashes y advertencias). NADA SE INVENTA: cada
  fuente ausente se declara «No disponible» con la herramienta que la
  consigue y queda como `warning`; los datos de partida los recopila
  de `get_model_stats`, las mediciones v1.7, los informes v1.8,
  `validate_model` (solo lectura) y el almacén de revisiones.

- **Interoperabilidad honesta** (`interop.py` + `tools_docs.py`):
  `export_classification_schema` publica el diccionario de datos de la
  clasificación v1.7 como JSON abierto autocontenido (13 clases con
  definición es/en, metadatos tipados, conteos observados con fuente)
  y la candidatura IFC4 por clase etiquetada `unvalidated` en CADA
  registro. `get_interop_status` separa lo PROBADO (CSV/JSON/XLSX,
  revisiones Markdown/JSON/CSV, diccionario, determinismo), lo
  DEPENDIENTE de la instalación (exportador IFC de SketchUp Pro: no
  probado aquí) y la INVESTIGACIÓN (mapeo IFC, códigos Uniclass/
  OmniClass PENDIENTES de tablas oficiales: no se publican códigos no
  verificados). `explicit_non_promises` fija por contrato que NO hay
  compatibilidad BIM ni roundtrip prometidos. Investigación completa
  y plan de validación en `docs/INTEROPERABILIDAD.md`.

- **Panel de administración** (`status_panel.rb`): el panel de estado
  (v1.5) gana la sección «Administración» de SOLO LECTURA: modo de
  autenticación, `execute_ruby`, sesiones activas, integridad del
  almacén de clientes, clientes con perfil y estado de revocación
  (los revocados se LISTAN), registro de auditoría con verificación
  de la cadena de hashes y cola de eventos depurada con el mismo
  criterio que `Audit#scrub`. NINGÚN secreto viaja en el payload
  (test Ruby dedicado). Un fallo interno de seguridad se REPORTA en
  la tarjeta, jamás rompe el refresco.

- **Booleanas encadenadas en el mock**: `punch_hole` del motor CSG
  añade la vía alternativa de anillos de agujero directos
  (`add_hole`, expuesto por el mock de tests desde v1.7 pero NO por
  la API real de SketchUp) cuando la división por aristas no aplica.
  En instalaciones reales la primera vía es la buena y esta no se
  ejecuta; con el mock habilita composiciones encadenadas
  (muro → ventanas → puerta) con volumen certificado exacto.

- **Pruebas (§11.4)**: `tests/test_qto_revisions.py` (28: persistencia
  atómica, integridad de hash, duplicados, comparabilidad, atribución
  §8.7, informes deterministas), `tests/test_qto_compare.py` (12:
  partidas/parámetros/procedencia, compatibilidad de re-ejecución
  contra los 9 perfiles integrados), `tests/test_construction_systems.py`
  (22: catálogo, rangos por unidad, encadenado $ref+path,
  distribución anti-solape, determinismo), `tests/test_doc_engine.py`
  (14: secciones completas, nada inventado, fuentes ausentes
  declaradas), `tests/test_interop.py` (11: espejo del contrato Ruby,
  mapeo validado SOLO a nivel de esquema, sin códigos inventados, sin
  servicios externos), `tests/test_ifc_validation.py` (16: validación
  IFC §5 completa —unidad con snapshot sintético, E2E por ciclo MCP
  stdio con corpus de las 13 clases, determinismo de bytes,
  anti-manipulación de cantidades, escritura `.ifc` con política de
  archivos y auditoría, evidencia reproducible—),
  `tests/test_e2e_v110.py` (22: ciclo profesional completo
  sobre el mock —sistemas por batch atómico, revisiones, comparaciones
  con atribución, exports auditados con .md, documentación, interop—),
  `tests/test_panel_v110.rb` (10: resumen administrativo, CERO
  secretos en el payload, revocados visibles, cola depurada, fallos
  reportados sin romper gather).

### Corregido

- **`construction_systems`: rango por unidad**: el rango del catálogo
  está en METROS y los valores del usuario en la unidad pedida: 500 cm
  == 5 m es válido; los valores POR DEFECTO se interpretan en metros
  siempre (detectado por test de equivalencia cm/m).
- **Distribución de ventanas**: el reparto equiespaciado anterior podía
  colocar ventanas dentro del vano de la puerta; ahora reparte
  proporcionalmente entre los tramos libres con margen de extremos y
  de puerta, y los mensajes de error dicen exactamente qué no cabe.

### Validación IFC — plan §5 de docs/INTEROPERABILIDAD.md EJECUTADO

- **`validate_ifc_mapping`** (145ª herramienta, `ifc_validation.py` +
  `tools_docs.py`): ejecuta el plan de validación §5 sobre el modelo
  vivo —captura snapshot v1.7 en base métrica, ESCRIBE un archivo
  IFC4 real con IfcOpenShell (implementación open-source del
  estándar), lo RE-ABRE de forma independiente y verifica: reglas
  EXPRESS de IFC4 (0 errores), matriz de entidades 13/13 con
  `Classification` conservada en `Pset_SketchupMcp` y
  `PredefinedType` reales (IfcSlab=FLOOR, IfcCovering=CEILING),
  `NetVolume` re-leído == volumen certificado por divergencia
  (tolerancia 1e-9; una alteración del ±5 % SE DETECTA), agregación
  por `IfcBuildingStorey` == metadato `level` (contención para
  elementos, `IfcRelAggregates` para `IfcSpace`) y conservación de
  los property sets de procedencia §8.1. El informe declara los
  desvíos aceptados (§5.2 del documento) y viaja con
  `sketchup_pro_export_tested=false` y `bim_promise=false`.
- **Alcance honesto**: el paso 2 original (exportar .ifc desde
  SketchUp Pro) no es ejecutable en el entorno de pruebas; se
  documenta ADAPTADO y el estado del mapeo pasa de `unvalidated` a
  **`schema_validated`** —validado a nivel de esquema IFC4 con lector
  independiente—, nunca «validated» a secas. `export_classification_schema`
  y `get_interop_status` reflejan el alcance exacto y las
  no-promesas se REDUCEN a lo demostrado (el flujo SketchUp Pro y el
  roundtrip siguen SIN prometerse).
- **Cantidades contra plantillas OFICIALES**: cada Qto_* usado
  (Qto_WallBaseQuantities, Qto_SlabBaseQuantities, ...) se comprueba
  contra las plantillas IfcPropertySetTemplate IFC4 oficiales que
  distribuye IfcOpenShell antes de escribir (un nombre inexistente
  aborta). IFC4 no define BaseQuantities con volumen para
  roof/covering/stair/furniture/proxy: esos valores viajan en
  `Qto_SketchupMcpQuantities` (nombre propio, declarado).
- **Evidencia reproducible**: `tests/fixtures/ifc_validation/`
  versiona el corpus de referencia (13 clases, 20 entidades,
  `.ifc` de 29 615 bytes, SHA-256 `902ae2f1…8f56605`) y su informe;
  `python tests/test_ifc_validation.py --regenerate-fixture` lo
  regenera byte a byte (GlobalIds UUIDv5, conjuntos EXPRESS
  ordenados, cabecera con fecha fija — §8.6). El `.ifc` puede
  escribirse en disco con la política de archivos v1.6 (`.ifc`
  admitido en `write_report_file` con auditoría `report.write`).
- **Uniclass/OmniClass**: se comprobó el estado de las tablas
  oficiales (2026-12-26): Uniclass 2015 está licenciada CC BY-ND 4.0
  (prohíbe redistribuir tablas DERIVADAS como un mapeo versiónado) y
  OmniClass es copyright de CSI (solicitud por correo). Siguen
  PENDIENTES con las fuentes documentadas (§2 del documento): este
  proyecto no publica códigos sin permiso.
- **Dependencia opcional**: `pip install 'sketchup-mcp-server[ifc]'`
  (extra `ifc`, ifcopenshell>=0.9,<0.10); CI y la puerta de Release
  la instalan para ejercitar la validación; sin ella todo funciona y
  `validate_ifc_mapping` responde con instrucciones accionables
  (criterio §10: local, sin servicios externos).

### Notas

- Los snapshots e informes de la SESIÓN (v1.8) siguen siendo LRU en
  memoria; las REVISIONES persisten. `save_revision` valida que el
  informe pertenezca al snapshot indicado antes de casarlos.
- `export_revision_report` con `path` queda AUDITADO como
  `report.write`, igual que los informes v1.8.

## [1.9.0] — 2026-12-26

Advanced Modeling & Quality (ROADMAP Fase 4): modelado arquitectónico con
contratos verificados, motor booleano HÍBRIDO (nativo de Group cuando la
instalación lo expone + CSG propio con fallback reportado) y auditoría y
reparación del modelo con autorización explícita. Veintitrés herramientas
MCP nuevas (133 en total), 23 comandos Ruby nuevos (122) y un corpus de
regresión booleana de 12 casos.

### Añadido

- **Doce herramientas arquitectónicas** (`tools_architectural.py` +
  `commands_architectural.rb`, ROADMAP §9.1): `create_wall` ·
  `create_floor` · `create_roof` · `create_opening` · `create_staircase` ·
  `create_beam` · `create_column` · `create_slab` · `create_room` ·
  `create_grid` · `create_building_level` · `create_array_pattern`.
  Contrato común: unidades explícitas (convierte el servidor), cada pieza
  en su propio grupo con metadatos de clasificación v1.7 (`source:
  tool:<nombre>`, `review_state: confirmed`) que la cadena de mediciones
  y cantidades reconoce SIN pasos extra, y resultado VERIFICABLE
  (manifold + volumen por teorema de la divergencia + bounding box).

- **Verificaciones de volumen certificadas**: muro 5×3×0,15 m → 2,25 m³
  (corpus §11.5); columna circular como prisma regular de N lados
  (volumen analítico N/2·r²·sen(2π/N)·h); cubierta a dos aguas como
  prisma (w+2a)(d+2a)·rise/2; escalera como UN PRISMA de sección
  escalonada con `expected_volume` == medido (las cajas apiladas
  dejaban aristas de T-junction no manifold); habitación con esquinas
  ACUADAS una sola vez (muros laterales entre frente y fondo) y cada
  pieza verificada por separado; retícula de ejes como DATUM
  (`include=false`: sus líneas no suman a los cómputos); nivel de
  edificio con la elevación como METADATO (capa `N1 (+3.00 m)`, nunca
  desplazamiento); patrones de copias (≤200) que heredan la
  clasificación del original.

- **`create_opening` con resta booleana verificada**: el hueco atraviesa
  todo el canto, la respuesta certifica la resta (`verified`: volumen
  antes−después == ancho×alto×grosor), deja un marcador plano clasificado
  `door`/`window` (hereda nivel, `include=false`) y el muro resultante
  HEREDA la clasificación v1.7 del original con todos sus metadatos
  (disciplina/planta/zona/sistema). Una puerta exige antepecho 0.

- **Motor booleano HÍBRIDO** (§9.2, `commands_booleans.rb` +
  `docs/MOTOR_BOOLEANO.md`): el parámetro `engine` de
  `boolean_union/subtract/intersect` elige `'auto'` (nativo si la
  instalación lo expone Y ambos operandos son grupos; fallback CSG
  reportado si el resultado nativo no supera las invariantes), `'native'`
  (exige el nativo con error claro si no aplica) o `'csg'`. El sondeo
  `SolidOps.native_booleans_available?` es en TIEMPO DE EJECUCIÓN sobre
  la clase cargada (nunca por número de versión): SketchUp Pro 8.0+
  expone `Group#union/subtract/intersect/trim/split/outer_shell`.
  AMBOS caminos validan el resultado con las MISMAS invariantes
  (manifold + volumen no degenerado) ANTES de tocar los operandos; la
  respuesta reporta el camino (`engine_used`) y todo fallback
  (`engine_note` + warning). `get_boolean_engine_status` expone la
  matriz de capacidades viva de la instalación.

- **Once herramientas de auditoría y reparación** (`tools_audit.py` +
  `commands_audit.rb`, §9.3): `validate_model` (síntesis con issues por
  severidad) · `validate_solids` · `find_open_edges` ·
  `find_duplicate_geometry` · `find_unused_components` ·
  `find_unassigned_materials` · `inspect_model_structure` ·
  `analyze_model_complexity` · `preview_operation` · `repair_model` ·
  `get_boolean_engine_status`. Las auditorías son de SOLO LECTURA
  (toda respuesta certifica `model_modified=false`); `repair_model` SIN
  `authorize=true` devuelve exactamente el plan de `preview_operation`
  (alcance, afectados, reversibilidad) sin tocar nada, y con
  autorización ejecuta purgas, clasificación sugerida (`proposed`,
  nunca confirmada en silencio) y borrados dentro de una ÚNICA
  operación deshacible, con registro de auditoría `model.repair`.
  `validate_model` no invalida el modelo por contenedores
  `include=false` (datum/marcadores planos: severidad `info`).

- **Pruebas (§11.4)**: `tests/test_solid_ops_v19.rb` — corpus de
  regresión del motor híbrido, 12 casos con modos de fallo simulados
  (nativo→nil/raise/degenerado, matriz viva, intactos los operandos);
  `tests/test_commands_v19.rb` — 26 tests de contratos arquitectónicos
  (volúmenes analíticos, herencias, límites, negativos) y de auditoría
  (solo lectura, plan==sin autorizar, reparación efectiva y
  deshacible); `tests/test_e2e_v19.py` — 12 tests E2E del ciclo MCP
  completo sobre el mock (cadena v1.7 incluida: las piezas entran en
  `get_model_measurements` sin pasos extra). El mock define las
  booleanas nativas de Group de forma OPT-IN (`--native-booleans` +
  `--native-fail nil|raise|degenerate`) con las diferencias frente a
  SketchUp real documentadas.

### Corregido

- **`repair_model` y `set_material` lanzaban `LocalJumpError` en
  producción**: un `return` dentro de un handler (despachado con
  `handler.call` desde server.rb) retorna del bloque, no del comando.
  Reestructurados con condicional (mismo contrato). Lo destapó el test
  Ruby de `repair_model`.

- **`create_column` circular construía caras laterales anidadas**
  (anillos dentro de un `map`): `Geom::Point3d.new` recibía Arrays y la
  columna circular fallaba siempre. Cada lateral es ahora un elemento
  independiente de la cáscara, con apareamiento de aristas dirigidas
  correcto (base en orden, tapa invertida, lateral `[Bj, Bi, Ti, Tj]`).

- **`create_staircase` producía shells no manifold**: las cajas
  apiladas de los peldaños comparten caras parcialmente coincidentes
  (T-junctions) que ni SketchUp ni el validador dividen. Reescrita como
  UN PRISMA de sección escalonada: mismo volumen
  (run·w·riser·Σi), cáscara cerrada.

- **Referencias de entidad con claves de símbolo**: `find_entity`
  esperaba claves de cadena (protocolo JSON) pero las llamadas
  INTERNAS del plugin usan `entity_ref` (símbolos): `create_opening`
  fallaba siempre al resolver su propio resultado booleano. Ahora
  `find_entity` normaliza ambas y además resuelve grupos por NOMBRE
  cuando el `id` no resuelve.

- **Una referencia que no resuelve devolvía nil en silencio**
  (`find_entity_by_any` con Hash inexistente): los fallos aparecían
  aguas abajo con mensajes confusos. Ahora lanza `ArgumentError` con
  pista accionable (¿se borró o reemplazó por una booleana?).

- **`validate_model` se saltaba el aviso de sin-clasificar en
  contenedores vacíos u organizativos** (el `next` del análisis de
  solidez lo excluía): ahora la comprobación aplica a TODOS los
  contenedores, y la severidad de solidez/aristas distingue
  `include=false` (datum/marcador: `info`) de un sólido a medio
  modelar (`error`).

- **`audit_used_material_names` usaba la API cruda** (Material|String):
  ahora reutiliza los adaptadores v1.7 (`Api.material_name`), que
  aceptan Material (API real) y nombre plano.

- **Tests**: eliminado el bloque duplicado (constante + `wall_faces`)
  en `tests/test_e2e_v18.py`.

## [1.8.0] — 2026-12-26

Quantity Takeoff (ROADMAP Fase 3, ADR-006): cantidades constructivas a
partir de mediciones validadas de v1.7, con un motor de reglas DECLARATIVO
— las fórmulas son árboles de expresión JSON, jamás `eval`/`exec` en
Python ni en Ruby. Nueve herramientas MCP (110 en total) y un comando
Ruby (99) para escribir informes con la política de archivos v1.6.

### Añadido

- **Motor declarativo de reglas** (`server/sketchup_mcp_server/
  qto_engine.py`, ROADMAP §8.1): nodos `const/param/metric/qty` y
  operaciones whitelisted (`add, sub, mul, div, pow, min, max, neg,
  abs, round, ceil, floor`); validación estática de esquema, unidades,
  referencias y ciclos (DFS con estados); división por cero explícita
  (`on_zero: error|zero`); álgebra dimensional cerrada sobre longitud,
  masa y moneda (m2, kg/m, l/m2, eur/m2...) con rechazo de combinaciones
  no permitidas y de conversiones entre divisas. Reglas y perfiles
  versionados (semver) con autoría; cada parámetro registra fuente,
  autor, fecha y observaciones (§8.1).

- **Tipos de cantidad separados por contrato** (§8.2):
  `geometric_exact` (solo métrica medida desnuda), `derived`,
  `estimated` y `purchase`. Las estimadas y de compra llevan SIEMPRE su
  tipo y advertencia: nunca se presentan como medición geométrica. Las
  partidas con parámetro ausente o sin fuente se OMITEN con
  advertencia — jamás se inventa un 0. El acero solo se cuantifica con
  despiece modelado y peso lineal parametrizado con fuente: sin datos
  del modelo no se aplica ninguna cuantía normativa (§8.4).

- **Perfiles integrados versionados** (`qto_profiles.py`, §8.3/§8.4):
  arquitectura, albañilería (superficies bruta/neta, deducción explícita
  de aberturas con aviso anti-doble-deducción §8.5, bloques por formato
  y junta, mortero con dosificación del usuario), hormigón/estructura
  (volumen certificado manifold, compra con desperdicio), encofrado
  (solo superficies modeladas), pavimentos (recortes, baldosas por
  formato, rodapié), pintura (rendimiento por mano, envases),
  carpintería (recuentos), instalaciones (disciplina+sistema) y
  presupuesto (costes SOLO con precios del usuario con fuente y
  vigencia: el perfil no incluye precios universales).

- **Nueve herramientas MCP** (`tools_qto.py`, familia Cantidades
  §11.1): `list_qto_profiles` · `get_qto_profile` · `validate_qto_
  profile` · `create_qto_profile` · `capture_measurement_snapshot` ·
  `list_measurement_snapshots` · `compare_measurement_snapshots` ·
  `run_quantity_takeoff` · `export_qto_report`. El usuario personaliza
  reglas sin editar código: clona un perfil, ajusta fórmulas/parámetros
  con sus fuentes y lo registra con nueva versión.

- **Snapshots de medición y comparación de revisiones** (§8.7): la
  captura congela agregados (`get_model_measurements`) y registros por
  entidad (`measure_geometry`, ahora con `metadata` aditivo:
  disciplina/planta/zona/sistema/include). La comparación empareja por
  `persistent_id` (respaldo `entityID`), reporta nuevas/eliminadas/
  modificadas con diferencias absolutas y porcentuales, cambios de
  clasificación y de totales; y distingue cambios de REGLAS (perfil o
  parámetros) de cambios GEOMÉTRICOS mediante el contexto QTO del
  snapshot.

- **Resolución con herencia** (§8.6): la clasificación y los metadatos
  de nivel/zona/disciplina/sistema se heredan del contenedor clasificado
  más cercano; volúmenes solo del sólido certificado más externo
  (nada de doble cómputo en anidados); recuentos solo de contenedores
  clasificados; `include=false` excluye por entidad como en v1.7. Cada
  partida es trazable a sus entidades (`entity_refs`, con tope) y a
  sus reglas base (`basis`).

- **Informes reproducibles** (§8.6): fórmula renderizada como texto,
  parámetros con procedencia, advertencias, resumen por tipo de
  cantidad, clasificación, planta y zona; hashes canónicos SHA-256 del
  snapshot, perfil y parámetros (mismo modelo + mismas reglas → mismo
  informe y los mismos bytes exportados).

- **Exportación CSV/JSON/XLSX sin dependencias nuevas** (`qto_export.py`
  + comando Ruby `write_report_file`, §8.6): el XLSX se genera con
  zipfile+SpreadsheetML (cadenas inline, 4 hojas, ZIP con estampado
  fijo → bytes deterministas). La escritura pasa por el plugin:
  `Security::FilePolicy.check_write!` (raíces de exportación, anti
  traversal/symlinks, sobrescritura explícita con permiso
  `files.overwrite`), extensión coherente con el formato, límite de
  10 MiB y auditoría `report.write` (permiso `files.export`, riesgo
  medio). Sin `path` el contenido viaja inline (CSV/JSON texto; XLSX
  base64) con SHA-256.

- **Pruebas** (§11.4): `test_qto_engine.py` (36: unidades, validación,
  ciclos, tipos de cantidad, herencia, anti-doble-cómputo,
  determinismo, comparación), `test_qto_profiles.py` (20: partidas
  §8.4 con valores esperados), `test_qto_export.py` (10: CSV/JSON/
  XLSX, escapes XML, bytes deterministas) y `test_e2e_v18.py` (18:
  ciclo MCP stdio completo sobre el mock con el corpus §11.5 — muro
  5×3×0,15 m certificado 2,25 m³, pavimento 20 m², aberturas,
  overrides con fuente, exportación auditada con política de raíces y
  negativas: rutas fuera de raíces, sobrescritura no autorizada,
  formato/extensión incoherentes, perfiles cíclicos, divisas mixtas).
  Suite total: 374 Python + 109 Ruby.

### Corregido

- `measure_geometry` ahora incluye el campo `metadata` por registro
  (aditivo, compatible con v1.7): sin él el snapshot de cantidades no
  podía agrupar por planta/zona/disciplina heredadas.

### Riesgos y migración

- Sin cambios de contrato en las herramientas v1.7 (el campo nuevo en
  `measure_geometry` es aditivo). El comando Ruby nuevo exige cliente
  con permiso `files.export` (perfiles modelador/editor/admin ya lo
  tienen). Los registros de sesión (snapshots, informes, perfiles de
  usuario) viven en el proceso del servidor MCP y no sobreviven a un
  reinicio: captura de nuevo si lo necesitas (es determinista).

## [1.7.0] — 2026-12-26

Measurement Engine (ROADMAP Fase 2): convierte la geometría de SketchUp
en mediciones exactas, trazables y reutilizables. Nueve herramientas MCP
(101 en total) y 98 comandos con el contrato de medición de §11.2 — cada
registro lleva identificadores (`entityID` + `persistent_id` + ruta de
instancias), métrica, valor con unidad y valor interno en pulgadas,
método de cálculo, estado, confianza, regla y advertencias.

### Añadido

- **Extracción geométrica en Ruby** (`plugin/sketchup_mcp/measurements.rb`,
  ROADMAP §7.1): recorrido con transformaciones acumuladas a través de
  grupos y componentes anidados (coordenadas globales, escalas
  incluidas), instancias repetidas contadas sin confundir definición con
  instancia, materiales frontal/trasero, entidades ocultas con filtro
  explícito (`include_hidden`), caras con agujeros y `persistent_id`
  cuando la API lo ofrece. Los agregados se calculan DENTRO de SketchUp:
  no se transfiere la malla al cliente por defecto (la extracción
  detallada `measure_geometry` queda para diagnóstico, con paginación).

- **Magnitudes y unidades unificadas** (§7.3/§7.2): longitudes de
  aristas y curvas, áreas netas (con agujeros) y brutas, perímetros,
  volúmenes, dimensiones de caja envolvente y cotas de elevación, con
  desgloses por material y lado de cara, capa, clasificación y
  definición de componente (volumen de definición en coordenadas
  locales + total global; nunca se promedian instancias escaladas).
  Una base de longitud (`mm, cm, m, in, ft`) define la familia completa
  (`m` → áreas en `m2`, volúmenes en `m3`); también se aceptan unidades
  derivadas explícitas (`ft2`, `cm3`...). El cálculo SIEMPRE se hace en
  pulgadas internas con precisión completa y solo el valor final se
  redondea con decimales documentados por unidad — nunca se acumulan
  valores ya redondeados.

- **Volumen certificado solo para sólidos manifold** (§7, criterio de
  aceptación): cáscara verificada por incidencia de aristas (cada
  segmento exactamente 2 veces, una por dirección) y volumen exacto por
  teorema de la divergencia sobre la cáscara triangulada (abanico para
  anillos convexos, ear-clipping para cóncavos; los agujeros se restan
  con su viento nativo). Un grupo con caras sueltas NO emite volumen —
  ni siquiera 0.0, que podría leerse como «volumen cero»: se expresa con
  `closed_shell=false` + advertencia `not_manifold`, y
  `validate_measurements` lo reporta con severidad warning.

- **Clasificación y metadatos de medición** (§7.4): diccionario
  `skmcp_measure` por entidad (clase del catálogo `wall`, `floor`,
  `roof`, `door`, `window`, `beam`, `column`, `slab`, `staircase`,
  `room`, `furniture`, `other`; disciplina, nivel, zona, sistema
  constructivo, `include`, estado de revisión, procedencia y fecha).
  `classify_entity` (individual o lote), `set_entity_metadata` con
  rechazo explícito de claves/valores no permitidos,
  `get_entity_metadata` y `find_unclassified_entities` con sugerencias
  por nombre/definición (`name_heuristic_v1`) que NUNCA se aplican solas
  (criterio: la clasificación no depende solo del nombre visual): la IA
  debe confirmar con `classify_entity`, y la procedencia
  (`rule:name_heuristic_v1`) queda registrada en el diccionario y en la
  auditoría. Las entidades con `include=false` se excluyen de los
  agregados y se contabilizan (`excluded_by_flag`).

- **`validate_measurements`**: cáscaras no manifold, geometría
  duplicada (advertencia sin deduplicación silenciosa), transformaciones
  degeneradas (determinante ~0), aristas de longitud cero, áreas
  negativas y entidades sin clasificar — issues con severidad
  (error/warning/info), entidad y sugerencia de arreglo.

- **Nuevas herramientas MCP** (`tools_measurements.py`):
  `measure_entity` · `measure_selection` (totales aditivos derivados,
  nunca dimensiones de bbox) · `measure_geometry` (diagnóstico con
  filtros tipo/capa/material/clasificación, `include_vertices` y
  paginación por cursor) · `get_model_measurements` (hoja de agregados
  con bbox, elevaciones, curvas y advertencias) ·
  `validate_measurements` · `classify_entity` · `set_entity_metadata` ·
  `get_entity_metadata` · `find_unclassified_entities`. Validación
  temprana de unidades en Python (`core.measurement_base`) y autoridad
  numérica única en Ruby.

- **Permisos v1.7** (`security.rb`): lectura con `measurements.read`
  (ya presente en los cuatro perfiles desde v1.6) y escritura de
  clasificación con el NUEVO `measurements.manage` (modelador, editor y
  admin; el observador puede medir pero no clasificar). Nuevos eventos
  de auditoría `measurement.classified` y `measurement.metadata` además
  del `cmd.ok` genérico. Test de denegación por perfil en
  `test_security_v16.rb`.

- **Corpus geométrico de referencia §11.5 verificado** (30 tests Ruby
  puro contra el plugin real + 12 E2E por MCP stdio): cubo 1×1×1 m (1
  m³/6 m²), pavimento 5×4 m (20 m²), muro 5×3×0,15 m (2,25 m³), muro
  con abertura (neta = bruta − abertura), componente escalado ×2
  (volumen ×8 en globales), 10+1 instancias contadas, grupo anidado con
  transformación compuesta, no manifold sin volumen certificado, cara
  con agujero, ocultas con filtro, materiales opuestos separados por
  lado y duplicadas advertidas.

### Cambiado

- **Mock de tests** (`tests/sketchup_mock.rb`): `persistent_id`,
  diccionarios de atributos `set/get_attribute` por entidad,
  `Face#back_material`, caras con agujeros (`add_hole`, `loops` con el
  contrato de la API real), `Transformation#*` con puntos y vectores
  (columna, como la API real) y modo librería
  `SKETCHUP_MOCK_NO_SERVER=1` para tests de Ruby puro que cargan el
  plugin real sin servidor de escucha.
- **Tests de versión**: las aserciones `plugin == "1.6.2"` de las suites
  E2E/MCP se actualizan a 1.7.0 (290 tests Python).

## [1.6.2] — 2026-12-26

Corrección de usabilidad de la Security Foundation, sin cambios en el
modelo de seguridad. Motivo: usuarios reales de opencode/Claude Desktop
quedaban bloqueados tras v1.6.0 — el modelo IA hacía `ping`, el panel
mostraba «conectado» y ninguna herramienta más funcionaba (config local
sin credenciales y/o servidor Python pre-1.6.0). Instalable encima de
v1.6.1.

### Añadido

- **Autodescubrimiento local de credenciales** (`server/credentials.py`):
  sin `SKETCHUP_MCP_CLIENT_ID`/`_SECRET` configurados, el servidor
  encuentra solo el `clients.json` del plugin (mismo usuario:
  `%APPDATA%`/macOS/`$SKETCHUP_MCP_SECURITY_DIR`) y usa su cliente
  `default` activo. En el caso local típico, instalar y funcionar: no hay
  que copiar secretos a mano. Lo explícito siempre gana; el secreto
  sigue sin viajar (firma el desafío HMAC). Test E2E del escenario
  opencode completo en `test_e2e_v162.py`.

### Cambiado

- **Rechazo del protocolo v1 autodescubrible por el cliente**: un comando
  sin handshake (servidor Python < 1.6.0) recibe ahora `{id, ok:false,
  error}` con SU propio id — incluso el bridge antiguo muestra al modelo
  el diagnóstico accionable («actualiza sketchup-mcp-server con el .whl
  de la última Release…») en vez del críptico «Respuesta desincronizada
  (llegó id=None)». Auditado como `auth.v1_rejected`.

### Documentación

- `docs/MIGRACION_V160.md` §2 y `clients/README.md`: configuración cero
  para el caso local; aviso explícito de «ping funciona y nada más →
  actualiza el servidor Python». Corregida la versión desactualizada
  del chequeo rápido de `get_versions`.

## [1.6.1] — 2026-12-26

Mantenimiento de cadena de suministro. Sin cambios en el plugin Ruby;
el servidor pasa a fastmcp 4.1.8. Instalable encima de v1.6.0.

### Cambiado

- **fastmcp 3.2.0 → 4.1.8** (Dependabot, PR #3): cierra
  GHSA-7xgj-8392-5q4r y elimina la única ignorancia de vulnerabilidad
  documentada (`--ignore-vuln` en CI). La migración a 3.4.10+ planificada
  en el ROADMAP resultó sin fricción: una sonda del formato en el cable
  verificó que `content` (JSON idéntico byte a byte) y
  `structuredContent` (misma estructura) no cambian para las 92
  herramientas, y la suite completa (263 tests) pasó bajo ambas versiones.
- **actions/checkout v4 → v7** y **actions/setup-python v5 → v7** en
  `ci.yml` y `release.yml` (Dependabot, PRs #1 y #2).

### Eliminado

- `--ignore-vuln GHSA-7xgj-8392-5q4r` del paso pip-audit de CI: con
  4.1.8 ya no aplica; cualquier hallazgo nuevo rompe el CI.

## [1.6.0] — 2026-12-26

Security Foundation (Fase 1 del ROADMAP 2.0.0): **ningún transporte acepta
comandos anónimos**, identidad y permisos verificables por cliente,
`execute_ruby` tras doble puerta, auditoría persistente encadenada,
políticas de archivos y cadena de suministro. Protocolo TCP v2
autenticado (handshake HMAC-SHA256); el bridge Python lo habla solo con
credenciales. 263 tests Python (+50 vs v1.5.1) + 78 Ruby (+28).
Guía de migración: `docs/MIGRACION_V160.md`; modelo: `docs/SEGURIDAD.md`.

### Añadido

- **Protocolo TCP autenticado (v2)**: desafío-respuesta HMAC-SHA256 con
  nonces frescos, clave de sesión derivada por conexión, MAC de cada
  mensaje con secuencia monotónica estricta (anti-repetición/modificación),
  comparación en tiempo constante y sesiones con caducidad (15 min de
  inactividad). Límites: 3 fallos de MAC por conexión, 16 sesiones, 8
  clientes TCP, líneas ≤10 MB, handshake con plazo. El secreto jamás se
  transmite ni se registra.
- **Credenciales por cliente** (`security/clients.json`, 0600, escritura
  atómica): ids estables, perfiles, permisos extra, revocación con corte
  de sesiones en caliente, regeneración de secreto y restablecimiento con
  respaldo del archivo dañado. Primer arranque: cliente `default`
  (perfil admin) + revelado solo bajo petición local.
- **Autorización central en Ruby antes de despachar**: tabla de permisos
  y riesgo de los 89 comandos (test que exige cobertura completa),
  16 permisos y 4 perfiles (observador/modelador/editor/admin).
  `batch` autoriza CADA paso; denegaciones accionables con permiso,
  comando, cliente y perfil (`{ok:false, denied:true, ...}`).
- **Comandos de auditoría** `get_audit_log` / `export_audit_log`
  (permiso `security.manage`) con cadena verificada y filtros.
- **Registro de auditoría persistente** (`security/audit/audit.jsonl`):
  JSONL versionado, cadena de hashes (tamper-evident), rotación 512 KB x3,
  filtros anti-secretos, eventos de autenticación, comandos con
  duración/resultado, denegaciones, cambios de configuración de
  seguridad, uso de `execute_ruby` (hash del código, no el código) y
  accesos a archivos rechazados.
- **Políticas de archivos**: raíces de lectura/exportación configurables
  (`file_roots_read`/`file_roots_export`), canonicalización con
  realpath (traversal y symlinks fuera de raíz rechazados) y
  sobrescritura explícita `"overwrite": true` + permiso
  `files.overwrite` en `save_model_as`, `export_model` y
  `save_component`.
- **Menú «Seguridad y clientes»**: ver credenciales, crear/cambiar perfil/
  revocar/regenerar, vincular cliente HTTP, exportar auditoría, modo
  legado TCP (opt-in, VISIBLE, registrado), activación de `execute_ruby`
  con advertencia y restablecimiento con doble confirmación.
- **Cadena de suministro**: `fastmcp` fijado a 3.2.0 (auditado con
  `pip-audit` en CI; GHSA-7xgj-8392-5q4r documentado como no aplicable y
  migración planificada), Dependabot (pip + actions), **SBOM CycloneDX**
  y `SHA256SUMS.txt` en cada Release, y `ruby 3.4` en CI (el plugin usa
  `IO#timeout` de Ruby 3.2+, integrado en SketchUp 2024+).
- Bridge/CLI: `SKETCHUP_MCP_CLIENT_ID`/`SKETCHUP_MCP_SECRET` y flags
  `--sketchup-client-id`/`--sketchup-secret`; re-autenticación
  transparente al caducar la sesión; errores que explican la migración.

### Cambiado

- El HTTP de la LAN ejecuta los comandos con la identidad del **cliente
  vinculado** (`http_client_id`): un token válido ya no basta. Al
  activarlo desde el menú se crea y vincula `lan` (perfil editor); sin
  vínculo, `/command` responde 403 con la explicación (y `/health`
  sigue vivo para diagnóstico).
- Los recursos MCP devuelven JSON serializado (compatibilidad fastmcp 3).

### Seguridad

- **`execute_ruby` deshabilitado por defecto** (preferencia estricta,
  fallo cerrado) y con doble puerta: permiso `ruby.execute` del cliente
  + activación local del usuario con advertencia de que NO hay sandbox.
- `open_model`/`import_file`/`load_component` sujetos a raíces de
  lectura; `get_view_screenshot`/vistas siguen siendo de solo lectura.
- Cancelaciones firmadas: la línea `{"cancel": id}` anónima ya no se
  acepta en el TCP (un atacante local no puede abortar operaciones ajenas).
- Fallo cerrado ante preferencias corruptas: `tcp_auth`,
  `ruby_execute_enabled`, almacén de credenciales y cadena de auditoría.

### Corregido

- Bug interno: sesiones recién creadas se podaban como «caducadas» al
  instante (estado `:challenged` confundido con expiración), lo que podía
  perder sesiones establecidas del registro y romper la revocación.
- Mock de tests: `--http-client ID` ya no se interpreta como CERT/KEY.

## [1.5.1] — 2026-12-26

Integridad y correcciones críticas (Fase 0 del ROADMAP reanclado): sin
pérdida de trabajo por el ciclo de vida de documentos, booleanas que
conservan los operandos hasta validar el resultado y servidor HTTP con
límites de conexión/lectura y validación de Host. 23 tests E2E nuevos
(211 → 234 Python; Ruby: 50, sin cambios). Documentación: nuevo
`AGENTS.md` (instrucciones para agentes de IA) y `ROADMAP.md` revisión
2.0.0 reanclado a esta línea base.

### Corregido

- **`new_model`/`open_model` ya no descartan cambios sin guardar en
  silencio.** v1.5.0 cerraba el documento modificado y solo lo avisaba
  DESPUÉS (en `had_unsaved_changes`); además, la detección
  `modified? && !path.empty?` ignoraba los documentos NUEVOS que nunca
  se guardaron (sin ruta), justo los más fáciles de perder. Ahora ambos
  comandos fallan con un error accionable (guardar primero o repetir con
  `discard_changes=true`) y cubren también los modelos sin ruta. La
  respuesta conserva `had_unsaved_changes` y añade `discarded_changes`.
- **`save_model` sin ruta guardada nunca abre `UI.savepanel`.** Un panel
  modal invocado desde una llamada remota bloquearía el hilo principal
  con SketchUp a la espera de un usuario que quizá no está delante (el
  mismo interbloqueo del ping de menú corregido en v1.5). Ahora falla
  con un error accionable que pide `save_model_as` con un path explícito.
- **Las booleanas validan el resultado antes de borrar los originales**
  (`strict_validation`, activado por defecto): manifold, volumen no
  degenerado y reconstrucción sin caras omitidas. Antes, la unión de dos
  sólidos que solo se tocan por una arista dejaba un resultado no-manifold
  y BORRABA los operandos. Ahora: si la validación falla, la operación
  entera se revierte (`abort_operation`) y los operandos quedan intactos;
  con `strict_validation=false` el resultado se acepta conservando
  también los originales, y todo queda reportado en la respuesta.
  Campos aditivos: `validated`, `validation_errors`, `originals_preserved`
  (los anteriores no cambian). El caso vacío (intersección disjunta)
  reporta `originals_preserved=true`.

### Añadido

- **Límites y timeouts de lectura del servidor HTTP (endurecimiento)**:
  máximo de clientes simultáneos (8 por defecto; la conexión en exceso se
  cierra de inmediato), timeout de lectura por conexión (15 s por defecto
  vía `IO#timeout`, Ruby 3.2+; las conexiones lentas o keep-alive
  abandonadas ya no retienen un hilo — anti slowloris), techo de
  cabeceras por petición (64) y de peticiones por conexión keep-alive
  (200), y rechazo explícito de `Transfer-Encoding` (400; solo se acepta
  `Content-Length`).
- **Validación de `Host` (anti DNS rebinding)**: la cabecera `Host` debe
  ser un nombre local (hostname del equipo, localhost o una IP propia) en
  TODAS las rutas, incluida `/health`; si no, 403 con explicación. Una web
  remota que resuelva a 127.0.0.1 no puede hablar con el plugin. La
  comprobación falla cerrado (preferencia corrupta no la desactiva) y es
  configurable con la preferencia `http_validate_host=false` para quien
  use un proxy propio.
- `get_server_status`/panel: el estado del servidor HTTP expone los
  límites vigentes (`limits`: `max_clients`, `read_timeout`,
  `max_headers`, `max_requests_per_connection`, `validate_host`).
- Documentación de agente: **`AGENTS.md`** (reglas obligatorias para
  agentes de IA/desarrollo, en español) y **`ROADMAP.md` 2.0.0**: hoja de
  ruta reanclada a v1.5.0 real, fases renumeradas (v1.5.1 integridad →
  v1.6.0 Security Foundation → v1.7.0 Measurement Engine → v1.8.0 QTO →
  v1.9.0 Advanced Modeling → v1.10.0 Professional Workflow) y deuda
  técnica validada con evidencia de archivo.

### Compatibilidad (leer antes de actualizar scripts)

- `new_model`/`open_model` sobre un documento MODIFICADO pasan de
  "descartar y avisar después" a "rechazar con error accionable" salvo
  `discard_changes=true`. Este es el comportamiento seguro solicitado en
  el ROADMAP; los flujos que dependieran del descarte silencioso deben
  añadir `discard_changes=true` (así se hizo en las suites de prueba).
- Las booleanas que produjeran resultados no-manifold (p. ej. sólidos
  tangentes por arista) antes borraban los operandos; ahora se revierten
  por defecto. `strict_validation=false` recupera el resultado conservando
  además los originales.
- `save_model` sin ruta guardada ahora devuelve error (antes: panel modal
  en el equipo con SketchUp, o "éxito" ficticio en el mock).
- Todo lo demás es aditivo: mismos nombres de herramientas, mismos
  argumentos anteriores y mismas respuestas previas (campos nuevos solo
  se añaden).

## [1.5.0] — 2026-12-25

El roadmap abierto de experiencia y seguridad: panel de estado, cancelación
cooperativa y HTTPS real para la LAN. Cambios 100 % aditivos + 2 fixes de
robustez; todo lo de v1.4.0 sigue funcionando igual. 15 tests E2E Python
nuevos (196 → 211) y 15 tests Ruby nuevos (35 → 50).

### Añadido

- **Panel de estado (HtmlDialog)**: ventana en vivo dentro de SketchUp
  (*Extensiones → SketchUp MCP → Panel de estado* o la herramienta
  `show_status_panel`) con estado de los servidores TCP/LAN (puerto,
  clientes, cola, tiempo activo), comando en curso con **botón Cancelar**,
  botones de iniciar/detener cada servidor, ping asíncrono y **log en vivo**
  de los últimos 200 eventos (comandos con su duración, errores,
  cancelaciones, conexiones). `server.rb` registra los eventos en un ring
  buffer (`SketchupMCP.event_log`) y los servidores notifican su ciclo de
  vida. El HTML es autocontenido (tema oscuro, sin dependencias) y se
  refresca cada 0,5 s sin bloquear el hilo principal.
- **Cancelación cooperativa de operaciones largas**: el cliente puede abortar
  el comando en curso enviando `{"cancel": <id>}` (línea del protocolo TCP)
  o `POST /cancel {"id": <id>}` (transporte HTTP, requiere token). El plugin
  la comprueba **entre pasos de un batch** y en **todas las fases del motor
  booleano** (cortes, uniformizado, clasificación por rayos y fusión
  coplanaria); al aplicarla revierte TODO el modelo con `abort_operation`
  (atómico, como un Ctrl+Z) y responde `{ok: false, cancelled: true}`.
  Nueva herramienta MCP `cancel_operation` (no bloquea: envía la cancelación
  mientras la operación original espera) y botón Cancelar en el panel.
  `get_server_status`/`get_bridge_status` exponen el comando en curso.
- **HTTPS/TLS real para la LAN**: el servidor HTTP del plugin puede correr
  sobre TLS con un **certificado autofirmado propio** (RSA-2048, 10 años,
  SAN con hostname + IPs locales) que SketchUp genera en un clic
  (*Servidor HTTP (LAN) → Activar HTTPS (certificado propio)*; archivos en
  `sketchup_mcp/certs/`, excluidos del .rbz). El bridge conecta con
  `--sketchup-tls` (o `SKETCHUP_MCP_TLS=1`); con `--sketchup-cafile`
  (o `SKETCHUP_MCP_CAFILE`) verifica estrictamente contra el `.crt` copiado
  desde el equipo con SketchUp, y sin él confía en el certificado (LAN de
  confianza — el token sigue siendo obligatorio). TLS 1.2+ mínimo.
- **Diagnóstico ampliado**: `status` de ambos servidores con `queue`,
  `uptime`, `current_command`, y en el HTTP `tls`/`scheme`;
  `get_bridge_status` con transporte efectivo (http/https), `tls`,
  `tls_cafile` y `current_command`.
- **Guía de publicación en Extension Warehouse**
  (`docs/EXTENSION_WAREHOUSE.md`): paso a paso para publicar y conseguir el
  `.rbz` firmado por Trimble (requiere cuenta de desarrollador y revisión).

### Corregido

- **Interbloqueo latente en «Probar conexión (ping)»**: el ping del menú
  esperaba la respuesta de forma síncrona en el hilo principal, pero el
  despacho de comandos corre en ese mismo hilo → SketchUp se congelaba para
  siempre. Ahora el ping corre en un hilo aparte y el resultado se muestra
  con un timer de un solo disparo (y queda registrado en el log del panel).
- **Serial del certificado TLS único** (milisegundos + aleatorio): dos
  generaciones en el mismo segundo ya no producen el mismo certificado.

## [1.4.0] — 2026-12-25

El resto del roadmap de mediano plazo: progreso MCP + heartbeat, LAN con
HTTP y token, multi-modelo y motor booleano más limpio y rápido. Cambios
100 % aditivos: todo lo de v1.3.0 sigue funcionando igual.

### Añadido

- **Notificaciones de progreso MCP**: `run_batch` emite
  `notifications/progress` (con `progressToken` del cliente) y mensajes de
  logging por cada paso ejecutado. El protocolo del plugin añade líneas
  `{"progress": {...}}` (sin id) antes de la respuesta cuando la petición
  pide `"progress": true`; funcionan igual por TCP y por HTTP. Los clientes
  sin soporte de progreso no se ven afectados.
- **Heartbeat del bridge**: ping automático cada 15 s (configurable con
  `SKETCHUP_MCP_HEARTBEAT`; `0` lo desactiva) que detecta caídas de
  SketchUp entre comandos, cierra el socket muerto y fuerza la
  reconexión en la siguiente llamada. Nunca bloquea llamadas en curso
  (try-lock) y expone contadores en la nueva herramienta.
- **Transporte HTTP con token (LAN)**: servidor HTTP dentro del plugin
  (`http_server.rb`, sin dependencias, HTTP/1.1 con keep-alive y respuestas
  chunked ndjson) para controlar SketchUp desde otra máquina de la red:
  `GET /health` (vida, sin token) y `POST /command` con
  `Authorization: Bearer <token>` (o `X-SketchUp-Token`). El token se
  configura desde el menú (*Servidor HTTP (LAN) → Configurar token...*)
  y se compara por digest SHA-256; **el servidor no arranca sin token**.
  El bridge Python lo usa con `--sketchup-transport http
  --sketchup-host <ip> --sketchup-token <t>` o las variables
  `SKETCHUP_MCP_TRANSPORT/HOST/TOKEN`. Los comandos siguen ejecutándose
  en el hilo principal de SketchUp (misma cola que el TCP).
- **Multi-modelo**: `list_models` (documentos abiertos con título/ruta/
  activo/modificado), `activate_model` (best-effort: la Ruby API no
  garantiza el cambio de documento activo; cascade `activate!` /
  `active_model=` y, si no existe, respuesta con las alternativas) y
  `close_model` (rechaza cerrar con cambios sin guardar salvo `force`,
  nunca muestra diálogos que bloquearían el hilo principal).
- **Diagnóstico**: `get_server_status` (estado TCP + HTTP + versiones del
  plugin) y `get_bridge_status` (transporte, último latido, caídas
  detectadas, peticiones enviadas) para que la IA depure la conexión sola.
- **Motor booleano — fusión coplanaria**: nueva fase tras la decisión que
  re-fusiona las caras coplanarias del resultado conectadas por aristas
  (unión-find sobre aristas canceladas, encadenado de fronteras,
  clasificación de bucles por área con signo y reparto de agujeros por
  contención). Una resta con herramienta circular deja la tapa en UNA
  cara con agujero en vez de decenas de gajos; red de seguridad que
  revierte la fusión si cambia el volumen o rompe el manifold (se reporta
  `faces_merged` y `merge_reverted`; `merge_faces: false` la desactiva).
- **Motor booleano — caras curvas densas**: aceleración por cajas
  envolventes: descarte de pares de caras sin solape en la fase de
  cortes, descarte por caja global del sólido en la clasificación y
  índice por X en `uniform_fragments!`. Un cilindro de 96 segmentos
  atravesando una placa pasa de ~165 s a ~4 s (21×) con idéntico
  resultado. Las líneas de corte quedan acotadas al segmento de solape
  real entre caras (antes cortaban la línea infinita).
- **Recetas Ruby documentadas** (`docs/RECETAS_RUBY.md`): verificar y
  reparar sólidos, localizar aristas abiertas, fusionar caras coplanarias
  de geometría importada, reducir densidad de curvas, casos degenerados
  (sólidos que solo se tocan), voltear normales y diagnosticar los
  servidores del plugin.

### Corregido

- **Volumen de caras con agujero** (latente en v1.3.0, destapado por la
  fusión): `shell_volume` restaba el abanico del agujero cuando la
  convención del motor (agujeros orientados al revés que el contorno)
  exige sumarlo algebraicamente. Además `prepare_faces` ahora se ejecuta
  antes de `normalize_orientation!` (que recalcula los datos derivados
  al voltear), de modo que la orientación se decide con la convención ya
  aplicada. Ninguna herramienta de v1.3.0 generaba caras con agujero, por
  lo que no afectaba a resultados anteriores.

### Cambiado

- Versiones sincronizadas a 1.4.0 (plugin, servidor Python,
  `build_rbz.sh`, `pyproject.toml`); 82 → 86 comandos Ruby y 83 → 88
  herramientas MCP.
- El servidor TCP del plugin comparte ahora la cola de comandos con el
  servidor HTTP (refactor de `Request` con sinks); el protocolo TCP
  existente no cambia (líneas JSON idénticas).

### Tests

- 166 → 194 tests Python (+28): E2E de progreso por TCP y HTTP, transporte
  HTTP completo (health, 401/404, token erróneo, chunked ndjson,
  errores), multi-modelo (listar/activar/cerrar con protección de cambios),
  heartbeat (latidos frescos, desactivación), fusión coplanaria por el
  protocolo (activada, desactivada, conservación de volumen, caso sin
  fusión necesaria) y ciclo MCP stdio con `progressToken` real (notificaciones
  `notifications/progress` con step/total).
- 25 → 35 tests del motor en Ruby puro (`test_solid_ops_v14.rb`): fusión
  directa y a través de booleanas, convención de volumen con agujeros,
  pliegues que no deben fusionarse, cilindros densos de 48 y 96 lados con
  volúmenes analíticos, unión de cilindros cruzados y unit test del
  descarte por caja en rayos.

## [1.3.0] — 2026-12-25

El roadmap de mediano plazo (booleanas, plantillas paramétricas y $ref).
Cambios 100 % aditivos: todo lo de v1.2.0 sigue funcionando igual.

### Añadido

- **Operaciones booleanas** (78 -> 83 herramientas; 79 -> 82 comandos Ruby):
  `boolean_union`, `boolean_subtract` e `boolean_intersect` entre sólidos.
  La Ruby API de SketchUp no expone los Solid Tools, así que v1.3.0 incluye
  un motor CSG completo en Ruby puro (`solid_ops.rb`, ~900 líneas, enfoque
  tipo Eneroth Solid Operations): extrae las caras de cada grupo (con su
  transformación al mundo, agujeros incluidos), las trocea por las líneas de
  intersección de los planos, clasifica cada fragmento por paridad de rayos
  (voto entre 9 direcciones) y reconstruye el resultado como grupo nuevo.
  Soporta caras coplanares (misma y opuesta normal, con desduplicación de
  caras coincidentes), sólidos que solo se tocan, herramientas rotadas
  (p. ej. 45°), cavidades con paredes volteadas y volúmenes reportados
  en in3/m3/ft3. Los originales se borran como los Solid Tools nativos
  (`keep_originals` para conservarlos); todo en un solo paso deshacible.
  Validación clara de entradas: exige grupos/componentes cerrados (manifold)
  y explica qué hacer si no lo son.
- **Plantillas paramétricas**: `build_from_template` construye piezas
  completas con una llamada (un solo Ctrl+Z): `casa` (muros por planta con
  puerta y ventanas restadas booleanamente, cubierta plana o a dos aguas),
  `edificio` (masas con bandas de losa), `mesa`, `silla`, `escalera`,
  `valla` (con `array_copy`), `estanteria` y `marco` (resta booleana con
  $ref). `list_templates` devuelve el catálogo con parámetros, defaults y
  rangos en metros para que cualquier modelo IA se autodescubra y
  autocorrija (los errores listan las opciones válidas). Medidas en
  `m/cm/mm/ft/in` via `unit` y `position` para colocar el resultado.
- **Placeholders `$ref` en `run_batch`**: los argumentos de cada paso pueden
  referenciar el resultado de un paso anterior con `{"$ref": N}` (índice
  0-based), que se sustituye por la entidad devuelta (funciona con caras,
  aristas, grupos y componentes, anidado en arrays u objetos). Esto elimina
  la limitacion documentada de v1.2.0 y es la base de las plantillas:
  crear grupo -> caja dentro -> restar hueco sin conocer entityIDs de
  antemano.
- `find_entity` resuelve ahora tambien referencias `{type: "face"|"edge"|
  "text"|"dimension"|"section_plane"|"image"}` por entityID en cualquier
  nivel de anidamiento (antes solo grupos/componentes/definiciones).

### Tests

- 25 tests unitarios nuevos del motor CSG en Ruby puro
  (`tests/test_solid_ops.rb`, ejecutables sin SketchUp ni mock): volúmenes analíticos
  exactos (solapes, disjuntas, tocadas, rotadas a 45°, coplanares misma y
  opuesta normal, cavidades, restas encadenadas, orientación invertida) y
  rutas de error. La suite Python pasa de 119 a 166: E2E de booleanas por el
  protocolo completo, $ref (encadenado, en arrays, forward-ref, ref no
  entidad), ciclo MCP de las 5 herramientas nuevas y 21 tests unitarios de
  plantillas (validación, unidades, expansión golden). CI en verde.

## [1.2.0] — 2026-12-25

Todo el roadmap de corto plazo (7 puntos). Cambios 100 % aditivos: las 62
herramientas de v1.1.0 siguen funcionando igual y cubiertas por sus tests.

### Corregido

- **UTF-8 en el protocolo**: los nombres no-ASCII (acentos, ñ) llegaban del
  socket como strings `BINARY` y `String#==` devolvía false aunque los bytes
  coincidieran, de modo que fallaba cualquier búsqueda por nombre
  («No se encontró la capa "Mobiliario"»…) y la interpolación en mensajes de
  error lanzaba `Encoding::CompatibilityError`. `JsonMin.parse` fuerza ahora
  UTF-8 al parsear (JSON es UTF-8 por especificación). Bug latente desde
  v1.0.0 que destaparon los estilos con nombres acentuados; cubierto por test
  de regresión E2E por MCP.
- `build_rbz.sh` fallaba con el destino `dist/` (ruta relativa inválida tras
  hacer `cd` a `plugin/`): ahora usa la ruta absoluta. Además, si `zip` no
  está disponible (Git Bash de Windows), empaqueta con Python.

### Añadido

- **Matrices de copias**: `array_copy` (lineal: columnas, vallas, escaleras)
  y `array_copy_radial` (radial: pilares alrededor de una mesa, dientes de
  engranaje) — N copias en un solo paso deshacible. Las copias de grupos se
  insertan como instancias de componente con la misma geometría (única vía
  de copia que ofrece la Ruby API).
- **Selección avanzada**: `select_by_type`, `select_by_layer` y
  `select_by_bounds` (caja 3D, modo contenido o intersección) para
  operaciones masivas; incluyen entidades anidadas y modo `add` para
  acumular sobre la selección actual.
- **Cotas y anotaciones**: `add_dimension` (cotas lineales entre dos puntos
  con offset opcional) y `draw_text` ahora acepta `color`, `font`, `bold` e
  `italic` (los setters no implementados en versiones antiguas de SketchUp
  se ignoran con elegancia).
- **Planos de sección**: `add_section_plane` (cortes y alzados para
  documentación).
- **Estilos y presentación**: `list_styles` / `set_style` (estilos visuales
  del modelo), `get_shadow_info` / `set_shadows` (hora, fecha, norte y
  proyección de sombras solares) y `get_rendering_options` /
  `set_rendering_options` (por pares clave/valor; las claves inválidas se
  reportan en `failed` sin romper las demás).
- **Biblioteca de componentes**: `save_component` (guarda una definición
  como `.skp`, por defecto en la carpeta Components del usuario),
  `load_component` (carga e inserta) y `list_component_library` (lista los
  `.skp` disponibles, con subcarpetas).
- **Paginación de `list_entities`**: cursor `after` + `next_cursor` para
  recorrer modelos grandes por páginas sin cortar respuestas; los errores
  de cursor explican qué hacer.
- Nuevos tipos de entidad reconocidos en `list_entities`/`get_entity_info`:
  `text`, `dimension` y `section_plane`.
- Email de contacto del desarrollador actualizado
  (`reidelalcantarac@gmail.com`) en el README y la constante
  `DEVELOPER_EMAIL` del plugin (diálogo «Acerca de» y metadatos).

### Cambiado

- Versiones sincronizadas a 1.2.0 (plugin, servidor Python, `build_rbz.sh`,
  `pyproject.toml`); 63 → 79 comandos Ruby y 62 → 78 herramientas MCP.

### Tests

- 61 → 119 tests (+58): matrices de copias (lineal/radial, validaciones,
  transformaciones compuestas), selección avanzada (tipo/capa/caja,
  modo add, hints de error), cotas y secciones, estilo de texto,
  estilos/sombras/render (round-trips y validaciones), biblioteca de
  componentes (guardar/cargar/listar), paginación completa e inválida,
  ciclo MCP stdio de las 16 herramientas nuevas y regresión UTF-8.
- Mock de SketchUp: `Vector3d#length`, composición de transformaciones
  (`Transformation#*`), `BoundingBox#add/empty?`, bounds reales de caras y
  aristas, `MockGroup#definition`, `MockDimension`/`MockSectionPlane`,
  `MockStyles`/`MockShadowInfo`/`MockRenderingOptions`,
  `ComponentDefinition#save_as`, `Definitions#add/load_from_file`,
  `Sketchup.find_support_file` y alias `Sketchup::Text/Dimension/SectionPlane`.

## [1.1.0] — 2026-12-25

### Corregido

- `get_camera`: `NoMethodError` en SketchUp real (`cam.z` no existe; era
  `cam.eye.z`). La herramienta estaba rota desde v1.0.0 — ningún test la
  cubría; ahora sí.
- `redo` devolvía `{undone: true}` (error de copy-paste) → `{redone: true}`.
- `new_model` era un no-op que respondía `created: true` sin crear nada;
  ahora hace `model.close(true)` y deja un modelo nuevo sin título,
  informando `had_unsaved_changes` como `open_model`.
- `undo`/`redo` usan `send_action('editUndo'/'editRedo')` — acciones por
  nombre documentadas y multiplataforma (antes: IDs de menú de Windows).

### Añadido

- Herramientas: `follow_me`, `set_entity_visibility`, `set_entity_name`,
  `get_versions` y `run_batch` (batch atómico: varios comandos en una sola
  operación deshacible; si uno falla, se revierten todos).
- `get_view_screenshot(include_image=True)`: imagen PNG en base64 opcional
  (se omite si pesa > 8 MB).
- Errores con sugerencias: "No se encontró la capa X (capas disponibles: …)"
  en capas, materiales, escenas y definiciones — los modelos ligeros
  (DeepSeek flash y similares) se autocorrigen en el siguiente intento.
- Recursos MCP (`sketchup://context`, `sketchup://versions`) y prompts MCP
  (`inspeccionar_modelo`, `modelar_habitacion`).
- «Acerca de» del plugin con la información del desarrollador; metadatos de
  la extensión (creator/copyright) actualizados en el Extension Manager.
- CI de GitHub Actions (61 tests) y +26 tests nuevos: fixes de v1.0.x,
  comandos nuevos, screenshot base64, recursos y prompts.
- Mock de SketchUp: `require 'tmpdir'`, `MockGroup#transformation`,
  `Transformation#xscale/yscale/zscale`, `MockComponentInstance#name=` y
  `MockModel#close` (huecos del mock que dejaban rutas sin cubrir).

### Cambiado

- Versiones sincronizadas a 1.1.0 (plugin, servidor Python, `build_rbz.sh`,
  `pyproject.toml`).
- `build_rbz.sh` escribe por defecto en `dist/` (antes apuntaba a una ruta
  local de desarrollo).

## [1.0.1] — 2026-12-24

### Corregido

- NoMethodError `loaded?` al instalar en SketchUp Pro 2024 (issue #1):
  `loaded?/mark_loaded!` se definen ahora ANTES de
  `Sketchup.register_extension` (que carga `main.rb` de forma síncrona).
- Re-evaluación del punto de entrada idempotente (no duplica arranques).

## [1.0.0] — 2026-12-23

- Versión inicial: plugin Ruby (servidor TCP + 58 comandos), servidor MCP
  Python/FastMCP (57 herramientas), bridge TCP con reconexión, 32 tests,
  configs de clientes (Claude Desktop, opencode, genérico), docs y MIT.
