#!/usr/bin/env python3
"""generate_sbom.py — SBOM CycloneDX 1.5 de la Release (v1.6, cadena de
suministro).

Genera un inventario mínimo pero honesto, sin dependencias nuevas:
- Componente principal: plugin Ruby (sketchup_mcp, versión del plugin) con
  el hash SHA-256 del .rbz empaquetado.
- Componente: servidor Python (sketchup-mcp-server) con la versión de
  fastmcp fijada en requirements.txt.
- Componente: Ruby estándar usado en CI (3.4) y OpenSSL como primitiva
  criptográfica usada por el plugin (HMAC-SHA256 y TLS).

Uso: python scripts/generate_sbom.py <dist_dir> <out_json>
Escribe el SBOM en out_json y imprime el sha256 del .rbz por stdout.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    dist_dir, out_path = sys.argv[1], sys.argv[2]

    # Versión del plugin: la del .rbz presente en dist/.
    rbz = [f for f in os.listdir(dist_dir) if f.endswith(".rbz")]
    if not rbz:
        print(f"ERROR: no hay .rbz en {dist_dir}", file=sys.stderr)
        return 1
    rbz_path = os.path.join(dist_dir, rbz[0])
    rbz_hash = sha256_file(rbz_path)
    version = rbz[0].rsplit("-", 1)[1].removesuffix(".rbz")

    # fastmcp fijado en requirements.txt (línea fastmcp==X.Y.Z).
    fastmcp_version = "desconocida"
    req = os.path.join(os.path.dirname(__file__), "..", "server",
                       "requirements.txt")
    with open(req, encoding="utf-8") as f:
        for line in f:
            if line.strip().startswith("fastmcp=="):
                fastmcp_version = line.strip().split("==", 1)[1]
                break

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{time.time_ns()}-{version}",
        "version": 1,
        "metadata": {
            "timestamp": now,
            "component": {
                "type": "application",
                "name": "sketchup-mcp",
                "version": version,
                "description":
                    "Plugin Ruby de SketchUp + servidor MCP Python "
                    "(Model Context Protocol) con autenticación HMAC-SHA256, "
                    "autorización por permisos, auditoría encadenada y "
                    "políticas de archivos (v1.6 Security Foundation).",
                "licenses": [{"license": {"id": "MIT"}}],
                "purl": "pkg:github/Reidel-GodOfWar/sketchup-mcp@"
                        f"v{version}",
            },
        },
        "components": [
            {
                "type": "library",
                "name": "sketchup_mcp_plugin",
                "version": version,
                "purl": f"pkg:generic/sketchup_mcp_plugin@{version}",
                "hashes": [{"alg": "SHA-256", "content": rbz_hash}],
                "description":
                    "Plugin Ruby (.rbz) instalable en SketchUp Pro 2024+. "
                    "Hash del artefacto empaquetado por esta Release.",
            },
            {
                "type": "library",
                "name": "sketchup-mcp-server",
                "version": version,
                "purl": "pkg:pypi/sketchup-mcp-server@" + version,
                "description": "Servidor MCP (Python 3.10+) que expone las "
                               "herramientas a los clientes IA.",
            },
            {
                "type": "library",
                "name": "fastmcp",
                "version": fastmcp_version,
                "purl": f"pkg:pypi/fastmcp@{fastmcp_version}",
                "description": "Framework MCP del servidor (fijado en "
                               "requirements.txt; auditado con pip-audit en "
                               "CI).",
            },
            {
                "type": "framework",
                "name": "ruby",
                "version": "3.4",
                "description": "Ruby integrado de SketchUp 2024+ (3.2) y "
                               "usado en CI (3.4). El plugin requiere "
                               "openssl de la stdlib para HMAC-SHA256 y TLS.",
            },
        ],
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(sbom, f, indent=2, ensure_ascii=False)
    print(f"SBOM: {out_path}")
    print(f"rbz: {rbz[0]} sha256={rbz_hash}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
