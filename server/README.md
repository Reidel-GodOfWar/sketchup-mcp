# sketchup-mcp-server

Servidor MCP (Model Context Protocol) que expone **SketchUp Pro 2024/2026**
a cualquier cliente IA compatible (Claude Desktop, opencode, Zed, Cursor...).

Traduce las herramientas MCP a comandos de un plugin Ruby que corre dentro
de SketchUp (puente TCP local en `127.0.0.1:9871`), con conversión de
unidades (`in`, `ft`, `mm`, `cm`, `m`) incluida.

## Instalación

```powershell
pip install -e .          # desde esta carpeta (server/)
# o en el futuro: pip install sketchup-mcp-server
```

Requiere **Python 3.10+**. La documentación completa (instalación del
plugin SketchUp, configuración de clientes, catálogo de las 78
herramientas) está en el [README del repositorio](../README.md).

## Uso

```powershell
# Transporte stdio (Claude Desktop, opencode, ...):
python -m sketchup_mcp_server

# HTTP/SSE (otros clientes):
python -m sketchup_mcp_server --transport http --port 8000

# Puerto personalizado del plugin (por defecto 9871):
python -m sketchup_mcp_server --sketchup-port 9871
# o variable de entorno: SKETCHUP_MCP_PORT=9871
```

Ejemplo de configuración para un cliente MCP:

```json
{
  "mcp": {
    "sketchup": {
      "type": "local",
      "command": ["python", "-m", "sketchup_mcp_server"],
      "enabled": true
    }
  }
}
```

## Licencia

MIT — © Reidel Alcantara Castellano.
