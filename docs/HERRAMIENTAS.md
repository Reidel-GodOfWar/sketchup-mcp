# Catálogo de herramientas MCP

78 herramientas expuestas al cliente IA. Todas las medidas aceptan `unit`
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
| `new_model(template?)` | Modelo nuevo |
| `open_model(path)` | Abrir .skp |
| `save_model()` | Guardar |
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
  `draw_edge`, `move_entity`, ...), no los de las herramientas MCP, y de
  momento no puede referenciar el resultado de un paso anterior dentro del
  mismo lote.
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
