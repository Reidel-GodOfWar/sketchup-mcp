# SketchUp MCP

**Conecta SketchUp Pro (2024 / 2026, Windows) con cualquier cliente IA compatible con MCP** (Claude Desktop, opencode, Zed, Cursor, etc.) para modelar en 3D con instrucciones en lenguaje natural.

Dile *"construye una casa de dos plantas con porche"* y la IA creará la geometría en tu SketchUp real, con todas las operaciones deshacibles (Ctrl+Z) y visibles en pantalla.

```
┌──────────────────┐   MCP (stdio)   ┌───────────────────┐   TCP local    ┌─────────────────────┐
│  Cliente IA      │ ◄─────────────► │  Servidor MCP     │ ◄────────────► │  Plugin Ruby        │
│  (Claude, ...)   │   JSON-RPC      │  (Python)         │  JSON-lines    │  (dentro de         │
│                  │                 │  57 herramientas  │  :9871         │   SketchUp Pro)     │
└──────────────────┘                 └───────────────────┘                 └─────────────────────┘
```

## Qué puede hacer

- **Modelado guiado por IA**: cajas, cilindros, esferas, conos, caras, líneas, arcos, polígonos, textos.
- **Extrusión y edición**: push/pull, offset, mover, rotar, escalar, reflejar, borrar.
- **Organización**: grupos, componentes, capas (crear/ocultar/mover entidades), materiales.
- **Escena**: cámara, zoom, capturas de la vista, escenas (pages), selección.
- **Archivos**: nuevo/abrir/guardar .skp, importar (.dwg, .obj, .stl...), exportar (.dae, .stl, .obj, .dwg...).
- **Potencia completa**: `execute_ruby` ejecuta cualquier código de la SketchUp Ruby API para lo no cubierto por las 57 herramientas.
- **Unidades flexibles**: todas las herramientas aceptan `unit` (`m`, `cm`, `mm`, `ft`, `in`); internamente SketchUp trabaja en pulgadas y la conversión es automática.

## Componentes del repositorio

| Carpeta | Contenido |
| --- | --- |
| `plugin/` | Complemento Ruby para SketchUp (se instala como `.rbz`) — servidor TCP + 58 comandos |
| `server/` | Servidor MCP en Python (FastMCP) — 57 herramientas, bridge TCP |
| `clients/` | Configs listos para Claude Desktop, opencode y cualquier cliente MCP |
| `tests/` | Mock de SketchUp en Ruby + 35 tests (carga del plugin, protocolo E2E, bridge, MCP stdio) |
| `docs/` | Arquitectura y catálogo detallado de herramientas |

## Instalación (Windows 11 + SketchUp Pro 2024/2026)

### 1. Instalar el plugin en SketchUp

Opción A — desde la interfaz:
1. Abre SketchUp Pro.
2. Menú **Extensiones → Extension Manager** (o *Window → Extension Manager*).
3. Pulsa **Install Extension** y selecciona `sketchup_mcp_plugin-1.0.1.rbz`.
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
> - "Exporta el modelo a STL en el escritorio" → `export_model`
> - "Dame una captura de la vista actual" → `get_view_screenshot`

La IA ve la lista de herramientas con sus descripciones y decide qué llamar; tú puedes dirigirla paso a paso. Todo lo que haga queda en el historial de deshacer de SketchUp.

## Seguridad

- El plugin escucha **solo en 127.0.0.1** (localhost): nadie exterior puede conectarse.
- `execute_ruby` da acceso total a la Ruby API: úsalo solo con clientes de confianza.
- Las operaciones se agrupan como operaciones deshacibles; Ctrl+Z revierte cualquier cambio.

## Desarrollo y tests

```bash
# Tests del bridge (sin SketchUp)
python tests/test_bridge.py

# E2E con mock de SketchUp (requiere ruby)
RUBY_BIN=ruby python tests/test_e2e_protocol.py
RUBY_BIN=ruby python tests/test_mcp_stdio.py

# Reempaquetar el .rbz tras cambiar el plugin
bash scripts/build_rbz.sh
```

Más de 30 tests cubren el protocolo JSON-lines, la conversión de unidades, el
ciclo MCP completo (initialize / tools/list / tools/call) y los errores.

## Limitaciones actuales

- Requiere SketchUp **Pro de escritorio** (la versión web/Free no soporta Ruby).
- `get_view_screenshot` devuelve la ruta del PNG; los clientes que no leen
  archivos locales no podrán mostrarla directamente (pídele a la IA que la
  describa con `get_camera` + `get_context`).
- Los comandos `undo`/`redo` usan los IDs de menú de Windows (`send_action`);
  en macOS habría que mapearlos (`21021`/`21022`).

## Licencia

MIT — código abierto, úsalo y modifícalo libremente.
