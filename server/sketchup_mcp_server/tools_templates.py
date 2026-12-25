"""tools_templates.py — Plantillas paramétricas (v1.3.0).

list_templates descubre el catálogo (con parámetros, defaults y rangos)
y build_from_template construye cualquier plantilla con una única
llamada batch atómica (un solo paso de deshacer).
"""

from __future__ import annotations

from typing import Any

from .bridge import BridgeError, bridge
from .core import mcp, unit_factor
from .templates import TemplateError, build_commands, catalog, validate_params


@mcp.tool
def list_templates() -> dict[str, Any]:
    """Catálogo de plantillas paramétricas disponibles.

    Devuelve, para cada plantilla, su descripción y sus parámetros con
    tipo, valor por defecto, rango válido (en metros) y descripción.
    Úsalo ANTES de build_from_template para descubrir qué se puede
    construir y con qué opciones.
    """
    items = catalog()
    return {"templates": items, "count": len(items)}


@mcp.tool
def build_from_template(template: str,
                        params: dict[str, Any] | None = None,
                        unit: str = "m",
                        position: list[float] | None = None) -> dict[str, Any]:
    """Construye una plantilla paramétrica en el modelo (un solo Ctrl+Z).

    Expande la plantilla a comandos base (grupos, cajas, booleanas,
    matrices) y los ejecuta con una única llamada batch atómica.
    Descubre las plantillas y sus parámetros con list_templates.

    Args:
        template: Nombre de la plantilla (casa, edificio, mesa, silla,
            escalera, valla, estanteria, marco).
        params: Parámetros de la plantilla (los que falten usan su valor
            por defecto). Ejemplo: {"plantas": 2, "techo": "dos_aguas"}.
        unit: Unidad de las medidas de `params` (m, cm, mm, ft, in).
        position: Offset [x, y, z] (en `unit`) para colocar el resultado.

    Ejemplos:
        - build_from_template("casa", {"plantas": 2, "ventanas": 3})
        - build_from_template("mesa", {"ancho": 2.0, "altura": 0.9})
        - build_from_template("valla", {"largo": 12, "alto": 1.5})
    """
    factor = unit_factor(unit)
    try:
        normalized = validate_params(template, params, factor, unit)
    except TemplateError as exc:
        # El mensaje ya lista las opciones válidas para que el modelo
        # cliente pueda autocorregirse en el siguiente intento.
        raise BridgeError(str(exc)) from exc

    pos = list(position) if position else [0.0, 0.0, 0.0]
    if len(pos) != 3 or not all(isinstance(v, (int, float)) for v in pos):
        raise BridgeError(
            f"'position' debe ser [x, y, z] numérico (recibió {position!r})")
    pos = [float(v) * factor for v in pos]

    commands = build_commands(template, normalized, pos)
    batch = bridge.call("batch", {"commands": commands})

    groups = [
        r["result"].get("name") or r["result"].get("definition")
        for r in batch.get("results", [])
        if isinstance(r.get("result"), dict)
        and r["result"].get("type") in ("group", "component")
    ]
    return {
        "template": template,
        "unit": unit,
        "position": pos,
        "commands_executed": batch.get("executed", 0),
        "groups_created": [g for g in groups if g],
        "batch": batch,
    }
