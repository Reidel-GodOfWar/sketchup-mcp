# SketchUp MCP

**Conecta SketchUp Pro (2024 / 2026, Windows) con cualquier cliente IA compatible con MCP** (Claude Desktop, opencode, Zed, Cursor, etc.) para modelar en 3D con instrucciones en lenguaje natural.

Dile *"construye una casa de dos plantas con porche"* y la IA creará la geometría en tu SketchUp real, con todas las operaciones deshacibles (Ctrl+Z) y visibles en pantalla.

```
┌──────────────────┐   MCP (stdio)   ┌───────────────────┐  TCP local o    ┌─────────────────────┐
│  Cliente IA      │ ◄─────────────► │  Servidor MCP     │ ◄─────────────► │  Plugin Ruby        │
│  (Claude, ...)   │   JSON-RPC      │  (Python)         │  HTTP/HTTPS LAN │  (dentro de         │
│                  │                 │ 145 herramientas  │  + token        │   SketchUp Pro)     │
└──────────────────┘                 └───────────────────┘                 └─────────────────────┘
```

## Qué puede hacer

- **Modelado guiado por IA**: cajas, cilindros, esferas, conos, caras, líneas, arcos, polígonos, textos con estilo (color, fuente, negrita).
- **Extrusión y edición**: push/pull, offset, mover, rotar, escalar, reflejar, borrar.
- **Operaciones booleanas**: `boolean_union`, `boolean_subtract` e `boolean_intersect` entre sólidos (motor CSG propio en Ruby puro, porque la Ruby API no expone los Solid Tools): huecos de puertas y ventanas, cavidades, fusiones y cortes — como los Solid Tools nativos, con un solo paso de deshacer. Desde v1.5.1 el resultado se **valida antes de borrar los originales** (manifold/volumen): si no supera la validación, la operación entera se revierte y los operandos quedan intactos (`strict_validation=false` lo acepta conservando también los originales). Desde v1.4 el resultado se **limpia automáticamente**: las caras coplanarias troceadas por los cortes se re-fusionan (una tapa con agujero circular queda en UNA cara, no en decenas de gajos) y el motor soporta caras curvas de alta densidad (cilindros de 96+ segmentos) con aceleración por cajas envolventes.
- **Plantillas paramétricas**: `build_from_template` construye piezas completas de una vez (casa con puerta y ventanas, edificio, mesa, silla, escalera, valla, estantería, marco) con parámetros en metros y validación que guía a la IA; `list_templates` descubre el catálogo.
- **Matrices de copias**: `array_copy` lineal y `array_copy_radial` radial — columnas, vallas, escaleras o pilares alrededor de una mesa en un solo paso.
- **Organización**: grupos, componentes, capas (crear/ocultar/mover entidades), materiales, ocultar/renombrar entidades, selección masiva por tipo, capa o caja 3D.
- **Barridos y lotes**: `follow_me` para perfiles barridos (tuberías, molduras,
  barandillas) y `run_batch` para ejecutar varios comandos en una sola
  llamada atómica (un solo paso de deshacer), con placeholders `{"$ref": N}`
  que reutilizan la entidad devuelta por pasos anteriores y **notificaciones
  de progreso MCP** en clientes que las soporten (v1.4).
- **Multi-modelo** (v1.4): `list_models` enumera los documentos abiertos,
  `activate_model` cambia el activo (donde la API lo permite) y
  `close_model` cierra con protección de cambios sin guardar.
- **Diagnóstico** (v1.4): `get_server_status` (servidores TCP/HTTP del plugin)
  y `get_bridge_status` (conexión, latidos y caídas detectadas).
- **Panel de estado** (v1.5): ventana en vivo dentro de SketchUp
  (*Extensiones → SketchUp MCP → Panel de estado*, o la herramienta
  `show_status_panel`) con servidores, comando en curso con **botón
  Cancelar**, botones de control, ping y log de los últimos eventos — ideal
  para quien no usa clientes IA.
- **Cancelación de operaciones largas** (v1.5): `cancel_operation` aborta el
  batch o la booleana en curso; el plugin la comprueba entre pasos y en el
  motor booleano, y revierte TODO el modelo atómicamente (como un Ctrl+Z).
- **Documentación**: cotas lineales (`add_dimension`), planos de sección
  (`add_section_plane`) y textos anotados — plantas, cortes y alzados.
- **Presentación**: estilos visuales (`set_style`), sombras solares por
  hora/fecha/norte (`set_shadows`) y opciones de renderizado.
- **Biblioteca de componentes**: guarda y carga definiciones `.skp` reutilizables desde la carpeta Components del usuario.
- **Escena**: cámara, zoom, capturas de la vista (PNG y base64 opcional), escenas (pages), selección.
- **Archivos**: nuevo/abrir/guardar .skp, importar (.dwg, .obj, .stl...), exportar (.dae, .stl, .obj, .dwg...).
- **Potencia completa**: `execute_ruby` ejecuta cualquier código de la SketchUp Ruby API para lo no cubierto por las 145 herramientas (con recetas listas en [docs/RECETAS_RUBY.md](docs/RECETAS_RUBY.md)).
- **Unidades flexibles**: todas las herramientas aceptan `unit` (`m`, `cm`, `mm`, `ft`, `in`); internamente SketchUp trabaja en pulgadas y la conversión es automática.
- **Mediciones trazables** (v1.7): `measure_entity`, `measure_selection`,
  `measure_geometry`, `get_model_measurements` y `validate_measurements`
  con contrato completo (persistent_id, método, confianza, advertencias);
  clasificación por partida con disciplina/planta/zona y exclusión
  `include=false`. El volumen solo se certifica con cáscara cerrada.
- **Cantidades constructivas** (v1.8): perfiles declarativos versionados
  (ADR-006: reglas como datos, nunca `eval`) — albañilería, hormigón,
  encofrado, pavimentos, pintura, carpintería, instalaciones y
  presupuesto. `run_quantity_takeoff` produce partidas trazables a sus
  entidades con parámetros con fuente/autor/fecha; `compare_measurement_
  snapshots` compara revisiones separando cambios de reglas de los
  geométricos; `export_qto_report` genera CSV/JSON/XLSX (bytes
  deterministas) escritos por el plugin con la política de archivos
  v1.6 y auditoría. Sin precios ni cuantías universales: los supuestos
  los aportas TÚ con fuente y vigencia.
- **Modelado arquitectónico** (v1.9): muros, suelos, losas, vigas,
  columnas (rectangulares o circulares), cubiertas planas y a dos
  aguas, escaleras macizas certificadas, habitaciones sin esquinas
  duplicadas, retículas de ejes, niveles de edificio y patrones de
  copias que heredan clasificación; `create_opening` abre huecos de
  puerta/ventana con resta booleana VERIFICADA y el muro resultante
  conserva su clasificación.
- **Calidad del modelo** (v1.9): auditorías de solo lectura
  (`validate_model`, `validate_solids`, `find_open_edges`,
  duplicados, componentes y materiales sin uso, estructura,
  complejidad) y `repair_model` con plan previo y autorización
  explícita (purgas, clasificación sugerida, borrados), todo
  deshacible en una sola operación. Motor booleano HÍBRIDO:
  nativo de Group (SketchUp Pro 8.0+) o CSG propio, con fallback
  siempre reportado ([docs/MOTOR_BOOLEANO.md](docs/MOTOR_BOOLEANO.md)).
- **Flujo profesional** (v1.10): `save_revision` congela el estado
  (mediciones + partidas con hashes) en un historial PERSISTENTE que
  detecta duplicados y manipulaciones; `compare_revisions` produce el
  informe de cambios por partida, planta y zona atribuyendo los
  cambios de reglas (§8.7); `compare_qto_profiles` compara tus reglas
  (valor Y procedencia); `export_revision_report` lo lleva a
  Markdown/JSON/CSV con auditoría. Biblioteca de SISTEMAS
  constructivos (muro con aberturas, habitación completa, forjado
  con vigas, estructura de plantas) en un solo Ctrl+Z, piezas
  clasificadas y enlazadas a sus perfiles de partidas.
  `generate_project_documentation` ensambla la documentación del
  proyecto SIN inventar nada, y `export_classification_schema` /
  `get_interop_status` publican la interoperabilidad honesta: lo
  probado, lo dependiente de la instalación y el mapeo IFC con su
  ALCANCE exacto (plan §5 de docs/INTEROPERABILIDAD.md EJECUTADO:
  `schema_validated` con lector independiente IfcOpenShell) SIN
  promesas BIM
  ([docs/INTEROPERABILIDAD.md](docs/INTEROPERABILIDAD.md)).
  `validate_ifc_mapping` ejecuta esa validación sobre el modelo vivo
  (opcional: `pip install 'sketchup-mcp-server[ifc]'`).

## Componentes del repositorio

| Carpeta | Contenido |
| --- | --- |
| `plugin/` | Complemento Ruby para SketchUp (se instala como `.rbz`) — servidor TCP + HTTP/HTTPS con token, 122 comandos, panel de estado y administración |
| `server/` | Servidor MCP en Python (FastMCP), publicable en PyPI — 145 herramientas, bridge TCP/HTTP(S) con heartbeat y cancelación |
| `clients/` | Configs listos para Claude Desktop, opencode, cliente remoto (LAN) y cualquier cliente MCP |
| `tests/` | Mock de SketchUp en Ruby + 514 tests Python (carga del plugin, protocolo E2E, bridge, MCP stdio, v1.1.0–v1.10.0; v1.7: mediciones trazables; v1.8: cantidades declarativas; v1.9: arquitectura y auditoría; v1.10: revisiones comparables, sistemas constructivos, documentación, interop y validación IFC §5) y 160 en Ruby puro (motor booleano + corpus híbrido + contratos v1.9 + panel/cancelación/TLS + panel de administración; desde v1.10.1 el mock es fiel a la API real: ComponentInstance sin `#entities`) |
| `docs/` | Arquitectura, catálogo de herramientas, recetas Ruby y guías de publicación (PyPI, Extension Warehouse) |

## Instalación (Windows 11 + SketchUp Pro 2024/2026)

Requisitos: SketchUp **Pro** de escritorio (2024 o 2026), Python 3.10+ con `pip` en el PATH y acceso a GitHub. Plugin y servidor deben quedar en la **misma versión** (desde v1.6 hablan el protocolo autenticado v2).

> **Atajo — deja que tu propia IA lo instale:** si ya usas un agente de IA en tu IDE (opencode, Claude Code, Cursor, Windsurf, VS Code Copilot…), copia el prompt de **[clients/PROMPT_CONEXION_IA.md](clients/PROMPT_CONEXION_IA.md)** y pégalo como mensaje: el agente consulta la última release, descarga los artefactos, instala el servidor y escribe su propia configuración, pidiéndote únicamente los pasos que requieren la GUI de SketchUp.

### 1. Descargar

De la [última Release](https://github.com/Reidel-GodOfWar/sketchup-mcp/releases/latest):

- `sketchup_mcp_plugin-X.Y.Z.rbz` — plugin de SketchUp.
- `sketchup_mcp_server-X.Y.Z-py3-none-any.whl` — servidor MCP (Python).

Cada release incluye `SHA256SUMS.txt` y el SBOM por si quieres verificar la integridad antes de instalar.

### 2. Instalar el plugin en SketchUp

Opción A — desde la interfaz:
1. Abre SketchUp Pro.
2. Menú **Extensiones → Extension Manager** (o *Window → Extension Manager*).
3. Pulsa **Install Extension** y selecciona el `.rbz` descargado en el paso 1.
4. Acepta el aviso de seguridad (es código local y de código abierto; ver «Firma digital» más abajo).
5. Reinicia SketchUp. El servidor TCP arranca solo (127.0.0.1:9871, autostart activado por defecto) y se crea el cliente `default` con sus credenciales.

Opción B — manual: descomprime el `.rbz` en
`C:\Users\<tu-usuario>\AppData\Roaming\SketchUp\SketchUp 2024\SketchUp\Plugins\`
(ajusta `2024`/`2026` a tu versión instalada).

### 3. Instalar el servidor MCP (Python 3.10+)

Sin clonar el repo — instala el wheel de la release:

```powershell
pip install sketchup_mcp_server-X.Y.Z-py3-none-any.whl
python -m sketchup_mcp_server --version    # debe imprimir la misma X.Y.Z del .rbz
```

O desde el código fuente:

```powershell
git clone https://github.com/Reidel-GodOfWar/sketchup-mcp.git
cd sketchup-mcp\server
pip install -e .        # o: pip install -r requirements.txt
```

### 4. Conectar tu cliente IA

El servidor habla **stdio** (MCP estándar) y sirve a cualquier cliente compatible. **En la misma máquina no copias credenciales** (v1.6.2+): el servidor autodescubre el almacén del plugin y usa su cliente `default`. Solo necesitas `SKETCHUP_MCP_CLIENT_ID` y `SKETCHUP_MCP_SECRET` si el cliente corre en otra máquina o quieres otro perfil: el secreto lo muestra SketchUp en **Extensiones → SketchUp MCP → Seguridad y clientes → Ver credenciales de un cliente...**.

Configuración mínima local (formato `mcpServers` de Claude Desktop, Cursor, Windsurf y clientes genéricos):

```json
{
  "mcpServers": {
    "sketchup": {
      "command": "python",
      "args": ["-m", "sketchup_mcp_server"],
      "env": { "SKETCHUP_MCP_PORT": "9871" }
    }
  }
}
```

Dónde va esa configuración según el cliente (ejemplos listos para copiar en [`clients/`](clients/)):

| Cliente | Archivo / método |
| --- | --- |
| Claude Desktop | `%APPDATA%\Claude\claude_desktop_config.json` — [ejemplo](clients/claude_desktop_config.json) |
| opencode | `opencode.json` del proyecto o `~/.config/opencode/opencode.json` (global) — formato `mcp.servers`, [ejemplo](clients/opencode_config.json) |
| Claude Code | `claude mcp add sketchup -- python -m sketchup_mcp_server`, o `.mcp.json` del proyecto |
| Cursor | `~/.cursor/mcp.json` (global) o `.cursor/mcp.json` (proyecto) |
| Windsurf | `~/.codeium/windsurf/mcp_config.json` |
| Otro cliente MCP | formato genérico — [ejemplo](clients/generic_mcp_config.json) |

Guía completa con perfiles, variables de entorno y casos de error: [clients/README.md](clients/README.md) y [docs/MIGRACION_V160.md](docs/MIGRACION_V160.md). Para controlar SketchUp **desde otra máquina** de la LAN, sigue la sección siguiente (transporte HTTP con token).

### 5. Verificar

1. En SketchUp: **Extensiones → SketchUp MCP → Estado del servidor** (debe decir ACTIVO, puerto 9871).
2. En tu cliente IA: *"Haz ping a SketchUp"* → debe responder `connected: true`.
3. Prueba: *"Crea un cubo de 2 metros de lado en el origen"*.
4. *"¿Qué versiones hay?"* → `get_versions` debe devolver la misma versión en plugin y servidor.

## Control desde otra máquina (LAN) — opcional, v1.4

Por defecto todo es local (127.0.0.1). Si quieres controlar SketchUp desde
**otro equipo de tu red** (p. ej. un servidor con la IA):

1. **En el equipo con SketchUp**: *Extensiones → SketchUp MCP → Servidor HTTP
   (LAN) → Activar servidor HTTP*. La primera vez se genera un **token** de
   acceso (mínimo 8 caracteres; consúltalo en *Ver dirección y token...*).
2. **En el equipo con el cliente IA**: añade a la config del servidor MCP
   (o a las variables de entorno) el transporte HTTP y el token:

```json
{
  "mcp": {
    "sketchup": {
      "type": "local",
      "command": ["python", "-m", "sketchup_mcp_server",
                  "--sketchup-transport", "http",
                  "--sketchup-host", "192.168.1.50",
                  "--sketchup-token", "TU-TOKEN"],
      "enabled": true
    }
  }
}
```

   Equivalente con variables de entorno: `SKETCHUP_MCP_TRANSPORT=http`,
   `SKETCHUP_MCP_HOST=192.168.1.50`, `SKETCHUP_MCP_TOKEN=TU-TOKEN`.
3. **Protocolo**: `GET /health` (comprobación de vida, sin token) y
   `POST /command` con cabecera `Authorization: Bearer <token>` y cuerpo
   `{"id", "command", "args", "progress"}`; la respuesta es JSON-lines en
   streaming con notificaciones de progreso. Ejemplo rápido:

```bash
curl http://192.168.1.50:9872/health
curl -X POST http://192.168.1.50:9872/command \
  -H "Authorization: Bearer TU-TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"id": 1, "command": "ping", "args": {}}'
```

**Seguridad**: el servidor HTTP exige token (comparación por digest SHA-256)
   y **no arranca sin uno**. Desde v1.5 puedes activar **HTTPS/TLS real**:

4. **HTTPS (opcional, v1.5)**: en el equipo con SketchUp, *Servidor HTTP
   (LAN) → Activar HTTPS (certificado propio)*. El plugin genera un
   certificado autofirmado (RSA-2048, 10 años, válido para hostname + IPs
   locales) y el servidor pasa a `https://`. En el cliente añade
   `--sketchup-tls`; para verificación estricta copia el `.crt` (ruta en
   *Ver dirección y token...*) y configúralo con `--sketchup-cafile` (o
   `SKETCHUP_MCP_CAFILE`). Sin cafile se confía en el certificado (LAN de
   confianza — el token sigue siendo obligatorio). TLS 1.2+ mínimo.

   El transporte TCP local sigue intacto y es el predeterminado.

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
> - "¿Qué documentos tengo abiertos y cuál está activo?" → `list_models`
> - "Cierra este documento sin guardar" → `close_model` (con `force`)
> - "¿Cómo va la conexión con SketchUp?" → `get_bridge_status`
> - "Abre el panel de estado en SketchUp" → `show_status_panel`
> - "Para, cancela lo que estás haciendo" → `cancel_operation` (revierte el modelo)

La IA ve la lista de herramientas con sus descripciones y decide qué llamar; tú puedes dirigirla paso a paso. Todo lo que haga queda en el historial de deshacer de SketchUp.

## Seguridad

**v1.6.0 — Security Foundation** (detalle completo en
[`docs/SEGURIDAD.md`](docs/SEGURIDAD.md)):

- **Ningún transporte acepta comandos anónimos**: el TCP local usa un
  handshake desafío-respuesta **HMAC-SHA256** con clave de sesión, y cada
  mensaje viaja firmado con **secuencia monotónica** (imposible repetir o
  modificar sin que se detecte). Credenciales por cliente con revocación
  individual, almacenadas con permisos 0600 y **fallo cerrado** si el
  almacén está corrupto.
- **Autorización central en Ruby antes de cada comando** (y de cada paso
  de un `batch`): 16 permisos y 4 perfiles (`observador`, `modelador`,
  `editor`, `admin`) — da a cada cliente lo justo.
- **`execute_ruby` deshabilitado por defecto** y con doble puerta:
  permiso del cliente + activación local del usuario (con advertencia);
  cada uso queda auditado (hash del código, nunca el código).
- **Políticas de archivos**: raíces permitidas de lectura/exportación,
  traversal y symlinks bloqueados, y sobrescribir archivos exige
  `"overwrite": true` + permiso `files.overwrite`.
- **Auditoría persistente** JSONL con **cadena de hashes** y rotación:
  quién, qué, cuánto duró y qué se denegó — sin secretos jamás.
- Servidor TCP en **127.0.0.1**; HTTP de LAN con **token** + validación
  **anti DNS rebinding** + **TLS opcional** + límites de conexión
  (v1.5.1) e identidad vinculada con permisos propios.
- **Cadena de suministro**: `fastmcp` fijado y auditado con `pip-audit`
  en CI, Dependabot y **SBOM + SHA256SUMS en cada Release**.
- El bridge mantiene un **heartbeat** (ping cada 15 s por defecto,
  configurable con `SKETCHUP_MCP_HEARTBEAT`; `0` lo desactiva) que detecta
  caídas de SketchUp y reconecta (re-autenticando) automáticamente.
- Las operaciones se agrupan como operaciones deshacibles; Ctrl+Z revierte cualquier cambio. Las operaciones largas (batch, booleanas) se pueden **cancelar** y el modelo revierte atómicamente.
- Un **modo legado** sin autenticar existe solo como opt-in local,
  registrado en auditoría y desactivado por defecto, para migrar clientes
  antiguos (ver `docs/MIGRACION_V160.md`).

### Firma digital (eliminar el aviso de «extensión sin firma»)

Este repositorio distribuye el `.rbz` por GitHub, por lo que SketchUp lo
muestra como *unsigned / sin firmar*. Eso es solo un aviso: con la política
de carga por defecto (**Unrestricted**) la extensión instala y funciona
igual. Para que aparezca como firmada hay que pasar por Trimble — la guía
completa, paso a paso y en español, está en
[docs/EXTENSION_WAREHOUSE.md](docs/EXTENSION_WAREHOUSE.md). Resumen:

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
ruby tests/test_solid_ops_v14.rb      # fusión coplanaria + curvas densas

# E2E con mock de SketchUp (requiere ruby)
RUBY_BIN=ruby python tests/test_e2e_protocol.py
RUBY_BIN=ruby python tests/test_mcp_stdio.py
RUBY_BIN=ruby python tests/test_e2e_extras.py
RUBY_BIN=ruby python tests/test_mcp_extras.py
RUBY_BIN=ruby python tests/test_e2e_v13.py   # booleanas + $ref
RUBY_BIN=ruby python tests/test_mcp_v13.py   # ciclo MCP v1.3.0
RUBY_BIN=ruby python tests/test_e2e_v14.py   # progreso, HTTP+token, multi-modelo, fusión
RUBY_BIN=ruby python tests/test_mcp_v14.py   # ciclo MCP v1.4.0 + progressToken
RUBY_BIN=ruby python tests/test_e2e_v15.py   # cancelación TCP/HTTP, HTTPS/TLS, panel
ruby tests/test_panel_v15.rb                 # panel, cancelación, certificado (unitarios)
python tests/test_templates.py               # plantillas (sin mock)

# Reempaquetar el .rbz tras cambiar el plugin
bash scripts/build_rbz.sh
```

Consulta [CHANGELOG.md](CHANGELOG.md) y [ROADMAP.md](ROADMAP.md) para ver qué cambió y qué viene.

514 tests Python cubren el protocolo JSON-lines, la conversión de unidades, el
ciclo MCP completo (initialize / tools/list / tools/call, recursos, prompts y
notificaciones de progreso), la carga del plugin y las novedades de v1.1.0–v1.10.0
(fixes, batch + $ref, follow me, matrices, selección avanzada, cotas, secciones,
estilos, sombras, render, biblioteca de componentes, paginación, regresión
UTF-8, operaciones booleanas, plantillas paramétricas, transporte HTTP con
token, multi-modelo, heartbeat, cancelación cooperativa, HTTPS/TLS y panel de
estado; seguridad v1.6, mediciones v1.7, cantidades v1.8, arquitectura y
auditoría v1.9, revisiones comparables, sistemas constructivos, documentación
e interoperabilidad con validación IFC v1.10). Las suites Ruby suman 160 tests
en Ruby puro (volúmenes analíticos exactos, handshake y permisos, corpus de
mediciones, motor booleano híbrido, cancelación, certificado TLS y paneles de
estado/administración).

## Limitaciones actuales

- Requiere SketchUp **Pro de escritorio** (la versión web/Free no soporta Ruby).
- `get_view_screenshot` devuelve la ruta del PNG por defecto; con `include_image=True` añade la imagen en base64 (para clientes con visión; se omite si pesa > 8 MB).
- `undo`/`redo` usan acciones por nombre (`editUndo`/`editRedo`), por lo que funcionan igual en Windows y macOS.
- Las operaciones booleanas requieren grupos/componentes cerrados (manifold; SketchUp los marca como «Sólido» en Entity Info). Un corte que atraviese exactamente un agujero de una cara es un caso degenerado: el resultado se reporta como no-manifold para que la IA pueda deshacer y reintentar con sólidos más simples (más recetas en [docs/RECETAS_RUBY.md](docs/RECETAS_RUBY.md)).
- Multi-modelo: la Ruby API no garantiza el cambio de documento activo en todas las versiones/plataformas; `activate_model` lo intenta por cascada y, si no es posible, responde con las alternativas (enfocar la ventana del modelo, `open_model`, o ejecutar el plugin en la instancia que tiene ese modelo).

## Acerca del desarrollador

**Reidel Alcantara Castellano** — desarrollador independiente.

- GitHub: <https://github.com/Reidel-GodOfWar>
- Repositorio: <https://github.com/Reidel-GodOfWar/sketchup-mcp>
- Contacto: reidelalcantarac@gmail.com

El mismo dato aparece en el propio plugin: *Extensiones → SketchUp MCP → Acerca
de SketchUp MCP*, y en los metadatos de la extensión (Extension Manager).

## Licencia

MIT — código abierto, úsalo y modifícalo libremente.
