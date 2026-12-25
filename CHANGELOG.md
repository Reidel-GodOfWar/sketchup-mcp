# Changelog

Formato: [Keep a Changelog](https://keepachangelog.com/es/1.1.0/); versionado
semántico. Este proyecto sincroniza la versión entre plugin, servidor y
empaquetado.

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
