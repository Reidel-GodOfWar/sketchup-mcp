# Configuración de clientes IA

Este servidor MCP usa el transporte **stdio** estándar, por lo que funciona
con cualquier cliente compatible con MCP (Claude Desktop, opencode, Zed,
Cursor, Continue, etc.).

Requisito previo en todos los casos:

```bash
cd server
pip install -e .        # o: pip install -r requirements.txt
```

## Credenciales (obligatorias desde la v1.6.0)

El plugin exige autenticación: copia el id y el secreto del cliente que
verás en **SketchUp → Extensiones → SketchUp MCP → Seguridad y clientes →
Ver credenciales de un cliente...** en las variables de entorno
`SKETCHUP_MCP_CLIENT_ID` y `SKETCHUP_MCP_SECRET` (todas las configs de
esta carpeta ya las incluyen como plantilla). Guía completa:
[`docs/MIGRACION_V160.md`](../docs/MIGRACION_V160.md).

## Claude Desktop (Windows)

Edita (o crea) el archivo:

```
%APPDATA%\Claude\claude_desktop_config.json
```

y copia el contenido de [`claude_desktop_config.json`](claude_desktop_config.json):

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

> Si `python` no está en el PATH del cliente, usa la ruta completa, p. ej.
> `"command": "C:/Python312/python.exe"` o la de tu entorno virtual
> (`C:/ruta/al/venv/Scripts/python.exe`).

Tras guardar, reinicia Claude Desktop por completo. Deberías ver el icono de
herramientas con "sketchup" disponible.

## opencode

Edita `.opencode.json` (proyecto) o `~/.config/opencode/opencode.json`:

```json
{
  "mcp": {
    "sketchup": {
      "type": "local",
      "command": ["python", "-m", "sketchup_mcp_server"],
      "enabled": true,
      "environment": { "SKETCHUP_MCP_PORT": "9871" }
    }
  }
}
```

(fuente: [`opencode_config.json`](opencode_config.json))

## Cualquier otro cliente MCP

Los clientes que siguen la especificación estándar usan el formato de
[`generic_mcp_config.json`](generic_mcp_config.json):

```json
{
  "servers": {
    "sketchup": {
      "command": "python",
      "args": ["-m", "sketchup_mcp_server"],
      "env": { "SKETCHUP_MCP_PORT": "9871" }
    }
  }
}
```

## Modo HTTP/SSE (avanzado)

Si tu cliente solo habla HTTP/SSE en lugar de stdio:

```bash
python -m sketchup_mcp_server --transport http --host 127.0.0.1 --port 8000
python -m sketchup_mcp_server --transport sse  --host 127.0.0.1 --port 8000
```

Y conecta el cliente a `http://127.0.0.1:8000/mcp` (o `/sse` según el cliente).

## Control remoto desde otra máquina (LAN, v1.4)

Si el cliente IA corre en **otro equipo** de tu red, usa el transporte HTTP
con token ([`remote_http_config.json`](remote_http_config.json)):

1. En el equipo con SketchUp: *Extensiones → SketchUp MCP → Servidor HTTP
   (LAN) → Activar servidor HTTP* (la primera vez se genera un token;
   consúltalo en *Ver dirección y token...*).
2. En el equipo del cliente: configura `--sketchup-transport http`,
   `--sketchup-host <IP-de-SketchUp>` y `--sketchup-token <token>`
   (puerto HTTP por defecto: 9872).

```json
{
  "mcpServers": {
    "sketchup": {
      "command": "python",
      "args": ["-m", "sketchup_mcp_server",
               "--sketchup-transport", "http",
               "--sketchup-host", "192.168.1.50",
               "--sketchup-token", "TU-TOKEN"]
    }
  }
}
```

> Seguridad: el token viaja sin cifrar por la LAN — úsalo solo en redes de
> confianza. El modo local TCP (por defecto) no está afectado.

## Variables de entorno

| Variable | Por defecto | Descripción |
| --- | --- | --- |
| `SKETCHUP_MCP_PORT` | `9871` | Puerto del plugin dentro de SketchUp (TCP local o HTTP remoto). Debe coincidir con el configurado en el menú del plugin. |
| `SKETCHUP_MCP_TRANSPORT` | `tcp` | Transporte hacia el plugin: `tcp` (local) o `http` (LAN con token). |
| `SKETCHUP_MCP_HOST` | `127.0.0.1` | Host del plugin (IP del equipo con SketchUp en modo remoto). |
| `SKETCHUP_MCP_TOKEN` | — | Token del servidor HTTP del plugin (modo remoto). |
| `SKETCHUP_MCP_HEARTBEAT` | `15` | Segundos entre pings del heartbeat (`0` lo desactiva). |

## Verificación rápida

1. Abre SketchUp Pro y activa el servidor: *Extensiones → SketchUp MCP → Iniciar servidor MCP*.
2. En tu cliente IA pregunta: *"Haz ping a SketchUp"* — debe responder `connected: true`.
3. Prueba: *"Crea una caja de 5×5×3 metros en SketchUp"* (la IA usará `add_box` con `unit="m"`).
4. Verifica la versión instalada: *"¿Qué versiones hay?"* — `get_versions` debe responder plugin `1.4.0`.
5. Diagnóstico de conexión: *"¿Cómo va la conexión con SketchUp?"* — `get_bridge_status` muestra transporte, último latido y caídas.
