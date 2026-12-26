"""construction_systems.py — Biblioteca de sistemas constructivos (v1.10.0).

Un SISTEMA CONSTRUCTIVO (ROADMAP §10: «bibliotecas de sistemas
constructivos y reglas») es una composición ATÓMICA de herramientas
arquitectónicas v1.9 con tres cosas que una herramienta suelta no da:

1. VARIAS piezas en un solo paso de deshacer (batch) encadenadas con
   $ref + path (extensión v1.10 de batch): muro → aberturas,
   habitación → puerta y ventanas, forjado → vigas de borde...
2. Metadatos v1.7 COHERENTES en todas las piezas (misma planta, zona y
   sistema constructivo), de modo que la cadena de mediciones
   (v1.7) y partidas (v1.8) las agrupe juntas SIN pasos extra.
3. ENLACE DECLARATIVO a las reglas: cada sistema declara el perfil
   de cantidades recomendado y los parámetros que el usuario debe
   aportar CON FUENTE (jamás valores inventados: §8.1).

Todo se expande a comandos base existentes: el motor de sistemas no
llama a la API de SketchUp ni conoce el bridge. La validación de
parámetros replica el contrato de las plantillas (templates.py):
rangos claros para que el cliente IA pueda autocorregirse.
"""

from __future__ import annotations

from typing import Any, Callable

IN_PER_M = 1000.0 / 25.4
# Margen de seguridad respecto a los extremos del muro al distribuir
# aberturas (en pulgadas; ~30 cm).
_EDGE_MARGIN = 0.30 * IN_PER_M


class SystemError(ValueError):
    """Sistema inexistente o parámetros inválidos."""


# ----------------------------------------------------------------------
# Especificación de parámetros (mismo contrato que templates.py)
# ----------------------------------------------------------------------

def _float_param(default: float, min_value: float, max_value: float,
                 desc: str, dim: bool = True) -> dict[str, Any]:
    return {"type": "float", "default": default, "min": min_value,
            "max": max_value, "dim": dim, "desc": desc}


def _int_param(default: int, min_value: int, max_value: int,
               desc: str) -> dict[str, Any]:
    return {"type": "int", "default": default, "min": min_value,
            "max": max_value, "dim": False, "desc": desc}


def _text_param(default: str, desc: str) -> dict[str, Any]:
    return {"type": "text", "default": default, "dim": False,
            "desc": desc}


def _validate(specs: dict[str, dict[str, Any]], params: dict[str, Any],
              factor: float, unit: str) -> dict[str, Any]:
    """Valida y normaliza los parámetros (convierte los `dim` a pulgadas)."""
    out: dict[str, Any] = {}
    unknown = set(params) - set(specs)
    if unknown:
        raise SystemError(
            f"Parámetros desconocidos: {', '.join(sorted(unknown))}. "
            f"Válidos: {', '.join(sorted(specs))}.")
    for name, spec in specs.items():
        from_default = name not in params or params[name] is None
        if from_default:
            value = spec.get("default")
        else:
            value = params[name]
        kind = spec.get("type")
        if kind == "float":
            if not isinstance(value, (int, float)) \
                    or isinstance(value, bool):
                raise SystemError(f"'{name}' debe ser un número.")
            value = float(value)
            if spec.get("dim"):
                # El rango del catálogo está en METROS y los DEFAULTS
                # también: los valores del USUARIO llegan en `unit`. Se
                # compara todo en pulgadas para que 500 cm == 5 m y el
                # default 2.7 m == 270 cm den el mismo resultado.
                value_in = value * (IN_PER_M if from_default else factor)
                min_in = spec["min"] * IN_PER_M
                max_in = spec["max"] * IN_PER_M
                if value_in < min_in or value_in > max_in:
                    raise SystemError(
                        f"'{name}' fuera de rango: {value} "
                        f"{'m (valor por defecto del catálogo)' if from_default else unit} "
                        f"(válido: {spec['min']}..{spec['max']} m "
                        "equivalentes).")
                value = value_in
            elif value < spec["min"] or value > spec["max"]:
                raise SystemError(
                    f"'{name}' fuera de rango: {value} "
                    f"(válido: {spec['min']}..{spec['max']}).")
        elif kind == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise SystemError(f"'{name}' debe ser un entero.")
            if value < spec["min"] or value > spec["max"]:
                raise SystemError(
                    f"'{name}' fuera de rango: {value} "
                    f"(válido: {spec['min']}..{spec['max']}).")
        elif kind == "text":
            value = str(value)
            if len(value) > 120:
                raise SystemError(f"'{name}' demasiado largo (máx. 120).")
        out[name] = value
    return out


def _origin_param(desc: str) -> dict[str, Any]:
    return {"type": "point3", "default": [0.0, 0.0, 0.0], "dim": True,
            "desc": desc}


def _read_origin(params: dict[str, Any], factor: float) -> list[float]:
    origin = params.get("origin", [0.0, 0.0, 0.0])
    if not isinstance(origin, (list, tuple)) or len(origin) != 3 \
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                       for v in origin):
        raise SystemError("'origin' debe ser [x, y, z] numérico.")
    return [float(v) * factor for v in origin]


# ----------------------------------------------------------------------
# Distribución de aberturas (determinista y verificable)
# ----------------------------------------------------------------------

def _window_offsets(wall_length: float, count: int, width: float,
                    margin: float = _EDGE_MARGIN,
                    door_span: tuple[float, float] | None = None
                    ) -> list[float]:
    """Posiciones equiespaciadas de `count` aberturas de ancho `width`.

    Si se pasa `door_span` (inicio, fin de la puerta centrada), las
    ventanas se reparten PROPORCIONALMENTE entre los dos tramos libres,
    con margen respecto a extremos y puerta: nunca solapan la puerta.
    Levanta SystemError accionable si no caben.
    """
    if count <= 0:
        return []
    if door_span is None:
        segments = [(margin, wall_length - margin)]
    else:
        ds, de = door_span
        if not (0.0 <= ds < de <= wall_length):
            raise SystemError(
                "el vano de la puerta no cabe en el muro: ajusta "
                "length o door_width.")
        segments = [(margin, ds - margin),
                    (de + margin, wall_length - margin)]
    segments = [(a, b) for a, b in segments if b - a >= width]
    if not segments:
        raise SystemError(
            "el muro es demasiado corto para abrir ventanas con el "
            f"margen de {margin / IN_PER_M:.2f} m por extremo"
            + (" y a ambos lados de la puerta." if door_span else "."))
    total = sum(b - a for a, b in segments)
    if count * width > total:
        raise SystemError(
            f"{count} ventana(s) de {width / IN_PER_M:.2f} m no caben en "
            f"{total / IN_PER_M:.2f} m útiles de muro"
            + (" (libres de la puerta)" if door_span else "")
            + ": reduce windows_count o window_width.")
    # Reparto proporcional determinista (mayores restos; empates por
    # orden de tramo) y centrado por hueco dentro de cada tramo.
    exact = [count * (b - a) / total for a, b in segments]
    alloc = [int(x) for x in exact]
    left = count - sum(alloc)
    order = sorted(range(len(segments)),
                   key=lambda i: (-(exact[i] - alloc[i]), i))
    for i in order[:left]:
        alloc[i] += 1
    offsets: list[float] = []
    for (a, b), n in zip(segments, alloc):
        if n <= 0:
            continue
        slot = (b - a) / n
        for k in range(n):
            offsets.append(a + (slot - width) / 2.0 + k * slot)
    return sorted(offsets)


# ----------------------------------------------------------------------
# Definición de sistemas
# ----------------------------------------------------------------------

def _meta(p: dict[str, Any]) -> dict[str, Any]:
    """Metadatos v1.7 coherentes: solo los presentes viajan."""
    meta: dict[str, Any] = {}
    for key in ("level", "zone", "system"):
        value = p.get(key)
        if value:
            meta[key] = value
    return meta


def _build_muro_aberturas(p: dict[str, Any],
                          origin: list[float]) -> list[dict[str, Any]]:
    cmds: list[dict[str, Any]] = [{
        "command": "create_wall",
        "args": {
            "origin": origin,
            "length": p["length"], "height": p["height"],
            "thickness": p["thickness"], "direction": p["direction"],
            "name": p["name"], **_meta(p),
        },
    }]
    # Orden de corte (geometría más limpia y trazable en cualquier
    # instalación): PRIMERO las ventanas —agujeros interiores— y AL
    # FINAL la puerta, cuyo arranque en el suelo PARTe el contorno de
    # la cara; hacerlo último evita booleanas sobre contornos abiertos.
    # create_opening RECREA el muro al certificar la resta (v1.9): cada
    # abertura referencia el muro RENOvado del paso anterior (entity).
    door_span = None
    if p["door"]:
        door_start = (p["length"] - p["door_width"]) / 2.0
        door_span = (door_start, door_start + p["door_width"])
    previous = 0
    for offset in _window_offsets(
            p["length"], p["windows_count"], p["window_width"],
            door_span=door_span):
        cmds.append({
            "command": "create_opening",
            "args": {
                "entity_id": {"$ref": previous, "path": "entity"},
                "opening_type": "window", "width": p["window_width"],
                "height": p["window_height"], "sill": p["window_sill"],
                "offset": round(offset, 6),
            },
        })
        previous = len(cmds) - 1
    if p["door"]:
        cmds.append({
            "command": "create_opening",
            "args": {
                "entity_id": {"$ref": previous, "path": "entity"},
                "opening_type": "door", "width": p["door_width"],
                "height": p["door_height"], "centered": True,
            },
        })
    return cmds


def _build_habitacion_matriz(p: dict[str, Any],
                             origin: list[float]) -> list[dict[str, Any]]:
    cmds: list[dict[str, Any]] = [{
        "command": "create_room",
        "args": {
            "origin": origin, "width": p["width"], "depth": p["depth"],
            "height": p["height"], "wall_thickness": p["wall_thickness"],
            "floor_thickness": p["floor_thickness"],
            "name": p["name"], **_meta(p),
        },
    }]
    if p["door"]:
        cmds.append({
            "command": "create_opening",
            "args": {
                # walls[0] = muro frontal (create_room lo devuelve ordenado)
                "entity_id": {"$ref": 0, "path": "walls.0"},
                "opening_type": "door", "width": p["door_width"],
                "height": p["door_height"], "centered": True,
            },
        })
    # El muro izquierdo (walls.2) solo se referencia ORIGINAL la
    # primera vez: create_opening lo recrea, así que las ventanas
    # siguientes encadenan con el muro renovado del paso anterior.
    left_wall_ref = {"$ref": 0, "path": "walls.2"}
    for offset in _window_offsets(
            p["depth"], p["windows_count"], p["window_width"]):
        cmds.append({
            "command": "create_opening",
            "args": {
                "entity_id": left_wall_ref,
                "opening_type": "window", "width": p["window_width"],
                "height": p["window_height"], "sill": p["window_sill"],
                "offset": round(offset, 6),
            },
        })
        left_wall_ref = {"$ref": len(cmds) - 1, "path": "entity"}
    return cmds


def _build_forjado_vigado(p: dict[str, Any],
                          origin: list[float]) -> list[dict[str, Any]]:
    x0, y0, z0 = origin
    w, d, t = p["width"], p["depth"], p["thickness"]
    bw, bh = p["beam_width"], p["beam_height"]
    cmds: list[dict[str, Any]] = [{
        "command": "create_slab",
        "args": {
            "origin": [x0, y0, z0], "width": w, "depth": d,
            "thickness": t, "name": p["name"], **_meta(p),
        },
    }]
    zb = z0 - bh  # las vigas cuelgan BAJO la cara inferior de la losa
    if p["with_beams"]:
        inner = d - 2.0 * bw
        if inner <= 0:
            raise SystemError(
                "beam_width demasiado grande para la profundidad de la "
                "losa: reduce beam_width o aumenta depth.")
        cmds += [
            {"command": "create_beam", "args": {
                "origin": [x0, y0, zb], "length": w, "width": bw,
                "height": bh, "direction": "x", "name": "Viga borde 1",
                **_meta(p)}},
            {"command": "create_beam", "args": {
                "origin": [x0, y0 + d - bw, zb], "length": w, "width": bw,
                "height": bh, "direction": "x", "name": "Viga borde 2",
                **_meta(p)}},
            {"command": "create_beam", "args": {
                "origin": [x0, y0 + bw, zb], "length": inner, "width": bw,
                "height": bh, "direction": "y", "name": "Viga borde 3",
                **_meta(p)}},
            {"command": "create_beam", "args": {
                "origin": [x0 + w - bw, y0 + bw, zb], "length": inner,
                "width": bw, "height": bh, "direction": "y",
                "name": "Viga borde 4", **_meta(p)}},
        ]
    return cmds


def _build_estructura_plantas(p: dict[str, Any],
                              origin: list[float]) -> list[dict[str, Any]]:
    x0, y0, z0 = origin
    cmds: list[dict[str, Any]] = []
    step = 0
    for i in range(p["levels_count"]):
        level_name = f"{p['level_prefix']}{i + 1}"
        elevation = z0 + i * p["level_height"]
        cmds.append({
            "command": "create_building_level",
            "args": {"elevation": elevation, "height": p["level_height"],
                     "name": level_name},
        })
        step += 1
        cmds.append({
            "command": "create_slab",
            "args": {
                "origin": [x0, y0, elevation], "width": p["width"],
                "depth": p["depth"], "thickness": p["slab_thickness"],
                "name": f"Losa {level_name}", "level": level_name,
                **({k: v for k, v in _meta(p).items()
                    if k != "level"}),
            },
        })
        step += 1
    return cmds


# ----------------------------------------------------------------------
# Catálogo
# ----------------------------------------------------------------------

def _system(system_id: str, name: str, description: str,
            params: dict[str, dict[str, Any]],
            builder: Callable[[dict[str, Any], list[float]],
                              list[dict[str, Any]]],
            components: list[str],
            qto_profile: str, qto_notes: str) -> dict[str, Any]:
    return {
        "id": system_id, "name": name, "description": description,
        "params": params, "build": builder, "components": components,
        "qto_profile": qto_profile, "qto_notes": qto_notes,
    }


SYSTEMS: dict[str, dict[str, Any]] = {
    "muro_aberturas": _system(
        "muro_aberturas",
        "Muro con aberturas",
        "Muro sólido clasificado con una puerta centrada y N ventanas "
        "equiespaciadas, todo en un paso de deshacer. Los huecos atraviesan "
        "el canto y quedan verificados por create_opening (v1.9).",
        {
            "origin": _origin_param("Esquina de la base del muro [x, y, z]."),
            "length": _float_param(5.0, 0.1, 100.0, "Longitud del muro."),
            "height": _float_param(2.7, 0.5, 30.0, "Altura del muro."),
            "thickness": _float_param(0.15, 0.02, 2.0,
                                      "Grosor del muro."),
            "direction": {"type": "choice", "default": "x",
                          "choices": ["x", "y"], "dim": False,
                          "desc": "Eje longitudinal del muro."},
            "door": {"type": "choice", "default": "yes",
                     "choices": ["yes", "no"], "dim": False,
                     "desc": "¿Abrir puerta centrada?"},
            "door_width": _float_param(0.9, 0.3, 5.0,
                                       "Ancho de la puerta."),
            "door_height": _float_param(2.1, 1.0, 5.0,
                                       "Alto de la puerta."),
            "windows_count": _int_param(2, 0, 8,
                                        "Número de ventanas."),
            "window_width": _float_param(1.2, 0.1, 5.0,
                                        "Ancho de cada ventana."),
            "window_height": _float_param(1.5, 0.1, 5.0,
                                          "Alto de cada ventana."),
            "window_sill": _float_param(1.0, 0.0, 5.0,
                                        "Antepecho de la ventana."),
            "name": _text_param("Muro con aberturas", "Nombre del grupo."),
            "level": _text_param("", "Planta (metadato v1.7; vacío = sin planta)."),
            "zone": _text_param("", "Zona (metadato v1.7)."),
            "system": _text_param("", "Sistema constructivo (metadato)."),
        },
        _build_muro_aberturas,
        ["create_wall", "create_opening"],
        "albanileria",
        "El área neta descuenta las aberturas según la regla del perfil; "
        "para mortero y unidades de bloque aporta formato y dosificación "
        "CON FUENTE (§8.1), no se estiman solos.",
    ),
    "habitacion_matriz": _system(
        "habitacion_matriz",
        "Habitación matriz",
        "Habitación completa: cuatro muros, suelo opcional, puerta centrada "
        "en el frente y ventanas equiespaciadas en el muro izquierdo, con "
        "metadatos coherentes de planta/zona para que las partidas agrupen "
        "todo junto.",
        {
            "origin": _origin_param("Esquina de la base [x, y, z]."),
            "width": _float_param(4.0, 1.0, 100.0,
                                  "Ancho de la habitación."),
            "depth": _float_param(3.0, 1.0, 100.0,
                                  "Fondo de la habitación."),
            "height": _float_param(2.7, 0.5, 30.0, "Altura."),
            "wall_thickness": _float_param(0.15, 0.02, 2.0,
                                           "Grosor de muros."),
            "floor_thickness": _float_param(0.12, 0.0, 2.0,
                                            "Canto del suelo (0 = sin suelo)."),
            "door": {"type": "choice", "default": "yes",
                     "choices": ["yes", "no"], "dim": False,
                     "desc": "¿Abrir puerta centrada en el frente?"},
            "door_width": _float_param(0.9, 0.3, 5.0,
                                       "Ancho de la puerta."),
            "door_height": _float_param(2.1, 1.0, 5.0,
                                       "Alto de la puerta."),
            "windows_count": _int_param(1, 0, 8,
                                        "Ventanas en el muro izquierdo."),
            "window_width": _float_param(1.2, 0.1, 5.0,
                                         "Ancho de cada ventana."),
            "window_height": _float_param(1.5, 0.1, 5.0,
                                          "Alto de cada ventana."),
            "window_sill": _float_param(1.0, 0.0, 5.0,
                                        "Antepecho de la ventana."),
            "name": _text_param("Habitación", "Nombre del grupo."),
            "level": _text_param("", "Planta (metadato v1.7)."),
            "zone": _text_param("", "Zona (metadato v1.7)."),
            "system": _text_param("", "Sistema constructivo (metadato)."),
        },
        _build_habitacion_matriz,
        ["create_room", "create_opening"],
        "arquitectura",
        "Revestimientos y pintura usan el área neta de muros y suelo: "
        "aporta rendimientos y manos CON FUENTE antes de comprar.",
    ),
    "forjado_vigado": _system(
        "forjado_vigado",
        "Forjado de losa con vigas de borde",
        "Losa maciza con cuatro vigas de borde colgadas bajo su cara "
        "inferior (esquinas sin solape: las vigas Y se acortan al hueco "
        "interior). Piezas independientes y certificadas.",
        {
            "origin": _origin_param("Esquina de la base de la losa."),
            "width": _float_param(5.0, 0.5, 200.0, "Ancho (eje x)."),
            "depth": _float_param(4.0, 0.5, 200.0, "Fondo (eje y)."),
            "thickness": _float_param(0.15, 0.02, 3.0,
                                      "Canto de la losa."),
            "with_beams": {"type": "choice", "default": "yes",
                           "choices": ["yes", "no"], "dim": False,
                           "desc": "¿Crear las vigas de borde?"},
            "beam_width": _float_param(0.2, 0.05, 2.0,
                                       "Ancho de viga."),
            "beam_height": _float_param(0.3, 0.05, 3.0,
                                        "Canto de viga."),
            "name": _text_param("Forjado", "Nombre de la losa."),
            "level": _text_param("", "Planta (metadato v1.7)."),
            "zone": _text_param("", "Zona (metadato v1.7)."),
            "system": _text_param("", "Sistema constructivo (metadato)."),
        },
        _build_forjado_vigado,
        ["create_slab", "create_beam"],
        "hormigon_estructura",
        "El hormigón se cuantifica con el volumen geométrico certificado; "
        "el acero SOLO con despiece modelado y peso lineal CON FUENTE "
        "(§8.4): sin despiece no hay partida de acero.",
    ),
    "estructura_plantas": _system(
        "estructura_plantas",
        "Estructura de plantas",
        "Repetición vertical de niveles: capa de nivel + losa maciza por "
        "planta a su elevación exacta (la elevación es DATO, no "
        "desplazamiento) y metadatos de planta para agrupar mediciones y "
        "partidas por nivel.",
        {
            "origin": _origin_param("Esquina de la base [x, y, z]."),
            "width": _float_param(8.0, 1.0, 300.0,
                                  "Ancho de cada losa."),
            "depth": _float_param(6.0, 1.0, 300.0,
                                  "Fondo de cada losa."),
            "levels_count": _int_param(2, 1, 20, "Número de plantas."),
            "level_height": _float_param(3.0, 1.0, 30.0,
                                         "Altura entre plantas."),
            "slab_thickness": _float_param(0.15, 0.02, 3.0,
                                           "Canto de cada losa."),
            "level_prefix": _text_param("N", "Prefijo del nivel (N → N1, N2...)."),
            "zone": _text_param("", "Zona común (metadato v1.7)."),
            "system": _text_param("", "Sistema constructivo (metadato)."),
        },
        _build_estructura_plantas,
        ["create_building_level", "create_slab"],
        "hormigon_estructura",
        "Cada losa queda etiquetada con su nivel: el resumen QTO agrupa "
        "por planta sin pasos extra (v1.8 §8.6).",
    ),
}


def list_systems() -> list[dict[str, Any]]:
    """Catálogo declarativo (sin las funciones constructoras)."""
    out = []
    for system in SYSTEMS.values():
        out.append({
            "id": system["id"], "name": system["name"],
            "description": system["description"],
            "params": system["params"],
            "components": system["components"],
            "qto": {"profile": system["qto_profile"],
                    "notes": system["qto_notes"]},
        })
    return out


def _flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("yes", "si", "sí", "true", "1")
    return bool(value)


def build_system_commands(system_id: str,
                          params: dict[str, Any] | None,
                          factor: float,
                          unit: str) -> dict[str, Any]:
    """Expande un sistema a comandos base listos para `run_batch`.

    Devuelve {commands, pieces} donde pieces describe la composición
    (para documentar lo que se creó sin ejecutar nada).

    Raises SystemError (heredada de ValueError) con mensajes
    accionables para que el cliente IA pueda corregir los parámetros.
    """
    system = SYSTEMS.get(system_id)
    if system is None:
        raise SystemError(
            f"Sistema constructivo '{system_id}' no encontrado. "
            f"Disponibles: {', '.join(sorted(SYSTEMS))}.")
    params = dict(params or {})
    # origin se valida aparte (es lista convertible)
    origin_raw = params.pop("origin", [0.0, 0.0, 0.0])
    normalized = _validate(system["params"], params, factor, unit)
    normalized["origin"] = origin_raw
    origin = _read_origin(normalized, factor)
    # Banderas yes/no → booleanas
    for key in ("door", "with_beams"):
        if key in normalized:
            normalized[key] = _flag(normalized[key])
    commands = system["build"](normalized, origin)
    return {
        "commands": commands,
        "pieces": {
            "system": system_id,
            "name": system["name"],
            "command_count": len(commands),
            "components": system["components"],
            "metadata": {k: v for k, v in _meta(normalized).items() if v},
            "qto_profile": system["qto_profile"],
            "qto_notes": system["qto_notes"],
        },
    }
