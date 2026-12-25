"""templates.py — Plantillas paramétricas de modelado (v1.3.0).

Catálogo de plantillas de alto nivel (`casa`, `mesa`, `escalera`, ...)
que se expanden a secuencias de comandos base y se ejecutan con una
única llamada `batch` (atómica: un solo paso de deshacer). Los
parámetros se validan con rangos claros para que cualquier modelo de IA
pueda autocorregirse a partir de los mensajes de error.

Convenciones:
- Todas las medidas del usuario se expresan en `unit` (por defecto
  metros) y se convierten a pulgadas (unidad interna de SketchUp).
- Los pasos pueden referenciar resultados anteriores con {"$ref": N}
  (soportado por `batch` desde v1.3.0).
- Cada pieza se crea dentro de su propio grupo (add_group + add_box con
  parent), lo que deja el modelo organizado y permite operaciones
  booleanas posteriores sobre cada pieza.
"""

from __future__ import annotations

import math
from typing import Any, Callable


class TemplateError(ValueError):
    """Error de validación de plantilla o de sus parámetros."""


# ----------------------------------------------------------------------
# Especificación de parámetros
#
# Cada parámetro: {"type": "float"|"int"|"choice", "default": ...,
#                  "min": ..., "max": ..., "choices": [...],
#                  "dim": bool (¿es una medida convertible con unit?),
#                  "desc": "..."}
# ----------------------------------------------------------------------

def _float_param(default: float, min_value: float, max_value: float,
                 desc: str, dim: bool = True) -> dict[str, Any]:
    return {"type": "float", "default": default, "min": min_value,
            "max": max_value, "dim": dim, "desc": desc}


def _int_param(default: int, min_value: int, max_value: int,
               desc: str) -> dict[str, Any]:
    return {"type": "int", "default": default, "min": min_value,
            "max": max_value, "dim": False, "desc": desc}


def _choice_param(default: str, choices: list[str], desc: str) -> dict[str, Any]:
    return {"type": "choice", "default": default, "choices": choices,
            "dim": False, "desc": desc}


# ----------------------------------------------------------------------
# Constructor de batches con $ref
# ----------------------------------------------------------------------

class _Batch:
    """Acumula comandos y facilita referencias {$ref: N} entre pasos."""

    def __init__(self) -> None:
        self.cmds: list[dict[str, Any]] = []

    def add(self, command: str, args: dict[str, Any] | None = None) -> int:
        self.cmds.append({"command": command, "args": args or {}})
        return len(self.cmds) - 1

    @staticmethod
    def ref(step: int) -> dict[str, int]:
        return {"$ref": step}

    def group_box(self, name: str, origin: list[float],
                  width: float, depth: float, height: float) -> int:
        """Crea un grupo con una caja sólida dentro. Devuelve el paso del grupo."""
        g = self.add("add_group", {"name": name})
        self.add("add_box", {
            "parent": self.ref(g), "origin": origin,
            "width": width, "depth": depth, "height": height,
        })
        return g

    def subtract(self, target_step: int, tool_step: int, name: str) -> int:
        return self.add("boolean_subtract", {
            "entity_a": self.ref(target_step), "entity_b": self.ref(tool_step),
            "result_name": name,
        })


# ----------------------------------------------------------------------
# Plantillas
# ----------------------------------------------------------------------

def _build_mesa(p: dict[str, float], o: list[float], b: _Batch) -> None:
    inset = 0.05 * M2IN  # 5 cm de margen para las patas
    leg = p["lado_pata"]
    b.group_box("Mesa tablero", [o[0], o[1], o[2] + p["altura"] - p["grosor_tablero"]],
                p["ancho"], p["fondo"], p["grosor_tablero"])
    for x in (inset, p["ancho"] - inset - leg):
        for y in (inset, p["fondo"] - inset - leg):
            b.group_box("Mesa pata",
                        [o[0] + x, o[1] + y, o[2]], leg, leg,
                        p["altura"] - p["grosor_tablero"])


def _build_silla(p: dict[str, float], o: list[float], b: _Batch) -> None:
    w, d = p["ancho_asiento"], p["fondo_asiento"]
    g, leg = p["grosor"], p["lado_pata"]
    seat_z = p["altura_asiento"] - g
    for x in (0.0, w - leg):
        for y in (0.0, d - leg):
            b.group_box("Silla pata", [o[0] + x, o[1] + y, o[2]],
                        leg, leg, seat_z)
    b.group_box("Silla asiento", [o[0], o[1], o[2] + seat_z], w, d, g)
    b.group_box("Silla respaldo",
                [o[0], o[1] + d - g, o[2] + p["altura_asiento"]],
                w, g, p["alto_respaldo"])


def _build_escalera(p: dict[str, float], o: list[float], b: _Batch) -> None:
    n = max(1, int(round(p["altura_total"] / p["contrahuella"])))
    ch = p["altura_total"] / n
    for i in range(n):
        b.group_box(f"Peldaño {i + 1}",
                    [o[0] + i * p["huella"], o[1], o[2]],
                    p["huella"], p["ancho"], (i + 1) * ch)


def _build_valla(p: dict[str, float], o: list[float], b: _Batch) -> None:
    post = p["ancho_poste"]
    sep = p["separacion"]
    g = b.group_box("Valla poste",
                    [o[0], o[1] - post / 2.0, o[2]], post, post, p["alto"])
    # margen relativo para tolerar el redondeo flotante del cociente
    n_postes = max(1, int(math.floor(p["largo"] / sep + 1e-6)) + 1)
    if n_postes > 1:
        b.add("array_copy", {
            "entity_id": b.ref(g), "vector": [sep, 0.0, 0.0],
            "count": n_postes - 1,
        })
    for frac in (0.25, 0.75):
        b.group_box("Valla travesaño",
                    [o[0], o[1] - p["grosor"] / 2.0, o[2] + p["alto"] * frac],
                    p["largo"], p["grosor"], 0.08 * M2IN)


def _build_estanteria(p: dict[str, float], o: list[float], b: _Batch) -> None:
    w, h, d, t = p["ancho"], p["alto"], p["fondo"], p["grosor"]
    b.group_box("Estantería lateral izq", [o[0], o[1], o[2]], t, d, h)
    b.group_box("Estantería lateral der", [o[0] + w - t, o[1], o[2]], t, d, h)
    b.group_box("Estantería fondo",
                [o[0] + t, o[1] + d - t, o[2]], w - 2 * t, t, h)
    n = int(p["baldas"])
    for i in range(1, n + 1):
        z = i * h / (n + 1) - t / 2.0
        b.group_box(f"Estantería balda {i}",
                    [o[0] + t, o[1], o[2] + z], w - 2 * t, d, t)


def _build_edificio(p: dict[str, float], o: list[float], b: _Batch) -> None:
    floors = int(p["plantas"])
    fp, slab, vuelo = p["altura_planta"], p["grosor_losa"], p["vuelo_losa"]
    for i in range(floors):
        b.group_box(f"Edificio planta {i + 1}",
                    [o[0], o[1], o[2] + i * fp],
                    p["ancho"], p["fondo"], fp - slab)
        b.group_box(f"Edificio losa {i + 1}",
                    [o[0] - vuelo, o[1] - vuelo, o[2] + (i + 1) * fp - slab],
                    p["ancho"] + 2 * vuelo, p["fondo"] + 2 * vuelo, slab)


def _build_marco(p: dict[str, float], o: list[float], b: _Batch) -> None:
    t = p["grosor_bastidor"]
    outer = b.group_box("Marco exterior", [o[0], o[1], o[2]],
                        p["ancho"], p["fondo"], p["alto"])
    inner = b.group_box("Marco hueco",
                        [o[0] + t, o[1] - 0.02 * M2IN, o[2] + t],
                        p["ancho"] - 2 * t, p["fondo"] + 0.04 * M2IN,
                        p["alto"] - 2 * t)
    b.subtract(outer, inner, "Marco")


def _build_casa(p: dict[str, float], o: list[float], b: _Batch) -> None:
    w, d = p["ancho"], p["fondo"]
    hp, t = p["altura_planta"], p["grosor_muro"]
    floors = int(p["plantas"])
    win_n = int(p["ventanas"])
    win_w, win_h = p["ventana_ancho"], p["ventana_alto"]
    sill = p["alfeizar"]
    door_w, door_h = p["puerta_ancho"], p["puerta_alto"]
    win_ok = win_n > 0 and sill + win_h < hp - 0.05 * M2IN

    for f in range(floors):
        z = o[2] + f * hp
        front = b.group_box(f"Casa muro frontal p{f + 1}", [o[0], o[1], z],
                            w, t, hp)
        back = b.group_box(f"Casa muro trasero p{f + 1}",
                           [o[0], o[1] + d - t, z], w, t, hp)
        b.group_box(f"Casa muro izq p{f + 1}", [o[0], o[1] + t, z],
                    t, d - 2 * t, hp)
        b.group_box(f"Casa muro der p{f + 1}", [o[0] + w - t, o[1] + t, z],
                    t, d - 2 * t, hp)
        # puerta en la fachada de la planta baja
        if f == 0:
            door = b.group_box("Casa hueco puerta",
                               [o[0] + w / 2.0 - door_w / 2.0, o[1] - 0.05 * M2IN, z],
                               door_w, t + 0.1 * M2IN, door_h)
            b.subtract(front, door, f"Casa muro frontal p{f + 1}")
        # ventanas repartidas en fachada y trasera
        if win_ok:
            door_x0 = w / 2.0 - door_w / 2.0 - 0.1 * M2IN
            door_x1 = w / 2.0 + door_w / 2.0 + 0.1 * M2IN
            for k in range(win_n):
                x = (k + 1) * w / (win_n + 1) - win_w / 2.0
                overlaps_door = not (x + win_w < door_x0 or x > door_x1)
                for wall, wy, is_front in (
                        (front, o[1], True), (back, o[1] + d - t, False)):
                    # en la fachada de la planta baja no se pisa la puerta
                    if is_front and f == 0 and overlaps_door:
                        continue
                    win = b.group_box(
                        "Casa hueco ventana",
                        [o[0] + x, wy - 0.05 * M2IN, z + sill],
                        win_w, t + 0.1 * M2IN, win_h)
                    b.subtract(wall, win,
                               f"Casa muro {'frontal' if is_front else 'trasero'} p{f + 1}")

    z_top = o[2] + floors * hp
    if p["techo"] == "dos_aguas":
        hg = p["altura_gable"]
        face = b.add("draw_face", {"points": [
            [o[0], o[1], z_top],
            [o[0] + w / 2.0, o[1], z_top + hg],
            [o[0] + w, o[1], z_top],
        ]})
        b.add("push_pull", {"entity_id": b.ref(face), "distance": d})
        b.add("set_entity_name", {"entity_id": b.ref(face), "name": "Casa cubierta"})
    else:
        b.group_box("Casa cubierta",
                    [o[0] - 0.15 * M2IN, o[1] - 0.15 * M2IN, z_top],
                    w + 0.3 * M2IN, d + 0.3 * M2IN, 0.15 * M2IN)


def _validate_marco(p: dict[str, float]) -> None:
    if p["ancho"] <= 2 * p["grosor_bastidor"] or p["alto"] <= 2 * p["grosor_bastidor"]:
        raise TemplateError(
            "El marco es demasiado fino: 'ancho' y 'alto' deben superar el doble "
            "de 'grosor_bastidor' para que quede bastidor.")


def _validate_casa(p: dict[str, float]) -> None:
    if p["puerta_ancho"] >= p["ancho"]:
        raise TemplateError(
            "'puerta_ancho' debe ser menor que 'ancho' de la casa.")
    if p["puerta_alto"] >= p["altura_planta"]:
        raise TemplateError(
            "'puerta_alto' debe ser menor que 'altura_planta'.")
    if p["ventanas"] > 0:
        if p["ventana_ancho"] >= p["ancho"] / (p["ventanas"] + 1):
            raise TemplateError(
                "'ventana_ancho' es demasiado grande para tantas ventanas "
                "en el ancho de la fachada.")
        if p["alfeizar"] + p["ventana_alto"] >= p["altura_planta"]:
            raise TemplateError(
                "'alfeizar' + 'ventana_alto' debe ser menor que 'altura_planta'.")


M2IN = 1000.0 / 25.4  # metros -> pulgadas (factor exacto, igual que core.py)


TEMPLATES: dict[str, dict[str, Any]] = {
    "casa": {
        "description": (
            "Casa paramétrica: muros por planta con huecos de puerta y "
            "ventanas (resta booleana), cubierta plana o a dos aguas."
        ),
        "params": {
            "ancho": _float_param(8.0, 1.0, 100, "Ancho de la fachada (m)"),
            "fondo": _float_param(10.0, 1.0, 100, "Profundidad de la casa (m)"),
            "altura_planta": _float_param(2.8, 2.0, 6.0, "Altura libre de cada planta (m)"),
            "plantas": _int_param(1, 1, 3, "Número de plantas"),
            "grosor_muro": _float_param(0.2, 0.05, 1.0, "Grosor de los muros (m)"),
            "techo": _choice_param("plano", ["plano", "dos_aguas"], "Tipo de cubierta"),
            "altura_gable": _float_param(2.0, 0.3, 10, "Altura del caballete (techo dos aguas)"),
            "puerta_ancho": _float_param(0.9, 0.5, 3.0, "Ancho del hueco de puerta (m)"),
            "puerta_alto": _float_param(2.1, 1.5, 4.0, "Alto del hueco de puerta (m)"),
            "ventanas": _int_param(2, 0, 6, "Ventanas por fachada y planta"),
            "ventana_ancho": _float_param(1.2, 0.2, 4.0, "Ancho de ventana (m)"),
            "ventana_alto": _float_param(1.2, 0.2, 3.0, "Alto de ventana (m)"),
            "alfeizar": _float_param(1.0, 0.0, 2.0, "Altura del alfeizar (borde inferior de la ventana) (m)"),
        },
        "build": _build_casa,
        "validate": _validate_casa,
    },
    "edificio": {
        "description": (
            "Edificio en volumen: prisma por planta con banda de losa "
            "volada entre niveles (estudio de masas)."
        ),
        "params": {
            "plantas": _int_param(5, 1, 30, "Número de plantas"),
            "ancho": _float_param(20.0, 2.0, 200, "Ancho de la huella (m)"),
            "fondo": _float_param(15.0, 2.0, 200, "Fondo de la huella (m)"),
            "altura_planta": _float_param(3.0, 2.0, 8.0, "Altura de cada planta (m)"),
            "grosor_losa": _float_param(0.3, 0.05, 2.0, "Grosor de la banda de losa (m)"),
            "vuelo_losa": _float_param(0.25, 0.0, 2.0, "Vuelo (saliente) de la losa (m)"),
        },
        "build": _build_edificio,
    },
    "mesa": {
        "description": "Mesa de cuatro patas: tablero configurable.",
        "params": {
            "ancho": _float_param(1.6, 0.3, 5.0, "Ancho del tablero (m)"),
            "fondo": _float_param(0.9, 0.2, 3.0, "Fondo del tablero (m)"),
            "altura": _float_param(0.75, 0.3, 2.0, "Altura total (m)"),
            "grosor_tablero": _float_param(0.04, 0.01, 0.2, "Grosor del tablero (m)"),
            "lado_pata": _float_param(0.07, 0.02, 0.3, "Lado de la pata cuadrada (m)"),
        },
        "build": _build_mesa,
    },
    "silla": {
        "description": "Silla: asiento, respaldo y cuatro patas.",
        "params": {
            "ancho_asiento": _float_param(0.45, 0.25, 1.0, "Ancho del asiento (m)"),
            "fondo_asiento": _float_param(0.45, 0.25, 1.0, "Fondo del asiento (m)"),
            "altura_asiento": _float_param(0.45, 0.25, 0.8, "Altura del asiento (m)"),
            "alto_respaldo": _float_param(0.45, 0.1, 1.0, "Alto del respaldo sobre el asiento (m)"),
            "grosor": _float_param(0.04, 0.01, 0.1, "Grosor de tablas (m)"),
            "lado_pata": _float_param(0.04, 0.015, 0.1, "Lado de la pata (m)"),
        },
        "build": _build_silla,
    },
    "escalera": {
        "description": "Escalera recta de peldaños macizos en cascada.",
        "params": {
            "ancho": _float_param(1.0, 0.4, 4.0, "Ancho de la escalera (m)"),
            "altura_total": _float_param(2.6, 0.3, 10, "Altura a salvar (m)"),
            "huella": _float_param(0.28, 0.15, 0.5, "Huella (profundidad del peldaño) (m)"),
            "contrahuella": _float_param(0.18, 0.12, 0.25, "Contrahuella objetivo (m)"),
        },
        "build": _build_escalera,
    },
    "valla": {
        "description": "Valla: postes repetidos con array_copy y dos travesaños.",
        "params": {
            "largo": _float_param(10.0, 0.5, 100, "Largo total de la valla (m)"),
            "alto": _float_param(1.2, 0.3, 4.0, "Altura de la valla (m)"),
            "separacion": _float_param(2.0, 0.3, 10, "Separación entre postes (m)"),
            "ancho_poste": _float_param(0.08, 0.03, 0.4, "Lado del poste (m)"),
            "grosor": _float_param(0.04, 0.01, 0.15, "Grosor de los travesaños (m)"),
        },
        "build": _build_valla,
    },
    "estanteria": {
        "description": "Estantería: laterales, fondo y baldas equiespaciadas.",
        "params": {
            "ancho": _float_param(0.9, 0.3, 3.0, "Ancho exterior (m)"),
            "alto": _float_param(1.8, 0.5, 3.0, "Alto total (m)"),
            "fondo": _float_param(0.3, 0.1, 1.0, "Profundidad (m)"),
            "baldas": _int_param(5, 1, 20, "Número de baldas intermedias"),
            "grosor": _float_param(0.025, 0.01, 0.08, "Grosor de la madera (m)"),
        },
        "build": _build_estanteria,
    },
    "marco": {
        "description": (
            "Marco/cuadro con hueco interior: demuestra la resta booleana "
            "encadenada con $ref."
        ),
        "params": {
            "ancho": _float_param(0.6, 0.15, 3.0, "Ancho exterior (m)"),
            "alto": _float_param(0.9, 0.15, 3.0, "Alto exterior (m)"),
            "fondo": _float_param(0.03, 0.01, 0.3, "Grosor del marco (m)"),
            "grosor_bastidor": _float_param(0.06, 0.015, 0.3, "Ancho del bastidor (m)"),
        },
        "build": _build_marco,
        "validate": _validate_marco,
    },
}


# ----------------------------------------------------------------------
# Validación y expansión
# ----------------------------------------------------------------------

def validate_params(template: str, params: dict[str, Any] | None,
                     unit_factor: float,
                     unit_label: str = "m") -> dict[str, float]:
    """Valida y normaliza los parámetros de una plantilla.

    Devuelve un dict con valores por defecto + los proporcionados, con
    las medidas ya convertidas a pulgadas. Lanza TemplateError con un
    mensaje accionable si algo falla.
    """
    spec = TEMPLATES.get(template)
    if spec is None:
        available = ", ".join(sorted(TEMPLATES))
        raise TemplateError(
            f"Plantilla desconocida '{template}'. Disponibles: {available}")
    params = params or {}

    unknown = [k for k in params if k not in spec["params"]]
    if unknown:
        raise TemplateError(
            f"Parámetros desconocidos para '{template}': {', '.join(sorted(unknown))}. "
            f"Válidos: {', '.join(spec['params'])}")

    out: dict[str, float] = {}
    for name, pspec in spec["params"].items():
        is_dim = bool(pspec.get("dim"))
        if name not in params:
            # valor por defecto: ya está en metros (unidad canónica) -> a
            # pulgadas directamente, sin pasar por la unidad del usuario
            out[name] = (pspec["default"] * M2IN) if is_dim else pspec["default"]
            continue
        value = params[name]
        if pspec["type"] == "choice":
            if value not in pspec["choices"]:
                raise TemplateError(
                    f"Parámetro '{name}' de '{template}' debe ser uno de: "
                    f"{', '.join(pspec['choices'])} (recibió {value!r})")
            out[name] = value
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TemplateError(
                f"Parámetro '{name}' de '{template}' debe ser numérico "
                f"(recibió {value!r})")
        if pspec["type"] == "int":
            if float(value) != int(value):
                raise TemplateError(
                    f"Parámetro '{name}' de '{template}' debe ser entero "
                    f"(recibió {value!r})")
            value = int(value)
        # convertir a pulgadas ANTES de comparar con el rango interno;
        # el rango dimensional está en metros y también pasa a pulgadas
        # (M2IN), independientemente de la unidad del usuario
        value = float(value) * unit_factor if is_dim else float(value)
        lo = pspec["min"] * M2IN if is_dim else pspec["min"]
        hi = pspec["max"] * M2IN if is_dim else pspec["max"]
        if value < lo or value > hi:
            if is_dim:
                detail = (f"[{pspec['min']:g} m .. {pspec['max']:g} m] "
                          f"(recibió {params.get(name, pspec['default'])!r} {unit_label})")
            else:
                detail = (f"[{pspec['min']:g} .. {pspec['max']:g}] "
                          f"(recibió {params.get(name, pspec['default'])!r})")
            raise TemplateError(
                f"Parámetro '{name}' de '{template}' fuera de rango: {detail}")
        out[name] = value

    validator: Callable[[dict[str, float]], None] | None = spec.get("validate")
    if validator:
        validator(out)
    return out


def build_commands(template: str, params: dict[str, float],
                   position: list[float]) -> list[dict[str, Any]]:
    """Expande una plantilla a la lista de comandos para `batch`."""
    spec = TEMPLATES[template]
    batch = _Batch()
    offset = [float(v) for v in position]
    spec["build"](params, offset, batch)
    return batch.cmds


def catalog() -> list[dict[str, Any]]:
    """Catálogo de plantillas para list_templates."""
    out = []
    for name in sorted(TEMPLATES):
        spec = TEMPLATES[name]
        params = {}
        for pname, pspec in spec["params"].items():
            # los defaults y rangos de los parámetros dimensionales se
            # expresan en metros (unidad canónica del catálogo)
            info: dict[str, Any] = {
                "type": pspec["type"],
                "default": pspec["default"],
                "unit": "m" if pspec.get("dim") else None,
                "desc": pspec["desc"],
            }
            if "min" in pspec:
                info["min"] = pspec["min"]
                info["max"] = pspec["max"]
            if "choices" in pspec:
                info["choices"] = pspec["choices"]
            params[pname] = info
        out.append({
            "name": name,
            "description": spec["description"],
            "params": params,
        })
    return out
