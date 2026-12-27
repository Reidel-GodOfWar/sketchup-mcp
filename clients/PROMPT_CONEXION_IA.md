# Prompt de autoconexión para agentes de IA

Objetivo: que el agente de IA de tu IDE (opencode, Claude Code, Cursor,
Windsurf, VS Code Copilot, Zed, Continue…) **instale y conecte él solo** el
servidor MCP de SketchUp, pidiéndote únicamente lo que de verdad requiere tu
mano (instalar el `.rbz` desde la GUI de SketchUp y reiniciar el cliente).

**Cómo se usa:** copia el bloque de abajo **completo** y pégalo como mensaje
para tu agente, en el **mismo equipo Windows donde está instalado SketchUp
Pro 2024/2026**. El agente consulta la última release, descarga los
artefactos, instala el wheel y escribe su propia configuración con el
formato correcto de su entorno.

> Si el cliente IA va a correr en **otra máquina** distinta a la de SketchUp,
> añade al prompt esta línea: «El SketchUp está en otra máquina: IP `<…>`,
> token HTTP `<…>`» — el agente usará el transporte HTTP con token
> ([`remote_http_config.json`](remote_http_config.json)).

> El plugin no se puede instalar de forma automatizada: SketchUp solo carga
> `.rbz` desde su propia GUI (Extension Manager). El agente te dará los
> pasos exactos y esperará tu confirmación.

---

## El prompt (copia desde aquí)

```text
Eres el agente de IA de este IDE y vas a instalar y conectar el servidor
MCP "sketchup-mcp" (https://github.com/Reidel-GodOfWar/sketchup-mcp),
que conecta clientes IA con SketchUp Pro 2024/2026 (Windows) para modelar
3D con lenguaje natural. Trabaja paso a paso y pídeme confirmación cuando
se necesite mi mano. NO inventes datos: si falta algo, pregúntame.

CONTEXTO DEL PROYECTO (datos verificados; apréndelos antes de actuar)
- Distribución: solo GitHub Releases (NO está en PyPI; "pip install
  sketchup-mcp-server" fallará). Consulta la última versión con:
  curl -s https://api.github.com/repos/Reidel-GodOfWar/sketchup-mcp/releases/latest
  y lee "tag_name" y la lista "assets" (nombres y browser_download_url).
  Cada versión X.Y.Z publica:
  * sketchup_mcp_plugin-X.Y.Z.rbz  (plugin de SketchUp)
  * sketchup_mcp_server-X.Y.Z-py3-none-any.whl  (servidor MCP de Python)
- Arquitectura: cliente IA → (stdio) → servidor Python
  "sketchup_mcp_server" → (TCP 127.0.0.1:9871) → plugin Ruby dentro de
  SketchUp. Requiere SketchUp PRO de escritorio (la versión web/Free no
  soporta Ruby) con el servidor ACTIVO (autostart por defecto).
- Versiones: plugin y servidor DEBEN quedar en la misma versión (desde
  v1.6 hablan el protocolo autenticado v2). Si el ping conecta pero los
  comandos fallan, casi seguro hay desajuste de versiones: reinstala el
  wheel de la última release.
- Credenciales (v1.6.2+): en ESTA misma máquina no se configuran: el
  servidor autodescubre el almacén del plugin (~/.sketchup_mcp/security
  o el %APPDATA% de SketchUp) y usa su cliente "default". Solo para otra
  máquina u otro perfil se ponen SKETCHUP_MCP_CLIENT_ID y
  SKETCHUP_MCP_SECRET (los muestra SketchUp en Extensiones → SketchUp
  MCP → Seguridad y clientes → Ver credenciales de un cliente...).
- Herramientas MCP útiles para ti: "ping" (eco), "get_versions"
  (versiones de plugin y servidor), "add_box" (crear caja),
  "get_bridge_status" y "get_server_status" (diagnóstico).

TAREAS (en orden)
1. Infórmame antes de tocar nada: qué cliente/IDE eres, mi SO, y las
   versiones de Python (python --version) y pip detectadas. Si Python
   < 3.10 o no existe, detente y avísame; no sigas.
2. Descarga a la carpeta Descargas del usuario el .rbz y el .whl de la
   ÚLTIMA release (usa las URLs de "assets" del paso anterior; en
   PowerShell: Invoke-WebRequest <url> -OutFile <destino>). No descargues
   versiones viejas.
3. Plugin de SketchUp: no puedes instalarlo tú (requiere la GUI de
   SketchUp). Indícame exactamente estos pasos y ESPERA mi confirmación:
   abrir SketchUp Pro → menú Extensiones → Extension Manager →
   Install Extension → seleccionar sketchup_mcp_plugin-X.Y.Z.rbz (está
   en Descargas) → aceptar el aviso de seguridad → reiniciar SketchUp.
   Si ya lo tuviera instalado, lo verificaremos después con
   "¿qué versiones hay?" y omitiré estos pasos.
4. Instala el servidor con el wheel descargado: pip install <ruta-al-.whl>
   (si prefieres un venv, créalo y usa SU python en la configuración del
   paso 5). Verifica con:
   python -m sketchup_mcp_server --version
   y comprueba que coincide con el .rbz que instalé.
5. Regístrate como cliente: localiza tu PROPIO archivo de configuración
   y añade SOLO el bloque de este servidor (no toques nada más del
   archivo: ni otros servidores MCP, ni modelos, ni permisos):
   - Claude Desktop: %APPDATA%\Claude\claude_desktop_config.json →
     "mcpServers" → "sketchup" → { "command", "args", "env" }.
   - Claude Code: ejecuta
     claude mcp add sketchup --scope user -- python -m sketchup_mcp_server
     (o crea .mcp.json en la raíz del proyecto con "mcpServers").
   - opencode: opencode.json del proyecto o
     ~/.config/opencode/opencode.json (global), con "$schema":
     "https://opencode.ai/config.json" → "mcp" → "servers" →
     "sketchup" → { "type": "local", "command": [...], "enabled": true,
     "environment": {...} }.
   - Cursor: ~/.cursor/mcp.json (global) o .cursor/mcp.json (proyecto)
     → "mcpServers" → "sketchup" → { "command", "args", "env" }.
   - Windsurf: ~/.codeium/windsurf/mcp_config.json → "mcpServers".
   - VS Code (Copilot Chat / agent mode): .vscode/mcp.json → "servers"
     → "sketchup" → { "type": "stdio", "command", "args", "env" }.
   - Zed: settings.json → "context_servers" → "sketchup" →
     { "command": [...], "env" }.
   - Otro cliente: formato genérico "mcpServers" → "sketchup" →
     { "command", "args", "env" }.
   Configuración base LOCAL (sin credenciales, misma máquina):
   command: "python" (o la ruta completa del python/venv que instaló el
   wheel), args: ["-m", "sketchup_mcp_server"],
   env: { "SKETCHUP_MCP_PORT": "9871" }.
   Solo si te lo pido para OTRA máquina: añade al env
   "SKETCHUP_MCP_TRANSPORT": "http", "SKETCHUP_MCP_HOST": "<IP>", y
   "SKETCHUP_MCP_TOKEN": "<token>" (o clientId/secret si te los doy).
6. Verifica y reporta:
   a. Pídeme reiniciar el cliente (o recargar la ventana) para que
      cargue el MCP y dime cómo hacerlo en mi entorno.
   b. Con las herramientas ya cargadas: "haz ping a SketchUp" → debe
      responder connected:true. "¿qué versiones hay?" → get_versions:
      plugin y servidor en la MISMA versión. "crea un cubo de 2 metros
      de lado en el origen" → debe aparecer en mi SketchUp.
   c. Si algo falla: pregunta "¿cómo va la conexión con SketchUp?" →
      get_bridge_status, y comprueba en SketchUp el menú Extensiones →
      SketchUp MCP → Estado del servidor (ACTIVO, puerto 9871).
      Reporta el diagnóstico ANTES de reintentar; no reinstales en
      bucle ni cambies la configuración de otros servidores.

REGLAS OBLIGATORIAS
- No inventes secretos, tokens, IPs, puertos ni versiones: pídemelos.
- Escribe solo la configuración de este servidor MCP en el archivo.
- Plugin y servidor en la MISMA versión antes de declarar éxito.
- No borres el .rbz ni el .whl descargados; dime sus rutas.
- Reporta al final: versión instalada, archivo(s) de configuración
  escritos, resultado del ping, pasos que quedaron en mi mano y
  cualquier limitación encontrada.
```

(hasta aquí — no copies esta línea)

---

## Qué queda siempre en tu mano

| Paso | Por qué |
| --- | --- |
| Instalar el `.rbz` en SketchUp | SketchUp solo carga extensiones desde su propia GUI (Extension Manager); no hay instalación por CLI. |
| Aceptar el aviso de «extensión sin firma» | Política de SketchUp; el aviso es normal (código abierto y auditable en el repo). |
| Reiniciar el cliente / recargar la ventana | Los clientes cargan la configuración MCP al arrancar. |
| (Solo modo remoto) Copiar el secreto o token de SketchUp | Los muestra la UI del plugin; nunca viajan por la red. |

## Si algo falla después

- **Ping OK pero comandos fallan** → versiones desajustadas: reinstala el wheel de la última release y verifica con `get_versions`.
- **«No tiene credenciales»** → arranca SketchUp al menos una vez tras instalar el plugin (crea el cliente `default`) y actualiza el servidor a ≥ 1.6.2 (descubre `~/.sketchup_mcp/security`).
- **Puerto ocupado / servidor inactivo** → *Extensiones → SketchUp MCP → Estado del servidor*; el puerto por defecto es 9871 (`SKETCHUP_MCP_PORT` en la configuración si lo cambiaste).
- **Cliente en otra máquina** → guía completa de transporte HTTP, token y TLS en [README.md](../README.md) (sección «Control desde otra máquina») y [docs/MIGRACION_V160.md](../docs/MIGRACION_V160.md).
