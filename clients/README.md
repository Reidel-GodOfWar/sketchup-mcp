# Configuración de clientes IA

Este servidor MCP usa el transporte **stdio** estándar, por lo que funciona
con cualquier cliente compatible con MCP (Claude Desktop, opencode, Zed,
Cursor, Continue, etc.).

Requisito previo en todos los casos:

```bash
cd server
pip install -e .        # o: pip install -r requirements.txt
```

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

## Variables de entorno

| Variable | Por defecto | Descripción |
| --- | --- | --- |
| `SKETCHUP_MCP_PORT` | `9871` | Puerto TCP del plugin dentro de SketchUp. Debe coincidir con el configurado en *Extensiones → SketchUp MCP → Cambiar puerto*. |

## Verificación rápida

1. Abre SketchUp Pro y activa el servidor: *Extensiones → SketchUp MCP → Iniciar servidor MCP*.
2. En tu cliente IA pregunta: *"Haz ping a SketchUp"* — debe responder `connected: true`.
3. Prueba: *"Crea una caja de 5×5×3 metros en SketchUp"* (la IA usará `add_box` con `unit="m"`).
4. Verifica la versión instalada: *"¿Qué versiones hay?"* — `get_versions` debe responder plugin `1.1.0`.
