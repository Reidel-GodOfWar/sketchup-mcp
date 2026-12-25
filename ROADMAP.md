# Hoja de ruta (ROADMAP)

Prioridades acordadas tras investigar el ecosistema MCP (especificación
2025-11-25: tools / resources / prompts / logging), proyectos similares
(Blender MCP oficial y de comunidad, otros sketchup-mcp) y el uso real con
clientes ligeros (opencode + DeepSeek flash). Criterio rector: **mejorar sin
romper lo que ya funciona** — solo cambios aditivos, cubiertos por tests
antes de publicarse.

Leyenda: ✅ hecho · 🔝 corto plazo (v1.2) · 🧭 mediano plazo · 💡 abierto.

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


## 🧭 Mediano plazo

8. **Operaciones booleanas** (unión/resta/intersección): la Ruby API no las
   expone; implementar en Ruby puro (enfoque tipo Eneroth Solid Tools) o
   documentar recetas de `execute_ruby`. Requiere diseño de sólidos manifold.
9. **Plantillas paramétricas**: `build_from_template('casa', plantas=2, …)`
   como envoltorios de alto nivel sobre `run_batch`.
10. **Placeholders en batch**: `{"$ref": 0}` para reutilizar el entity_id
    devuelto por el paso 0 en pasos siguientes.
11. **Notificaciones de progreso MCP** (logging/progress) para operaciones
    largas + heartbeat automático del bridge (ping cada N s).
12. **Multi-modelo**: gestionar varios documentos abiertos (hoy
    `Sketchup.active_model` apunta al activo; `new_model`/`open_model` ya
    cambian de contexto).
13. **Transporte HTTP con token** para usar el servidor desde otra máquina
    de la LAN de forma segura (hoy: solo 127.0.0.1, a propósito; ver
    README §Seguridad).

## 💡 Abierto / ecosistema

14. Publicar en PyPI (`pip install sketchup-mcp-server`) y el `.rbz` firmado
    en Extension Warehouse (ver README §Firma digital).
15. Panel de estado (HtmlDialog) con log en vivo y botones — mejor
    onboarding para quien no use clientes IA.
16. Configs listos para más clientes (Zed, Cursor, Continue) en `clients/`.
17. Benchmark de latencia del protocolo (JSON-lines vs binario) si el
    modelado masivo lo exige.

## Cómo aportar una mejora

1. Añade el comando Ruby en `commands_*.rb` + la herramienta Python
   correspondiente (mismo nombre en el bridge).
2. Añade tests contra el mock de SketchUp — la CI los exige.
3. Sincroniza la versión (plugin, servidor, `build_rbz.sh`, README) y
   actualiza `CHANGELOG.md`.
