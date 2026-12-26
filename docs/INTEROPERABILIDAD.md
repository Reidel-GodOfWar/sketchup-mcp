# Interoperabilidad e investigación IFC (v1.10.0)

> **Resumen ejecutivo:** este proyecto NO promete compatibilidad BIM ni
> roundtrip IFC. Este documento separa lo PROBADO (con pruebas
> automatizadas), lo DEPENDIENTE de la instalación de SketchUp y la
> INVESTIGACIÓN en curso (candidaturas de mapeo clase→entidad IFC4
> etiquetadas como no validadas), y define el plan y los criterios para
> validar antes de prometer nada.

Fecha de investigación: 2026-12-26 · versión del documento: 1.0.0.

---

## 1. Niveles de capacidad (lo que se puede afirmar hoy)

### 1.1. Probado con pruebas automatizadas

| Capacidad | Herramienta | Pruebas |
|---|---|---|
| Informes de cantidades CSV/JSON/XLSX | `export_qto_report` | `test_qto_export.py`, `test_e2e_v18.py` |
| Revisiones y comparaciones JSON/Markdown/CSV | `export_revision_report` | `test_qto_revisions.py`, `test_e2e_v110.py` |
| Diccionario de datos de clasificación (JSON abierto) | `export_classification_schema` | `test_interop.py`, E2E |
| Documentación de proyecto (Markdown reproducible) | `generate_project_documentation` | `test_doc_engine.py`, E2E |
| Determinismo de bytes (mismo contenido → mismo hash) | todos los exports | suite completa |

Nada de esto requiere red ni servicios externos (criterio §10 del
ROADMAP): la operación local sigue siendo la vía habitual.

### 1.2. Dependiente de la instalación (no probado aquí)

`export_model` delega en el exportador de SketchUp (`.dae`, `.dwg`,
`.dxf`, `.ifc`, `.obj`, `.stl`, ...). Su disponibilidad y fidelidad
dependen de la VERSIÓN y edición (el exportador IFC exige SketchUp Pro);
este proyecto no ha verificado ninguna exportación real. El estado se
consulta con `get_interop_status` (`installation_dependent:
verified_here=false`).

### 1.3. Investigación (candidaturas, sin validación)

El mapeo clase v1.7 → entidad IFC4 de la sección 3 es una CANDIDATURA
documentada: entidades estándar reales de IFC4, emparejamiento elegido
por el autor, `ifc_candidate_status="unvalidated"` en cada registro de
`export_classification_schema`. Ninguna prueba con un lector IFC
independiente lo ha confirmado.

---

## 2. Clasificación alineada con estándares

La clasificación semántica v1.7 (13 clases: `wall`, `floor`, `roof`,
`ceiling`, `door`, `window`, `beam`, `column`, `slab`, `staircase`,
`room`, `furniture`, `other`) es el VOCABULARIO propio del proyecto,
publicado como diccionario de datos JSON autocontenido
(`sketchup_mcp_classification/1.0`) con definiciones es/en, campos de
metadatos tipados (disciplina, planta, zona, sistema, material,
inclusión, estado de revisión, procedencia y fecha).

**Uniclass 2015 / OmniClass:** quedan PENDIENTES. Publicar códigos
Uniclass (Pr_...) u OmniClass (23-...) sin sus tablas oficiales sería
inventar datos: este proyecto no lo hace. Para incorporarlos:

1. Obtener las tablas oficiales vigentes (license terms mediante).
2. Añadir la tabla de mapeo versiónada con fuente y fecha (§8.1).
3. Exponerla como campo opcional del diccionario de datos y en los
   metadatos de entidad, SIN romper el contrato v1.7.

---

## 3. Candidatura IFC4 por clase (INVESTIGACIÓN)

| Clase v1.7 | Entidad IFC4 candidata | Observaciones |
|---|---|---|
| `wall` | `IfcWall` | IFC4 dejó `IfcWallStandardCase` deprecado; candidatura única. |
| `floor` | `IfcSlab` | Con `PredefinedType=FLOOR`. |
| `slab` | `IfcSlab` | Distinguir floor/slab exige el metadato de sistema/disciplina. |
| `roof` | `IfcRoof` | La tipología (gable...) iría en atributos propios. |
| `ceiling` | `IfcCovering` | Con `PredefinedType=CEILING`. |
| `door` | `IfcDoor` | Los marcadores de abertura son REPRESENTACIÓN, no huecos IfcOpeningElement: candidatura a validar. |
| `window` | `IfcWindow` | Ídem: hoy son marcadores planos clasificados. |
| `beam` | `IfcBeam` | |
| `column` | `IfcColumn` | Las columnas circulares v1.9 prueban prismas de N lados. |
| `staircase` | `IfcStair` | El volumen certificado v1.9 iría en Qto_FoundationSet/base quantities. |
| `room` | `IfcSpace` | El contenedor v1.7 coincide con la noción espacial. |
| `furniture` | `IfcFurniture` | |
| `other` | `IfcBuildingElementProxy` | Datums (retículas, niveles) NUNCA exportan geometría. |

Metadatos v1.7 → property sets candidatos (también sin validar):
`discipline`/`system` → `Pset_ProductRequirements`;
`level` → participación en `IfcBuildingStorey` (agregación espacial);
`zone` → `IfcZone` o agrupación por propiedad; `review_state` y
`source` → trazabilidad en PSet propio del proyecto.

---

## 4. Lo que NO se promete (explícito)

1. **No se promete compatibilidad BIM**: la semántica exportada a IFC
   no está validada contra ningún lector externo.
2. **No se promete importación IFC** ni roundtrip de ida y vuelta.
3. **No se promete que SketchUp Free exporte IFC**: depende de la
   edición instalada (Pro).
4. **No se publican códigos Uniclass/OmniClass** sin las tablas
   oficiales correspondientes.

`get_interop_status` devuelve estas no-promesas en
`explicit_non_promises` para que cualquier cliente IA las transmita.

---

## 5. Plan de validación (antes de prometer compatibilidad)

Condiciones mínimas observables para cambiar el estado de
`research` a `validated`:

1. **Modelo de referencia:** un corpus v1.9/v1.10 con las 13 clases,
   volumen certificado por el teorema de la divergencia.
2. **Exportación:** abrir el modelo en una versión declarada de
   SketchUp Pro y exportar `.ifc`; registrar versión y opciones.
3. **Lectura independiente:** cargar el archivo con un lector IFC
   open-source (p. ej. IfcOpenShell) y verificar:
   entidades asignadas por clase (matriz completa 13/13), volúmenes
   de referencia (`BaseQuantities` frente a los certificados del
   motor v1.7/v1.9), agregación espacial por `IfcBuildingStorey`
   frente a `by_level`, y conservación de property sets.
4. **Informe de diferencias** documentado en este archivo, con
   desfases aceptados y limitaciones conocidas.
5. Recién entonces: `ifc_candidate_status="validated"` en el
   diccionario de datos y `explicit_non_promises` reducido — con
   pruebas de regresión que fijen lo validado.

Hasta que exista evidencia de los pasos 2 y 3 en una instalación real,
toda comunicación de este proyecto sobre IFC debe señalar este
documento.

---

## 6. Diferencias conocidas del mock de tests (capa §11.4.3)

- `pushpull` solo registra un evento (no extruye): las herramientas
  v1.9 construyen caras explícitas por eso.
- `punch_hole` del motor booleano usa `add_hole` del mock (v1.7+)
  cuando la división por aristas no aplica; en SketchUp real la vía
  buena es la división por aristas y `add_hole` no existe. La mejora
  v1.10 permite booleanas ENCADENADAS en el mock (muro con ventanas +
  puerta) y no cambia el comportamiento con SketchUp real.
