# Hoja de ruta (ROADMAP)

Prioridades acordadas tras investigar el ecosistema MCP (especificación
2025-11-25: tools / resources / prompts / logging), proyectos similares
(Blender MCP oficial y de comunidad, otros sketchup-mcp) y el uso real con
clientes ligeros (opencode + DeepSeek flash). Criterio rector: **mejorar sin
romper lo que ya funciona** — solo cambios aditivos, cubiertos por tests
antes de publicarse.

Leyenda: ✅ hecho · 🧭 mediano plazo (v1.4) · 💡 abierto.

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


## 🧭 Mediano plazo (v1.4)

1. **Notificaciones de progreso MCP** (logging/progress) para operaciones
   largas + heartbeat automático del bridge (ping cada N s).
2. **Multi-modelo**: gestionar varios documentos abiertos (hoy
   `Sketchup.active_model` apunta al activo; `new_model`/`open_model` ya
   cambian de contexto).
3. **Transporte HTTP con token** para usar el servidor desde otra máquina
   de la LAN de forma segura (hoy: solo 127.0.0.1, a propósito; ver
   README §Seguridad).
4. **Mejoras del motor booleano**: fusión de caras coplanarias del
   resultado (menos caras tras restas), soporte de sólidos con caras
   curvas de altas densidades y recetas documentadas de `execute_ruby`
   para casos degenerados.

## 💡 Abierto / ecosistema

5. Publicar en PyPI (`pip install sketchup-mcp-server`) y el `.rbz` firmado
    en Extension Warehouse (ver README §Firma digital).
6. Panel de estado (HtmlDialog) con log en vivo y botones — mejor
    onboarding para quien no use clientes IA.
7. Configs listos para más clientes (Zed, Cursor, Continue) en `clients/`.
8. Benchmark de latencia del protocolo (JSON-lines vs binario) si el
    modelado masivo lo exige.

## Cómo aportar una mejora

1. Añade el comando Ruby en `commands_*.rb` + la herramienta Python
   correspondiente (mismo nombre en el bridge).
2. Añade tests contra el mock de SketchUp — la CI los exige.
3. Sincroniza la versión (plugin, servidor, `build_rbz.sh`, README) y
   actualiza `CHANGELOG.md`.
