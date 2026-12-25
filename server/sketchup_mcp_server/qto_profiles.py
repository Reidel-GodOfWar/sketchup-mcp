"""qto_profiles.py — Perfiles integrados de cantidades (v1.8.0).

Perfiles iniciales del ROADMAP §8.3: arquitectura, albañilería,
hormigón/estructura, encofrado, pavimentos y revestimientos, pintura e
impermeabilización, carpintería y equipamiento, instalaciones y
presupuesto/análisis de precios. Partidas de §8.4.

Convencies del catálogo (ADR-006):

- Los perfiles están VERSIONADOS (semver) y declaran autoría y fecha
  (§8.1); los parámetros llevan procedencia.
- Los valores por defecto de parámetros de supuestos (desperdicio,
  rendimientos...) son «default_perfil» con notas que piden
  verificación: son hipótesis de trabajo, nunca datos universales.
- Los parámetros que NO tienen por defecto aceptable (dosificación de
  mortero, formato de baldosa, precio, peso lineal del acero) se
  declaran SIN VALOR: su partida se omite con advertencia hasta que
  el usuario los aporte CON FUENTE Y FECHA (§8 criterios: sin precios
  ni normas como datos universales).
- El acero NUNCA se cuantifica por cuantías normativas (§8.4): solo con
  despiece modelado (clasificación other + sistema 'acero_despiece')
  y un peso lineal parametrizado con fuente.
- Las cantidades de compra (desperdicios, redondeos, envases) son
  partidas separadas y etiquetadas 'purchase': jamás se presentan como
  medición geométrica (§8.2).
"""

from __future__ import annotations

from typing import Any

from .qto_engine import validate_profile, QtoValidationError

CREATED = "2026-12-26"
AUTHOR = "SketchUp MCP (perfil integrado v1.8.0)"

# Fuente de los valores por defecto: hipótesis de trabajo revisables.
DEFAULT_SRC = "perfil_integrado_v1.8.0"
DEFAULT_NOTE = ("Valor por defecto del perfil integrado: hipótesis de "
                "trabajo ajena a tu proyecto. Revísala y sobrescribe el "
                "parámetro con tu fuente (ficha técnica, pliego, "
                "presupuesto) y fecha.")


def _param(value: Any, unit: str, notes: str, source: str | None = DEFAULT_SRC,
           author: str = AUTHOR, date: str = CREATED,
           ptype: str = "number") -> dict[str, Any]:
    return {"value": value, "unit": unit, "type": ptype, "source": source,
            "author": author, "date": date, "notes": notes}


def _required_param(unit: str, notes: str) -> dict[str, Any]:
    """Parámetro SIN valor por defecto: exige fuente del usuario (§8.1)."""
    return {"value": None, "unit": unit, "type": "number", "source": None,
            "author": None, "date": None, "notes": notes}


def _metric(metric: str, classification: str | None = None,
            **filters: str) -> dict[str, Any]:
    node: dict[str, Any] = {"metric": metric}
    if classification is not None:
        node["classification"] = classification
    for key, value in filters.items():
        if value is not None:
            node[key] = value
    return node


def _qty(rule_id: str) -> dict[str, Any]:
    return {"qty": rule_id}


def _op(op: str, *args: Any, **extra: Any) -> dict[str, Any]:
    node: dict[str, Any] = {"op": op, "args": list(args)}
    node.update(extra)
    return node


def _partida(rule_id: str, name: str, quantity_type: str, unit: str,
             formula: dict[str, Any], scope: list[str] | None = None,
             requires_measured_source: bool = False, round_to: float | None = None,
             notes: str | None = None) -> dict[str, Any]:
    p: dict[str, Any] = {
        "rule_id": rule_id, "name": name, "quantity_type": quantity_type,
        "unit": unit, "formula": formula,
        "requires_measured_source": requires_measured_source,
    }
    if scope:
        p["scope"] = scope
    if round_to is not None:
        p["round_to"] = round_to
    if notes:
        p["notes"] = notes
    return p


# ----------------------------------------------------------------------
# 1. Arquitectura — hoja resumen de superficies y volúmenes
# ----------------------------------------------------------------------

ARQUITECTURA = {
    "profile_id": "arquitectura",
    "name": "Arquitectura — superficies y volúmenes",
    "version": "1.0.0",
    "author": AUTHOR,
    "created_at": CREATED,
    "description": (
        "Hoja resumen del modelo clasificado: superficies netas por "
        "elemento (muro, suelo, cubierta), volumen certificado y recuentos "
        "de escaleras y habitaciones. Base para el resto de perfiles."
    ),
    "quantity_base": "m",
    "params": {},
    "partidas": [
        _partida("wall_gross_area", "Muros: superficie bruta",
                 "geometric_exact", "m2",
                 _metric("area_gross", "wall"), ["wall"],
                 notes="Área bruta medida por caras clasificadas como muro."),
        _partida("wall_net_area", "Muros: superficie neta",
                 "geometric_exact", "m2",
                 _metric("area_net", "wall"), ["wall"],
                 notes="Área neta (con agujeros ya restados por la geometría)."),
        _partida("floor_area_net", "Suelos: superficie neta",
                 "geometric_exact", "m2",
                 _metric("area_net", "floor"), ["floor"]),
        _partida("roof_area_net", "Cubiertas: superficie neta",
                 "geometric_exact", "m2",
                 _metric("area_net", "roof"), ["roof"]),
        _partida("total_volume_certified", "Volumen total certificado",
                 "geometric_exact", "m3",
                 _metric("volume"),
                 notes=("Suma de volúmenes de sólidos con cáscara cerrada "
                        "(verificación manifold de v1.7); los no manifold "
                        "nunca aportan volumen.")),
        _partida("staircase_count", "Escaleras: unidades",
                 "geometric_exact", "count",
                 _metric("count", "staircase"), ["staircase"],
                 requires_measured_source=True,
                 notes="Conteo de contenedores clasificados como escalera."),
        _partida("room_count", "Habitaciones: unidades",
                 "geometric_exact", "count",
                 _metric("count", "room"), ["room"],
                 requires_measured_source=True),
    ],
}

# ----------------------------------------------------------------------
# 2. Albañilería — muros, bloques y morteros (§8.4)
# ----------------------------------------------------------------------

ALBANILERIA = {
    "profile_id": "albanileria",
    "name": "Albañilería — bloques, ladrillos y morteros",
    "version": "1.0.0",
    "author": AUTHOR,
    "created_at": CREATED,
    "description": (
        "Superficies de muros (bruta/neta), deducción explícita de "
        "aberturas, estimación de piezas según formato y junta "
        "configurados y mortero según dosificación del usuario. La "
        "superficie de compra añade desperdicio (partida separada)."
    ),
    "quantity_base": "m",
    "params": {
        "block_length": _param(
            0.40, "m", "Longitud de la cara vista de la pieda (formato). "
            + DEFAULT_NOTE),
        "block_height": _param(
            0.20, "m", "Altura de la pieda con su formato. " + DEFAULT_NOTE),
        "joint_vertical": _param(
            0.015, "m", "Junta vertical entre piezas. " + DEFAULT_NOTE),
        "joint_horizontal": _param(
            0.015, "m", "Junta horizontal (soga). " + DEFAULT_NOTE),
        "waste_factor": _param(
            0.03, "count", "Desperdicio de piezas por rotura y corte (3%). "
            + DEFAULT_NOTE),
        "mortar_per_m2": _required_param(
            "m3/m2", "Consumo de mortero por m2 de fábrica según TU "
            "dosificación (m3 por m2). Fuente: pliego o ensayo propio."),
    },
    "partidas": [
        _partida("wall_gross_area", "Muros: superficie bruta",
                 "geometric_exact", "m2",
                 _metric("area_gross", "wall"), ["wall"]),
        _partida("wall_net_area", "Muros: superficie neta medida",
                 "geometric_exact", "m2",
                 _metric("area_net", "wall"), ["wall"],
                 notes=("Superficie medida por el modelo: si el hueco está "
                        "recortado en la geometría, YA está restado aquí.")),
        _partida("openings_area", "Aberturas: superficie (caras de puerta y ventana)",
                 "derived", "m2",
                 _op("add",
                     _metric("area_net", "window"),
                     _metric("area_net", "door")),
                 ["window", "door"],
                 notes=("Suma de caras clasificadas como puerta/ventana. Solo "
                        "aplica si las aberturas están modeladas como paneles "
                        "clasificados.")),
        _partida("wall_area_after_deduction", "Muros: neta tras deducción explícita",
                 "derived", "m2",
                 _op("sub", _op("sub", _qty("wall_net_area"),
                                _metric("area_net", "window")),
                     _metric("area_net", "door")),
                 ["wall"],
                 notes=("USAR SOLO SI los huecos están modelados como paneles "
                        "clasificados y el muro SIN el hueco recortado; si "
                        "no, esta resta deduciría dos veces (§8.5). "
                        "Elige entre esta partida y wall_net_area según cómo "
                        "esté modelado el muro.")),
        _partida("blocks_estimate", "Piezas: estimación por formato y junta",
                 "estimated", "count",
                 _op("div", _qty("wall_net_area"),
                     _op("mul",
                         _op("add", {"param": "block_length"},
                             {"param": "joint_vertical"}),
                         _op("add", {"param": "block_height"},
                             {"param": "joint_horizontal"}))),
                 ["wall"],
                 notes=("Piezas teóricas = superficie neta / ((largo+junta "
                        "vertical) × (alto+junta horizontal)). Estimación: "
                        "no es una medición geométrica (§8.2).")),
        _partida("blocks_purchase", "Piezas: cantidad de compra (con desperdicio)",
                 "purchase", "count",
                 _op("ceil",
                     _op("mul", _qty("blocks_estimate"),
                         _op("add", {"const": 1}, {"param": "waste_factor"}))),
                 ["wall"],
                 notes="Piezas a pedir: estimación redondeada al alza más desperdicio."),
        _partida("mortar_volume", "Mortero: volumen según dosificación del usuario",
                 "estimated", "m3",
                 _op("mul", _qty("wall_net_area"),
                     {"param": "mortar_per_m2"}),
                 ["wall"],
                 notes=("Requiere el parámetro mortar_per_m2 CON FUENTE: "
                        "la dosificación no es un dato universal (§8.4). "
                        "Sin él, la partida se omite.")),
    ],
}

# ----------------------------------------------------------------------
# 3. Hormigón / estructura — volumen certificado y acero modelado
# ----------------------------------------------------------------------

HORMIGON_ESTRUCTURA = {
    "profile_id": "hormigon_estructura",
    "name": "Hormigón y estructura — volumen certificado y acero",
    "version": "1.0.0",
    "author": AUTHOR,
    "created_at": CREATED,
    "description": (
        "Volumen de hormigón por elemento (solo sólidos certificados "
        "manifold, v1.7), cantidad de compra con desperdicio configurable "
        "y acero SOLO con despiece modelado: jamás cuantías normativas "
        "automáticas (§8.4)."
    ),
    "quantity_base": "m",
    "params": {
        "waste_factor": _param(
            0.02, "count", "Desperdicio/mermas de hormigón (2%). " +
            DEFAULT_NOTE),
        "steel_kg_per_m": _required_param(
            "kg/m", "Peso lineal del acero modelado (kg/m) según diámetro "
            "de TU despiece. Fuente: tabla del proveedor o catálogo con "
            "fecha. Sin este parámetro con fuente, la partida de acero se "
            "omite (nunca se aplica una cuantía normativa automática, §8.4)."),
    },
    "partidas": [
        _partida("concrete_volume_certified", "Hormigón: volumen certificado total",
                 "geometric_exact", "m3", _metric("volume"),
                 notes="Solo sólidos con cáscara cerrada (v1.7)."),
        _partida("concrete_volume_slabs", "Hormigón: losas",
                 "geometric_exact", "m3",
                 _metric("volume", "slab"), ["slab"]),
        _partida("concrete_volume_beams", "Hormigón: vigas",
                 "geometric_exact", "m3",
                 _metric("volume", "beam"), ["beam"]),
        _partida("concrete_volume_columns", "Hormigón: columnas",
                 "geometric_exact", "m3",
                 _metric("volume", "column"), ["column"]),
        _partida("concrete_purchase", "Hormigón: cantidad de compra (con desperdicio)",
                 "purchase", "m3",
                 _op("ceil",
                     _op("mul", _qty("concrete_volume_certified"),
                         _op("add", {"const": 1}, {"param": "waste_factor"}))),
                 notes="Volumen a pedir: certificado × (1+desperdicio), redondeado al alza."),
        _partida("steel_rebar_length", "Acero: longitud de despiece modelado",
                 "geometric_exact", "m",
                 _metric("length", "other", system="acero_despiece"),
                 requires_measured_source=True,
                 notes=("Longitudes/aristas clasificadas como 'other' con "
                        "sistema 'acero_despiece'. Sin despiece modelado la "
                        "partida se omite: no se estima acero sin modelo "
                        "(§8.4).")),
        _partida("steel_rebar_mass", "Acero: masa del despiece modelado",
                 "estimated", "kg",
                 _op("mul", _qty("steel_rebar_length"),
                     {"param": "steel_kg_per_m"}),
                 requires_measured_source=True,
                 notes=("Masa = longitud del despiece × peso lineal "
                        "parametrizado con fuente. Requiere el despiece "
                        "modelado Y el parámetro steel_kg_per_m.")),
    ],
}

# ----------------------------------------------------------------------
# 4. Encofrado — solo superficies modeladas (§8.4)
# ----------------------------------------------------------------------

ENCOFRADO = {
    "profile_id": "encofrado",
    "name": "Encofrado — superficies en contacto",
    "version": "1.0.0",
    "author": AUTHOR,
    "created_at": CREATED,
    "description": (
        "Superficie de encofrado según las caras que el modelo marca "
        "para encofrar (clasificación 'other' + sistema 'encofrado'). "
        "Si no hay superficies modeladas y clasificadas, la partida se "
        "omite con advertencia: no se deduce del volumen."
    ),
    "quantity_base": "m",
    "params": {
        "waste_factor": _param(
            0.05, "count", "Sobremedida de tableros y reutilizaciones "
            "fallidas (5%). " + DEFAULT_NOTE),
    },
    "partidas": [
        _partida("formwork_area", "Encofrado: superficie modelada",
                 "geometric_exact", "m2",
                 _metric("area_net", "other", system="encofrado"),
                 requires_measured_source=True,
                 notes=("Clasifica las caras laterales con sistema "
                        "'encofrado' (classify_entity) para que alimenten "
                        "esta partida.")),
        _partida("formwork_purchase", "Encofrado: cantidad de compra",
                 "purchase", "m2",
                 _op("round",
                     _op("mul", _qty("formwork_area"),
                         _op("add", {"const": 1}, {"param": "waste_factor"})),
                     to=0.01),
                 notes="Superficie a adquirir con sobremedida, redondeada a 0.01 m2."),
    ],
}

# ----------------------------------------------------------------------
# 5. Pavimentos y revestimientos — recortes, baldosas y rodapié (§8.4)
# ----------------------------------------------------------------------

PAVIMENTOS = {
    "profile_id": "pavimentos_revestimientos",
    "name": "Pavimentos y revestimientos",
    "version": "1.0.0",
    "author": AUTHOR,
    "created_at": CREATED,
    "description": (
        "Superficie de pavimento medida, cantidad de compra con "
        "recortes/desperdicio, estimación de baldosas según TU formato y "
        "rodapié modelado (clasificación 'other' + sistema 'rodapie')."
    ),
    "quantity_base": "m",
    "params": {
        "waste_factor": _param(
            0.05, "count", "Recortes y desperdicio de pavimento (5%). " +
            DEFAULT_NOTE),
        "tile_length": _required_param(
            "m", "Largo de la baldosa/losa de TU formato. Fuente: ficha del "
            "producto."),
        "tile_width": _required_param(
            "m", "Ancho de la baldosa/losa de TU formato. Fuente: ficha del "
            "producto."),
    },
    "partidas": [
        _partida("floor_area_net", "Pavimento: superficie medida",
                 "geometric_exact", "m2",
                 _metric("area_net", "floor"), ["floor"]),
        _partida("flooring_purchase", "Pavimento: cantidad de compra (recortes)",
                 "purchase", "m2",
                 _op("round",
                     _op("mul", _qty("floor_area_net"),
                         _op("add", {"const": 1}, {"param": "waste_factor"})),
                     to=0.01),
                 notes="Superficie a pedir con recortes, redondeada a 0.01 m2."),
        _partida("tiles_estimate", "Baldosas: estimación por formato",
                 "estimated", "count",
                 _op("div", _qty("floor_area_net"),
                     _op("mul", {"param": "tile_length"},
                         {"param": "tile_width"})),
                 ["floor"],
                 notes=("Baldosas teóricas = superficie / (largo × ancho). "
                        "Requiere TU formato con fuente; sin él se omite.")),
        _partida("tiles_purchase", "Baldosas: cantidad de compra",
                 "purchase", "count",
                 _op("ceil",
                     _op("mul", _qty("tiles_estimate"),
                         _op("add", {"const": 1}, {"param": "waste_factor"}))),
                 notes="Cajas no: baldosas, redondeadas al alza con desperdicio."),
        _partida("skirting_length", "Rodapié: longitud modelada",
                 "geometric_exact", "m",
                 _metric("length", "other", system="rodapie"),
                 requires_measured_source=True,
                 notes=("Clasifica las aristas del rodapié con sistema "
                        "'rodapie'. Sin modelo, se omite (no se deduce del "
                        "perímetro: sería un supuesto no contenido en el "
                        "modelo, §8.2).")),
    ],
}

# ----------------------------------------------------------------------
# 6. Pintura e impermeabilización — rendimiento, manos y desperdicio
# ----------------------------------------------------------------------

PINTURA = {
    "profile_id": "pintura_impermeabilizacion",
    "name": "Pintura e impermeabilización",
    "version": "1.0.0",
    "author": AUTHOR,
    "created_at": CREATED,
    "description": (
        "Superficies a pintar (muros) e impermeabilizar (cubiertas) y "
        "litros según rendimiento por mano, número de manos y desperdicio "
        "CONFIGURADOS (§8.4). La compra se redondea a envases."
    ),
    "quantity_base": "m",
    "params": {
        "paint_liters_per_m2": _param(
            0.12, "l/m2", "Consumo de pintura por m2 y por mano (l/m2). " +
            DEFAULT_NOTE),
        "paint_coats": _param(
            2, "count", "Manos de pintura (2). " + DEFAULT_NOTE),
        "paint_waste_factor": _param(
            0.05, "count", "Desperdicio de pintura (5%). " + DEFAULT_NOTE),
        "can_volume_l": _param(
            4.0, "l", "Volumen del envase comercial (4 l). " + DEFAULT_NOTE),
        "waterproof_liters_per_m2": _required_param(
            "l/m2", "Consumo del impermeabilizante por m2 y por mano según "
            "ficha técnica del producto QUE USES (l/m2). Fuente obligatoria."),
    },
    "partidas": [
        _partida("wall_painted_area", "Pintura: superficie de muros",
                 "geometric_exact", "m2",
                 _metric("area_net", "wall"), ["wall"]),
        _partida("roof_waterproof_area", "Impermeabilización: superficie de cubiertas",
                 "geometric_exact", "m2",
                 _metric("area_net", "roof"), ["roof"]),
        _partida("paint_volume", "Pintura: litros estimados",
                 "estimated", "l",
                 _op("mul",
                     _op("mul",
                         _op("mul", _qty("wall_painted_area"),
                             {"param": "paint_liters_per_m2"}),
                         {"param": "paint_coats"}),
                     _op("add", {"const": 1},
                         {"param": "paint_waste_factor"})),
                 ["wall"],
                 notes="Litros = superficie × consumo por mano × manos × (1+desperdicio)."),
        _partida("paint_cans_purchase", "Pintura: envases a comprar",
                 "purchase", "count",
                 _op("ceil",
                     _op("div", _qty("paint_volume"),
                         {"param": "can_volume_l"})),
                 notes="Envases redondeados al alza."),
        _partida("waterproof_volume", "Impermeabilización: litros estimados",
                 "estimated", "l",
                 _op("mul", _qty("roof_waterproof_area"),
                     {"param": "waterproof_liters_per_m2"}),
                 ["roof"],
                 notes=("Requiere el rendimiento de TU producto con fuente "
                        "(ficha técnica y fecha); sin él se omite.")),
    ],
}

# ----------------------------------------------------------------------
# 7. Carpintería y equipamiento — recuentos (§8.4)
# ----------------------------------------------------------------------

CARPINTERIA = {
    "profile_id": "carpinteria_equipamiento",
    "name": "Carpintería y equipamiento — recuentos",
    "version": "1.0.0",
    "author": AUTHOR,
    "created_at": CREATED,
    "description": (
        "Recuento de unidades de puertas, ventanas y equipamiento "
        "(clasificación 'furniture'). Solo cuentan contenedores "
        "clasificados: una instancia = una unidad."
    ),
    "quantity_base": "m",
    "params": {
        "door_package_units": _param(
            1, "count", "Unidades por envase de carpintería (1: sin "
            "agrupar). " + DEFAULT_NOTE),
    },
    "partidas": [
        _partida("door_units", "Carpintería: puertas (unidades)",
                 "geometric_exact", "count",
                 _metric("count", "door"), ["door"],
                 requires_measured_source=True),
        _partida("window_units", "Carpintería: ventanas (unidades)",
                 "geometric_exact", "count",
                 _metric("count", "window"), ["window"],
                 requires_measured_source=True),
        _partida("furniture_units", "Equipamiento: unidades",
                 "geometric_exact", "count",
                 _metric("count", "furniture"), ["furniture"],
                 requires_measured_source=True),
        _partida("door_packages_purchase", "Carpintería: envases de compra de puertas",
                 "purchase", "count",
                 _op("ceil",
                     _op("div", _qty("door_units"),
                         {"param": "door_package_units"})),
                 notes="Envases/lotes a pedir según unidades por envase."),
    ],
}

# ----------------------------------------------------------------------
# 8. Instalaciones — tuberías, canalizaciones y aparatos (disciplina)
# ----------------------------------------------------------------------

INSTALACIONES = {
    "profile_id": "instalaciones",
    "name": "Instalaciones — tuberías, canalizaciones y aparatos",
    "version": "1.0.0",
    "author": AUTHOR,
    "created_at": CREATED,
    "description": (
        "Longitudes y recuentos de la disciplina 'instalaciones': "
        "clasifica los elementos con classify_entity(discipline="
        "'instalaciones') y distingue sistema 'tuberia', 'canalizacion' "
        "o 'aparatos'. Sin modelo clasificado, las partidas se omiten."
    ),
    "quantity_base": "m",
    "params": {
        "pipe_waste_factor": _param(
            0.05, "count", "Recortes de tubería (5%). " + DEFAULT_NOTE),
    },
    "partidas": [
        _partida("pipe_length", "Instalaciones: longitud de tubería",
                 "geometric_exact", "m",
                 _metric("length", discipline="instalaciones",
                         system="tuberia"),
                 requires_measured_source=True),
        _partida("conduit_length", "Instalaciones: longitud de canalización",
                 "geometric_exact", "m",
                 _metric("length", discipline="instalaciones",
                         system="canalizacion"),
                 requires_measured_source=True),
        _partida("fixture_units", "Instalaciones: aparatos (unidades)",
                 "geometric_exact", "count",
                 _metric("count", discipline="instalaciones",
                         system="aparatos"),
                 requires_measured_source=True),
        _partida("installations_total_length", "Instalaciones: longitud total",
                 "derived", "m",
                 _op("add", _qty("pipe_length"), _qty("conduit_length")),
                 notes="Tubería + canalización medidas."),
        _partida("pipe_purchase", "Instalaciones: tubería a comprar (recortes)",
                 "purchase", "m",
                 _op("round",
                     _op("mul", _qty("pipe_length"),
                         _op("add", {"const": 1},
                             {"param": "pipe_waste_factor"})),
                     to=0.01)),
    ],
}

# ----------------------------------------------------------------------
# 9. Presupuesto y análisis de precios — sin precios universales (§8)
# ----------------------------------------------------------------------

PRESUPUESTO = {
    "profile_id": "presupuesto_analisis",
    "name": "Presupuesto y análisis de precios",
    "version": "1.0.0",
    "author": AUTHOR,
    "created_at": CREATED,
    "description": (
        "Base de análisis de precios: cantidades agregadas y partidas de "
        "coste que SOLO se activan cuando TÚ aportas el precio unitario "
        "con fuente y fecha de vigencia (§8: este perfil NO incluye "
        "precios como datos universales; cámbialos por tu moneda y "
        "mercado con create_qto_profile o params_override)."
    ),
    "quantity_base": "m",
    "params": {
        "unit_price_masonry_eur": _required_param(
            "eur/m2", "Precio por m2 de fábrica de albañilería EN TU MONEDA "
            "y mercado (cambia 'eur' por usd/cup/mlc en un perfil propio si "
            "trabajas en otra divisa). Fuente: presupuesto/contrato con "
            "fecha de vigencia. Se omite sin fuente (§8)."),
        "unit_price_concrete_eur": _required_param(
            "eur/m3", "Precio por m3 de hormigón EN TU MONEDA y mercado, "
            "con fuente y vigencia."),
        "unit_price_opening_eur": _required_param(
            "eur", "Precio por unidad de carpintería (puerta o ventana) EN "
            "TU MONEDA, con fuente y vigencia."),
    },
    "partidas": [
        _partida("masonry_area", "Presupuesto: superficie de muros",
                 "geometric_exact", "m2",
                 _metric("area_net", "wall"), ["wall"]),
        _partida("concrete_volume", "Presupuesto: volumen de hormigón",
                 "geometric_exact", "m3",
                 _metric("volume")),
        _partida("openings_count", "Presupuesto: aberturas (unidades)",
                 "derived", "count",
                 _op("add", _metric("count", "door"),
                     _metric("count", "window")),
                 ["door", "window"]),
        _partida("masonry_cost", "Coste: albañilería (precio × m2)",
                 "estimated", "eur",
                 _op("mul", _qty("masonry_area"),
                     {"param": "unit_price_masonry_eur"}),
                 ["wall"],
                 notes=("Valor en la moneda del parámetro. Omitido hasta que "
                        "aportes el precio con fuente y vigencia.")),
        _partida("concrete_cost", "Coste: hormigón (precio × m3)",
                 "estimated", "eur",
                 _op("mul", _qty("concrete_volume"),
                     {"param": "unit_price_concrete_eur"}),
                 notes=("Valor en la moneda del parámetro. Omitido hasta que "
                        "aportes el precio con fuente y vigencia.")),
        _partida("openings_cost", "Coste: carpintería (precio × unidad)",
                 "estimated", "eur",
                 _op("mul", _qty("openings_count"),
                     {"param": "unit_price_opening_eur"}),
                 ["door", "window"],
                 notes="Valor en la moneda del parámetro; omitido sin precio con fuente."),
    ],
}

BUILTIN_PROFILES: list[dict[str, Any]] = [
    ARQUITECTURA, ALBANILERIA, HORMIGON_ESTRUCTURA, ENCOFRADO,
    PAVIMENTOS, PINTURA, CARPINTERIA, INSTALACIONES, PRESUPUESTO,
]


def builtin_index() -> list[dict[str, Any]]:
    """Índice compacto de perfiles integrados (list_qto_profiles)."""
    return [
        {
            "profile_id": p["profile_id"],
            "name": p["name"],
            "version": p["version"],
            "author": p["author"],
            "description": p["description"],
            "partida_count": len(p["partidas"]),
            "builtin": True,
        }
        for p in BUILTIN_PROFILES
    ]


def get_builtin(profile_id: str,
                version: str | None = None) -> dict[str, Any]:
    """Devuelve un perfil integrado por id (y versión opcional)."""
    matches = [p for p in BUILTIN_PROFILES
               if p["profile_id"] == profile_id]
    if not matches:
        raise QtoValidationError(
            f"Perfil integrado '{profile_id}' no encontrado. Disponibles: "
            + ", ".join(p["profile_id"] for p in BUILTIN_PROFILES)
        )
    if version is not None:
        exact = [p for p in matches if p["version"] == version]
        if not exact:
            raise QtoValidationError(
                f"El perfil '{profile_id}' no tiene la versión '{version}'. "
                "Versiones disponibles: "
                + ", ".join(p["version"] for p in matches)
            )
        return exact[0]
    # Última versión declarada (orden del catálogo).
    return matches[-1]


def validate_all_builtins() -> None:
    """Asegura que el catálogo integrado cumple su propio contrato."""
    problems = []
    for profile in BUILTIN_PROFILES:
        for issue in validate_profile(profile):
            problems.append(f"{profile['profile_id']}: {issue}")
    if problems:
        raise QtoValidationError(
            "Perfiles integrados inválidos: " + "; ".join(problems)
        )
