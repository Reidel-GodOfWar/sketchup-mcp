"""tools_systems.py — Herramientas MCP de la biblioteca de sistemas
constructivos (v1.10.0).

Dos herramientas (ROADMAP §10: «bibliotecas de sistemas constructivos y
reglas»):

- ``list_construction_systems``: catálogo declarativo con parámetros,
  componentes y el enlace a las reglas (perfil de partidas
  recomendado + parámetros que el usuario debe aportar CON FUENTE).
- ``build_construction_system``: expande el sistema a un batch
  ATÓMICO encadenado con $ref+path (un solo paso de deshacer) y lo
  ejecuta; cada pieza nace clasificada (v1.7) con metadatos coherentes
  de planta/zona/sistema.
"""

from __future__ import annotations

from typing import Any

from .bridge import BridgeError, bridge
from .construction_systems import (
    SystemError,
    build_system_commands,
    list_systems,
)
from .core import mcp, unit_factor


@mcp.tool
def list_construction_systems() -> dict[str, Any]:
    """Catálogo de SISTEMAS CONSTRUCTIVOS: composiciones profesionales
    de varias piezas (muro+aberturas, habitación completa, forjado con
    vigas, estructura de plantas) en un solo paso de deshacer.

    Cada sistema declara: parámetros con rangos (en metros por
    defecto; build_construction_system convierte la unidad que pidas),
    los componentes v1.9 que ejecuta y el ENLACE A LAS REGLAS (perfil
    de cantidades recomendado y parámetros que deberás aportar con
    fuente). Úsalo antes de build_construction_system.
    """
    systems = list_systems()
    return {"systems": systems, "count": len(systems)}


@mcp.tool
def build_construction_system(
    system: str,
    params: dict[str, Any] | None = None,
    unit: str = "m",
) -> dict[str, Any]:
    """Construye un SISTEMA CONSTRUCTIVO completo (un solo Ctrl+Z).

    Ejecuta el batch atómico expandido por la biblioteca: cada pieza
    queda clasificada v1.7 (source tool:<...>, review_state confirmed)
    con los metadatos de planta/zona/sistema que pases, lista para
    medir (v1.7) y cuantificar (v1.8) sin pasos extra. Descubre los
    sistemas y sus parámetros con list_construction_systems.

    Args:
        system: Sistema a construir (muro_aberturas,
            habitacion_matriz, forjado_vigado, estructura_plantas).
        params: Parámetros del sistema (los ausentes usan su valor por
            defecto). Ejemplo: {"origin": [0,0,0], "length": 6,
            "windows_count": 3, "level": "N1", "zone": "Salón"}.
        unit: Unidad de las medidas de `params` (m, cm, mm, ft, in).

    Ejemplos:
        - build_construction_system("muro_aberturas",
            {"length": 6, "windows_count": 3, "level": "N1"})
        - build_construction_system("habitacion_matriz",
            {"width": 4, "depth": 3, "zone": "Dormitorio",
             "windows_count": 2})
        - build_construction_system("estructura_plantas",
            {"levels_count": 3, "level_height": 3.2})
    """
    try:
        factor = unit_factor(unit)
    except ValueError as exc:
        raise BridgeError(str(exc)) from exc
    expansion = build_system_commands(system, params, factor, unit)
    commands = expansion["commands"]
    pieces = expansion["pieces"]
    # El batch es ATÓMICO en el plugin (una sola operación deshacible,
    # v1.3): misma vía que cualquier herramienta de creación; los pasos
    # van encadenados con $ref+path, sin viajes de ida y vuelta.
    executed = bridge.call("batch", {"commands": commands})
    return {
        "system": system,
        "pieces": pieces,
        "executed": executed,
        "notes": [
            "Cada pieza quedó clasificada (v1.7) con los metadatos de "
            "planta/zona/sistema; entra en get_model_measurements sin "
            "pasos extra.",
            "Perfil de partidas recomendado: "
            f"{pieces.get('qto_profile')} — {pieces.get('qto_notes')}",
        ],
    }
