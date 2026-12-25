"""core.py — Instancia FastMCP compartida y utilidades de unidades.

SketchUp trabaja internamente en PULGADAS (inches). Todas las herramientas
aceptan un parámetro `unit` para que la IA pueda expresar medidas en el
sistema que prefiera; aquí se convierten a pulgadas antes de enviarlas
al plugin Ruby.
"""

from __future__ import annotations

from fastmcp import FastMCP

mcp = FastMCP(
    "SketchUp",
    instructions=(
        "Control de SketchUp Pro (2024+) para modelado 3D guiado por IA. "
        "Requiere: SketchUp abierto + plugin 'SketchUp MCP' instalado y su "
        "servidor TCP activo (Extensiones → SketchUp MCP → Iniciar servidor). "
        "Convenciones: los entity_id pueden ser un entero (entityID de SketchUp) "
        "o un dict {type, id, parent}. Las coordenadas son [x, y, z] o {x, y, z} "
        "en el eje Z hacia arriba. Todas las medidas usan `unit` (por defecto "
        "pulgadas, unidad interna de SketchUp)."
    ),
)

# Factores de conversión a pulgadas (unidad interna de SketchUp).
UNIT_TO_INCHES = {
    "in": 1.0,
    "inch": 1.0,
    "inches": 1.0,
    "ft": 12.0,
    "feet": 12.0,
    "mm": 1.0 / 25.4,
    "cm": 10.0 / 25.4,
    "m": 1000.0 / 25.4,
    "meters": 1000.0 / 25.4,
}

VALID_UNITS = "in, ft, mm, cm, m"


def unit_factor(unit: str | None) -> float:
    """Factor de conversión de `unit` a pulgadas (1.0 si es None/in)."""
    if unit is None:
        return 1.0
    key = unit.lower().strip()
    if key not in UNIT_TO_INCHES:
        raise ValueError(f"Unidad inválida '{unit}'. Usa una de: {VALID_UNITS}")
    return UNIT_TO_INCHES[key]


# v1.7: unidades de SALIDA de medición. La base de longitud define la
# familia completa: 'm' → longitudes en m, áreas en m2, volúmenes en m3;
# 'ft2' → áreas en ft2 con longitudes en ft. El cálculo numérico lo hace
# el plugin Ruby (siempre en pulgadas internas con precisión completa);
# aquí solo se valida el vocabulario para fallar rápido con mensaje claro.
MEASUREMENT_BASES = ("mm", "cm", "m", "in", "ft")


def measurement_base(unit: str | None) -> str:
    """Valida la unidad de medición y devuelve la base de longitud.

    Acepta mm/cm/m/in/ft y área/volumen derivadas (m2, ft2, m3, cm3...).
    Devuelve la base ('m2' → 'm'); None → 'in' (unidad interna).
    """
    if unit is None:
        return "in"
    u = unit.lower().strip()
    if u in MEASUREMENT_BASES:
        return u
    if len(u) >= 2 and u[-1] in ("2", "3") and u[:-1] in MEASUREMENT_BASES:
        return u[:-1]
    raise ValueError(
        f"Unidad de medición inválida '{unit}'. Usa mm, cm, m, in, ft "
        "o área/volumen derivadas (m2, ft2, m3, cm3, ...)"
    )


def to_len(value: float, factor: float) -> float:
    """Convierte una magnitud al sistema interno (pulgadas)."""
    return float(value) * factor


def to_point(point, factor: float) -> list[float] | dict:
    """Convierte un punto {x,y,z} o [x,y,z] a pulgadas manteniendo su forma."""
    if isinstance(point, dict):
        return {
            "x": float(point.get("x", 0)) * factor,
            "y": float(point.get("y", 0)) * factor,
            "z": float(point.get("z", 0)) * factor,
        }
    if isinstance(point, (list, tuple)):
        return [float(v) * factor for v in point]
    raise ValueError(f"Punto inválido: {point!r} (usa [x,y,z] o {{x,y,z}})")
