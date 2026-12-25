"""qto_engine.py — Motor declarativo de reglas de cantidades (v1.8.0).

Quantity Takeoff (ROADMAP §8 / ADR-006): convierte mediciones validadas
(v1.7) en cantidades constructivas trazables. El motor es DECLARATIVO:

- Las fórmulas son ÁRBOLES DE EXPRESIÓN (diccionarios JSON), jamás
  cadenas a evaluar: no existe `eval`, `exec` ni código dinámico en
  Python ni en Ruby (ADR-006).
- Tipos de cantidad separados por contrato (§8.2): geométrica exacta,
  derivada, estimada y de compra. Una cantidad estimada o de compra
  NUNCA se presenta como medición geométrica: `geometric_exact` solo
  se admite cuando la fórmula es una métrica medida desnuda.
- Cada parámetro registra procedencia (fuente, autor, fecha y
  observaciones, §8.1); las partidas estimadas/de compra sin fuente
  se omiten con advertencia en lugar de inventar el dato.
- Detección de fórmulas cíclicas (DFS con estados), división por cero
  explícita y álgebra de unidades estática (longitud/área/volumen).
- Determinismo: mismo modelo + mismas reglas + mismos parámetros →
  mismo informe (hashes canónicos de reproducibilidad).

Las métricas se resuelven contra un SNAPSHOT de medición (v1.7):
los agregados los calcula Ruby (§11.6: nada de malla por el cable);
aquí solo se agregan los registros ya medidos.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

# ----------------------------------------------------------------------
# Errores tipados (AGENTS §3.13: sin ocultar errores)
# ----------------------------------------------------------------------


class QtoError(ValueError):
    """Error de base del motor de cantidades."""


class QtoValidationError(QtoError):
    """El perfil/la regla no cumple el esquema o las unidades."""


class QtoEvaluationError(QtoError):
    """La regla no puede evaluarse con los datos disponibles."""


# ----------------------------------------------------------------------
# Unidades y familias (§7.2 heredado: base de longitud → familia)
# ----------------------------------------------------------------------

# Álgebra dimensional cerrada sobre tres ejes (longitud L, masa M,
# moneda C): las familias permitidas están en una whitelist; cualquier
# combinación fuera de ella se rechaza en validación (§8.1: unidades
# incompatibles). La moneda NO se convierte entre divisas: un perfil
# trabaja en UNA moneda declarada por el usuario (eur/usd/cup/mlc...).
FAMILY_VECTORS = {
    "count": (0, 0, 0),           # unidades, piezas, coeficientes
    "length": (1, 0, 0),
    "area": (2, 0, 0),
    "volume": (3, 0, 0),
    "mass": (0, 1, 0),           # kg (acero, cemento en sacos...)
    "mass_per_length": (-1, 1, 0),  # kg/m (peso lineal de barra)
    "mass_per_area": (-2, 1, 0),    # kg/m2 (mallazos, láminas)
    "mass_per_volume": (-3, 1, 0),   # kg/m3 (dosificaciones, densidades)
    "money": (0, 0, 1),            # eur/usd/cup/mlc (una por perfil)
    "money_per_length": (-1, 0, 1),  # eur/m
    "money_per_area": (-2, 0, 1),    # eur/m2 (precios unitarios)
    "money_per_volume": (-3, 0, 1),  # eur/m3
}
VECTOR_TO_FAMILY = {v: k for k, v in FAMILY_VECTORS.items()}

# Divisas admitidas como unidades de la familia 'money' (la conversión
# entre ellas está PROHIBIDA: no hay tasas universales, §8 criterios).
CURRENCIES = ("eur", "usd", "cup", "mlc")

# Cuántas unidades de cada base caben en 1 m (longitud).
LENGTH_PER_METER = {
    "mm": 1000.0, "cm": 100.0, "m": 1.0,
    "in": 1.0 / 0.0254, "ft": 1.0 / 0.3048,
}
BASES = ("mm", "cm", "m", "in", "ft")


def base_length_of(unit: str) -> str:
    """'m2' → 'm', 'cm3' → 'cm'; valida el vocabulario de base."""
    u = unit.lower().strip()
    if u in BASES:
        return u
    if len(u) >= 2 and u[-1] in ("2", "3") and u[:-1] in BASES:
        return u[:-1]
    raise QtoValidationError(
        f"Unidad inválida '{unit}'. Usa mm, cm, m, in, ft o área/volumen "
        "derivadas (m2, ft3, ...)"
    )


def _simple_dim(unit: str) -> tuple[int, int, int]:
    """Vector de dimensión de una unidad simple (sin '/')."""
    u = unit.lower().strip()
    if u in ("count", "un", "ud"):
        return (0, 0, 0)
    if u in CURRENCIES:
        return (0, 0, 1)
    if u == "kg":
        return (0, 1, 0)
    if u in ("l", "liter", "litro", "litros"):
        return (3, 0, 0)  # 1 l = 1 dm3: volumen
    base = base_length_of(u)  # valida y acepta m2/cm3/ft2...
    exp = 1 if u in BASES else int(u[-1])
    return (exp, 0, 0)


def _unit_vector(unit: str) -> tuple[int, int, int]:
    """Vector de dimensión, admitiendo compuestas 'a/b' (kg/m, eur/m2...)."""
    u = unit.lower().strip()
    if "/" in u:
        num, den = u.split("/", 1)
        n = _simple_dim(num)
        d = _simple_dim(den)
        return (n[0] - d[0], n[1] - d[1], n[2] - d[2])
    return _simple_dim(u)


def family_of_unit(unit: str) -> str:
    """Familia de la unidad: 'm2'→area, 'kg/m'→mass_per_length..."""
    vector = _unit_vector(unit)
    if vector not in VECTOR_TO_FAMILY:
        raise QtoValidationError(
            f"Unidad sin familia permitida: '{unit}'. Familias válidas: "
            f"{', '.join(sorted(FAMILY_VECTORS))}"
        )
    return VECTOR_TO_FAMILY[vector]


def _unit_si_factor(unit: str) -> float:
    """Factor tal que valor_en_unidad × factor = valor en SI (m, m2, m3, kg).

    Compuestas 'a/b': factor(a)/factor(b) (p. ej. 'l/m2' → 0.001). Las
    divisas y masas devuelven 1.0: no hay conversiones entre ellas.
    """
    u = unit.lower().strip()
    if "/" in u:
        num, den = u.split("/", 1)
        return _unit_si_factor(num) / _unit_si_factor(den)
    if u in ("count", "un", "ud") or u in CURRENCIES:
        return 1.0
    if u == "kg":
        return 1.0
    if u in ("l", "liter", "litro", "litros"):
        return 0.001  # m3
    base = base_length_of(u)
    exp = 1 if u in BASES else int(u[-1])
    return (1.0 / LENGTH_PER_METER[base]) ** exp


def convert(value: float, from_unit: str, to_unit: str) -> float:
    """Convierte entre unidades de la MISMA familia (o adimensionales).

    Las divisas NO se convierten entre sí: no existen tasas
    universales (§8 criterios); el error lo hace explícito.
    """
    u_from, u_to = from_unit.lower().strip(), to_unit.lower().strip()
    f1, f2 = family_of_unit(from_unit), family_of_unit(to_unit)
    if f1 != f2:
        raise QtoValidationError(
            f"No se puede convertir '{from_unit}' a '{to_unit}' "
            f"(familias {f1} ≠ {f2})"
        )
    if f1.startswith("money") and u_from != u_to:
        raise QtoValidationError(
            f"No se convierten divisas ('{from_unit}' → '{to_unit}'): usa "
            "una sola moneda por perfil y ajusta los precios a mano"
        )
    return float(value) * (_unit_si_factor(from_unit)
                           / _unit_si_factor(to_unit))


def family_unit_in_base(family: str, base: str) -> str:
    """Unidad canónica de la familia EXPRESADA en la base del snapshot.

    ('area','m') → 'm2'; ('mass_per_length','in') → 'kg/in';
    ('money_per_area','m') → 'eur/m2' (la moneda es fija: 'eur').
    """
    if base not in BASES:
        raise QtoValidationError(f"Base inválida: {base}")
    mapping = {
        "count": "count", "length": base, "area": f"{base}2",
        "volume": f"{base}3", "mass": "kg",
        "mass_per_length": f"kg/{base}",
        "mass_per_area": f"kg/{base}2",
        "mass_per_volume": f"kg/{base}3",
        "money": "eur", "money_per_length": f"eur/{base}",
        "money_per_area": f"eur/{base}2",
        "money_per_volume": f"eur/{base}3",
    }
    return mapping[family]


def currency_of(unit: str) -> str | None:
    """Divisa de una unidad monetaria ('cup/m2' → 'cup'), o None."""
    u = unit.lower().strip()
    try:
        if family_of_unit(u).startswith("money"):
            return u.split("/")[0]
    except QtoError:
        pass
    return None


def money_unit_in_base(unit: str, base: str) -> str:
    """Reexpresa una unidad monetaria en la base del snapshot MANTENIENDO
    su divisa ('cup/m2' con base 'in' → 'cup/in2'). Las divisas nunca se
    convierten entre sí (§8 criterios), solo cambia el denominador de
    longitud."""
    u = unit.lower().strip()
    family = family_of_unit(u)
    if not family.startswith("money"):
        raise QtoValidationError(f"'{unit}' no es una unidad monetaria")
    cur = u.split("/")[0]
    if "/" not in u:
        return cur
    vector = _unit_vector(u)
    exp = -vector[0]
    return f"{cur}/{base}" + ("" if exp == 1 else str(exp))


# Familia estática de cada métrica conocida del contrato de medición.
METRIC_FAMILIES = {
    "area_net": "area",
    "area_gross": "area",
    "perimeter": "length",
    "length": "length",
    "volume": "volume",
    "bbox_width": "length",
    "bbox_depth": "length",
    "bbox_height": "length",
    "count": "count",
}

QUANTITY_TYPES = ("geometric_exact", "derived", "estimated", "purchase")

# Estado por tipo de cantidad: una estimada nunca es una medición (§8.2).
QUANTITY_STATUS = {
    "geometric_exact": "measured",
    "derived": "derived",
    "estimated": "estimated",
    "purchase": "purchase",
}

MAX_ENTITY_REFS = 50


# ----------------------------------------------------------------------
# Utilidades deterministas
# ----------------------------------------------------------------------


def canonical_hash(obj: Any) -> str:
    """SHA-256 del JSON canónico (claves ordenadas, sin espacios)."""
    payload = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# ----------------------------------------------------------------------
# Normalización del snapshot de medición
# ----------------------------------------------------------------------

CONTAINER_TYPES = ("group", "component_instance")


def normalize_entities(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normaliza los registros de measure_geometry para el motor.

    - metrics: lista → diccionario {métrica: valor} (en la base del
      snapshot; el Ruby ya convirtió a la unidad pedida).
    - entity ref aplanado: id, persistent_id, instance_path.
    """
    out: list[dict[str, Any]] = []
    for rec in records:
        entity = rec.get("entity") or {}
        metrics: dict[str, float] = {}
        for m in rec.get("metrics") or []:
            name = m.get("metric")
            if name and name in METRIC_FAMILIES and name not in metrics:
                metrics[name] = float(m.get("value") or 0.0)
        out.append({
            "id": entity.get("id"),
            "persistent_id": entity.get("persistent_id"),
            "instance_path": entity.get("instance_path") or [],
            "name": rec.get("name"),
            "type": rec.get("type"),
            "layer": rec.get("layer"),
            "hidden": bool(rec.get("hidden")),
            "classification": rec.get("classification"),
            "metadata": rec.get("metadata") or {},
            "metrics": metrics,
        })
    return out


def _ancestor_ids(record: dict[str, Any]) -> list[Any]:
    return [p.get("id") for p in record.get("instance_path") or []]


class SnapshotIndex:
    """Índice del snapshot: clasificación/metadatos EFECTIVOS por herencia.

    La clasificación y los metadatos (disciplina, planta, zona) se
    heredan del contenedor clasificado más cercano: clasificar el grupo
    «Muro N01» como wall/nivel N01 etiqueta también sus caras internas
    (§8.6 resúmenes por planta y zona). La inclusión en mediciones
    (include=false) NO se hereda: es el contrato por-entidad de v1.7.
    """

    def __init__(self, snapshot: dict[str, Any]):
        self.snapshot = snapshot
        self.base = base_length_of(snapshot.get("unit_base") or "m")
        self.include_hidden = bool(snapshot.get("include_hidden"))
        entities = snapshot.get("entities") or []
        self.entities = normalize_entities(entities)
        self.by_id: dict[Any, dict[str, Any]] = {}
        for rec in self.entities:
            if rec["id"] is not None:
                self.by_id[rec["id"]] = rec
        self._effective: dict[Any, tuple[str | None, dict[str, Any]]] = {}

    # -- clasificación y metadatos efectivos ----------------------------

    def effective_of(self, record: dict[str, Any]) -> tuple[str | None, dict[str, Any]]:
        key = record["id"]
        if key in self._effective:
            return self._effective[key]
        cls = record.get("classification")
        meta = dict(record.get("metadata") or {})
        if cls is None or not (meta.get("level") or meta.get("zone")
                               or meta.get("discipline") or meta.get("system")):
            for aid in reversed(_ancestor_ids(record)):
                parent = self.by_id.get(aid)
                if not parent:
                    continue
                pcls, pmeta = self.effective_of(parent)
                if cls is None:
                    cls = pcls
                for k in ("level", "zone", "discipline", "system"):
                    if not meta.get(k) and pmeta.get(k):
                        meta[k] = pmeta[k]
                if cls is not None and meta.get("level") \
                        and meta.get("zone") and meta.get("discipline") \
                        and meta.get("system"):
                    break
        result = (cls, meta)
        self._effective[key] = result
        return result

    # -- inclusión/visibilidad ------------------------------------------

    def _excluded(self, record: dict[str, Any]) -> bool:
        if record.get("hidden") and not self.include_hidden:
            return True
        # include=false: por-entidad, igual que get_model_measurements v1.7.
        return record.get("metadata", {}).get("include") is False

    # -- resolución de métricas -----------------------------------------

    def _matches(self, record: dict[str, Any], filters: dict[str, Any],
                 cls: str | None, meta: dict[str, Any]) -> bool:
        if self._excluded(record):
            return False
        if filters.get("classification") is not None \
                and cls != filters["classification"]:
            return False
        if filters.get("type") is not None and record["type"] != filters["type"]:
            return False
        if filters.get("layer") is not None and record["layer"] != filters["layer"]:
            return False
        if filters.get("level") is not None and meta.get("level") != filters["level"]:
            return False
        if filters.get("zone") is not None and meta.get("zone") != filters["zone"]:
            return False
        if filters.get("discipline") is not None \
                and meta.get("discipline") != filters["discipline"]:
            return False
        if filters.get("system") is not None and meta.get("system") != filters["system"]:
            return False
        return True

    def resolve_metric(self, filters: dict[str, Any],
                       metric: str) -> dict[str, Any]:
        """Agrega una métrica sobre los registros que cumplen los filtros.

        Reglas anti-doble-cómputo (§8.5):
        - volumen: solo se suma el sólido CERTIFICADO más externo (si un
          grupo con volumen contiene otro grupo con volumen, el interior
          ya está dentro del exterior y no se vuelve a contar);
        - count: solo cuentan contenedores (grupos/instancias) clasificados
          —una puerta/componente es una unidad— excluyendo los anidados
          dentro de otro contenedor ya contado de la misma clasificación.

        Devuelve {value, family, entity_refs, entity_ref_count,
        entity_refs_truncated, matched} en unidades del snapshot.
        """
        family = METRIC_FAMILIES[metric]
        total = 0.0
        refs: list[dict[str, Any]] = []
        for record in self.entities:
            cls, meta = self.effective_of(record)
            if not self._matches(record, filters, cls, meta):
                continue
            if metric == "count":
                if record["type"] not in CONTAINER_TYPES:
                    continue
                # Unidad = contenedor clasificado más externo: si un
                # ancestro también matchea (misma clasificación), este
                # ya se contó.
                outer = False
                for aid in _ancestor_ids(record):
                    parent = self.by_id.get(aid)
                    if parent is None:
                        continue
                    pcls, _ = self.effective_of(parent)
                    if pcls == filters.get("classification") \
                            and parent["type"] in CONTAINER_TYPES \
                            and not self._excluded(parent):
                        outer = True
                        break
                if outer:
                    continue
                refs.append(self._ref(record))
                continue
            if metric not in record.get("metrics", {}):
                continue
            if metric == "volume":
                # Sólido interior de otro sólido matcheado: no repetir.
                outer = False
                for aid in _ancestor_ids(record):
                    parent = self.by_id.get(aid)
                    if parent is not None and "volume" in parent.get("metrics", {}):
                        outer = True
                        break
                if outer:
                    continue
            total += record["metrics"][metric]
            refs.append(self._ref(record))
        if metric == "count":
            total = float(len(refs))
        return {
            "value": total,
            "family": family,
            "entity_refs": refs[:MAX_ENTITY_REFS],
            "entity_ref_count": len(refs),
            "entity_refs_truncated": len(refs) > MAX_ENTITY_REFS,
            "matched": len(refs) > 0,
        }

    @staticmethod
    def _ref(record: dict[str, Any]) -> dict[str, Any]:
        return {"id": record["id"], "persistent_id": record["persistent_id"]}


# ----------------------------------------------------------------------
# Validación de perfiles (esquema, unidades, ciclos, procedencia)
# ----------------------------------------------------------------------

_OPS_BINARY = ("add", "sub", "mul", "div", "pow", "min", "max")
_OPS_UNARY = ("neg", "abs", "round", "ceil", "floor")
_OPS = _OPS_BINARY + _OPS_UNARY
PARAM_TYPES = ("number", "enum", "bool")


def _formula_params(node: dict[str, Any], acc: set[str]) -> None:
    if not isinstance(node, dict):
        return
    kind = node.get("op")
    if node.get("param") is not None:
        acc.add(node["param"])
    if node.get("qty") is not None:
        return  # referencia entre reglas: se valida aparte (ciclos)
    if kind is None:
        return
    for child in node.get("args") or []:
        _formula_params(child, acc)


def _formula_metrics(node: dict[str, Any], acc: set[str]) -> None:
    if not isinstance(node, dict):
        return
    if node.get("metric") is not None:
        acc.add(node["metric"])
    for child in node.get("args") or []:
        _formula_metrics(child, acc)


def _is_bare_metric(node: Any) -> bool:
    return (isinstance(node, dict) and node.get("metric") is not None
            and "op" not in node and "param" not in node
            and "qty" not in node and "const" not in node)


def _node_family(node: Any, profile: dict[str, Any],
                 rule_families: dict[str, str],
                 path: str) -> str:
    """Familia estática de un nodo (validación de tipos §8.1)."""
    if not isinstance(node, dict):
        raise QtoValidationError(
            f"{path}: la fórmula debe ser un objeto (nodo de expresión), "
            f"no {node!r}"
        )
    if node.get("const") is not None or ("const" in node):
        unit = node.get("unit", "count")
        return family_of_unit(unit)
    if node.get("param") is not None:
        name = node["param"]
        params = profile.get("params") or {}
        if name not in params:
            raise QtoValidationError(
                f"{path}: el parámetro '{name}' no existe en el perfil"
            )
        unit = params[name].get("unit") or "count"
        return family_of_unit(unit)
    if node.get("metric") is not None:
        metric = node["metric"]
        if metric not in METRIC_FAMILIES:
            raise QtoValidationError(
                f"{path}: métrica desconocida '{metric}'. Válidas: "
                f"{', '.join(sorted(METRIC_FAMILIES))}"
            )
        return METRIC_FAMILIES[metric]
    if node.get("qty") is not None:
        rule_id = node["qty"]
        if rule_id not in rule_families:
            raise QtoValidationError(
                f"{path}: la partida '{rule_id}' referenciada no existe "
                "(referencias entre reglas deben apuntar a partidas del "
                "mismo perfil)"
            )
        return rule_families[rule_id]
    op = node.get("op")
    if op is None:
        raise QtoValidationError(
            f"{path}: nodo sin 'const', 'param', 'metric', 'qty' ni 'op'; "
            f"recibido {node!r}"
        )
    if op not in _OPS:
        raise QtoValidationError(
            f"{path}: operación '{op}' no permitida. Válidas: "
            f"{', '.join(_OPS)} (motor declarativo, sin eval)"
        )
    args = node.get("args")
    if not isinstance(args, list) or not args:
        raise QtoValidationError(f"{path}: '{op}' requiere 'args' no vacío")
    n_expected = 1 if op in _OPS_UNARY else 2
    if len(args) != n_expected:
        raise QtoValidationError(
            f"{path}: '{op}' espera {n_expected} argumento(s), "
            f"recibidos {len(args)}"
        )
    if op == "round":
        # round(x, to): el multiplicador va en 'to', no en args.
        to = node.get("to")
        if not _is_number(to) or to <= 0:
            raise QtoValidationError(
                f"{path}: 'round' requiere 'to' numérico > 0"
            )
    if op == "div":
        zero_policy = node.get("on_zero", "error")
        if zero_policy not in ("error", "zero"):
            raise QtoValidationError(
                f"{path}: on_zero debe ser 'error' o 'zero' "
                f"(recibido '{zero_policy}')"
            )
    if op == "pow":
        exponent = args[1]
        if not (isinstance(exponent, dict)
                and exponent.get("const") is not None
                and float(exponent["const"]).is_integer()
                and 0 <= float(exponent["const"]) <= 3):
            raise QtoValidationError(
                f"{path}: 'pow' exige exponente entero constante entre 0 y 3 "
                "(álgebra de unidades cerrada)"
            )
    fams = [_node_family(a, profile, rule_families, f"{path}.{op}[{i}]")
            for i, a in enumerate(args)]
    vecs = [FAMILY_VECTORS[f] for f in fams]
    if op in ("add", "sub", "min", "max"):
        if vecs[0] != vecs[1]:
            raise QtoValidationError(
                f"{path}: '{op}' mezcla unidades incompatibles "
                f"({', '.join(fams)})"
            )
        return fams[0]
    if op == "mul":
        vector = tuple(a + b for a, b in zip(vecs[0], vecs[1]))
        if vector not in VECTOR_TO_FAMILY:
            raise QtoValidationError(
                f"{path}: 'mul' produce una familia no permitida "
                f"({fams[0]} × {fams[1]}); familias válidas: "
                f"{', '.join(sorted(FAMILY_VECTORS))}"
            )
        return VECTOR_TO_FAMILY[vector]
    if op == "div":
        vector = tuple(a - b for a, b in zip(vecs[0], vecs[1]))
        if vector not in VECTOR_TO_FAMILY:
            raise QtoValidationError(
                f"{path}: 'div' produce una familia no permitida "
                f"({fams[0]} / {fams[1]}); invierte o reordena la fórmula"
            )
        return VECTOR_TO_FAMILY[vector]
    if op == "pow":
        exponent = int(float(args[1]["const"]))
        vector = tuple(a * exponent for a in vecs[0])
        if vector not in VECTOR_TO_FAMILY:
            raise QtoValidationError(
                f"{path}: 'pow' excede las familias permitidas"
            )
        return VECTOR_TO_FAMILY[vector]
    # neg/abs/round/ceil/floor: conservan la familia
    return fams[0]


def _detect_cycles(partidas: list[dict[str, Any]]) -> None:
    """DFS con estados: partidas que se referencian en ciclo."""
    graph: dict[str, list[str]] = {}
    for p in partidas:
        deps: list[str] = []
        _collect_qty(p["formula"], deps)
        graph[p["rule_id"]] = deps
    state: dict[str, int] = {}  # 0=visitando, 1=hecho

    def visit(node: str, stack: list[str]) -> None:
        mark = state.get(node)
        if mark == 0:
            raise QtoValidationError(
                "Fórmula cíclica detectada: " + " → ".join(stack + [node])
            )
        if mark == 1:
            return
        state[node] = 0
        for dep in graph.get(node, []):
            visit(dep, stack + [node])
        state[node] = 1

    for rule_id in graph:
        visit(rule_id, [])


def _collect_qty(node: Any, acc: list[str]) -> None:
    if not isinstance(node, dict):
        return
    if node.get("qty") is not None:
        acc.append(node["qty"])
    for child in node.get("args") or []:
        _collect_qty(child, acc)


def validate_profile(profile: dict[str, Any]) -> list[str]:
    """Valida un perfil completo. Devuelve la lista de problemas (vacía=ok).

    Comprueba (§8.1): esquema, regla_id únicos, métricas conocidas,
    parámetros existentes y con tipo/unidad coherentes, unidades de
    salida de cada partida, ciclos entre reglas y que solo las
    partidas con fórmula métrica desnuda se declaren geométricas.
    """
    issues: list[str] = []
    try:
        _validate_profile_or_raise(profile)
    except QtoError as exc:
        issues.append(str(exc))
    return issues


def _validate_profile_or_raise(profile: dict[str, Any]) -> None:
    if not isinstance(profile, dict):
        raise QtoValidationError("El perfil debe ser un objeto JSON")
    for key in ("profile_id", "name", "version", "author", "created_at"):
        if not isinstance(profile.get(key), str) or not profile[key]:
            raise QtoValidationError(
                f"El perfil necesita el campo de texto '{key}' "
                "(versionado y autoría, §8.1)"
            )
    base = profile.get("quantity_base", "m")
    if base not in BASES:
        raise QtoValidationError(
            f"quantity_base inválido '{base}'. Usa: {', '.join(BASES)}"
        )
    params = profile.get("params") or {}
    if not isinstance(params, dict):
        raise QtoValidationError("'params' debe ser un objeto {nombre: def}")
    for name, spec in params.items():
        if not isinstance(spec, dict):
            raise QtoValidationError(f"El parámetro '{name}' debe ser un objeto")
        ptype = spec.get("type", "number")
        if ptype not in PARAM_TYPES:
            raise QtoValidationError(
                f"Parámetro '{name}': tipo '{ptype}' no válido "
                f"({', '.join(PARAM_TYPES)})"
            )
        unit = spec.get("unit")
        if unit is not None:
            family_of_unit(unit)  # valida vocabulario y familia
        if spec.get("value") is not None:
            if ptype == "number" and not _is_number(spec["value"]):
                raise QtoValidationError(
                    f"Parámetro '{name}': valor numérico esperado"
                )
            if ptype == "bool" and not isinstance(spec["value"], bool):
                raise QtoValidationError(
                    f"Parámetro '{name}': valor booleano esperado"
                )
            if ptype == "enum" and spec.get("value") not in (spec.get("choices") or []):
                raise QtoValidationError(
                    f"Parámetro '{name}': valor fuera de las opciones "
                    f"{spec.get('choices')}"
                )
    partidas = profile.get("partidas")
    if not isinstance(partidas, list) or not partidas:
        raise QtoValidationError(
            "El perfil necesita 'partidas' (lista, al menos una)"
        )
    ids: set[str] = set()
    rule_families: dict[str, str] = {}
    for i, partida in enumerate(partidas):
        path = f"partidas[{i}]"
        if not isinstance(partida, dict):
            raise QtoValidationError(f"{path}: cada partida es un objeto")
        rule_id = partida.get("rule_id")
        if not isinstance(rule_id, str) or not rule_id:
            raise QtoValidationError(f"{path}: 'rule_id' es obligatorio")
        if rule_id in ids:
            raise QtoValidationError(
                f"{path}: 'rule_id' duplicado '{rule_id}'"
            )
        ids.add(rule_id)
        if not partida.get("name"):
            raise QtoValidationError(f"{path}: falta 'name'")
        qtype = partida.get("quantity_type")
        if qtype not in QUANTITY_TYPES:
            raise QtoValidationError(
                f"{path}: quantity_type '{qtype}' no válido "
                f"({', '.join(QUANTITY_TYPES)})"
            )
        unit = partida.get("unit")
        if not unit:
            raise QtoValidationError(f"{path}: falta la unidad 'unit'")
        family = family_of_unit(unit)
        rule_families[rule_id] = family
        if qtype == "geometric_exact" and not _is_bare_metric(partida.get("formula")):
            raise QtoValidationError(
                f"{path}: una partida geométrica exacta solo puede ser una "
                "métrica medida desnuda ({metric, filtros}); para calcular "
                "usa quantity_type 'derived' (§8.2)"
            )
        if partida.get("scope") is not None and not isinstance(partida["scope"], list):
            raise QtoValidationError(f"{path}: 'scope' debe ser una lista")
        if partida.get("round_to") is not None \
                and (not _is_number(partida["round_to"]) or partida["round_to"] <= 0):
            raise QtoValidationError(f"{path}: 'round_to' debe ser > 0")
    # Familias de fórmulas (necesita rule_families completo) + coincidencia
    # con la unidad declarada de la partida + coherencia de divisas.
    for i, partida in enumerate(partidas):
        path = f"partidas[{i}] ({partida['rule_id']})"
        fam = _node_family(partida["formula"], profile, rule_families, path)
        declared = family_of_unit(partida["unit"])
        if fam != declared:
            raise QtoValidationError(
                f"{path}: la fórmula produce familia '{fam}' pero la partida "
                f"declara '{declared}' ({partida['unit']})"
            )
        if declared.startswith("money"):
            needed: set[str] = set()
            _formula_params(partida["formula"], needed)
            declared_cur = currency_of(partida["unit"])
            for name in sorted(needed):
                param_cur = currency_of((params.get(name) or {}).get("unit") or "")
                if param_cur and declared_cur and param_cur != declared_cur:
                    raise QtoValidationError(
                        f"{path}: la partida declara '{partida['unit']}' pero "
                        f"usa el parámetro '{name}' en '{param_cur}'; usa UNA "
                        "sola moneda por perfil (las divisas no se convierten)"
                    )
    _detect_cycles(partidas)


# ----------------------------------------------------------------------
# Evaluación
# ----------------------------------------------------------------------

class _ParamSpec:
    __slots__ = ("name", "value", "unit", "family", "source", "author",
                 "date", "notes", "provided")

    def __init__(self, name: str, spec: dict[str, Any]) -> None:
        self.name = name
        self.value = spec.get("value")
        self.unit = spec.get("unit") or "count"
        self.family = family_of_unit(self.unit)
        self.source = spec.get("source")
        self.author = spec.get("author")
        self.date = spec.get("date")
        self.notes = spec.get("notes")
        self.provided = self.value is not None


def _merge_params(profile_params: dict[str, Any],
                  overrides: dict[str, Any] | None) -> dict[str, _ParamSpec]:
    """Combina los parámetros del perfil con los del usuario (§8.1).

    El override SIEMPRE trae procedencia propia; si trae solo el valor
    se rechaza (fuente obligatoria para trazar cada cantidad).
    """
    merged: dict[str, _ParamSpec] = {}
    for name, spec in (profile_params or {}).items():
        merged[name] = _ParamSpec(name, spec)
    for name, over in (overrides or {}).items():
        if name not in merged:
            raise QtoValidationError(
                f"El perfil no declara el parámetro '{name}'; decláralo en "
                "el perfil para versionarlo (§8.1)"
            )
        spec = merged[name]
        if isinstance(over, dict):
            if "value" not in over:
                raise QtoValidationError(
                    f"Override del parámetro '{name}': falta 'value'"
                )
            spec.value = over.get("value")
            spec.source = over.get("source")
            spec.author = over.get("author")
            spec.date = over.get("date")
            spec.notes = over.get("notes")
        else:
            raise QtoValidationError(
                f"Override del parámetro '{name}': usa {{value, source, "
                "author, date, notes}} — la fuente es obligatoria para la "
                "trazabilidad (§8.1)"
            )
        spec.provided = spec.value is not None
    return merged


def _formula_text(node: Any, profile: dict[str, Any]) -> str:
    """Renderiza la fórmula como texto legible y reproducible."""
    if not isinstance(node, dict):
        return str(node)
    if "const" in node:
        return str(node["const"])
    if node.get("param") is not None:
        return f"«{node['param']}»"
    if node.get("metric") is not None:
        filters = [f"{k}={node[k]}" for k in
                   ("classification", "type", "layer", "level", "zone",
                    "discipline", "system") if node.get(k) is not None]
        suffix = f"[{'; '.join(filters)}]" if filters else ""
        return f"{node['metric']}{suffix}"
    if node.get("qty") is not None:
        return f"«qty:{node['qty']}»"
    op = node.get("op")
    args = [_formula_text(a, profile) for a in (node.get("args") or [])]
    symbols = {"add": "+", "sub": "-", "mul": "*", "div": "/", "pow": "^",
               "neg": "-", "abs": "abs", "min": "min", "max": "max",
               "round": "round", "ceil": "ceil", "floor": "floor"}
    sym = symbols.get(op, str(op))
    if op in _OPS_UNARY:
        extra = f", {node['to']}" if op == "round" else ""
        return f"{sym}({args[0]}{extra})"
    return f"({args[0]} {sym} {args[1]})"


class _Evaluator:
    """Evaluador de fórmulas: (valor, familia) por nodo. Sin eval."""

    def __init__(self, profile: dict[str, Any], index: SnapshotIndex,
                 params: dict[str, _ParamSpec],
                 results: dict[str, dict[str, Any]]) -> None:
        self.profile = profile
        self.index = index
        self.params = params
        self.results = results  # partidas ya resueltas (para qty)
        self.refs_by_rule: dict[str, list[dict[str, Any]]] = {}

    def metric_value(self, filters: dict[str, Any], metric: str) -> tuple[float, str]:
        resolved = self.index.resolve_metric(filters, metric)
        self.refs_by_rule.setdefault("current", []).extend(resolved["entity_refs"])
        self.refs_by_rule["current_count"] = \
            self.refs_by_rule.get("current_count", 0) + resolved["entity_ref_count"]
        return resolved["value"], resolved["family"]

    def eval(self, node: Any) -> tuple[float, str]:
        if not isinstance(node, dict):
            raise QtoEvaluationError(f"Nodo de fórmula inválido: {node!r}")
        if "const" in node:
            family = family_of_unit(node.get("unit") or "count")
            return float(node["const"]), family
        if node.get("param") is not None:
            spec = self.params[node["param"]]
            if not spec.provided:
                raise QtoEvaluationError(
                    f"Parámetro sin valor: '{node['param']}' "
                    f"({spec.source or 'sin fuente'})"
                )
            if not _is_number(spec.value):
                raise QtoEvaluationError(
                    f"El parámetro '{node['param']}' debe ser numérico "
                    f"(recibido {spec.value!r})"
                )
            # Normaliza el valor del parámetro a la base del snapshot:
            # así 'l/m2' o 'kg/m' operan coherentemente con métricas en
            # cualquier base (mm, in, ft...). Las unidades monetarias se
            # renormalizan MANTENIENDO su divisa (nunca se convierten).
            value = float(spec.value)
            if spec.family == "count":
                pass
            elif spec.family.startswith("money"):
                target = money_unit_in_base(spec.unit, self.index.base)
                value = convert(value, spec.unit, target) \
                    if target != spec.unit.lower().strip() else value
            else:
                target = family_unit_in_base(spec.family, self.index.base)
                value = convert(value, spec.unit, target)
            return value, spec.family
        if node.get("metric") is not None:
            filters = {k: node[k] for k in
                      ("classification", "type", "layer", "level", "zone",
                       "discipline", "system") if node.get(k) is not None}
            return self.metric_value(filters, node["metric"])
        if node.get("qty") is not None:
            result = self.results.get(node["qty"])
            if result is None or result.get("value") is None:
                raise QtoEvaluationError(
                    f"La partida referenciada '{node['qty']}' no tiene valor "
                    "(se omitió por falta de datos o parámetros)"
                )
            # Trazabilidad (§8.7): la partida hereda las entidades de
            # origen de su base referenciada.
            self.refs_by_rule.setdefault("current", []).extend(
                result.get("entity_refs") or [])
            self.refs_by_rule["current_count"] = \
                self.refs_by_rule.get("current_count", 0) \
                + (result.get("entity_ref_count") or 0)
            family = family_of_unit(result["unit"])
            # La aritmética interna trabaja en la BASE del snapshot: el
            # valor qty está en la unidad DECLARADA de su partida (p. ej.
            # litros) y se renormaliza aquí para no mezclar escalas.
            value = result["value"]
            if family != "count":
                target = family_unit_in_base(family, self.index.base)
                value = convert(value, result["unit"], target)
            return value, family
        op = node.get("op")
        args = [self.eval(a) for a in node.get("args") or []]
        if op == "add":
            return args[0][0] + args[1][0], args[0][1]
        if op == "sub":
            return args[0][0] - args[1][0], args[0][1]
        if op == "mul":
            vec = tuple(a + b for a, b in
                        zip(FAMILY_VECTORS[args[0][1]],
                            FAMILY_VECTORS[args[1][1]]))
            if vec not in VECTOR_TO_FAMILY:
                raise QtoEvaluationError(
                    f"'mul' produce familia no permitida en ejecución "
                    f"({args[0][1]} × {args[1][1]})"
                )
            return args[0][0] * args[1][0], VECTOR_TO_FAMILY[vec]
        if op == "div":
            vec = tuple(a - b for a, b in
                        zip(FAMILY_VECTORS[args[0][1]],
                            FAMILY_VECTORS[args[1][1]]))
            if vec not in VECTOR_TO_FAMILY:
                raise QtoEvaluationError(
                    f"'div' produce familia no permitida en ejecución "
                    f"({args[0][1]} / {args[1][1]})"
                )
            if args[1][0] == 0.0:
                if node.get("on_zero", "error") == "zero":
                    return 0.0, VECTOR_TO_FAMILY[vec]
                raise QtoEvaluationError(
                    "División por cero (denominador = 0); corrige la regla, "
                    "el parámetro o usa on_zero='zero' si el cero es válido"
                )
            return args[0][0] / args[1][0], VECTOR_TO_FAMILY[vec]
        if op == "pow":
            exponent = int(node["args"][1]["const"])
            vec = tuple(a * exponent for a in FAMILY_VECTORS[args[0][1]])
            if vec not in VECTOR_TO_FAMILY:
                raise QtoEvaluationError(
                    "'pow' excede las familias permitidas en ejecución"
                )
            return (args[0][0] ** exponent, args[0][1])
        if op == "neg":
            return -args[0][0], args[0][1]
        if op == "abs":
            return abs(args[0][0]), args[0][1]
        if op == "min":
            return min(args[0][0], args[1][0]), args[0][1]
        if op == "max":
            return max(args[0][0], args[1][0]), args[0][1]
        if op == "round":
            to = float(node["to"])
            return round(args[0][0] / to) * to, args[0][1]
        if op == "ceil":
            return float(math.ceil(args[0][0])), args[0][1]
        if op == "floor":
            return float(math.floor(args[0][0])), args[0][1]
        raise QtoEvaluationError(f"Operación no permitida: {op!r}")


def _resolve_topologically(partidas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ordena las partidas respetando las referencias qty (determinista)."""
    by_id = {p["rule_id"]: p for p in partidas}
    order: list[dict[str, Any]] = []
    state: dict[str, int] = {}

    def visit(rule_id: str) -> None:
        mark = state.get(rule_id)
        if mark == 1:
            return
        if mark == 0:
            raise QtoValidationError(
                f"Fórmula cíclica implicando '{rule_id}'"
            )
        state[rule_id] = 0
        deps: list[str] = []
        _collect_qty(by_id[rule_id]["formula"], deps)
        for dep in deps:
            visit(dep)
        state[rule_id] = 1
        order.append(by_id[rule_id])

    for p in partidas:
        visit(p["rule_id"])
    return order


def run_takeoff(profile: dict[str, Any], snapshot: dict[str, Any],
                param_overrides: dict[str, Any] | None = None
                ) -> dict[str, Any]:
    """Ejecuta un perfil sobre un snapshot y devuelve el informe QTO.

    Toda partida es trazable: métricas de origen (con referencias a
    entidades), fórmula renderizada, parámetros con procedencia y
    advertencias. Las partidas con parámetros ausentes o sin fuente se
    OMITEN con advertencia —nunca se inventa un 0—.
    """
    issues = validate_profile(profile)
    if issues:
        raise QtoValidationError("Perfil inválido: " + "; ".join(issues))
    params = _merge_params(profile.get("params") or {}, param_overrides)
    index = SnapshotIndex(snapshot)
    ordered = _resolve_topologically(profile["partidas"])
    results: dict[str, dict[str, Any]] = {}
    evaluator = _Evaluator(profile, index, params, results)

    for partida in ordered:
        rule_id = partida["rule_id"]
        warnings: list[str] = []
        params_used: dict[str, dict[str, Any]] = {}
        needed: set[str] = set()
        _formula_params(partida["formula"], needed)
        for name in sorted(needed):
            spec = params[name]
            params_used[name] = {
                "value": spec.value, "unit": spec.unit, "source": spec.source,
                "author": spec.author, "date": spec.date, "notes": spec.notes,
            }
        # Parámetros requeridos sin valor → omitir (nunca 0 en silencio).
        missing = [n for n in sorted(needed) if not params[n].provided]
        if missing:
            results[rule_id] = _skip(partida, params_used, [],
                                     warning=f"param_missing: {', '.join(missing)}")
            continue
        # Procedencia obligatoria en estimadas/de compra (§8.1).
        qtype = partida["quantity_type"]
        if qtype in ("estimated", "purchase"):
            no_source = [n for n in sorted(needed)
                         if params[n].source in (None, "")]
            if no_source:
                results[rule_id] = _skip(
                    partida, params_used, [],
                    warning="param_without_source: " + ", ".join(no_source))
                continue
        elif qtype == "derived":
            for n in sorted(needed):
                if params[n].source in (None, ""):
                    warnings.append(
                        f"param_without_source (aviso): {n} sin fuente "
                        "documentada en una partida derivada"
                    )
        # Fórmula métrica: ¿hay fuente medida?
        metrics_needed: set[str] = set()
        _formula_metrics(partida["formula"], metrics_needed)
        has_metric = bool(metrics_needed)
        evaluator.refs_by_rule.pop("current", None)
        evaluator.refs_by_rule["current_count"] = 0
        try:
            value, family = evaluator.eval(partida["formula"])
        except QtoEvaluationError as exc:
            results[rule_id] = _skip(partida, params_used, [], warning=str(exc))
            continue
        refs = list(evaluator.refs_by_rule.get("current", []))
        seen: set[tuple[Any, Any]] = set()
        unique_refs: list[dict[str, Any]] = []
        for ref in refs:
            key = (ref.get("id"), ref.get("persistent_id"))
            if key not in seen:
                seen.add(key)
                unique_refs.append(ref)
        refs = unique_refs
        ref_count = len(refs)
        if has_metric and ref_count == 0 and partida.get("requires_measured_source"):
            # §8.4 (acero): sin despiece modelado NO se estima.
            results[rule_id] = _skip(
                partida, params_used, [],
                warning="no_measured_source: no hay entidades modeladas que "
                "satisfagan la métrica; esta partida no se estima sin datos "
                "del modelo")
            continue
        if has_metric and ref_count == 0:
            warnings.append(
                "no_measured_source: ningún registro del snapshot alimenta "
                "esta partida (¿falta clasificar o modelar?)")
        declared_unit = partida["unit"]
        if family_of_unit(declared_unit) != family:
            raise QtoValidationError(
                f"{rule_id}: familia calculada '{family}' ≠ declarada "
                f"'{family_of_unit(declared_unit)}'"
            )
        # Conversión base snapshot → unidad declarada de la partida.
        # Las divisas no se convierten (ya están en la moneda del
        # parámetro) y 'count' es adimensional.
        value_out = value
        if family not in ("count", "money"):
            base_unit = family_unit_in_base(family, index.base)
            value_out = convert(value, base_unit, declared_unit)
        round_to = partida.get("round_to")
        if round_to:
            value_out = round(value_out / round_to) * round_to
        basis: list[str] = []
        _collect_qty(partida["formula"], basis)
        if qtype in ("estimated", "purchase"):
            warnings.append(
                f"quantity_type={qtype}: esta cantidad incluye supuestos "
                "y no es una medición geométrica del modelo (§8.2)")
        results[rule_id] = {
            "rule_id": rule_id,
            "name": partida["name"],
            "quantity_type": qtype,
            "status": QUANTITY_STATUS[qtype],
            "value": value_out,
            "unit": declared_unit,
            "method": "metric_measure" if _is_bare_metric(partida["formula"])
                      else "declarative_rule",
            "formula_text": _formula_text(partida["formula"], profile),
            "scope": partida.get("scope") or [],
            "basis": basis,
            "params_used": [dict(p, name=n) for n, p in
                            sorted(params_used.items())],
            "entity_refs": refs[:MAX_ENTITY_REFS],
            "entity_ref_count": ref_count,
            "entity_refs_truncated": ref_count > MAX_ENTITY_REFS,
            "warnings": warnings,
            "notes": partida.get("notes"),
            "omitted": False,
        }

    # Salida en el orden del perfil (determinista y legible).
    partidas_out = [results[p["rule_id"]] for p in profile["partidas"]]
    report = {
        "profile": {
            "profile_id": profile["profile_id"],
            "name": profile["name"],
            "version": profile["version"],
            "author": profile["author"],
        },
        "quantity_base": index.base,
        "partidas": partidas_out,
        "summary": _summary(index, partidas_out),
        "snapshot_warnings": snapshot.get("warnings") or [],
        "reproducibility": {
            "engine": "qto_engine/1.0",
            "snapshot_hash": snapshot_hash(snapshot),
            "profile_hash": canonical_hash(profile),
            "params_hash": canonical_hash({
                n: {"value": p.value, "source": p.source, "unit": p.unit}
                for n, p in sorted(params.items())}),
            "deterministic": True,
        },
    }
    return report


def _skip(partida: dict[str, Any], params_used: dict[str, Any],
          basis: list[str], warning: str) -> dict[str, Any]:
    return {
        "rule_id": partida["rule_id"],
        "name": partida["name"],
        "quantity_type": partida["quantity_type"],
        "status": "skipped",
        "value": None,
        "unit": partida.get("unit"),
        "method": "declarative_rule",
        "formula_text": _formula_text(partida.get("formula", {}), partida),
        "scope": partida.get("scope") or [],
        "basis": basis,
        "params_used": [dict(p, name=n) for n, p in sorted(params_used.items())],
        "entity_refs": [],
        "entity_ref_count": 0,
        "entity_refs_truncated": False,
        "warnings": [warning],
        "notes": partida.get("notes"),
        "omitted": True,
    }


def _summary(index: SnapshotIndex,
             partidas: list[dict[str, Any]]) -> dict[str, Any]:
    """Resumen del informe (§8.6): por tipo de cantidad, clasificación,
    planta y zona —agregado desde los registros con herencia."""
    by_type: dict[str, dict[str, Any]] = {}
    for p in partidas:
        bucket = by_type.setdefault(p["quantity_type"], {"partidas": 0, "value": 0.0})
        bucket["partidas"] += 1
        if p["value"] is not None:
            bucket["value"] += p["value"]
    by_classification: dict[str, float] = {}
    by_level: dict[str, float] = {}
    by_zone: dict[str, float] = {}
    by_discipline: dict[str, float] = {}
    for record in index.entities:
        if index._excluded(record):
            continue
        cls, meta = index.effective_of(record)
        area = record.get("metrics", {}).get("area_net") or 0.0
        volume = record.get("metrics", {}).get("volume") or 0.0
        length = record.get("metrics", {}).get("length") \
            or record.get("metrics", {}).get("perimeter") or 0.0
        if cls:
            by_classification[cls] = by_classification.get(cls, 0.0) + area
        for key, target in (("level", by_level), ("zone", by_zone),
                            ("discipline", by_discipline)):
            value = meta.get(key)
            if value:
                target[value] = target.get(value, 0.0) + area + volume + length
    return {
        "by_quantity_type": by_type,
        "area_by_classification": by_classification,
        "by_level": by_level,
        "by_zone": by_zone,
        "by_discipline": by_discipline,
    }


def snapshot_hash(snapshot: dict[str, Any]) -> str:
    """Hash de reproducibilidad del snapshot (sin marca de tiempo).

    Dos capturas del mismo modelo en la misma base dan el mismo hash:
    así se distingue un cambio GEOMÉTRICO de un cambio de REGLAS (§8.7).
    """
    entities = normalize_entities(snapshot.get("entities") or [])
    measurements = snapshot.get("measurements") or {}
    content = {
        "unit_base": snapshot.get("unit_base"),
        "include_hidden": bool(snapshot.get("include_hidden")),
        "totals": measurements.get("totals"),
        "counts": measurements.get("counts"),
        "by_classification": measurements.get("by_classification"),
        "entities": [{k: e[k] for k in
                      ("id", "persistent_id", "type", "layer",
                       "classification", "metadata", "metrics", "hidden")}
                     for e in entities],
    }
    return canonical_hash(content)


# ----------------------------------------------------------------------
# Comparación de snapshots (§8.7)
# ----------------------------------------------------------------------

def _entity_key(record: dict[str, Any]) -> tuple[str, Any]:
    if record.get("persistent_id"):
        return ("pid", record["persistent_id"])
    return ("eid", record["id"])


def _record_metrics(snapshot: dict[str, Any]) -> dict[Any, dict[str, Any]]:
    out: dict[tuple[str, Any], dict[str, Any]] = {}
    for rec in normalize_entities(snapshot.get("entities") or []):
        out[_entity_key(rec)] = rec
    return out


def compare_snapshots(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Compara dos snapshots de medición (§8.7).

    - Empareja por persistent_id (y por entityID como respaldo).
    - Reporta entidades nuevas, eliminadas y modificadas con diferencias
      absolutas y porcentuales por métrica.
    - Aísla los cambios de REGLAS/PARÁMETROS (qto_context) para no
      atribuirlos a modificaciones geométricas.
    """
    tol = 1e-9
    old_recs = _record_metrics(old)
    new_recs = _record_metrics(new)
    added = [new_recs[k] for k in sorted(new_recs.keys() - old_recs.keys())
             if k in new_recs]
    removed = [old_recs[k] for k in sorted(old_recs.keys() - new_recs.keys())
               if k in old_recs]
    changed: list[dict[str, Any]] = []
    for key in sorted(old_recs.keys() & new_recs.keys()):
        o, n = old_recs[key], new_recs[key]
        diff: dict[str, Any] = {}
        for metric in sorted(set(o["metrics"]) | set(n["metrics"])):
            ov = o["metrics"].get(metric)
            nv = n["metrics"].get(metric)
            if ov is None and nv is None:
                continue
            if ov is None or nv is None:
                diff[metric] = {"old": ov, "new": nv, "abs": None, "pct": None}
                continue
            abs_diff = abs(nv - ov)
            if abs_diff <= tol * max(1.0, abs(ov)):
                continue
            pct = None if ov == 0 else (nv - ov) / abs(ov) * 100.0
            diff[metric] = {"old": ov, "new": nv, "abs": abs_diff,
                            "pct": pct}
        cls_changed = o.get("classification") != n.get("classification")
        if diff or cls_changed:
            changed.append({
                "entity": {"id": n["id"],
                           "persistent_id": n["persistent_id"],
                           "old_classification": o.get("classification"),
                           "new_classification": n.get("classification")},
                "classification_changed": cls_changed,
                "metrics_diff": diff,
            })
    # Totales del modelo (get_model_measurements).
    totals_diff: dict[str, Any] = {}
    old_totals = (old.get("measurements") or {}).get("totals") or {}
    new_totals = (new.get("measurements") or {}).get("totals") or {}
    for metric in sorted(set(old_totals) | set(new_totals)):
        ov, nv = old_totals.get(metric), new_totals.get(metric)
        if ov is None and nv is None:
            continue
        if ov is None or nv is None:
            totals_diff[metric] = {"old": ov, "new": nv, "abs": None,
                                   "pct": None}
            continue
        abs_diff = abs((nv or 0.0) - (ov or 0.0))
        if abs_diff <= tol * max(1.0, abs(ov or 0.0)):
            continue
        pct = None if not ov else ((nv or 0.0) - ov) / abs(ov) * 100.0
        totals_diff[metric] = {"old": ov, "new": nv, "abs": abs_diff,
                              "pct": pct}
    # Cambios de reglas/parámetros: no son geometría (§8.7). Solo se
    # comparan cuando AMBOS snapshots ejecutaron un contexto QTO.
    rule_changes: list[str] = []
    old_ctx = old.get("qto_context") or {}
    new_ctx = new.get("qto_context") or {}
    if old_ctx and new_ctx:
        for field in ("profile_id", "profile_version", "params_hash"):
            if old_ctx.get(field) != new_ctx.get(field):
                rule_changes.append(
                    f"{field}: {old_ctx.get(field)!r} → {new_ctx.get(field)!r}")
    return {
        "old_snapshot": {"id": old.get("snapshot_id"),
                         "hash": snapshot_hash(old)},
        "new_snapshot": {"id": new.get("snapshot_id"),
                        "hash": snapshot_hash(new)},
        "same_geometry": snapshot_hash(old) == snapshot_hash(new),
        "added": [{"id": r["id"], "persistent_id": r["persistent_id"],
                   "type": r["type"],
                   "classification": r["classification"]} for r in added],
        "removed": [{"id": r["id"], "persistent_id": r["persistent_id"],
                     "type": r["type"],
                     "classification": r["classification"]} for r in removed],
        "changed": changed,
        "totals_diff": totals_diff,
        "rule_changes": rule_changes,
        "warning": (
            "rule_changes no vacío: las diferencias podrían provenir de "
            "reglas/parámetros, no de la geometría (§8.7)"
        ) if rule_changes else None,
    }
