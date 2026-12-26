# sketchup-mcp-server

[![CI](https://github.com/Reidel-GodOfWar/sketchup-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/Reidel-GodOfWar/sketchup-mcp/actions)
[![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-blue.svg)](../LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org)

Servidor **MCP (Model Context Protocol)** que expone **SketchUp Pro
2024/2026** a cualquier cliente IA compatible: Claude Desktop, opencode,
Zed, Cursor, Continue...

Controla SketchUp con lenguaje natural: crea cajas, paredes y cubiertas,
hace **operaciones booleanas** (unión/resta/intersección), usa
**plantillas paramétricas** (casa, mesa, escalera, valla...), matrices de
copias, cotas, secciones, estilos y sombras — todo deshacible con un
Ctrl+Z y con **cancelación cooperativa** de las operaciones largas.

## Arquitectura

    Cliente IA (Claude Desktop, opencode, ...)
        ↕  MCP (stdio / HTTP-SSE) — este paquete
    Puente TCP JSON-lines en 127.0.0.1:9871 (local)
        ↕  o HTTP/HTTPS con token (LAN, v1.4/v1.5)
    Plugin Ruby dentro de SketchUp (sketchup_mcp.rb + server.rb + http_server.rb)
        ↕  SketchUp Ruby API (hilo principal)

- **133 herramientas MCP** sobre **122 comandos Ruby**.
- Conversión de unidades integrada (`in`, `ft`, `mm`, `cm`, `m`).
- Notificaciones de progreso por paso en `run_batch`.
- Heartbeat con reconexión automática si SketchUp se cierra.
- **v1.5**: panel de estado en vivo dentro de SketchUp (HtmlDialog) y
  cancelación de operaciones largas (el modelo revierte atómicamente).

## Instalación

```powershell
pip install sketchup-mcp-server
```

Requiere **Python 3.10+**. Además necesitas el **plugin de SketchUp**
(`.rbz`, un archivo): descárgalo de
[Releases](https://github.com/Reidel-GodOfWar/sketchup-mcp/releases) e
instálalo con *Extensiones → Administrar extensiones → Instalar extensión*
(o arrastra el `.rbz` a la ventana de SketchUp). La guía completa está en
el [README del repositorio](https://github.com/Reidel-GodOfWar/sketchup-mcp#readme).

## Uso

```powershell
# Transporte stdio (Claude Desktop, opencode, ...):
sketchup-mcp-server                 # o: python -m sketchup_mcp_server

# HTTP/SSE (otros clientes):
sketchup-mcp-server --transport http --port 8000

# SketchUp en otra máquina de la LAN (servidor HTTP con token activado
# en el plugin; v1.5: añade --sketchup-tls si activaste HTTPS):
sketchup-mcp-server --sketchup-transport http --sketchup-host 192.168.1.50 `
                    --sketchup-port 9872 --sketchup-token TU-TOKEN
```

Variables de entorno equivalentes: `SKETCHUP_MCP_TRANSPORT`, `SKETCHUP_MCP_HOST`,
`SKETCHUP_MCP_PORT`, `SKETCHUP_MCP_TOKEN`, `SKETCHUP_MCP_TLS`,
`SKETCHUP_MCP_CAFILE`, `SKETCHUP_MCP_HEARTBEAT`.

Ejemplo de configuración para un cliente MCP:

```json
{
  "mcp": {
    "sketchup": {
      "type": "local",
      "command": ["sketchup-mcp-server"],
      "enabled": true
    }
  }
}
```

## Desarrollo

```powershell
git clone https://github.com/Reidel-GodOfWar/sketchup-mcp
cd sketchup-mcp/server
pip install -e ".[dev]"
python -m pytest ../tests -q          # 211 tests Python + 50 Ruby (CI los exige)
```

## Licencia

MIT — © Reidel Alcantara Castellano.
