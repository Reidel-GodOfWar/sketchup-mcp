# Catálogo de herramientas MCP

101 herramientas expuestas al cliente IA. Todas las medidas aceptan `unit`
(`in`, `ft`, `mm`, `cm`, `m`; por defecto pulgadas). Los `entity_id` son el
entityID numérico de SketchUp o una referencia `{type, id, parent}`. Los
puntos son `[x, y, z]` o `{x, y, z}`.

## Contexto y consulta

| Herramienta | Descripción |
| --- | --- |
| `ping` | Comprueba la conexión y mide la latencia |
| `get_context` | Nombre, ruta, unidades, capas, recuentos del modelo |
| `get_model_stats` | Entidades por tipo (nivel superior y anidadas) |
| `list_entities(parent?, limit?, after?)` | Lista entidades (paginada: pasa `next_cursor` como `after`) |
| `get_entity_info(entity_id)` | Detalles: bounds, vértices, área, transformación... |

## Dibujo 2D

| Herramienta | Descripción |
| --- | --- |
| `draw_edge(start, end)` | Línea entre dos puntos |
| `draw_face(points)` | Cara a partir de >= 3 puntos coplanarios |
| `draw_rectangle(origin, width, height, plane)` | Rectángulo en plano XY/XZ/YZ |
| `draw_circle(center, radius, segments?, normal?)` | Círculo con cara |
| `draw_arc(center, radius, start_angle, end_angle, ...)` | Arco (radianes) |
| `draw_polygon(center, radius, sides, normal?)` | Polígono regular |
| `draw_text(point, text, height?, color?, font?, bold?, italic?)` | Etiqueta de texto 3D con estilo |

## Sólidos primitivos

| Herramienta | Descripción |
| --- | --- |
| `add_box(origin, width, depth, height)` | Caja por extrusión de la base |
| `add_cylinder(center, radius, height, segments?)` | Cilindro vertical |
| `add_sphere(center, radius, segments?)` | Esfera (componente, followme) |
| `add_cone(center, radius, height, segments?)` | Cono (componente, followme) |

## Edición de geometría

| Herramienta | Descripción |
| --- | --- |
| `push_pull(entity_id, distance)` | Extrusión clásica de una cara |
| `extrude_face(entity_id, distance, reverse?)` | Extrusión con reorientación previa |
| `offset_face(entity_id, distance)` | Desfase del contorno de una cara |
| `move_entity(entity_id, vector)` | Traslación |
| `rotate_entity(entity_id, axis, angle, origin?)` | Rotación (radianes) |
| `scale_entity(entity_id, scale? / x,y,z, origin?)` | Escala uniforme o por eje |
| `mirror_entity(entity_id, axis, origin?)` | Reflejo respecto a plano x/y/z |
| `delete_entity(entity_id)` | Borrar una entidad |
| `erase_entities(entity_ids)` | Borrar varias |

## Grupos y componentes

| Herramienta | Descripción |
| --- | --- |
| `add_group(entity_ids?, name?, parent?)` | Agrupar (o grupo vacío) |
| `add_component(definition, position?, parent?)` | Insertar instancia existente |
| `create_component_definition(name, entity_ids?)` | Definición reutilizable |
| `list_component_definitions()` | Definiciones con recuentos |

## Capas

| Herramienta | Descripción |
| --- | --- |
| `list_layers()` | Capas y capa activa |
| `add_layer(name, hidden?)` | Crear capa |
| `set_active_layer(name)` | Cambiar capa activa |
| `set_layer_visibility(name, visible)` | Mostrar/ocultar capa |
| `set_entity_layer(entity_id, layer)` | Mover entidad de capa |
| `delete_layer(name)` | Eliminar capa |

## Materiales

| Herramienta | Descripción |
| --- | --- |
| `list_materials()` | Materiales del modelo |
| `create_material(name, color?, texture?)` | Crear material |
| `set_material(entity_id, material?)` | Aplicar/quitar material |

## Selección

| Herramienta | Descripción |
| --- | --- |
| `get_selection()` | Entidades seleccionadas |
| `select_entities(entity_ids)` | Seleccionar (reemplaza) |
| `clear_selection()` | Limpiar selección |
| `select_by_type(type, add?)` | Selecciona todas las de un tipo (incluidas anidadas) |
| `select_by_layer(layer, add?)` | Selecciona todas las de una capa |
| `select_by_bounds(min, max, partial?, add?)` | Selecciona las de una caja 3D (contenidas o que intersectan) |

## Cámara y vista

| Herramienta | Descripción |
| --- | --- |
| `get_camera()` | eye/target/up/fov actuales |
| `set_camera(eye, target, up?, fov?, perspective?)` | Colocar cámara |
| `zoom_extents()` | Encuadrar todo el modelo |
| `get_view_screenshot(width?, height?)` | Captura PNG de la vista (devuelve ruta) |

## Escenas (pages)

| Herramienta | Descripción |
| --- | --- |
| `list_scenes()` | Escenas y activa |
| `add_scene(name)` | Crear escena con el estado actual |
| `update_scene(name)` | Activar una escena |

## Archivos

| Herramienta | Descripción |
| --- | --- |
| `new_model(template?, discard_changes?)` | Modelo nuevo (protege cambios sin guardar; `discard_changes=true` los descarta de forma explícita) |
| `open_model(path, discard_changes?)` | Abrir .skp (protege cambios sin guardar del modelo actual; `discard_changes=true` los descarta) |
| `save_model()` | Guardar en la ruta actual (sin ruta: error accionable que pide `save_model_as`; nunca abre diálogos) |
| `save_model_as(path)` | Guardar como |
| `export_model(path)` | Exportar (.dae, .dwg, .dxf, .ifc, .obj, .stl, .wrl, .x3d, .fbx, .3ds...) |
| `import_file(path)` | Importar (.skp, .dwg, .obj, .stl, imágenes...) |

## Historial y avanzadas

| Herramienta | Descripción |
| --- | --- |
| `undo()` / `redo()` | Deshacer / rehacer |
| `execute_ruby(code)` | Ejecutar Ruby arbitrario (acceso total a la API) |

## Novedades v1.1.0

| Herramienta | Descripción |
| --- | --- |
| `follow_me(entity_id, path)` | Barre una cara a lo largo de un camino de aristas (tuberías, molduras, barandillas) |
| `set_entity_visibility(entity_id, visible)` | Muestra/oculta una entidad sin borrarla |
| `set_entity_name(entity_id, name)` | Renombra grupos/componentes (Outliner ordenado) |
| `get_versions()` | Versiones de plugin, SketchUp y Ruby (diagnóstico) |
| `run_batch(commands)` | Varios comandos en una sola llamada atómica (un solo Ctrl+Z) |

Notas:

- `get_view_screenshot` acepta `include_image=True` para devolver la imagen
  en base64 (se omite si pesa > 8 MB).
- `run_batch` usa los **nombres del protocolo del plugin** (`add_box`,
  `draw_edge`, `move_entity`, ...), no los de las herramientas MCP; desde
  v1.3.0 los argumentos pueden usar `{"$ref": N}` para reutilizar la
  entidad devuelta por el paso N (0-based) del mismo lote.
- Los errores de capas/materiales/escenas/definiciones incluyen ahora la
  lista de opciones disponibles, para que el modelo se autocorrija en el
  siguiente intento.
- Recursos MCP: `sketchup://context` y `sketchup://versions`.
  Prompts MCP: `inspeccionar_modelo` y `modelar_habitacion`.

## Novedades v1.2.0

### Matrices de copias

| Herramienta | Descripción |
| --- | --- |
| `array_copy(entity_id, vector, count, unit?)` | Copias en línea recta: columnas, vallas, escaleras |
| `array_copy_radial(entity_id, count, axis?, center?, total_angle?, unit?)` | Copias girando alrededor de un eje: pilares, dientes de engranaje |

Notas: solo grupos y componentes (la Ruby API no permite copiar geometría
suelta); las copias de grupos se insertan como instancias de componente con
la misma geometría; `count` es el número de copias sin contar el original
(máx. 1000); en el radial, `total_angle` en grados (360 = círculo completo).

### Selección avanzada

| Herramienta | Descripción |
| --- | --- |
| `select_by_type(type, add?)` | Todas las entidades de un tipo: group, component_instance, face, edge, text, image, dimension, section_plane |
| `select_by_layer(layer, add?)` | Todas las entidades de una capa (incluidas anidadas) |
| `select_by_bounds(min, max, partial?, add?)` | Entidades dentro de una caja 3D; `partial=False` exige contención completa |

Con `add=True` se acumula sobre la selección actual en vez de reemplazarla.

### Cotas, secciones y anotaciones

| Herramienta | Descripción |
| --- | --- |
| `add_dimension(start, end, offset?, unit?)` | Cota lineal entre dos puntos (offset por defecto 12 in hacia arriba) |
| `add_section_plane(point, normal?, unit?)` | Plano de sección para cortes y alzados (normal por defecto Z) |

`draw_text` gana `color` (`#RRGGBB` / nombre CSS / `[r,g,b]`), `font`,
`bold` e `italic`.

### Estilos, sombras y renderizado

| Herramienta | Descripción |
| --- | --- |
| `list_styles()` | Estilos visuales del modelo y el activo |
| `set_style(name)` | Aplica un estilo |
| `get_shadow_info()` | Ajustes de sombras actuales |
| `set_shadows(time?, date?, time_seconds?, enabled?, display_on_faces?, display_on_ground?, north_angle?)` | Configura sombras solares (`time` = 'HH:MM', `date` = 'YYYY-MM-DD') |
| `get_rendering_options()` | Opciones de renderizado actuales |
| `set_rendering_options(options)` | Cambia opciones por pares clave/valor; las claves inválidas se reportan en `failed` |

### Biblioteca de componentes

| Herramienta | Descripción |
| --- | --- |
| `save_component(definition, path?)` | Guarda una definición como `.skp` (por defecto en la carpeta Components del usuario) |
| `load_component(path, position?, unit?)` | Carga un `.skp` y opcionalmente lo inserta |
| `list_component_library(directory?)` | Lista los `.skp` de la biblioteca (con subcarpetas) |

### Paginación de `list_entities`

`list_entities` acepta `after` (el `next_cursor` de la página anterior) y
devuelve `next_cursor` mientras queden entidades — imprescindible en
modelos grandes. Los tipos `text`, `dimension` y `section_plane` ahora se
listan correctamente.

## Novedades v1.3.0

### Operaciones booleanas (motor CSG propio)

| Herramienta | Descripción |
| --- | --- |
| `boolean_union(entity_a, entity_b, keep_originals?, result_name?, merge_faces?, strict_validation?)` | Une dos sólidos (como los Solid Tools). v1.5.1: valida el resultado antes de borrar los originales |
| `boolean_subtract(target, tool, keep_originals?, result_name?, merge_faces?, strict_validation?)` | Resta `tool` de `target`: huecos, ventanas, cavidades. v1.5.1: validación antes de borrar originales |
| `boolean_intersect(entity_a, entity_b, keep_originals?, result_name?, merge_faces?, strict_validation?)` | Solo la parte común a ambos sólidos (disjuntos: resultado vacío y originales intactos) |

Ambos sólidos deben ser grupos/componentes cerrados (manifold). El
resultado es un grupo nuevo; por defecto los originales se borran (como
los Solid Tools nativos). El volumen se reporta en in³/m³/ft³ junto con
`manifold` y avisos que permiten a la IA autocorregirse.

### Plantillas paramétricas

| Herramienta | Descripción |
| --- | --- |
| `build_from_template(template, params?, unit?, position?)` | Construye una pieza completa en un solo paso deshacible: `casa`, `edificio`, `mesa`, `silla`, `escalera`, `valla`, `estanteria`, `marco` |
| `list_templates()` | Catálogo con parámetros, defaults y rangos (autodescubrible por la IA) |

### Placeholders `$ref` en `run_batch`

Los argumentos de cada paso pueden usar `{"$ref": N}` (índice 0-based) para
referenciar la entidad devuelta por el paso N: crear grupo → caja dentro →
restar hueco sin conocer entityIDs de antemano.

## Novedades v1.4.0

### Multi-modelo y diagnóstico

| Herramienta | Descripción |
| --- | --- |
| `list_models()` | Documentos abiertos: título, ruta, activo, cambios sin guardar |
| `activate_model(index?, title?, path?)` | Cambia el modelo activo (best-effort según versión; la respuesta guía si no es posible) |
| `close_model(index?, title?, force?)` | Cierra un documento; rechaza si hay cambios sin guardar salvo `force` |
| `get_server_status()` | Estado de los servidores TCP y HTTP del plugin + versiones |
| `get_bridge_status()` | Conexión desde el lado del servidor MCP: transporte, último latido, caídas, peticiones |

### Progreso y conexión

- `run_batch` emite **notificaciones de progreso MCP** por paso cuando el
  cliente envía `progressToken`; también mensajes de logging. En clientes
  sin soporte no cambia nada.
- El bridge mantiene un **heartbeat** (ping cada 15 s por defecto;
  `SKETCHUP_MCP_HEARTBEAT=0` lo desactiva) que detecta caídas de SketchUp
  y reconecta solo.
- **Transporte HTTP con token (LAN)**: `--sketchup-transport http
  --sketchup-host <ip> --sketchup-token <t>` (o `SKETCHUP_MCP_TRANSPORT/HOST/TOKEN`)
  para controlar SketchUp desde otra máquina. Ver README §«Control desde
  otra máquina (LAN)».

### Motor booleano más limpio y rápido

- **Fusión coplanaria** (por defecto, `merge_faces: false` la desactiva):
  las caras troceadas por los cortes se re-fusionan — una resta con
  herramienta circular deja la tapa en UNA cara con agujero. El resultado
  reporta `faces_merged` y `merge_reverted`.
- **Caras curvas densas**: aceleración por cajas envolventes (cortes,
  clasificación y uniformización) — cilindros de 96+ segmentos ~21× más
  rápidos.
- Recetas `execute_ruby` para casos degenerados en
  [RECETAS_RUBY.md](RECETAS_RUBY.md).

## Novedades v1.5.0

### Panel de estado (dentro de SketchUp)

| Herramienta | Descripción |
| --- | --- |
| `show_status_panel(open?)` | Abre (o cierra con `open: false`) la ventana de estado en vivo: servidores TCP/LAN, comando en curso con botón Cancelar, botones de control, ping y log de los últimos eventos |

También desde el menú: *Extensiones → SketchUp MCP → Panel de estado*.

### Cancelación de operaciones largas

| Herramienta | Descripción |
| --- | --- |
| `cancel_operation()` | Pide abortar el comando en curso (batch o booleana). El plugin la comprueba entre pasos y en el motor booleano, revierte TODO el modelo con `abort_operation` y la operación original responde con un error de cancelación. No bloquea: se puede llamar mientras la operación espera |

Protocolo (para clientes sin MCP): línea `{"cancel": <id>}` por TCP o
`POST /cancel {"id": <id>}` por HTTP (con token).

### HTTPS/TLS para la LAN

- En el plugin: *Servidor HTTP (LAN) → Activar HTTPS (certificado propio)*
  (genera certificado autofirmado RSA-2048 válido 10 años).
- En el servidor MCP: `--sketchup-tls` (o `SKETCHUP_MCP_TLS=1`);
  `--sketchup-cafile <cert.crt>` para verificación estricta.

### Diagnóstico ampliado

`get_server_status` añade `queue`, `uptime` y `current_command` en TCP, y
`tls`/`scheme` en HTTP; `get_bridge_status` añade el transporte efectivo,
`tls`, `tls_cafile` y `current_command`.

## Ejemplos de invocación (lo que ve la IA)

```json
{"name": "add_box", "arguments": {
  "origin": [0, 0, 0], "width": 5, "depth": 5, "height": 3, "unit": "m"
}}
→ {"type": "face", "id": 1042}

{"name": "push_pull", "arguments": {"entity_id": 1042, "distance": 1.5, "unit": "m"}}
→ {"type": "face", "id": 1042}

{"name": "get_entity_info", "arguments": {"entity_id": 1042}}
→ {"type": "face", "bounds": {"min": [0,0,0], "max": [196.9, 196.9, 118.1]}, ...}
```

Nota: los `bounds` y medidas devueltos por SketchUp siempre están en
**pulgadas** (unidad interna); la IA debe convertirlas de vuelta si el
usuario trabaja en metros (`× 25.4 / 1000`).

## v1.5.1 — Integridad y correcciones críticas

Contratos con cambios ADITIVOS (campos nuevos, sin renombrar nada):

- `new_model` / `open_model`: nuevo parámetro `discard_changes` (bool, por
  defecto `false`). Sobre un documento con cambios sin guardar, fallan con
  error accionable; con `discard_changes=true` confirman el descarte. La
  detección cubre también modelos sin ruta guardada.
- `save_model`: sin ruta guardada devuelve error accionable (nunca abre
  diálogos desde el servidor).
- `boolean_*`: nuevo parámetro `strict_validation` (bool, por defecto
  `true`) y campos de respuesta `validated`, `validation_errors` y
  `originals_preserved`. Con la validación activada, un resultado no
  manifold o degenerado revierte la operación completa y conserva los
  operandos.
- Servidor HTTP: límites de clientes/lectura/cabeceras, rechazo de
  `Transfer-Encoding` y validación de `Host` (403 si es un host ajeno;
  configurable con la preferencia `http_validate_host=false`).
  `get_server_status` expone los límites en `http.limits`.

## v1.6.0 — Security Foundation

**El protocolo TCP exige autenticación** (handshake desafío-respuesta
HMAC-SHA256 + MAC por mensaje con secuencia monotónica): el bridge
Python la negocia solo con `SKETCHUP_MCP_CLIENT_ID` y
`SKETCHUP_MCP_SECRET`. El resto de contratos NO cambia; los cambios son
aditivos:

- TODAS las respuestas de error por autorización son
  `{ok: false, denied: true, error: "Permiso 'X' requerido para ..."}`:
  el mensaje incluye el permiso, el comando, el cliente y su perfil.
- `batch`: cada paso se autoriza individualmente; una denegación dentro
  del lote aborta TODO el batch (atómico) con
  `batch[i] (comando): <motivo>` en el error.
- `save_model_as`, `export_model`, `save_component`: aceptan
  `"overwrite": true` para autorizar la sobrescritura explícita de un
  archivo EXISTENTE (además del permiso `files.overwrite` del cliente);
  sin él, el error explica cómo repetir la llamada. Las rutas deben
  estar dentro de las raíces permitidas
  (preferencias `file_roots_read` / `file_roots_export`).
- `execute_ruby`: deshabilitado por defecto; requiere además la
  activación local del usuario (menú Seguridad y clientes). El error
  explica el paso a paso.
- `get_server_status`: nuevos campos `tcp.auth_mode`, `tcp.sessions`,
  `tcp.security_clients`, `http_client_id`, `ruby_execute_enabled`,
  `audit_ok` y `audit_path`.
- `cancel_operation` y `POST /cancel` funcionan igual (la cancelación
  viaja firmada por dentro).

### Herramientas nuevas (permiso `security.manage` — perfil admin)

- **`get_audit_log(limit, event?, since?)`** — eventos del registro de
  auditoría con la cadena de hashes verificada en cada lectura
  (`chain_valid`, `first_bad_index`). Filtros por tipo de evento
  (`auth.ok`, `auth.rejected`, `auth.legacy`, `cmd.ok`, `cmd.denied`,
  `cmd.cancelled`, `sec.config`, `client.created/revoked/regenerated`,
  `ruby.executed`, `ruby.denied`, `file.denied`, `sec.error`) y por
  marca de tiempo ISO-8601.
- **`export_audit_log(path, overwrite?)`** — vuelca el registro completo
  (cronológico, con `chain_valid`) a un JSON dentro de las raíces de
  exportación; respeta la política de sobrescritura.

> La denegación de `execute_ruby`, los 403 del HTTP sin cliente vinculado
> y el paso a paso de migración están en `docs/MIGRACION_V160.md`; el
> modelo completo en `docs/SEGURIDAD.md`.

## v1.7.0 — Measurement Engine

Nueve herramientas de medición (101 en total). Todas comparten el
contrato de trazabilidad: cada métrica lleva `measurement_id`,
`entity_ref` (con `persistent_id` e `instance_path`), `value` con su
`unit` (y `value_internal` en pulgadas), `method` de cálculo, `status`
(`measured`/`derived`), `confidence`, `rule_id` y `warnings`.

### Unidades

El parámetro `unit` acepta una base de longitud (`mm`, `cm`, `m`, `in`,
`ft`) o un área/volumen derivado (`m2`, `ft2`, `m3`, `cm3`...): la base
define la familia completa (`unit: "m"` → longitudes en m, áreas en m2,
volúmenes en m3). Por defecto pulgadas (unidad interna de SketchUp). El
cálculo se hace en pulgadas con precisión completa; solo el valor final
se redondea (decimales documentados por unidad).

### Medición (permiso `measurements.read` — todos los perfiles)

- **`measure_entity(entity_id, unit?, include_hidden?)`** — una entidad
  con métricas según su tipo: cara (área neta con agujeros, bruta,
  perímetro), arista (longitud), grupo/componente (volumen certificado
  solo si la cáscara está cerrada, dimensiones bbox, agregados del
  subárbol). Anidamientos y escalas resueltos a coordenadas globales.
- **`measure_selection(unit?)`** — la selección actual, con totales
  aditivos derivados (áreas, perímetros, longitudes y volúmenes;
  nunca dimensiones de bbox).
- **`measure_geometry(parent?, unit?, include_hidden?, type?, layer?,
  material?, classification?, limit, after?, include_vertices?)`** —
  extracción detallada por entidad para diagnóstico, con filtros y
  paginación por cursor (`after`), igual que `list_entities`.
- **`get_model_measurements(unit?, include_hidden?)`** — hoja de
  agregados calculada en Ruby (sin transferir la malla): totales,
  desgloses por material/lado de cara, capa y clasificación,
  desglose por definición de componente (volumen de definición en
  coordenadas locales + total global, sin promedios), curvas, bbox,
  dimensiones y cotas de elevación, sólidos no manifold, conjuntos
  duplicados y advertencias.
- **`validate_measurements(unit?)`** — issues con severidad
  (error/warning/info), entidad y sugerencia: cáscaras no manifold,
  geometría duplicada (advertida, nunca deduplicada en silencio),
  transformaciones degeneradas, aristas de longitud cero, áreas
  negativas y grupos sin clasificar.

> Volumen honesto: un sólido cuya cáscara no está cerrada NO emite
> volumen (ni 0.0); se expresa con `closed_shell: false` +
> `warnings: ["not_manifold"]`. La geometría no manifold jamás se
> presenta como volumen exacto.

### Clasificación y metadatos

- **`classify_entity(entity_id, classification, discipline?, level?,
  zone?, system?, include?, review_state?, source?, entity_ids?)`** —
  escribe el diccionario `skmcp_measure` con clase del catálogo (wall,
  floor, roof, door, window, beam, column, slab, staircase, room,
  furniture, other) y procedencia (`manual`, `rule:<id>`,
  `ai_suggestion`) con fecha (permiso `measurements.manage`;
  modelador/editor/admin — el observador puede medir pero no clasificar;
  audita `measurement.classified`). Acepta lote con `entity_ids`.
- **`set_entity_metadata(entity_id, metadata)`** — escribe claves del
  catálogo de metadatos; rechaza claves o valores no permitidos con
  explicación (audita `measurement.metadata`).
- **`get_entity_metadata(entity_id)`** — clasificación y diccionario
  completo (`measurements.read`).
- **`find_unclassified_entities(limit, after?, include_hidden?,
  suggest?)`** — entidades medibles sin clasificar con sugerencias por
  nombre/definición (`name_heuristic_v1` → 'Muro norte' → `wall`).
  Las sugerencias NUNCA se aplican solas: confírmalas con
  `classify_entity` usando `source: "rule:name_heuristic_v1"`.

> Las entidades con `include=false` se excluyen de los agregados y se
> contabilizan en `excluded_by_flag` con su advertencia.

---

## v1.8.0 — Quantity Takeoff (Cantidades)

Nueve herramientas de cantidades (110 en total). Motor de reglas
DECLARATIVO (ADR-006): las fórmulas son árboles de expresión JSON
(`const`, `param`, `metric`, `qty`, `op` whitelisted: `add, sub, mul,
div, pow, min, max, neg, abs, round, ceil, floor`), jamás `eval` ni
cadenas ejecutables. Álgebra dimensional cerrada (longitud, masa y
moneda: `m2`, `kg/m`, `l/m2`, `eur/m2`...) con ciclos, división por
cero y divisas validados estáticamente.

### Contrato de cada partida

`rule_id`, `name`, `quantity_type` (`geometric_exact` — solo métrica
medida desnuda —, `derived`, `estimated`, `purchase`), `value` + `unit`,
`status`, `formula_text` (legible y reproducible), `params_used` (con
fuente/autor/fecha, §8.1), `entity_refs` (persistent_id de las
entidades de origen, con tope), `basis` (reglas base) y `warnings`.
Reglas inválidas: las partidas con parámetro ausente o sin fuente se
OMITEN con advertencia (nunca 0 en silencio); las estimadas y de compra
llevan siempre su tipo visible (§8.2).

### Catálogo y perfiles

- **`list_qto_profiles()`** — 9 perfiles integrados versionados
  (arquitectura, albañilería, hormigón/estructura, encofrado,
  pavimentos y revestimientos, pintura e impermeabilización,
  carpintería y equipamiento, instalaciones, presupuesto/análisis de
  precios) + los de usuario.
- **`get_qto_profile(profile_id, version?)`** — definición completa
  (reglas, parámetros con procedencia, partidas). Formato de
  exportación/intercambio.
- **`validate_qto_profile(profile)`** — valida sin ejecutar: esquema,
  unidades, ciclos, referencias y tipos de cantidad. Explica cada
  problema.
- **`create_qto_profile(profile)`** — registra/versiona un perfil de
  usuario en la sesión (la MISMA versión no se reescribe: sube semver).
  El usuario personaliza reglas sin editar código.

### Snapshots y comparación de revisiones (§8.7)

- **`capture_measurement_snapshot(unit?, include_hidden?)`** — congela
  la medición completa (agregados de `get_model_measurements` +
  registros de `measure_geometry` con sus metadatos) con hash de
  reproducibilidad. Registrado en la sesión del servidor MCP.
- **`list_measurement_snapshots()`** — snapshots e informes en sesión,
  con hashes y el último contexto QTO ejecutado.
- **`compare_measurement_snapshots(old, new)`** — entidades nuevas,
  eliminadas y modificadas por `persistent_id` (respaldo `entityID`),
  diferencias absolutas y porcentuales, cambios de clasificación y de
  totales; la sección `rule_changes` separa los cambios de REGLAS de
  los GEOMÉTRICOS para no atribuir mal las diferencias.

### Informes y exportación

- **`run_quantity_takeoff(profile_id, snapshot_id?, version?, unit?,
  include_hidden?, param_overrides?)`** — ejecuta un perfil sobre el
  snapshot (o captura uno al vuelo) con partidas trazables, resumen
  por tipo/clasificación/planta/zona (herencia del contenedor
  clasificado más cercano) y hashes de reproducibilidad. Los
  `param_overrides` llevan fuente obligatoria:
  `{nombre: {value, source, author, date, notes}}`.
- **`export_qto_report(format, report_id? | report?, path?,
  overwrite?)`** — CSV (`;` y decimales `.`), JSON canónico o XLSX de 4
  hojas (Resumen/Partidas/Parámetros/Advertencias), bytes
  deterministas. Sin `path` devuelve el contenido inline con SHA-256;
  con `path` lo escribe el PLUGIN dentro de las raíces de exportación
  (política v1.6: anti traversal/symlinks, sobrescritura explícita con
  permiso `files.overwrite`, extensión coherente, límite de 10 MiB) y
  audita `report.write` (comando Ruby `write_report_file`, permiso
  `files.export`).

> Honestidad presupuestaria (§8): el perfil de presupuesto NO incluye
> precios: los costes se omiten hasta que TÚ aportas el precio unitario
> con fuente y fecha de vigencia. El acero solo se cuantifica con
> despiece modelado + peso lineal parametrizado con fuente (§8.4). Las
> cantidades de compra (desperdicio, envases, redondeos) son partidas
> `purchase` separadas de las mediciones.

---

## v1.9.0 — Advanced Modeling & Quality (Arquitectura y Calidad)

Veintitrés herramientas nuevas (133 en total). Dos familias del ROADMAP
Fase 4 (§9): modelado arquitectónico con contratos verificados y
auditoría/reparación del modelo. Documentación del motor booleano
híbrido en [docs/MOTOR_BOOLEANO.md](MOTOR_BOOLEANO.md).

### Arquitectura (§9.1)

Contrato común: unidades explícitas (convierte el servidor a pulgadas),
cada pieza nace en su PROPIO grupo con nombre, metadatos v1.7
(`classification`, `level`, `zone`, `system`, `source: tool:<nombre>`,
`review_state: confirmed`) — la cadena de mediciones y cantidades las
reconoce SIN pasos extra — y resultado VERIFICABLE (manifold, volumen
por teorema de la divergencia y bounding box). Antes de duplicar,
compara con `build_from_template` (casa, edificio, mesa, silla...).

- **`create_wall(origin, length, height, thickness, direction?, name?,
  level?, zone?, system?, unit?)`** — muro sólido clasificado `wall`.
  Ej.: `length=5, height=3, thickness=0.15, unit='m'` → 2,25 m³
  certificados (corpus §11.5).
- **`create_floor(origin, width, depth, thickness, ...)`** — suelo con
  canto (`floor`, volumen real para las partidas de pavimento).
- **`create_slab(origin, width, depth, thickness, ...)`** — losa
  estructural (`slab`: hormigón, no acabado).
- **`create_beam(origin, length, width, height, direction?, ...)`** —
  viga prismática (`beam`).
- **`create_column(origin, width, depth, height, shape?, radius?,
  segments?, ...)`** — columna rectangular o circular (prisma regular
  de N lados, 3..96, volumen analítico).
- **`create_roof(origin, width, depth, roof_type?, thickness?, height?,
  overhang?, ...)`** — cubierta plana (con canto y alero) o a dos
  aguas (prisma; el caballete va paralelo al eje mayor de la huella).
- **`create_staircase(origin, width, total_rise, steps, step_run,
  direction?, ...)`** — escalera maciza como PRISMA de sección
  escalonada (una sola cáscara manifold; las cajas apiladas dejan
  T-junctions). `expected_volume` certificado junto al medido.
- **`create_room(origin, width, depth, height, wall_thickness,
  floor_thickness?, ...)`** — 4 muros con esquinas ACUADAS una sola
  vez (los laterales entre frente y fondo) + suelo opcional; cada pieza
  clasificada y verificada; el contenedor es organizativo
  (`include=false`).
- **`create_grid(origin, cols, rows, col_spacing, row_spacing,
  label_height?, ...)`** — retícula de ejes numerados 1..N y A..Z: un
  DATUM clasificado `other` con `include=false` (sus líneas jamás suman
  a los cómputos).
- **`create_building_level(elevation, height?, name?, unit?)`** — capa
  propia (`N1 (+3.00 m)`) + contenedor con la elevación como
  METADATO: pasa `level=<name>` a las demás herramientas para agrupar
  por planta sin transformaciones dobles.
- **`create_array_pattern(entity_id, pattern?, count?|cols?+rows?,
  col_spacing?, row_spacing?, dz?, name?, unit?)`** — patrón lineal o
  en retícula (≤200 copias) que HEREDA la clasificación v1.7 del
  original en cada copia.
- **`create_opening(entity_id, opening_type, width, height, sill?,
  offset?|centered?, unit?)`** — hueco de puerta/ventana por RESTA
  booleana validada que atraviesa todo el canto: el muro resultante
  HEREDA la clasificación del original, la respuesta certifica la
  resta (`verified`: volumen antes−después == ancho×alto×grosor) y deja
  un marcador plano clasificado `door`/`window` con `include=false`.
  Una puerta exige `sill=0`.

### Calidad (§9.3)

Las auditorías son de SOLO LECTURA: toda respuesta certifica
`model_modified=false`. Los recorridos deduplican por entityID (una
definición compartida por instancias se audita UNA vez).

- **`validate_model(include_hidden?)`** — síntesis integral: solidez,
  aristas de frontera, duplicados, definiciones y materiales sin uso,
  sin clasificar (con sugerencia de la heurística de nombre),
  aristas diminutas. `valid=false` solo con severidad `error`; los
  contenedores `include=false` (datum/marcadores) se reportan como
  `info` — un marcador jamás invalida el modelo.
- **`validate_solids(limit?, include_hidden?)`** — qué contenedores son
  sólidos cerrados (manifold, volumen, aristas de frontera) y cuáles
  no; los organizativos y vacíos se listan aparte. Mismo motor que
  valida las booleanas desde v1.5.1.
- **`find_open_edges(limit?, include_hidden?)`** — fugas de cáscara por
  contexto (aristas usadas por una sola cara), con muestra de
  segmentos; las caras sueltas de bocetos 2D se informan como contexto
  informativo.
- **`find_duplicate_geometry(limit?, include_hidden?)`** — huella,
  volumen y caras idénticas: posible duplicado (NO implica error;
  confirma antes de borrar).
- **`find_unused_components()`** — definiciones sin instancias (pesan
  en el archivo sin aportar geometría).
- **`find_unassigned_materials()`** — materiales no aplicados a ninguna
  entidad.
- **`inspect_model_structure(depth?, limit?, include_hidden?)`** —
  árbol de nodos con capa, clasificación, ocultamiento y profundidad.
- **`analyze_model_complexity(include_hidden?)`** — recuentos por tipo,
  profundidad máxima, aristas diminutas, caras degeneradas y explosión
  de instancias (instancias × entidades internas) con recomendaciones.
- **`preview_operation(operation, entity_ids?)`** — plan de reparación
  SIN ejecutar: alcance (`steps`), `affected_count`, `reversible` y
  `authorization_required`.
- **`repair_model(operations|operation, entity_ids?, authorize?)`** —
  SIN `authorize=true` devuelve el MISMO plan que `preview_operation`
  sin tocar nada. Con autorización ejecuta `purge_unused_definitions`,
  `purge_unused_materials`, `apply_classification_suggestions` (las
  clases se aplican como `proposed`: nunca confirmadas en silencio) y
  `delete_entities`, dentro de una ÚNICA operación deshacible (un
  Ctrl+Z lo revierte todo) y con registro de auditoría `model.repair`.

### Motor booleano híbrido (§9.2)

- **`get_boolean_engine_status()`** — matriz de capacidades VIVA de
  esta instalación (sondeo en tiempo de ejecución), restricciones del
  nativo, invariantes del CSG propio y política híbrida. Disponible
  para todo cliente autenticado.
- `boolean_union` / `boolean_subtract` / `boolean_intersect` ganan el
  parámetro **`engine`** (`auto` | `native` | `csg`, por defecto
  `auto`): nativo si está disponible y ambos operandos son grupos,
  CSG propio en el resto, fallback automático SIEMPRE reportado
  (`engine_used`, `engine_note`, `warnings`). Mismas invariantes en
  ambos caminos; ver [docs/MOTOR_BOOLEANO.md](MOTOR_BOOLEANO.md).

> `find_unclassified_entities` ya existía desde v1.7 (familia
> Mediciones) y es el complemento natural de estas auditorías.

## v1.10.0 — Professional Workflow (Revisiones y comparativas)

Doce herramientas nuevas (145 en total) más el panel de administración.
Familias del ROADMAP Fase 5 (§10). La interoperabilidad con validación
IFC REAL (plan §5) se documenta en
[docs/INTEROPERABILIDAD.md](INTEROPERABILIDAD.md).

### Sistemas constructivos (biblioteca declarativa)

Composiciones de varias piezas en UN solo paso de deshacer (batch
atómico encadenado con `$ref`+`path`, extensión v1.10 del protocolo de
batch: `{"$ref": N, "path": "entity"}` o `{"$ref": N, "path":
"walls.0"}`). Cada pieza nace clasificada v1.7 con metadatos coherentes
de planta/zona/sistema y el sistema declara el PERFIL de partidas
recomendado y los parámetros que debes aportar CON FUENTE (§8.1).

- **`list_construction_systems()`** — catálogo: 4 sistemas con
  parámetros (rangos en metros; los tuyos en la unidad que pidas),
  componentes y el enlace a las reglas.
- **`build_construction_system(system, params?, unit?)`** — construye:
  - `muro_aberturas`: muro + puerta centrada + N ventanas repartidas
    PROPORCIONALMENTE entre los tramos libres (jamás solapan la
    puerta; ventanas primero y puerta al final: su arranque en el
    suelo parte el contorno de la cara).
  - `habitacion_matriz`: habitación completa (4 muros, suelo, puerta
    frontal, ventanas en el muro izquierdo).
  - `forjado_vigado`: losa + 4 vigas de borde colgadas bajo su cara
    inferior (las de eje Y se acortan al hueco: esquinas sin solape).
  - `estructura_plantas`: niveles `N1 (+x,xx m)` + losa por planta a
    su elevación exacta (la elevación es DATO, no desplazamiento).

### Revisiones (historial persistente y comparables)

- **`save_revision(name, description?, author?, snapshot_id?,
  report_id?, unit?, include_hidden?)`** — congela el estado
  (snapshot completo + informe opcional con sus hashes) en el almacén
  de disco local. Detecta duplicados por hash de CONTENIDO
  (`duplicate_of`) en lugar de fingir avance.
- **`list_revisions()`** — historial con hashes; las ilegibles quedan
  marcadas `unreadable` (no se ocultan).
- **`get_revision(revision_id)`** — detalle público (el snapshot
  incrustado no viaja: lo leen las comparaciones desde el almacén).
- **`compare_revisions(old_revision_id, new_revision_id)`** — informe
  de cambios por PARTIDA (absoluto y %), PIEZA por (planta, zona) con
  herencia v1.7 de metadatos y geometría por entidad (§8.7); exige la
  MISMA base de unidades y declara `rule_changes` antes de interpretar
  el resto.
- **`export_revision_report(format, revision_id? |
  old_revision_id+new_revision_id, path?, overwrite?)`** — Markdown,
  JSON o CSV; inline con SHA-256 o escrito por el plugin bajo la
  política de archivos v1.6 (auditoría `report.write`).
- **`compare_qto_profiles(old_profile_id, old_version?, new_profile_id?,
  new_version?, new_profile?)`** — comparación de revisiones de
  REGLAS: partidas y parámetros (valor Y procedencia, §8.1) y el
  veredicto `compatible` para re-ejecutar informes.

### Documentación e interoperabilidad

- **`generate_project_documentation(title?, author?, description?,
  snapshot_id?, report_id?, include_audit?)`** — informe Markdown
  reproducible del proyecto: modelo, mediciones, partidas (con las
  omitidas declaradas), historial de revisiones, clasificación,
  auditoría de solo lectura y trazabilidad con hashes. NADA se
  inventa: lo que falta se declara con la herramienta que lo consigue.
- **`export_classification_schema(snapshot_id?)`** — diccionario de
  datos ABIERTO de la clasificación v1.7 (13 clases es/en, metadatos
  tipados, conteos observados con fuente) con el mapeo IFC4 por clase
  y su estado de validación EXPLÍCITO (`schema_validated`: validado a
  nivel de esquema con lector independiente; el flujo SketchUp Pro
  sigue sin probar).
- **`get_interop_status()`** — qué es PROBADO, qué depende de la
  instalación de SketchUp y qué queda de investigación con ALCANCE
  exacto; sin promesas BIM (ver
  [docs/INTEROPERABILIDAD.md](INTEROPERABILIDAD.md)).
- **`validate_ifc_mapping(snapshot_id?, output_path?, overwrite?)`** —
  ejecuta el plan de validación §5 sobre el modelo vivo: captura un
  snapshot v1.7 en base métrica, ESCRIBE un archivo IFC4 real con
  IfcOpenShell (dependencia opcional local:
  `pip install 'sketchup-mcp-server[ifc]'`; sin ella responde con
  instrucciones accionables), lo RE-ABRE de forma independiente y
  verifica reglas EXPRESS de IFC4, matriz de entidades por clase,
  `PredefinedType`, `NetVolume` contra el volumen certificado,
  agregación por `IfcBuildingStorey` y property sets de procedencia
  §8.1. Con `output_path` escribe el `.ifc` dentro de las raíces de
  exportación con la política de archivos v1.6 y auditoría. El
  informe declara los desvíos aceptados (§5.2) y NUNCA promete BIM:
  `sketchup_pro_export_tested=false`.

### Panel de administración (dentro de SketchUp)

El panel de estado (v1.5) gana la sección «Administración», de solo
lectura y SIN secretos: modo de autenticación, `execute_ruby`,
sesiones, integridad del almacén de clientes, clientes con perfil y
revocación (los revocados se listan), registro de auditoría con la
cadena de hashes verificada y cola de eventos depurada como
`Audit#scrub`. Los fallos internos se reportan en la tarjeta, nunca
rompen el refresco. Ábrelo igual que siempre:
`show_status_panel` o Extensiones → SketchUp MCP → Panel de estado.
