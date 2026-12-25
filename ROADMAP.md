# Hoja de ruta (ROADMAP)

Prioridades acordadas tras investigar el ecosistema MCP (especificación
2025-11-25: tools / resources / prompts / logging), proyectos similares
(Blender MCP oficial y de comunidad, otros sketchup-mcp) y el uso real con
clientes ligeros (opencode + DeepSeek flash). Criterio rector: **mejorar sin
romper lo que ya funciona** — solo cambios aditivos, cubiertos por tests
antes de publicarse.

Leyenda: ✅ hecho · 💡 abierto.

## ✅ v1.5.0 (hecho — 2026-12-25)

El roadmap abierto de experiencia y seguridad, con 15 tests E2E Python
nuevos (196 → 211) y 15 Ruby nuevos (35 → 50):

1. **Panel de estado (HtmlDialog)** con log en vivo, botones de control,
   comando en curso con botón Cancelar y herramienta `show_status_panel`
   para abrirlo desde el propio cliente IA.
2. **Cancelación de operaciones largas**: protocolo `{"cancel": id}` (TCP) y
   `POST /cancel` (HTTP con token); comprobación entre pasos del batch y en
   todas las fases del motor booleano; reversión atómica del modelo con
   `abort_operation`; herramienta `cancel_operation` sin bloquear.
3. **HTTPS/TLS real para el transporte LAN**: certificado autofirmado
   generado por el propio plugin (RSA-2048, SAN con hostname + IPs),
   `--sketchup-tls` / `SKETCHUP_MCP_CAFILE` en el bridge, TLS 1.2+.
4. **Guía de publicación en Extension Warehouse**
   (`docs/EXTENSION_WAREHOUSE.md`) — el `.rbz` firmado lo emite Trimble al
   aprobar la extensión; la guía detalla el proceso completo.
5. Fixes: interbloqueo del ping del menú (hilo principal bloqueado en
   `gets`) y serial único del certificado TLS.

## ✅ v1.4.0 (hecho — 2026-12-25)

El resto del mediano plazo, con 28 tests Python nuevos (166 → 194) y 10
más del motor en Ruby puro (25 → 35):

1. **Notificaciones de progreso MCP**: `run_batch` emite
   `notifications/progress` por paso (con `progressToken` cuando el
   cliente lo envía) sobre el protocolo del plugin ampliado con líneas
   `{"progress": ...}` sin id — idéntico comportamiento por TCP y HTTP.
2. **Heartbeat del bridge**: ping automático cada 15 s (configurable,
   `SKETCHUP_MCP_HEARTBEAT=0` lo desactiva) con detección de caídas,
   cierre del socket muerto, reconexión en la siguiente llamada y
   contadores expuestos por `get_bridge_status`.
3. **Transporte HTTP con token**: servidor HTTP en el plugin (chunked
   ndjson, SHA-256, sin token no arranca) + selección de transporte en el
   bridge (`--sketchup-transport http --sketchup-host --sketchup-token` o
   `SKETCHUP_MCP_TRANSPORT/HOST/TOKEN`). TCP local intacto por defecto.
4. **Multi-modelo**: `list_models` / `activate_model` (best-effort con
   guía accionable cuando la API no permite el cambio) / `close_model`
   (protección de cambios sin guardar, sin diálogos bloqueantes) y
   `get_server_status` + `get_bridge_status` para diagnóstico.
5. **Mejoras del motor booleano**: fusión coplanaria del resultado (una
   resta con herramienta circular deja la tapa en UNA cara con agujero;
   red de seguridad que revierte si cambia volumen/manifold), soporte
   eficiente de caras curvas densas (bounding boxes en cortes, rays y
   uniformización; 96 segmentos: 21× más rápido) y recetas `execute_ruby`
   documentadas en `docs/RECETAS_RUBY.md`.

## ✅ v1.3.0 (hecho — 2026-12-25)

El mediano plazo de modelado, con 47 tests nuevos (119 → 166 en Python +
25 del motor en Ruby):

8. **Operaciones booleanas**: motor CSG completo en Ruby puro
   (`solid_ops.rb`, enfoque tipo Eneroth Solid Tools) porque la Ruby API
   no expone los Solid Tools. `boolean_union` / `boolean_subtract` /
   `boolean_intersect` entre grupos/componentes sólidos: corta caras por
   la intersección de planos, clasifica fragmentos por paridad de rayos,
   desduplica caras coplanares coincidentes, vuela las paredes de
   cavidades y reporta manifold + volumen (in³/m³/ft³). 82 comandos Ruby.
9. **Plantillas paramétricas**: `build_from_template` + `list_templates`
   con 8 plantillas (casa, edificio, mesa, silla, escalera, valla,
   estanteria, marco) que se expanden a un `batch` atómico; parámetros
   con rangos validados y mensajes que permiten autocorrección, `unit`
   (m/cm/mm/ft/in) y `position`.
10. **Placeholders `$ref` en batch**: `{"$ref": N}` reutiliza la entidad
    devuelta por el paso N (caras, aristas, grupos…) dentro de pasos
    posteriores, anidado en arrays/objetos. Elimina la limitación
    documentada en v1.2.0 y es la infraestructura de las plantillas.

## ✅ v1.2.0 (hecho — 2026-12-25)

Todo el corto plazo, con 58 tests nuevos (61 → 119) y un fix de protocolo
(UTF-8) destapado por los estilos con acentos:

1. **Matrices de copias**: `array_copy` lineal y `array_copy_radial`
   (eje/centro/ángulo configurable) — columnas, vallas, escaleras, pilares.
2. **Selección avanzada**: `select_by_type`, `select_by_layer`,
   `select_by_bounds` (contención o intersección; entidades anidadas
   incluidas; modo `add`).
3. **Cotas y anotaciones**: `add_dimension` lineal y `draw_text` con
   color/font/bold/italic.
4. **Planos de sección**: `add_section_plane`.
5. **Estilos y sombras**: `list_styles`/`set_style`,
   `get_shadow_info`/`set_shadows` (hora, fecha, norte),
   `get_rendering_options`/`set_rendering_options`.
6. **Biblioteca de componentes**: `save_component`/`load_component`/
   `list_component_library` sobre la carpeta Components del usuario.
7. **Paginación de `list_entities`**: cursor `after` + `next_cursor`.

Además: fix UTF-8 del protocolo (nombres con acentos/ñ comparaban false),
tipos `text`/`dimension`/`section_plane` reconocidos, y versiones
sincronizadas a 1.2.0 (79 comandos Ruby / 78 herramientas MCP).

## ✅ v1.1.0 (hecho)

Correcciones de herramientas que fallaban (nunca rompen nada):

- `get_camera`: bug `cam.z` → `cam.eye.z` (NoMethodError en SketchUp real).
- `redo`: devolvía `{undone: true}` (copy-paste) → `{redone: true}`.
- `new_model`: era un no-op que mentía con `created: true`; ahora cierra el
  modelo y deja uno nuevo sin título, avisando de cambios sin guardar.
- `undo`/`redo` multiplataforma (`editUndo`/`editRedo` por nombre).

Nuevas herramientas (aditivas):

- `follow_me` — barridos: tuberías, molduras, barandillas, zócalos.
- `set_entity_visibility` / `set_entity_name` — ocultar y renombrar.
- `get_versions` — diagnóstico de instalación (plugin/SketchUp/Ruby).
- `run_batch` — varios comandos en una sola llamada atómica (un solo Ctrl+Z).
- `get_view_screenshot(include_image=True)` — imagen base64 opcional.

Calidad de interacción para modelos ligeros:

- Errores con sugerencias: "No se encontró la capa X (capas disponibles: …)"
  → el modelo se autocorrige en el siguiente intento.
- Recursos MCP (`sketchup://context`, `sketchup://versions`) y prompts MCP
  (`inspeccionar_modelo`, `modelar_habitacion`).
- CI en GitHub Actions (61 tests: bridge, E2E, ciclo MCP, carga del plugin).


## 💡 Abierto / ecosistema

1. **Publicar en PyPI**: el paquete está listo y verificado
   (`server/pyproject.toml` 1.5.0, wheel + sdist en cada Release); falta
   crear la cuenta/API token en pypi.org y subir con `twine` (pasos en
   `docs/PUBLICAR_PYPI.md`).
2. **`.rbz` firmado en Extension Warehouse**: la firma la emite Trimble al
   aprobar la extensión publicada; guía paso a paso en
   `docs/EXTENSION_WAREHOUSE.md`.
3. Configs listos para más clientes (Zed, Cursor, Continue) en `clients/`.
4. Benchmark de latencia del protocolo (JSON-lines vs binario) si el
   modelado masivo lo exige.

## Cómo aportar una mejora

1. Añade el comando Ruby en `commands_*.rb` + la herramienta Python
   correspondiente (mismo nombre en el bridge).
2. Añade tests contra el mock de SketchUp — la CI los exige.
3. Sincroniza la versión (plugin, servidor, `build_rbz.sh`, README) y
   actualiza `CHANGELOG.md`.
