"""tools_architectural.py — Herramientas arquitectónicas (v1.9.0).

Doce herramientas (ROADMAP §9.1) para modelado arquitectónico con
contrato paramétrico claro: unidades explícitas (convertidas aquí a
pulgadas, la unidad interna), cada pieza en su propio grupo con nombre,
metadatos de clasificación v1.7 (la cadena de mediciones y cantidades
las reconoce sin pasos extra) y resultado VERIFICABLE (manifold,
volumen por teorema de la divergencia y bounding box calculados tras
crear la geometría, por el mismo motor que valida las booleanas).

Antes de usarlas, comprueba si una plantilla paramétrica existente
(build_from_template: casa, edificio, mesa, silla, escalera, valla,
estantería, marco) ya cubre el caso: las plantillas generan más piezas
de una vez; estas herramientas generan UNA pieza certificada.
"""

from __future__ import annotations

from typing import Any

from .bridge import bridge
from .core import mcp, to_len, to_point, unit_factor, VALID_UNITS

IN3_TO_M3 = 0.0254**3
IN3_TO_FT3 = 1.0 / 1728.0


def _arch_units(result: Any) -> Any:
    """Añade conversiones de volumen (in³ -> m³, ft³) a los campos que
    traiga la respuesta arquitectónica."""
    if not isinstance(result, dict):
        return result
    for key in ("volume", "expected_volume", "volume_before",
                "volume_after", "expected_removed"):
        v = result.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            result[f"{key}_m3"] = round(float(v) * IN3_TO_M3, 9)
            result[f"{key}_ft3"] = round(float(v) * IN3_TO_FT3, 6)
    return result


def _meta_args(level: str | None, zone: str | None,
               system: str | None) -> dict[str, Any]:
    """Metadatos v1.7 opcionales (solo se envían si el usuario los dio)."""
    out: dict[str, Any] = {}
    if level is not None:
        out["level"] = level
    if zone is not None:
        out["zone"] = zone
    if system is not None:
        out["system"] = system
    return out


@mcp.tool
def create_wall(
    origin: list[float] | dict,
    length: float,
    height: float,
    thickness: float,
    direction: str = "x",
    name: str | None = None,
    level: str | None = None,
    zone: str | None = None,
    system: str | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Crea un muro sólido (castra certificada) clasificado como 'wall'.

    El muro nace en su propio grupo con metadatos v1.7, listo para las
    mediciones y las partidas QTO. Volumen verificado = length ×
    thickness × height.

    Args:
        origin: Esquina de la base del muro [x, y, z].
        length: Longitud del muro (a lo largo de `direction`).
        height: Altura del muro.
        thickness: Grosor del muro.
        direction: Eje longitudinal: 'x' o 'y' (por defecto 'x').
        name: Nombre del grupo (por defecto 'Muro').
        level: Planta/nivel (metadato v1.7).
        zone: Zona del proyecto (metadato v1.7).
        system: Sistema constructivo (metadato v1.7).
        unit: Unidad de las medidas (por defecto pulgadas).

    Ejemplo: create_wall(origin=[0,0,0], length=5, height=3,
    thickness=0.15, unit='m') — muro de 5 m con volumen certificado de
    2,25 m³ (corpus del ROADMAP §11.5).
    """
    f = unit_factor(unit)
    args: dict[str, Any] = {
        "origin": to_point(origin, f),
        "length": to_len(length, f),
        "height": to_len(height, f),
        "thickness": to_len(thickness, f),
        "direction": direction,
    }
    if name is not None:
        args["name"] = name
    args.update(_meta_args(level, zone, system))
    return _arch_units(bridge.call("create_wall", args))


@mcp.tool
def create_floor(
    origin: list[float] | dict,
    width: float,
    depth: float,
    thickness: float,
    name: str | None = None,
    level: str | None = None,
    zone: str | None = None,
    system: str | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Crea un suelo (sólido clasificado 'floor') con espesor real.

    A diferencia de una cara plana, un suelo con grosor tiene volumen
    certificado (width × depth × thickness) y entra en las partidas de
    pavimento de los perfiles QTO.

    Args:
        origin: Esquina de la base [x, y, z].
        width: Anchura en X.
        depth: Profundidad en Y.
        thickness: Espesor del suelo.
        name: Nombre del grupo (por defecto 'Suelo').
        level: Planta/nivel (metadato v1.7).
        zone: Zona del proyecto (metadato v1.7).
        system: Sistema constructivo (metadato v1.7).
        unit: Unidad de las medidas.
    """
    f = unit_factor(unit)
    args: dict[str, Any] = {
        "origin": to_point(origin, f),
        "width": to_len(width, f),
        "depth": to_len(depth, f),
        "thickness": to_len(thickness, f),
    }
    if name is not None:
        args["name"] = name
    args.update(_meta_args(level, zone, system))
    return _arch_units(bridge.call("create_floor", args))


@mcp.tool
def create_slab(
    origin: list[float] | dict,
    width: float,
    depth: float,
    thickness: float,
    name: str | None = None,
    level: str | None = None,
    zone: str | None = None,
    system: str | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Crea una losa (sólido clasificado 'slab'): horizontal, con canto.

    Para forjados, zapatas, encintados y plataformas. Igual que create_
    floor pero con clasificación 'slab' (los perfiles QTO la tratan
    como hormigón estructural, no como acabado de pavimento).

    Args:
        origin: Esquina inferior [x, y, z].
        width: Anchura en X.
        depth: Profundidad en Y.
        thickness: Canto de la losa.
        name: Nombre del grupo (por defecto 'Losa').
        level: Planta/nivel (metadato v1.7).
        zone: Zona del proyecto (metadato v1.7).
        system: Sistema constructivo (metadato v1.7).
        unit: Unidad de las medidas.
    """
    f = unit_factor(unit)
    args: dict[str, Any] = {
        "origin": to_point(origin, f),
        "width": to_len(width, f),
        "depth": to_len(depth, f),
        "thickness": to_len(thickness, f),
    }
    if name is not None:
        args["name"] = name
    args.update(_meta_args(level, zone, system))
    return _arch_units(bridge.call("create_slab", args))


@mcp.tool
def create_beam(
    origin: list[float] | dict,
    length: float,
    width: float,
    height: float,
    direction: str = "x",
    name: str | None = None,
    level: str | None = None,
    zone: str | None = None,
    system: str | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Crea una viga prismática (sólido clasificado 'beam').

    Args:
        origin: Esquina de la base [x, y, z].
        length: Longitud del eje de la viga (a lo largo de `direction`).
        width: Ancho de la viga.
        height: Canto (altura) de la viga.
        direction: Eje longitudinal: 'x' o 'y' (por defecto 'x').
        name: Nombre del grupo (por defecto 'Viga').
        level: Planta/nivel (metadato v1.7).
        zone: Zona del proyecto (metadato v1.7).
        system: Sistema constructivo (metadato v1.7).
        unit: Unidad de las medidas.
    """
    f = unit_factor(unit)
    args: dict[str, Any] = {
        "origin": to_point(origin, f),
        "length": to_len(length, f),
        "width": to_len(width, f),
        "height": to_len(height, f),
        "direction": direction,
    }
    if name is not None:
        args["name"] = name
    args.update(_meta_args(level, zone, system))
    return _arch_units(bridge.call("create_beam", args))


@mcp.tool
def create_column(
    origin: list[float] | dict,
    width: float,
    depth: float,
    height: float,
    shape: str = "rectangular",
    radius: float | None = None,
    segments: int = 24,
    name: str | None = None,
    level: str | None = None,
    zone: str | None = None,
    system: str | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Crea una columna (sólido clasificado 'column'), rectangular o
    circular (prisma regular de N lados con volumen analítico).

    Args:
        origin: Esquina (rectangular) o centro de la base (circular)
            [x, y, z].
        width: Anchura en X (solo rectangular).
        depth: Profundidad en Y (solo rectangular).
        height: Altura de la columna.
        shape: 'rectangular' (por defecto) o 'circular'.
        radius: Radio de la base (obligatorio con shape='circular').
        segments: Lados del prisma circular (3..96, por defecto 24).
        name: Nombre del grupo (por defecto 'Columna').
        level: Planta/nivel (metadato v1.7).
        zone: Zona del proyecto (metadato v1.7).
        system: Sistema constructivo (metadato v1.7).
        unit: Unidad de las medidas.

    Ejemplo: columna circular r=0.15 m, 24 lados, altura 2,7 m →
    volumen aproximado π·r²·h = 0,19 m³ (exacto para el prisma: N/2 ·
    r² · sen(2π/N) · h).
    """
    f = unit_factor(unit)
    args: dict[str, Any] = {
        "origin": to_point(origin, f),
        "width": to_len(width, f),
        "depth": to_len(depth, f),
        "height": to_len(height, f),
        "shape": shape,
        "segments": segments,
    }
    if radius is not None:
        args["radius"] = to_len(radius, f)
    if name is not None:
        args["name"] = name
    args.update(_meta_args(level, zone, system))
    return _arch_units(bridge.call("create_column", args))


@mcp.tool
def create_roof(
    origin: list[float] | dict,
    width: float,
    depth: float,
    roof_type: str = "flat",
    thickness: float | None = None,
    height: float | None = None,
    overhang: float = 0.0,
    name: str | None = None,
    level: str | None = None,
    zone: str | None = None,
    system: str | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Crea una cubierta (sólido clasificado 'roof'): plana o a dos
    aguas.

    Args:
        origin: Esquina de la huella base [x, y, z] (la cubierta se
            apoya en origin.z: sube origin.z para elevarla).
        width: Anchura de la huella en X.
        depth: Fondo de la huella en Y.
        roof_type: 'flat' (por defecto, requiere thickness) o 'gable'
            (dos aguas, requiere height).
        thickness: Canto de la cubierta plana.
        height: Altura del caballete sobre la base (solo gable).
        overhang: vuelo de alero extendido en las 4 direcciones
            (>= 0, por defecto 0).
        name: Nombre del grupo (por defecto 'Cubierta').
        level: Planta/nivel (metadato v1.7).
        zone: Zona del proyecto (metadato v1.7).
        system: Sistema constructivo (metadato v1.7).
        unit: Unidad de las medidas.

    Nota: en 'flat' la cubierta ignora height (se apoya en origin.z);
    en 'gable' el cuerpo es macizo (no hay thickness) y el caballete va
    paralelo al eje mayor de la huella.
    """
    f = unit_factor(unit)
    args: dict[str, Any] = {
        "origin": to_point(origin, f),
        "width": to_len(width, f),
        "depth": to_len(depth, f),
        "roof_type": roof_type,
        "overhang": to_len(overhang, f),
    }
    if thickness is not None:
        args["thickness"] = to_len(thickness, f)
    if height is not None:
        args["height"] = to_len(height, f)
    if name is not None:
        args["name"] = name
    args.update(_meta_args(level, zone, system))
    return _arch_units(bridge.call("create_roof", args))


@mcp.tool
def create_staircase(
    origin: list[float] | dict,
    width: float,
    total_rise: float,
    steps: int,
    step_run: float,
    direction: str = "x",
    name: str | None = None,
    level: str | None = None,
    zone: str | None = None,
    system: str | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Crea una escalera maciza escalonada (clasificada 'staircase').

    Cada peldaño es un bloque de profundidad step_run y su huella
    acumula la altura de los peldaños anteriores: el cuerpo es macizo
    (nada de piezas voladas). El volumen esperado va certificado en la
    respuesta (expected_volume) además del medido.

    Args:
        origin: Esquina de la base del primer peldaño [x, y, z].
        width: Anchura de la escalera.
        total_rise: Altura total a salvar (steps × contrahuilla).
        steps: Número de peldaños (2..50).
        step_run: Huella (profundidad) de cada peldaño.
        direction: Eje de subida: 'x' o 'y' (por defecto 'x').
        name: Nombre del grupo (por defecto 'Escalera').
        level: Planta/nivel (metadato v1.7).
        zone: Zona del proyecto (metadato v1.7).
        system: Sistema constructivo (metadato v1.7).
        unit: Unidad de las medidas.
    """
    f = unit_factor(unit)
    args: dict[str, Any] = {
        "origin": to_point(origin, f),
        "width": to_len(width, f),
        "total_rise": to_len(total_rise, f),
        "steps": steps,
        "step_run": to_len(step_run, f),
        "direction": direction,
    }
    if name is not None:
        args["name"] = name
    args.update(_meta_args(level, zone, system))
    return _arch_units(bridge.call("create_staircase", args))


@mcp.tool
def create_room(
    origin: list[float] | dict,
    width: float,
    depth: float,
    height: float,
    wall_thickness: float,
    floor_thickness: float | None = None,
    name: str | None = None,
    level: str | None = None,
    zone: str | None = None,
    system: str | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Crea una habitación: 4 muros (sin duplicar esquinas) + suelo
    opcional, cada pieza clasificada y verificada.

    Los muros laterales se acuan entre frente y fondo para que el
    conteo de esquinas no se duplique en las mediciones. El grupo
    contenedor es organizativo (excluido de volúmenes); los muros y el
    suelo SÍ se miden.

    Args:
        origin: Esquina exterior [x, y, z].
        width: Anchura interior-exterior total en X (> 2×wall_thickness).
        depth: Fondo total en Y (> 2×wall_thickness).
        height: Altura de los muros.
        wall_thickness: Grosor de los muros.
        floor_thickness: Espesor del suelo (opcional; sin él solo hay
            muros).
        name: Nombre del grupo (por defecto 'Habitación').
        level: Planta/nivel (metadato v1.7).
        zone: Zona del proyecto (metadato v1.7).
        system: Sistema constructivo (metadato v1.7).
        unit: Unidad de las medidas.
    """
    f = unit_factor(unit)
    args: dict[str, Any] = {
        "origin": to_point(origin, f),
        "width": to_len(width, f),
        "depth": to_len(depth, f),
        "height": to_len(height, f),
        "wall_thickness": to_len(wall_thickness, f),
    }
    if floor_thickness is not None:
        args["floor_thickness"] = to_len(floor_thickness, f)
    if name is not None:
        args["name"] = name
    args.update(_meta_args(level, zone, system))
    return _arch_units(bridge.call("create_room", args))


@mcp.tool
def create_grid(
    origin: list[float] | dict,
    cols: int,
    rows: int,
    col_spacing: float,
    row_spacing: float,
    label_height: float | None = None,
    name: str | None = None,
    level: str | None = None,
    zone: str | None = None,
    system: str | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Crea una retícula de ejes (datum): líneas numeradas 1..N y
    etiquetadas A..Z, fuera de las mediciones.

    Es un DATUM, no una cantidad constructiva: el grupo queda
    clasificado 'other' y excluido (include=false), de modo que sus
    líneas no suman a los cómputos.

    Args:
        origin: Origen de la retícula [x, y, z] (numeración desde
            aquí).
        cols: Número de intervalos en X (1..50; la retícula dibuja
            cols+1 líneas).
        rows: Número de intervalos en Y (1..50).
        col_spacing: Separación entre ejes en X.
        row_spacing: Separación entre ejes en Y.
        label_height: Altura del texto de las etiquetas (por defecto
            12 pulgadas).
        name: Nombre del grupo (por defecto 'Retícula').
        level: Planta/nivel (metadato v1.7).
        zone: Zona del proyecto (metadato v1.7).
        system: Sistema constructivo (metadato v1.7).
        unit: Unidad de las medidas.
    """
    f = unit_factor(unit)
    args: dict[str, Any] = {
        "origin": to_point(origin, f),
        "cols": cols,
        "rows": rows,
        "col_spacing": to_len(col_spacing, f),
        "row_spacing": to_len(row_spacing, f),
    }
    if label_height is not None:
        args["label_height"] = to_len(label_height, f)
    if name is not None:
        args["name"] = name
    args.update(_meta_args(level, zone, system))
    return bridge.call("create_grid", args)


@mcp.tool
def create_building_level(
    elevation: float,
    height: float | None = None,
    name: str | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Registra un nivel de edificio: capa propia + grupo contenedor
    con la elevación como metadato.

    La elevación es DATO, no desplazamiento: pasa level=<name> a las
    herramientas create_* para etiquetar cada entidad de la planta; la
    cadena v1.7/v1.8 agrupa por nivel sin transformaciones dobles.

    Args:
        elevation: Altura del nivel sobre el origen (p. ej. 0, 3.0...).
        height: Altura libre de planta (informativa, opcional).
        name: Nombre del nivel (por defecto 'Nivel N' con numeración
            automática; la capa resultante incluye la elevación en m).
        unit: Unidad de las medidas.

    Ejemplo: create_building_level(elevation=3.0, name='N1',
    unit='m') crea la capa 'N1 (+3.00 m)' y el contenedor 'N1';
    después create_wall(..., level='N1') etiqueta sus muros.
    """
    f = unit_factor(unit)
    args: dict[str, Any] = {"elevation": to_len(elevation, f)}
    if height is not None:
        args["height"] = to_len(height, f)
    if name is not None:
        args["name"] = name
    return bridge.call("create_building_level", args)


@mcp.tool
def create_array_pattern(
    entity_id: Any,
    pattern: str = "linear",
    count: int | None = None,
    cols: int | None = None,
    rows: int | None = None,
    col_spacing: float | None = None,
    row_spacing: float | None = None,
    dz: float = 0.0,
    name: str | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Crea un patrón de copias (lineal o en retícula) de una entidad,
    heredando su clasificación v1.7 en cada copia.

    Args:
        entity_id: Entidad a patronear (grupo o componente; entityID o
            referencia {type, id}).
        pattern: 'linear' (cuenta `count` copias a lo largo de X con
            `dz` opcional) o 'grid' (cols × rows con separaciones
            propias).
        count: Copias del patrón lineal (incluye posiciones 1..count;
            máximo 200 copias en total).
        cols: Columnas del patrón grid.
        rows: Filas del patrón grid.
        col_spacing: Separación entre copias en X.
        row_spacing: Separación entre copias en Y (solo grid).
        dz: Desplazamiento en Z entre copias consecutivas (solo
            linear; p. ej. escaleras apiladas).
        name: Nombre del grupo del patrón (por defecto
            'Patrón <origen>').
        unit: Unidad de las medidas (col_spacing, row_spacing, dz).

    Ejemplo: 20 pilares en retícula 5×4 con separación de 6 m:
    create_array_pattern(entity_id, pattern='grid', cols=5, rows=4,
    col_spacing=6, row_spacing=6, unit='m').
    """
    f = unit_factor(unit)
    args: dict[str, Any] = {"entity_id": entity_id, "pattern": pattern}
    if count is not None:
        args["count"] = count
    if cols is not None:
        args["cols"] = cols
    if rows is not None:
        args["rows"] = rows
    if col_spacing is not None:
        args["col_spacing"] = to_len(col_spacing, f)
    if row_spacing is not None:
        args["row_spacing"] = to_len(row_spacing, f)
    if dz:
        args["dz"] = to_len(dz, f)
    if name is not None:
        args["name"] = name
    return bridge.call("create_array_pattern", args)


@mcp.tool
def create_opening(
    entity_id: Any,
    opening_type: str,
    width: float,
    height: float,
    sill: float = 0.0,
    offset: float | None = None,
    centered: bool = False,
    unit: str | None = None,
) -> dict[str, Any]:
    """Abre un hueco (puerta o ventana) en un muro mediante resta
    booleana validada, y deja un marcador plano clasificado.

    El hueco atraviesa TODO el canto del muro. La respuesta certifica
    la resta: volumen antes/después y volumen teórico extraído
    (width × height × grosor) con verified=true cuando cuadran.

    Args:
        entity_id: Muro (grupo o componente; créalo con create_wall o
            agrupa la geometría con add_group).
        opening_type: 'door' (arranca en el suelo; sill debe ser 0) o
            'window'.
        width: Anchura del hueco (a lo largo del muro).
        height: Altura del hueco.
        sill: Altura del antepecho desde la base del muro (>= 0;
            solo ventanas).
        offset: Distancia del borde del hueco al PRINCIPIO del muro
            (borde inferior en la dirección del muro).
        centered: True para centrar el hueco en el muro (alternativa a
            offset).
        unit: Unidad de las medidas.

    Ejemplo: ventana 1,2 × 1,5 m centrada con antepecho de 1 m:
    create_opening(entity_id, 'window', width=1.2, height=1.5,
    sill=1.0, centered=True, unit='m').
    """
    f = unit_factor(unit)
    args: dict[str, Any] = {
        "entity_id": entity_id,
        "opening_type": opening_type,
        "width": to_len(width, f),
        "height": to_len(height, f),
        "sill": to_len(sill, f),
        "centered": centered,
    }
    if offset is not None:
        args["offset"] = to_len(offset, f)
    result = bridge.call("create_opening", args)
    return _arch_units(result)
