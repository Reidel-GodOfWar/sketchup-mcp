#!/bin/bash
# build_rbz.sh — Empaqueta el plugin SketchUp MCP como .rbz instalable.
#
# Un .rbz es un ZIP con la estructura:
#   sketchup_mcp.rb
#   sketchup_mcp/main.rb
#   sketchup_mcp/server.rb
#   ... (todo lo que hay en plugin/)

set -euo pipefail

PLUGIN_DIR="$(cd "$(dirname "$0")/../plugin" && pwd)"
OUT_DIR="${1:-/home/z/my-project/download}"
NAME="sketchup_mcp_plugin"
VERSION="1.0.1"

mkdir -p "$OUT_DIR"
OUT="$OUT_DIR/${NAME}-${VERSION}.rbz"
rm -f "$OUT"

# El zip debe crearse desde dentro de plugin/ para que las rutas sean relativas.
cd "$PLUGIN_DIR"
zip -r -q "$OUT" sketchup_mcp.rb sketchup_mcp/

echo "Creado: $OUT"
unzip -l "$OUT"
