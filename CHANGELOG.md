# Changelog

Formato: [Keep a Changelog](https://keepachangelog.com/es/1.1.0/); versionado
semántico. Este proyecto sincroniza la versión entre plugin, servidor y
empaquetado.

## [Sin publicar]

### Cambiado

- Email de contacto del desarrollador actualizado (`reidelalcantarac@gmail.com`)
  en el README y en la constante `DEVELOPER_EMAIL` del plugin (diálogo
  «Acerca de» y metadatos de la extensión).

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
