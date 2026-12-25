# SketchUp MCP

**Conecta SketchUp Pro (2024 / 2026, Windows) con cualquier cliente IA compatible con MCP** (Claude Desktop, opencode, Zed, Cursor, etc.) para modelar en 3D con instrucciones en lenguaje natural.

Dile *"construye una casa de dos plantas con porche"* y la IA creará la geometría en tu SketchUp real, con todas las operaciones deshacibles (Ctrl+Z) y visibles en pantalla.

```
┌──────────────────┐   MCP (stdio)   ┌───────────────────┐   TCP local    ┌─────────────────────┐
│  Cliente IA      │ ◄─────────────► │  Servidor MCP     │ ◄────────────► │  Plugin Ruby        │
│  (Claude, ...)   │   JSON-RPC      │  (Python)         │  JSON-lines    │  (dentro de         │
│                  │                 │  83 herramientas  │  :9871         │   SketchUp Pro)     │
└──────────────────┘                 └───────────────────┘                 └─────────────────────┘
```

## Qué puede hacer

- **Modelado guiado por IA**: cajas, cilindros, esferas, conos, caras, líneas, arcos, polígonos, textos con estilo (color, fuente, negrita).
- **Extrusión y edición**: push/pull, offset, mover, rotar, escalar, reflejar, borrar.
- **Operaciones booleanas**: `boolean_union`, `boolean_subtract` e `boolean_intersect` entre sólidos (motor CSG propio en Ruby puro, porque la Ruby API no expone los Solid Tools): huecos de puertas y ventanas, cavidades, fusiones y cortes — como los Solid Tools nativos, con un solo paso de deshacer.
- **Plantillas paramétricas**: `build_from_template` construye piezas completas de una vez (casa con puerta y ventanas, edificio, mesa, silla, escalera, valla, estantería, marco) con parámetros en metros y validación que guía a la IA; `list_templates` descubre el catálogo.
- **Matrices de copias**: `array_copy` lineal y `array_copy_radial` radial — columnas, vallas, escaleras o pilares alrededor de una mesa en un solo paso.
- **Organización**: grupos, componentes, capas (crear/ocultar/mover entidades), materiales, ocultar/renombrar entidades, selección masiva por tipo, capa o caja 3D.
- **Barridos y lotes**: `follow_me` para perfiles barridos (tuberías, molduras,
  barandillas) y `run_batch` para ejecutar varios comandos en una sola
  llamada atómica (un solo paso de deshacer), con placeholders `{"$ref": N}`
  que reutilizan la entidad devuelta por pasos anteriores.
- **Documentación**: cotas lineales (`add_dimension`), planos de sección
  (`add_section_plane`) y textos anotados — plantas, cortes y alzados.
- **Presentación**: estilos visuales (`set_style`), sombras solares por
  hora/fecha/norte (`set_shadows`) y opciones de renderizado.
- **Biblioteca de componentes**: guarda y carga definiciones `.skp` reutilizables desde la carpeta Components del usuario.
- **Escena**: cámara, zoom, capturas de la vista (PNG y base64 opcional), escenas (pages), selección.
- **Archivos**: nuevo/abrir/guardar .skp, importar (.dwg, .obj, .stl...), exportar (.dae, .stl, .obj, .dwg...).
- **Potencia completa**: `execute_ruby` ejecuta cualquier código de la SketchUp Ruby API para lo no cubierto por las 83 herramientas.
- **Unidades flexibles**: todas las herramientas aceptan `unit` (`m`, `cm`, `mm`, `ft`, `in`); internamente SketchUp trabaja en pulgadas y la conversión es automática.

## Componentes del repositorio

| Carpeta | Contenido |
| --- | --- |
| `plugin/` | Complemento Ruby para SketchUp (se instala como `.rbz`) — servidor TCP + 82 comandos |
| `server/` | Servidor MCP en Python (FastMCP) — 83 herramientas, bridge TCP |
| `clients/` | Configs listos para Claude Desktop, opencode y cualquier cliente MCP |
| `tests/` | Mock de SketchUp en Ruby + 166 tests Python (carga del plugin, protocolo E2E, bridge, MCP stdio, v1.1.0–v1.3.0) y 25 del motor booleano en Ruby puro |
| `docs/` | Arquitectura y catálogo detallado de herramientas |

## Instalación (Windows 11 + SketchUp Pro 2024/2026)

### 1. Instalar el plugin en SketchUp

Opción A — desde la interfaz:
1. Abre SketchUp Pro.
2. Menú **Extensiones → Extension Manager** (o *Window → Extension Manager*).
3. Pulsa **Install Extension** y selecciona `sketchup_mcp_plugin-1.3.0.rbz`.
4. Acepta el aviso de seguridad (es código local y de código abierto).
5. Reinicia SketchUp. El servidor arranca solo (autostart activado por defecto).

Opción B — manual: descomprime el `.rbz` en
`C:\Users\<tu-usuario>\AppData\Roaming\SketchUp\SketchUp 2026\SketchUp\Plugins\`.

### 2. Instalar el servidor MCP (Python 3.10+)

```powershell
cd server
pip install -r requirements.txt
# o instalable como paquete:
pip install -e .
```

### 3. Conectar tu cliente IA

Copia la config correspondiente de [`clients/`](clients/README.md):
- **Claude Desktop**: `clients/claude_desktop_config.json` → `%APPDATA%\Claude\claude_desktop_config.json`
- **opencode**: `clients/opencode_config.json` → tu `.opencode.json`
- **otros**: `clients/generic_mcp_config.json`

### 4. Verificar

1. En SketchUp: **Extensiones → SketchUp MCP → Estado del servidor** (debe decir ACTIVO, puerto 9871).
2. En tu cliente IA: *"Haz ping a SketchUp"* → debe responder `connected: true`.
3. Prueba: *"Crea un cubo de 2 metros de lado en el origen"*.

## Uso diario

Con el plugin activo, simplemente conversa con tu IA:

> - "Muestra el contexto del modelo" → `get_context`
> - "Dibuja un rectángulo de 6×4 m y extrúyelo 3 m" → `draw_rectangle` + `push_pull`
> - "Crea una capa 'Mobiliario' y mueve la silla ahí" → `add_layer` + `set_entity_layer`
> - "Crea un poste y repítelo 8 veces cada 2 m" → `add_group` + `array_copy`
> - "Pon 12 columnas alrededor de la piscina" → `array_copy_radial`
> - "Selecciona todos los muebles de la capa Mobiliario" → `select_by_layer`
> - "Pon cotas al frente de la casa y un corte a media altura" → `add_dimension` + `add_section_plane`
> - "Activa las sombras de un atardecer de junio" → `set_shadows`
> - "Guarda esa silla como componente para reutilizarla" → `save_component`
> - "Exporta el modelo a STL en el escritorio" → `export_model`
> - "Dame una captura de la vista actual" → `get_view_screenshot`
> - "Haz un tubo: barre ese perfil circular por este camino" → `follow_me`
> - "Abre un hueco de ventana de 1,2×1,2 m en ese muro" → grupo muro + grupo caja → `boolean_subtract`
> - "Fusiona esos dos volúmenes en uno solo" → `boolean_union`
> - "Construye una casa de 2 plantas con cubierta a dos aguas y 3 ventanas por fachada" → `build_from_template`
> - "¿Qué plantillas hay y con qué parámetros?" → `list_templates`
> - "Crea el suelo y la capa 'Estructura' de una sola vez" → `run_batch`
> - "Oculta el mobiliario sin borrarlo" → `set_entity_visibility`

La IA ve la lista de herramientas con sus descripciones y decide qué llamar; tú puedes dirigirla paso a paso. Todo lo que haga queda en el historial de deshacer de SketchUp.

## Seguridad

- El plugin escucha **solo en 127.0.0.1** (localhost): nadie exterior puede conectarse.
- `execute_ruby` da acceso total a la Ruby API: úsalo solo con clientes de confianza.
- Las operaciones se agrupan como operaciones deshacibles; Ctrl+Z revierte cualquier cambio.

### Firma digital (eliminar el aviso de «extensión sin firma»)

Este repositorio distribuye el `.rbz` por GitHub, por lo que SketchUp lo
muestra como *unsigned / sin firmar*. Eso es solo un aviso: con la política
de carga por defecto (**Unrestricted**) la extensión instala y funciona
igual. Para que aparezca como firmada hay que pasar por Trimble:

1. **Cuenta de desarrollador**: crea una cuenta en
   [extensions.sketchup.com](https://extensions.sketchup.com) y solicita
   acceso de desarrollador en
   [extensions.sketchup.com/application](https://extensions.sketchup.com/application)
   (aprobación manual por Trimble).
2. **Firmar sin publicar**: sube el `.rbz` al portal de firmas
   [extensions.sketchup.com/extension/sign](https://extensions.sketchup.com/extension/sign).
   Trimble analiza el paquete, le inyecta un archivo de firma y te devuelve
   el `.rbz` firmado. **No es necesario publicarlo en el Extension
   Warehouse**; la firma es un trámite separado.
3. **Re-firmar en cada cambio**: la firma cubre el contenido exacto del
   paquete — cualquier cambio de código exige regenerar y re-firmar el
   `.rbz` (fuente: [Extension Encryption and Signing](https://help.sketchup.com/en/extension-warehouse/extension-encryption-and-signing)).

Notas sobre el proceso:

- **Estructura**: nuestro `.rbz` ya cumple lo que exige el portal
  (un `.rb` raíz + carpeta `sketchup_mcp/`, todo `.rb` en texto plano).
- **Cifrado opcional**: al firmar puedes cifrar los `.rb` internos
  (formato `.rbe`). El `.rb` raíz nunca se cifra, y el código tendría que
  migrar a `Sketchup.require` para cargar archivos cifrados. Para un
  proyecto MIT abierto no tiene sentido; firma sin cifrar.
- **Políticas de carga** (Window → Preferences → Extensions):
  - *Unrestricted* (por defecto): cargan todas, firmadas o no.
  - *Approve Unidentified Extensions*: las firmadas cargan solas; las sin
    firma piden confirmación al usuario una vez.
  - *Identified Extensions Only*: solo cargan las firmadas — sin firma, el
    plugin no arranca.
- Mientras el `.rbz` no esté firmado, el aviso de instalación es normal y
  seguro de aceptar (el código es abierto y auditable en este mismo repo).

## Desarrollo y tests

```bash
# Tests del bridge (sin SketchUp)
python tests/test_bridge.py

# Motor booleano en Ruby puro (sin SketchUp ni mock)
ruby tests/test_solid_ops.rb

# E2E con mock de SketchUp (requiere ruby)
RUBY_BIN=ruby python tests/test_e2e_protocol.py
RUBY_BIN=ruby python tests/test_mcp_stdio.py
RUBY_BIN=ruby python tests/test_e2e_extras.py
RUBY_BIN=ruby python tests/test_mcp_extras.py
RUBY_BIN=ruby python tests/test_e2e_v13.py   # booleanas + $ref
RUBY_BIN=ruby python tests/test_mcp_v13.py   # ciclo MCP v1.3.0
python tests/test_templates.py               # plantillas (sin mock)

# Reempaquetar el .rbz tras cambiar el plugin
bash scripts/build_rbz.sh
```

Consulta [CHANGELOG.md](CHANGELOG.md) y [ROADMAP.md](ROADMAP.md) para ver qué cambió y qué viene.

166 tests Python cubren el protocolo JSON-lines, la conversión de unidades, el
ciclo MCP completo (initialize / tools/list / tools/call, recursos y prompts),
la carga del plugin y las novedades de v1.1.0–v1.3.0 (fixes, batch + $ref,
follow me, matrices, selección avanzada, cotas, secciones, estilos, sombras,
render, biblioteca de componentes, paginación, regresión UTF-8, operaciones
booleanas por el protocolo completo y plantillas paramétricas). El motor
booleano añade 25 tests en Ruby puro con volúmenes analíticos exactos.

## Limitaciones actuales

- Requiere SketchUp **Pro de escritorio** (la versión web/Free no soporta Ruby).
- `get_view_screenshot` devuelve la ruta del PNG por defecto; con `include_image=True` añade la imagen en base64 (para clientes con visión; se omite si pesa > 8 MB).
- `undo`/`redo` usan acciones por nombre (`editUndo`/`editRedo`), por lo que funcionan igual en Windows y macOS.
- Las operaciones booleanas requieren grupos/componentes cerrados (manifold; SketchUp los marca como «Sólido» en Entity Info). Un corte que atraviese exactamente un agujero de una cara es un caso degenerado: el resultado se reporta como no-manifold para que la IA pueda deshacer y reintentar con sólidos más simples.

## Acerca del desarrollador

**Reidel Alcantara Castellano** — desarrollador independiente.

- GitHub: <https://github.com/Reidel-GodOfWar>
- Repositorio: <https://github.com/Reidel-GodOfWar/sketchup-mcp>
- Contacto: reidelalcantarac@gmail.com

El mismo dato aparece en el propio plugin: *Extensiones → SketchUp MCP → Acerca
de SketchUp MCP*, y en los metadatos de la extensión (Extension Manager).

## Licencia

MIT — código abierto, úsalo y modifícalo libremente.
