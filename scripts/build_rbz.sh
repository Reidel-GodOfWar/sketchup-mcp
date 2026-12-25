#!/bin/bash
# build_rbz.sh — Empaqueta el plugin SketchUp MCP como .rbz instalable.
#
# Un .rbz es un ZIP con la estructura:
#   sketchup_mcp.rb
#   sketchup_mcp/main.rb
#   sketchup_mcp/server.rb
#   ... (todo lo que hay en plugin/)
#
# Usa `zip` si está disponible (CI/Linux/macOS) y si no recurre a Python
# (Git Bash en Windows no incluye zip, pero sí Python, requisito del servidor).

set -euo pipefail

PLUGIN_DIR="$(cd "$(dirname "$0")/../plugin" && pwd)"
OUT_DIR="${1:-dist}"
NAME="sketchup_mcp_plugin"
# Fuente única de verdad: la versión vive en plugin/sketchup_mcp.rb y aquí
# se lee de ella. Así el nombre del .rbz nunca se desincroniza del plugin
# (v1.6.0 la tenía hardcodeada y se desincronizó en el sync de v1.6.1).
VERSION="$(sed -n "s/^[[:space:]]*VERSION = '\(.*\)'\.freeze/\1/p" \
  "$PLUGIN_DIR/sketchup_mcp.rb")"
if [ -z "$VERSION" ]; then
  echo "ERROR: no se pudo leer VERSION desde plugin/sketchup_mcp.rb" >&2
  exit 1
fi

mkdir -p "$OUT_DIR"
OUT="$OUT_DIR/${NAME}-${VERSION}.rbz"
rm -f "$OUT"

# Ruta absoluta de salida (el cd siguiente rompería una ruta relativa).
OUT_ABS="$(cd "$OUT_DIR" && pwd)/${NAME}-${VERSION}.rbz"

# El zip debe crearse desde dentro de plugin/ para que las rutas sean relativas.
cd "$PLUGIN_DIR"

if command -v zip >/dev/null 2>&1; then
  # Los certificados TLS generados en el equipo del usuario NO van en el
  # .rbz (se crean al activar HTTPS en el menú del plugin).
  zip -r -q "$OUT_ABS" sketchup_mcp.rb sketchup_mcp/ \
    -x "sketchup_mcp/certs/*" -x "sketchup_mcp/certs/"
  echo "Creado: $OUT (con zip)"
  if command -v unzip >/dev/null 2>&1; then
    unzip -l "$OUT_ABS"
  fi
else
  python3 - "$OUT_ABS" <<'PYEOF'
import os
import sys
import zipfile

out = sys.argv[1]
# El CWD ya es plugin/ (cd arriba): las rutas del zip son relativas a él.
# Se excluye certs/ (certificados TLS generados localmente, no del plugin).
entries = ['sketchup_mcp.rb'] + sorted(
    os.path.join(dirpath, name)
    for dirpath, _dirnames, filenames in os.walk('sketchup_mcp')
    for name in filenames
    if 'certs' not in os.path.relpath(dirpath, 'sketchup_mcp').split(os.sep)
)
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
    for entry in entries:
        zf.write(entry, entry)
        print(f'  añadido: {entry}')
print(f'Creado: {out} (con Python)')
with zipfile.ZipFile(out) as zf:
    bad = zf.testzip()
    if bad:
        raise SystemExit(f'Entrada corrupta: {bad}')
    print(f'Integridad OK — {len(zf.namelist())} archivos')
PYEOF
fi
