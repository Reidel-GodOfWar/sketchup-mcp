"""tools_booleans.py — Herramientas de operaciones booleanas (v1.3.0).

unión / resta / intersección entre sólidos. v1.9.0: MOTOR HÍBRIDO —
la Ruby API de SketchUp Pro expone booleanas NATIVAS de Group desde
SU 8.0 (union/subtract/intersect); este plugin añade además su motor
CSG propio (solid_ops.rb), que funciona con grupos E instancias en
cualquier versión soportada. El parámetro `engine` elige el camino:

  • 'auto' (por defecto): nativo si la instalación lo expone Y ambos
    operandos son grupos; CSG en el resto. Si el resultado nativo no
    supera las invariantes comunes, se descarta y el CSG lo calcula
    (la respuesta reporta el fallback en engine_note/warnings).
  • 'native': exige el nativo (error claro si no es aplicable).
  • 'csg': motor propio siempre.

AMBOS caminos validan el resultado con las MISMAS invariantes
(manifold + volumen no degenerado) ANTES de tocar los operandos, y
las respuestas reportan el camino usado en engine_used.

Ambas entidades deben ser grupos o componentes que SketchUp reconozca
como sólidos (cerrados). Los operandos SOLO se borran si el resultado
supera la validación (v1.5.1); con keep_originals=True se conservan
siempre.
"""

from __future__ import annotations

from typing import Any

from .bridge import bridge
from .core import mcp

IN3_TO_M3 = 0.0254**3
IN3_TO_FT3 = 1.0 / 1728.0


def _with_volume_units(result: Any) -> Any:
    """Añade conversiones de volumen (in³ -> m³, ft³) si procede."""
    if isinstance(result, dict) and isinstance(result.get("volume"), (int, float)):
        v = float(result["volume"])
        result["volume_m3"] = round(v * IN3_TO_M3, 8)
        result["volume_ft3"] = round(v * IN3_TO_FT3, 6)
    return result


@mcp.tool
def boolean_union(entity_a: Any, entity_b: Any, keep_originals: bool = False,
                  result_name: str | None = None,
                  merge_faces: bool = True,
                  strict_validation: bool = True,
                  engine: str = "auto") -> dict[str, Any]:
    """Une dos sólidos en uno solo (como los Solid Tools de SketchUp).

    Fusiona grupo/componente A y B en un nuevo grupo; las partes
    solapadas se funden y las caras coincidentes desaparecen. Los
    originales se borran SOLO si el resultado supera la validación
    (keep_originals=False y strict_validation=True; Ctrl+Z lo devuelve
    todo).

    Args:
        entity_a: Primer sólido (entityID o {type, id}).
        entity_b: Segundo sólido.
        keep_originals: True para conservar los sólidos originales.
        result_name: Nombre opcional del grupo resultante.
        merge_faces: Fusionar las caras coplanarias del resultado (v1.4,
            por defecto sí: menos caras, modelo más limpio).
        strict_validation: Exigir que el resultado sea un sólido cerrado
            (manifold) antes de borrar los originales (v1.5.1, por
            defecto sí). Si falla, la operación entera se revierte y los
            operandos quedan intactos; el error explica cómo proceder.
            Con False el resultado se acepta y los originales también se
            conservan (respuesta con validated=false).
        engine: Motor de cálculo: 'auto' (nativo si está disponible y ambos
            son grupos, con fallback al CSG propio), 'native' (exige
            el nativo de Group, SU 8.0+ Pro) o 'csg' (motor propio
            siempre).

    Ejemplo: unir la tapa y el cuerpo de una caja, o dos edificios
    adosados en un único volumen.
    """
    return _with_volume_units(bridge.call("boolean_union", {
        "entity_a": entity_a, "entity_b": entity_b,
        "keep_originals": keep_originals, "result_name": result_name,
        "merge_faces": merge_faces, "strict_validation": strict_validation,
        "engine": engine,
    }))


@mcp.tool
def boolean_subtract(target: Any, tool: Any, keep_originals: bool = False,
                     result_name: str | None = None,
                     merge_faces: bool = True,
                     strict_validation: bool = True,
                     engine: str = "auto") -> dict[str, Any]:
    """Resta un sólido de otro: target menos tool (huecos y cavidades).

    Ideal para abrir huecos de puertas/ventanas en muros, vaciar
    interiores o crear molduras: el sólido `tool` talla el `target`.
    Las caras internas del hueco se generan volteadas (cavidad).

    Args:
        target: Sólido al que se le quita material.
        tool: Sólido que se resta (la "herramienta de corte").
        keep_originals: True para conservar los sólidos originales.
        result_name: Nombre opcional del grupo resultante.
        merge_faces: Fusionar las caras coplanarias del resultado (v1.4,
            por defecto sí: p. ej. la tapa de un hueco circular queda en
            UNA cara con agujero, no en decenas de gajos).
        strict_validation: Exigir un resultado manifold antes de borrar
            los originales (v1.5.1, por defecto sí); si falla, todo se
            revierte y el error explica cómo proceder.
        engine: Motor de cálculo: 'auto' (nativo si está disponible y ambos
            son grupos, con fallback al CSG propio), 'native' (exige
            el nativo de Group, SU 8.0+ Pro) o 'csg' (motor propio
            siempre).

    Ejemplo: muro (add_box en un grupo) menos caja de ventana cruzando el
    muro -> hueco pasante con jambas.
    """
    return _with_volume_units(bridge.call("boolean_subtract", {
        "entity_a": target, "entity_b": tool,
        "keep_originals": keep_originals, "result_name": result_name,
        "merge_faces": merge_faces, "strict_validation": strict_validation,
        "engine": engine,
    }))


@mcp.tool
def boolean_intersect(entity_a: Any, entity_b: Any, keep_originals: bool = False,
                      result_name: str | None = None,
                      merge_faces: bool = True,
                      strict_validation: bool = True,
                      engine: str = "auto") -> dict[str, Any]:
    """Intersección de dos sólidos: solo la parte común a ambos.

    Útil para recortar un volumen contra otro (p. ej. dejar solo la parte
    de un edificio que cae dentro de un solar).

    Args:
        entity_a: Primer sólido (entityID o {type, id}).
        entity_b: Segundo sólido.
        keep_originals: True para conservar los sólidos originales.
        result_name: Nombre opcional del grupo resultante.
        merge_faces: Fusionar las caras coplanarias del resultado (v1.4).
        strict_validation: Exigir un resultado manifold antes de borrar
            los originales (v1.5.1, por defecto sí). Nota: si los sólidos
            no se tocan, la intersección es vacía y NO se borra nada (la
            respuesta llega con empty=true y los originales intactos).
        engine: Motor de cálculo: 'auto' (nativo si está disponible y ambos
            son grupos, con fallback al CSG propio), 'native' (exige
            el nativo de Group, SU 8.0+ Pro) o 'csg' (motor propio
            siempre).
    """
    return _with_volume_units(bridge.call("boolean_intersect", {
        "entity_a": entity_a, "entity_b": entity_b,
        "keep_originals": keep_originals, "result_name": result_name,
        "merge_faces": merge_faces, "strict_validation": strict_validation,
        "engine": engine,
    }))
