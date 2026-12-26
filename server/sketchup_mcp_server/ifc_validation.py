"""ifc_validation.py — Validación REAL del mapeo IFC4 (v1.10.0).

Ejecuta el plan de docs/INTEROPERABILIDAD.md §5 con un lector/escritor
IFC open-source independiente (IfcOpenShell, https://ifcopenshell.org
— LGPL/GPL, soporta IFC4 lectura y escritura) y separa EVIDENCIA de
LIMITES igual que el resto del proyecto:

Qué hace (pasos §5 adaptados al alcance comprobable aquí):

1. **Corpus de referencia (§5.1):** un snapshot de medición v1.7 del
   modelo con las 13 clases — volúmenes CERTIFICADOS por el teorema de
   la divergencia — es la única entrada de datos. Este módulo no
   inventa geometría ni cantidades: lo que no está en el snapshot no
   viaja al archivo IFC.
2. **Generación (§5.2, ADAPTADA):** el paso original exige exportar
   desde SketchUp Pro, que no está disponible en el entorno de pruebas.
   En su lugar el archivo IFC4 lo escribe IfcOpenShell (implementación
   open-source del estándar) a partir del snapshot. La vía SketchUp Pro
   queda EXPLÍCITAMENTE sin validar y documentada como pendiente.
3. **Lectura independiente (§5.3):** el archivo se reabre con
   IfcOpenShell y se verifica la matriz de entidades 13/13 (clase v1.7
   → entidad IFC4 + clasificación conservada en PSet propio), las
   cantidades de referencia (NetVolume/propiedades de plantilla
   oficiales frente a los volúmenes certificados, tolerancia 1e-9),
   la agregación espacial por IfcBuildingStorey frente a ``by_level``
   de los metadatos y la conservación de los property sets de
   procedencia (§8.1). Además pasa el validador de reglas EXPRESS de
   IfcOpenShell contra IFC4.
4. **Informe de diferencias (§5.4):** todo desvise aceptado queda
   declarado en el propio informe (``declared_differences``) y en
   docs/INTEROPERABILIDAD.md.

Qué NO hace (no-promesas que se mantienen): no valida el exportador
IFC de SketchUp Pro (paso 2 original), no promete roundtrip BIM y no
publica códigos Uniclass/OmniClass (sus tablas oficiales tienen
licencia que impide redistribuir derivados: ver docs §2 con fuentes).

Determinismo (§8.6): GlobalIds derivados de UUIDv5 estables, orden de
creación fijo (entidades ordenadas por id), cabecera con fecha fija →
mismo snapshot produce los MISMS bytes (SHA-256 reproducible).

IfcOpenShell es una dependencia OPCIONAL (``pip install
sketchup-mcp-server[ifc]``): sin ella, las funciones responden con
``available: false`` y las instrucciones — nunca con un error criptico
ni un resultado inventado.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from typing import Any

from .qto_engine import canonical_hash

# ----------------------------------------------------------------------
# Dependencia opcional (IfcOpenShell)
# ----------------------------------------------------------------------

try:  # pragma: no cover - depende del entorno
    import ifcopenshell
    import ifcopenshell.api
    import ifcopenshell.validate

    IFCOPENSHELL_VERSION: str | None = ifcopenshell.version
except ImportError:  # pragma: no cover
    ifcopenshell = None  # type: ignore[assignment]
    IFCOPENSHELL_VERSION = None

IFC_SCHEMA = "IFC4"
SEMANTIC_PSET = "Pset_SketchupMcp"
CUSTOM_QTO = "Qto_SketchupMcpQuantities"
FIXED_TIMESTAMP = "2026-12-26T00:00:00"
# Identidad única del elemento IFC dentro del archivo: une el archivo
# con el registro del snapshot durante la verificación.
PSET_ENTITY_ID = "SketchUpEntityId"

# Tolerancia de comparación de cantidades (relativa y absoluta en m³/m):
# el valor certificado y el re-leído recorren JSON → IFC (REAL, doble
# precisión) → lectura; deben coincidir prácticamente bit a bit.
VOLUME_TOL_REL = 1e-9
VOLUME_TOL_ABS = 1e-12

# Espaciado de la rejilla representativa (m): el snapshot NO contiene
# posiciones; cada elemento se coloca en x = índice * GRID_SPACING para
# que el archivo sea inspeccionable. Declarado en el informe.
GRID_SPACING = 10.0

# UUID namespace estable del proyecto (determinismo de GlobalIds).
_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL,
                        "https://github.com/Reidel-GodOfWar/sketchup-mcp")

# Alfabeto base64 propio de IfcGloballyUniqueId (IFC4 §IfcGloballyUniqueId).
_IFC_B64 = ("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            "abcdefghijklmnopqrstuvwxyz_$")


def _ifc_guid(name: str) -> str:
    """IfcGloballyUniqueId determinista (22 chars) desde un UUIDv5."""
    value = uuid.uuid5(_NAMESPACE, name).int
    chars = []
    for shift in range(126, -1, -6):
        chars.append(_IFC_B64[(value >> shift) & 0x3F])
    return "".join(chars)


# ----------------------------------------------------------------------
# Mapeo cantidad→plantilla OFICIAL IFC4 (comprobado contra las
# plantillas que distribuye IfcOpenShell en generate_reference_ifc):
#   clase → (nombre Qto oficial | None=proyecto, {prop: métrica bbox},
#            propiedad de volumen oficial | None)
# Solo se usan nombres REALES de las plantillas IfcPropertySetTemplate
# oficiales; IFC4 no define BaseQuantities con volumen para roof,
# covering, stair, furniture ni building proxy (quedan en el Qto
# propio del proyecto, declarado en el informe).
# ----------------------------------------------------------------------

QTO_CONFIG: dict[str, tuple[str | None, dict[str, str], str | None]] = {
    "wall": ("Qto_WallBaseQuantities",
             {"Length": "bbox_width", "Width": "bbox_depth",
              "Height": "bbox_height"}, "NetVolume"),
    "floor": ("Qto_SlabBaseQuantities",
              {"Width": "bbox_height", "Length": "bbox_width",
               "Depth": "bbox_depth"}, "NetVolume"),
    "slab": ("Qto_SlabBaseQuantities",
             {"Width": "bbox_height", "Length": "bbox_width",
              "Depth": "bbox_depth"}, "NetVolume"),
    "roof": (None, {}, None),
    "ceiling": ("Qto_CoveringBaseQuantities", {"Width": "bbox_height"},
                None),
    "door": ("Qto_DoorBaseQuantities",
             {"Width": "bbox_width", "Height": "bbox_height"}, None),
    "window": ("Qto_WindowBaseQuantities",
               {"Width": "bbox_width", "Height": "bbox_height"}, None),
    "beam": ("Qto_BeamBaseQuantities", {"Length": "bbox_width"},
             "NetVolume"),
    "column": ("Qto_ColumnBaseQuantities", {"Length": "bbox_height"},
               "NetVolume"),
    "staircase": (None, {}, None),
    "room": ("Qto_SpaceBaseQuantities", {"Height": "bbox_height"},
             "NetVolume"),
    "furniture": (None, {}, None),
    "other": (None, {}, None),
}

# PredefinedType real de IFC4 por clase (solo donde la entidad lo
# define y el dato v1.7 lo justifica; no se inventa tipología).
PREDEFINED_TYPE: dict[str, str] = {
    "floor": "FLOOR",      # IfcSlabTypeEnum (distingue floor de slab)
    "ceiling": "CEILING",  # IfcCoveringTypeEnum
}

# Desvíos aceptados (§5.4): viajan en el informe y en la documentación.
DECLARED_DIFFERENCES = [
    "Generador: IfcOpenShell escribe el IFC4 desde el snapshot de "
    "medición; el exportador de SketchUp Pro (paso 2 original de §5) "
    "NO se ha probado y sigue pendiente en instalación real.",
    "Geometría: extrusiones rectangulares de las dimensiones bbox del "
    "snapshot colocadas en rejilla indexada (representativas, no la "
    "geometría ni la posición del modelo SketchUp).",
    "Puertas/ventanas: son marcadores planos include=false en el "
    "proyecto; viajan como IfcDoor/IfcWindow SIN IfcOpeningElement ni "
    "representación (el hueco real lo contiene el muro certificado).",
    "IFC4 no define plantilla oficial de BaseQuantities con volumen "
    "para roof/covering/stair/furniture/proxy: esos valores "
    "certificados viajan en " + CUSTOM_QTO + " (nombre propio).",
    "room → IfcSpace se agrega a la planta por IfcRelAggregates "
    "(composición espacial), no por contención de elementos.",
    "classified_at no viaja al PSet: es la fecha de clasificación del "
    "snapshot (varía por ejecución); queda en el snapshot y en el "
    "diccionario de datos. Sin ella el archivo de referencia es "
    "reproducible byte a byte (§8.6).",
    "Sin roundtrip: solo ida (snapshot → IFC4 → lectura independiente).",
]


# ----------------------------------------------------------------------
# Disponibilidad
# ----------------------------------------------------------------------

def ifc_availability() -> dict[str, Any]:
    """Estado de la dependencia opcional IfcOpenShell (§10: local, sin
    servicios externos). Nunca lanza: quien pregunta recibe una
    respuesta accionable."""
    if ifcopenshell is None:
        return {
            "available": False,
            "reason": "IfcOpenShell no está instalado",
            "install": "pip install 'sketchup-mcp-server[ifc]' "
                       "(o pip install ifcopenshell)",
        }
    return {"available": True, "reader_writer": "IfcOpenShell",
            "version": IFCOPENSHELL_VERSION, "schema": IFC_SCHEMA}


# ----------------------------------------------------------------------
# Preparación del corpus (§5.1): SOLO datos del snapshot
# ----------------------------------------------------------------------

def _metric_value(record: dict[str, Any], name: str) -> float | None:
    for metric in record.get("metrics") or []:
        if metric.get("metric") == name:
            value = metric.get("value")
            if isinstance(value, (int, float)):
                return float(value)
    return None


def _normalize_level(level: Any) -> str | None:
    """level v1.7 → cadena de planta. Acepta la cadena de capa
    ('N1 (+3.00 m)') y la referencia {'name': ...} que devuelven las
    herramientas de niveles; el resto no es una planta."""
    if isinstance(level, str) and level.strip():
        return level
    if isinstance(level, dict):
        name = level.get("name")
        if isinstance(name, str) and name.strip():
            return name
    return None


def _classified_entities(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """Registros clasificados del snapshot, deduplicados por id y
    ordenados por id (orden de creación estable → bytes deterministas)."""
    entities: list[dict[str, Any]] = []
    seen: set[Any] = set()
    for record in snapshot.get("entities") or []:
        meta = record.get("metadata") or {}
        cls = meta.get("classification") or record.get("classification")
        if not cls:
            continue  # sin clasificación no hay candidatura que validar
        ent = record.get("entity") or {}
        key = (ent.get("type"), ent.get("id"),
               tuple(p.get("id") for p in ent.get("instance_path") or []))
        if key in seen:
            continue
        seen.add(key)
        metrics = {m.get("metric"): m.get("value")
                   for m in record.get("metrics") or []}
        entities.append({
            "id": ent.get("id"),
            "type": ent.get("type"),
            "name": record.get("name") or ent.get("name") or "Sin nombre",
            "classification": cls,
            "metadata": meta,
            "level": _normalize_level(meta.get("level")),
            "volume": _metric_value(record, "volume"),
            "bbox_width": _metric_value(record, "bbox_width"),
            "bbox_depth": _metric_value(record, "bbox_depth"),
            "bbox_height": _metric_value(record, "bbox_height"),
        })
    entities.sort(key=lambda e: (str(e["type"]), str(e["id"])))
    return entities


def _validate_qto_config() -> list[str]:
    """Comprueba el vocabulario de cantidades contra las plantillas
    OFICIALES IFC4 (las que distribuye IfcOpenShell): cada Qto_*
    declarado debe existir, ser aplicable a la entidad y cada
    propiedad debe existir en la plantilla. Devuelve los problemas."""
    from ifcopenshell.util.pset import get_template
    from .interop import CLASSIFICATION_VOCABULARY
    entity_of = {e["class"]: e["ifc_candidate"]
                 for e in CLASSIFICATION_VOCABULARY}
    templates = get_template("IFC4")
    problems: list[str] = []
    for cls, (qto_name, props, vol_prop) in QTO_CONFIG.items():
        if qto_name is None:
            continue
        ifc_class = entity_of[cls]
        try:
            tpl = templates.get_by_name(qto_name)
        except Exception:
            problems.append(f"{qto_name} no existe como plantilla "
                           "oficial IFC4")
            continue
        applicable = {part.strip() for part in
                      str(tpl.ApplicableEntity or "").split(",")}
        if ifc_class not in applicable:
            problems.append(f"{qto_name} no es aplicable a {ifc_class} "
                            f"(aplica a: {sorted(applicable)})")
            continue
        official = {p.Name for p in tpl.HasPropertyTemplates}
        for prop in list(props) + ([vol_prop] if vol_prop else []):
            if prop not in official:
                problems.append(f"{qto_name}.{prop} no existe en la "
                                f"plantilla oficial IFC4")
    return problems


# ----------------------------------------------------------------------
# Generación (§5.2 adaptada): snapshot → IFC4 con IfcOpenShell
# ----------------------------------------------------------------------

def generate_reference_ifc(snapshot: dict[str, Any],
                           path: str) -> dict[str, Any]:
    """Escribe el archivo IFC4 de referencia desde el snapshot.

    Args:
        snapshot: Snapshot de medición v1.7 (unit_base='m') con las
            entidades clasificadas y sus métricas certificadas.
        path: Ruta de destino del ``.ifc``.

    Raises:
        RuntimeError: IfcOpenShell no instalado (ver ifc_availability).
        ValueError: snapshot sin base métrica en metros.
    """
    if ifcopenshell is None:
        raise RuntimeError(ifc_availability()["install"])
    if snapshot.get("unit_base") not in ("m", None):
        raise ValueError(
            "El snapshot debe estar en base métrica 'm' "
            f"(recibido: {snapshot.get('unit_base')!r}); captúralo con "
            "capture_measurement_snapshot(unit='m')")
    entities = _classified_entities(snapshot)
    if not entities:
        raise ValueError(
            "El snapshot no tiene entidades clasificadas: clasifica el "
            "modelo (classify_entity) antes de validar el mapeo IFC")
    template_problems = _validate_qto_config()
    if template_problems:
        raise ValueError(
            "El vocabulario de cantidades no superó la comprobación "
            "contra las plantillas oficiales IFC4: "
            + "; ".join(template_problems))

    from .interop import CLASSIFICATION_VOCABULARY
    entity_of = {e["class"]: e["ifc_candidate"]
                 for e in CLASSIFICATION_VOCABULARY}

    file = ifcopenshell.api.run("project.create_file", version=IFC_SCHEMA)
    project = ifcopenshell.api.run(
        "root.create_entity", file, ifc_class="IfcProject",
        name="Proyecto de referencia SketchUp MCP")
    ifcopenshell.api.run("unit.assign_unit", file,
                         length={"is_metric": True, "raw": "METERS"})
    context = ifcopenshell.api.run(
        "context.add_context", file, context_type="Model")
    site = ifcopenshell.api.run(
        "root.create_entity", file, ifc_class="IfcSite", name="Sitio")
    building = ifcopenshell.api.run(
        "root.create_entity", file, ifc_class="IfcBuilding",
        name="Edificio de referencia")
    ifcopenshell.api.run("aggregate.assign_object", file,
                         relating_object=project, products=[site])
    ifcopenshell.api.run("aggregate.assign_object", file,
                         relating_object=site, products=[building])

    warnings: list[str] = list(snapshot.get("warnings") or [])

    # Plantas: niveles de los metadatos v1.7 (+ fallback declarado).
    levels = sorted({e["level"] for e in entities if e["level"]})
    storeys: dict[str, Any] = {}
    for level in levels:
        elevation = None
        match = re.search(r"\(\+(-?\d+(?:[.,]\d+)?)\s*m\)", str(level))
        if match:
            elevation = float(match.group(1).replace(",", "."))
        storey = ifcopenshell.api.run(
            "root.create_entity", file, ifc_class="IfcBuildingStorey",
            name=level)
        storey.Elevation = elevation
        ifcopenshell.api.run("aggregate.assign_object", file,
                             relating_object=building, products=[storey])
        storeys[level] = storey
    fallback = None
    if any(not e["level"] for e in entities):
        fallback = ifcopenshell.api.run(
            "root.create_entity", file, ifc_class="IfcBuildingStorey",
            name="(sin nivel)")
        ifcopenshell.api.run("aggregate.assign_object", file,
                             relating_object=building, products=[fallback])
        warnings.append("ifc_entities_without_level: hay entidades sin "
                        "metadato level; se agrupan en la planta "
                        "'(sin nivel)'")

    generated: list[dict[str, Any]] = []
    grid_index = 0
    for item in entities:
        cls = item["classification"]
        ifc_class = entity_of.get(cls)
        if ifc_class is None:
            warnings.append(f"ifc_unknown_class: {cls!r} no está en el "
                            "vocabulario v1.7; se omite")
            continue
        element = ifcopenshell.api.run(
            "root.create_entity", file, ifc_class=ifc_class,
            name=item["name"])
        element.GlobalId = _ifc_guid(f"{cls}|{item['type']}|{item['id']}")
        if cls in PREDEFINED_TYPE:
            ifcopenshell.api.run(
                "attribute.edit_attributes", file, product=element,
                attributes={"PredefinedType": PREDEFINED_TYPE[cls]})

        # Geometría: extrusión del bbox (solo si las tres dimensiones
        # son positivas; el snapshot manda, nada se inventa).
        dims = (item["bbox_width"] or 0.0, item["bbox_depth"] or 0.0,
                item["bbox_height"] or 0.0)
        has_geometry = all(d > 0.0 for d in dims)
        if has_geometry:
            x = grid_index * GRID_SPACING
            grid_index += 1
            profile = file.create_entity(
                "IfcRectangleProfileDef", ProfileType="AREA",
                XDim=dims[0], YDim=dims[1])
            placement = file.create_entity(
                "IfcAxis2Placement3D",
                Location=file.create_entity("IfcCartesianPoint",
                                            (x, 0.0, 0.0)))
            solid = file.create_entity(
                "IfcExtrudedAreaSolid", SweptArea=profile,
                Position=placement,
                ExtrudedDirection=file.create_entity("IfcDirection",
                                                     (0.0, 0.0, 1.0)),
                Depth=dims[2])
            representation = file.create_entity(
                "IfcShapeRepresentation", ContextOfItems=context,
                RepresentationIdentifier="Body",
                RepresentationType="SweptSolid", Items=[solid])
            shape = ifcopenshell.api.run(
                "geometry.assign_representation", file, product=element,
                representation=representation)
            local = file.create_entity(
                "IfcLocalPlacement",
                RelativePlacement=file.create_entity(
                    "IfcAxis2Placement3D",
                    Location=file.create_entity("IfcCartesianPoint",
                                                (0.0, 0.0, 0.0))))
            element.ObjectPlacement = local

        # Agregación espacial: room → IfcSpace por composición; el
        # resto por contención (IFC4 distingue ambos).
        storey = storeys.get(item["level"]) or fallback
        if ifc_class == "IfcSpace":
            ifcopenshell.api.run("aggregate.assign_object", file,
                                 relating_object=storey,
                                 products=[element])
        else:
            ifcopenshell.api.run("spatial.assign_container", file,
                                 products=[element],
                                 relating_structure=storey)

        # PSet semántico del proyecto (§8.1: procedencia SIEMPRE).
        meta = {k: v for k, v in (item["metadata"] or {}).items()
                if v not in (None, "", [])}
        properties: dict[str, Any] = {
            "Classification": cls,
            PSET_ENTITY_ID: item["id"],
            "Include": bool(meta.get("include", False)),
            "ReviewState": str(meta.get("review_state") or ""),
            "Source": str(meta.get("source") or ""),
            "Level": str(item["level"] or ""),
            "Zone": str(meta.get("zone") or ""),
            "System": str(meta.get("system") or ""),
            "Material": str(meta.get("material") or ""),
            "Discipline": str(meta.get("discipline") or ""),
        }
        properties = {k: v for k, v in properties.items()
                      if v not in ("", None)}
        ifcopenshell.api.run("pset.add_pset", file, product=element,
                            name=SEMANTIC_PSET)
        pset = [r.RelatingPropertyDefinition
                for r in element.IsDefinedBy
                if r.is_a("IfcRelDefinesByProperties")
                and r.RelatingPropertyDefinition.is_a("IfcPropertySet")][0]
        ifcopenshell.api.run("pset.edit_pset", file, pset=pset,
                             properties=properties)

        # Cantidades: plantilla oficial cuando existe (nombres
        # reales), NetVolume certificado donde la plantilla lo define
        # y Qto propio para lo que IFC4 no cubre.
        qto_name, prop_map, vol_prop = QTO_CONFIG[cls]
        if qto_name is not None:
            qto_props = {prop: item[metric] for prop, metric
                         in prop_map.items() if item[metric]}
            if vol_prop and item["volume"]:
                qto_props[vol_prop] = item["volume"]
            if qto_props:
                _add_qto(file, element, qto_name, qto_props)
        if vol_prop is None and item["volume"]:
            _add_qto(file, element, CUSTOM_QTO, {"NetVolume":
                                                 item["volume"]})

        generated.append({**item, "ifc_class": ifc_class,
                          "ifc_guid": element.GlobalId,
                          "has_geometry": has_geometry})

    # Determinismo §8.6: la API de IfcOpenShell crea IfcRel* con
    # GlobalId aleatorio y emite los conjuntos EXPRESS (SET) en orden
    # no estable. Se normalizan las raíces sin guía asignada por el
    # proyecto (las IfcRel* internas de la API) con guías derivadas de
    # (tipo, id STEP) y los conjuntos se ordenan por id STEP — el orden
    # de creación es fijo, así que los bytes del archivo son
    # reproducibles.
    assigned = {e["ifc_guid"] for e in generated}
    for entity in file.by_type("IfcRoot"):
        if entity.GlobalId not in assigned:
            entity.GlobalId = _ifc_guid(
                f"root|{entity.is_a()}|{entity.id()}")
    for rel in file.by_type("IfcRelContainedInSpatialStructure"):
        rel.RelatedElements = tuple(
            sorted(rel.RelatedElements, key=lambda product: product.id()))
    for rel in file.by_type("IfcRelAggregates"):
        rel.RelatedObjects = tuple(
            sorted(rel.RelatedObjects, key=lambda obj: obj.id()))
    for assignment in file.by_type("IfcUnitAssignment"):
        assignment.Units = tuple(
            sorted(assignment.Units, key=lambda unit: unit.id()))

    file.header.file_name.name = os.path.basename(path)
    file.header.file_name.time_stamp = FIXED_TIMESTAMP
    file.write(path)
    with open(path, "rb") as fh:
        data = fh.read()
    return {
        "path": os.path.abspath(path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "schema": IFC_SCHEMA,
        "generator": f"IfcOpenShell {IFCOPENSHELL_VERSION}",
        "entity_count": len(generated),
        "storey_count": len(levels) + (1 if fallback else 0),
        "with_geometry": sum(1 for e in generated if e["has_geometry"]),
        "warnings": sorted(set(warnings)),
        "entities": generated,
    }


def _add_qto(file: Any, element: Any, name: str,
             properties: dict[str, Any]) -> None:
    ifcopenshell.api.run("pset.add_qto", file, product=element, name=name)
    # El elemento puede tener VARIOS IfcElementQuantity (oficial +
    # propio): se edita EXACTAMENTE el recién creado, nunca el primero
    # (un IfcElementQuantity sin Quantities viola IFC4).
    qto = [r.RelatingPropertyDefinition for r in element.IsDefinedBy
           if r.RelatingPropertyDefinition.is_a("IfcElementQuantity")
           and r.RelatingPropertyDefinition.Name == name][0]
    ifcopenshell.api.run("pset.edit_qto", file, qto=qto,
                         properties=properties)


# ----------------------------------------------------------------------
# Lectura independiente (§5.3): verificación contra el snapshot
# ----------------------------------------------------------------------

def _read_psets(element: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """(propiedades del PSet semántico, {qto: {prop: valor}})."""
    semantic: dict[str, Any] = {}
    qtos: dict[str, dict[str, Any]] = {}
    for rel in element.IsDefinedBy or []:
        definition = rel.RelatingPropertyDefinition
        if definition.is_a("IfcPropertySet") and \
                definition.Name == SEMANTIC_PSET:
            for prop in definition.HasProperties:
                value = prop.NominalValue
                semantic[prop.Name] = getattr(value, "wrappedValue",
                                              value)
        elif definition.is_a("IfcElementQuantity"):
            values: dict[str, Any] = {}
            for quantity in definition.Quantities or []:
                raw = quantity[3] if len(quantity) > 3 else None
                values[quantity.Name] = raw
            qtos[definition.Name] = values
    return semantic, qtos


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(VOLUME_TOL_ABS,
                             VOLUME_TOL_REL * max(abs(a), abs(b)))


def verify_reference_ifc(path: str,
                         snapshot: dict[str, Any],
                         generated: dict[str, Any] | None = None,
                         ) -> dict[str, Any]:
    """Reabre el archivo IFC4 con IfcOpenShell y verifica los cuatro
    puntos de §5.3: matriz de entidades 13/13, cantidades certificadas,
    agregación por IfcBuildingStorey y conservación de property sets,
    más el validador EXPRESS de reglas IFC4."""
    if ifcopenshell is None:
        raise RuntimeError(ifc_availability()["install"])
    from .interop import CLASSIFICATION_VOCABULARY
    entity_of = {e["class"]: e["ifc_candidate"]
                 for e in CLASSIFICATION_VOCABULARY}
    entities = _classified_entities(snapshot)
    if generated is not None:
        entities = generated.get("entities") or entities

    checks: dict[str, Any] = {}

    # -- reglas EXPRESS IFC4 (validador de IfcOpenShell) ---------------
    logger = ifcopenshell.validate.json_logger()
    try:
        ifcopenshell.validate.validate(path, logger, express_rules=True)
    except ModuleNotFoundError as exc:
        # v1.10.1 (CI rojo en v1.10.0): el ejecutor de reglas EXPRESS de
        # IfcOpenShell reescribe aserciones con _pytest; sin pytest
        # instalado muere con "No module named '_pytest'" — críptico
        # para el usuario. Se convierte en un error accionable.
        if exc.name in ("_pytest", "pytest"):
            raise RuntimeError(
                "Las reglas EXPRESS de IfcOpenShell requieren 'pytest' "
                "instalado (el ejecutor de reglas reescribe aserciones "
                "con _pytest). Instale el extra completo: "
                "pip install 'sketchup-mcp-server[ifc]' —o directamente "
                "pip install pytest— antes de validar."
            ) from exc
        raise
    schema_errors = [s["message"] if isinstance(s, dict)
                     else getattr(s, "message", str(s))
                     for s in logger.statements]
    checks["schema_validation"] = {
        "description": "Validador de reglas EXPRESS de IfcOpenShell "
                       "contra IFC4",
        "express_rules": True,
        "error_count": len(schema_errors),
        "errors": schema_errors[:10],
        "passed": not schema_errors,
    }

    file = ifcopenshell.open(path)
    by_guid = {e.GlobalId: e for e in file.by_type("IfcProduct")}

    # -- matriz de entidades 13/13 -------------------------------------
    matrix: dict[str, dict[str, Any]] = {}
    predefined_ok = 0
    for cls, ifc_class in entity_of.items():
        expected = [e for e in entities if e["classification"] == cls]
        found = []
        for e in expected:
            element = by_guid.get(e["ifc_guid"])
            if element is not None and element.is_a(ifc_class):
                semantic, _ = _read_psets(element)
                if semantic.get("Classification") == cls:
                    found.append(element)
        entry = {
            "ifc_class": ifc_class,
            "expected": len(expected),
            "found": len(found),
            "passed": len(expected) == len(found),
        }
        if cls in PREDEFINED_TYPE:
            entry["predefined_type"] = PREDEFINED_TYPE[cls]
            entry["predefined_passed"] = all(
                getattr(el, "PredefinedType", None) ==
                PREDEFINED_TYPE[cls] for el in found)
            if found and entry["predefined_passed"]:
                predefined_ok += 1
        matrix[cls] = entry
    classes_present = [cls for cls in matrix if matrix[cls]["expected"]]
    classes_ok = [cls for cls in classes_present if matrix[cls]["passed"]]
    checks["entity_matrix"] = {
        "description": "Clase v1.7 → entidad IFC4 candidata + "
                       "Classification conservada en " + SEMANTIC_PSET,
        "classes_expected": len(classes_present),
        "classes_passed": len(classes_ok),
        "passed": len(classes_present) == len(classes_ok)
                   and all(matrix[c]["passed"] for c in classes_present),
        "matrix": matrix,
    }

    # -- cantidades certificadas --------------------------------------
    comparisons: list[dict[str, Any]] = []
    quantity_mismatches = 0
    compared = 0
    for e in entities:
        if not e["volume"]:
            continue
        element = by_guid.get(e["ifc_guid"])
        if element is None:
            compared += 1
            quantity_mismatches += 1
            comparisons.append({
                "entity": e["name"], "class": e["classification"],
                "qto": "", "expected": e["volume"],
                "found": None,
                "reason": "entidad IFC no encontrada por GlobalId"})
            continue
        _, qtos = _read_psets(element)
        official = (QTO_CONFIG[e["classification"]][2]
                    and QTO_CONFIG[e["classification"]][0])
        qto_name = official or CUSTOM_QTO
        found = (qtos.get(qto_name) or {}).get("NetVolume")
        ok = found is not None and _close(float(found), e["volume"])
        compared += 1
        if not ok:
            quantity_mismatches += 1
            comparisons.append({
                "entity": e["name"], "class": e["classification"],
                "qto": qto_name, "expected": e["volume"], "found": found})
    checks["quantities"] = {
        "description": "NetVolume re-leído frente al volumen "
                       "certificado (teorema de la divergencia)",
        "tolerance_rel": VOLUME_TOL_REL,
        "tolerance_abs": VOLUME_TOL_ABS,
        "compared": compared,
        "mismatch_count": quantity_mismatches,
        "mismatches": comparisons[:10],
        "passed": quantity_mismatches == 0,
    }

    # -- agregación espacial por IfcBuildingStorey ---------------------
    storey_report: list[dict[str, Any]] = []
    aggregation_ok = True
    for storey in file.by_type("IfcBuildingStorey"):
        contained: set[str] = set()
        for rel in storey.ContainsElements or []:
            contained.update(el.GlobalId for el in rel.RelatedElements)
        aggregated: set[str] = set()
        for rel in storey.IsDecomposedBy or []:
            aggregated.update(o.GlobalId for o in rel.RelatedObjects)
        attached = contained | aggregated
        expected = sorted(e["name"] for e in entities
                          if (e.get("level") or "(sin nivel)") == storey.Name)
        ok = len(expected) == len(attached)
        aggregation_ok = aggregation_ok and ok
        storey_report.append({
            "storey": storey.Name,
            "expected_count": len(expected),
            "found_count": len(attached),
            "passed": ok,
        })
    checks["spatial_aggregation"] = {
        "description": "IfcBuildingStorey frente al metadato level de "
                       "v1.7 (contención de elementos + composición "
                       "de IfcSpace)",
        "storeys": storey_report,
        "passed": aggregation_ok,
    }

    # -- conservación de property sets ---------------------------------
    pset_compared = 0
    pset_mismatches: list[dict[str, Any]] = []
    for e in entities:
        element = by_guid.get(e["ifc_guid"])
        semantic, _ = _read_psets(element)
        meta = e["metadata"] or {}
        pset_compared += 1
        if semantic.get("Classification") != e["classification"] or \
                str(semantic.get(PSET_ENTITY_ID)) != str(e["id"]) or \
                bool(semantic.get("Include")) != \
                bool(meta.get("include", False)) or \
                (meta.get("source")
                 and semantic.get("Source") != meta["source"]) or \
                (e.get("level")
                 and semantic.get("Level") != e["level"]) or \
                (meta.get("zone")
                 and semantic.get("Zone") != meta["zone"]) or \
                (meta.get("system")
                 and semantic.get("System") != meta["system"]):
            pset_mismatches.append({
                "entity": e["name"], "class": e["classification"],
                "expected": {k: meta.get(k) for k in
                             ("classification", "include", "source",
                              "level", "zone", "system")},
                "found": semantic,
            })
    checks["property_sets"] = {
        "description": "Procedencia §8.1 (Classification, "
                       "SketchUpEntityId, Include, Source, Level, Zone, "
                       "System) re-leída del " + SEMANTIC_PSET,
        "compared": pset_compared,
        "mismatch_count": len(pset_mismatches),
        "mismatches": pset_mismatches[:10],
        "passed": not pset_mismatches,
    }

    return checks


# ----------------------------------------------------------------------
# Orquestación: generar + verificar + informe de diferencias (§5.4)
# ----------------------------------------------------------------------

def run_ifc_validation(snapshot: dict[str, Any],
                       out_dir: str) -> dict[str, Any]:
    """Ejecuta el ciclo completo §5 (adaptado) sobre un snapshot y
    escribe ``reference_corpus.ifc`` + ``validation_report.json`` en
    ``out_dir``. Devuelve el informe completo con hash canónico.

    Raises:
        RuntimeError: IfcOpenShell no instalado.
        ValueError: snapshot inválido (sin base métrica o sin clases).
    """
    os.makedirs(out_dir, exist_ok=True)
    ifc_path = os.path.join(out_dir, "reference_corpus.ifc")
    generated = generate_reference_ifc(snapshot, ifc_path)
    checks = verify_reference_ifc(ifc_path, snapshot, generated)
    all_passed = all(c.get("passed") for c in checks.values())
    classes_passed = checks["entity_matrix"]["classes_passed"]
    classes_expected = checks["entity_matrix"]["classes_expected"]
    report: dict[str, Any] = {
        "schema": "sketchup_mcp_ifc_validation/1.0",
        "plan": "docs/INTEROPERABILIDAD.md §5 (pasos 1, 3 y 4 "
                "ejecutados; paso 2 adaptado a generador IfcOpenShell "
                "por falta de SketchUp Pro en el entorno)",
        "verdict": "validated" if all_passed else "failed",
        "mapping_level": "schema",
        "ifc": {
            "path": generated["path"],
            "sha256": generated["sha256"],
            "bytes": generated["bytes"],
            "schema": generated["schema"],
            "generator": generated["generator"],
            "reader": f"IfcOpenShell {IFCOPENSHELL_VERSION}",
            "entity_count": generated["entity_count"],
            "storey_count": generated["storey_count"],
            "with_geometry": generated["with_geometry"],
        },
        "corpus": {
            "snapshot_id": snapshot.get("snapshot_id"),
            "snapshot_hash": None,
            "unit_base": snapshot.get("unit_base"),
            "entity_count": generated["entity_count"],
            "classes": sorted({e["classification"]
                               for e in generated["entities"]}),
            "classes_expected": classes_expected,
            "classes_passed": classes_passed,
        },
        "checks": checks,
        "declared_differences": DECLARED_DIFFERENCES,
        "warnings": generated["warnings"],
        "sketchup_pro_export_tested": False,
        "bim_promise": False,
    }
    from .qto_engine import snapshot_hash
    report["corpus"]["snapshot_hash"] = snapshot_hash(snapshot)
    # Hash de CONTENIDO: la ruta absoluta del archivo es localización,
    # no contenido (mismo contenido en otro directorio → mismo hash).
    hashable = {k: v for k, v in report.items() if k != "content_hash"}
    hashable["ifc"] = {k: v for k, v in report["ifc"].items()
                       if k != "path"}
    report["content_hash"] = canonical_hash(hashable)
    with open(os.path.join(out_dir, "validation_report.json"), "w",
              encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False,
                  sort_keys=True)
    return report
