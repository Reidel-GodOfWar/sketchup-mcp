# Interoperabilidad y validación IFC (v1.10.0)

> **Resumen ejecutivo:** este proyecto NO promete compatibilidad BIM ni
> roundtrip IFC. Este documento separa lo PROBADO (con pruebas
> automatizadas), lo DEPENDIENTE de la instalación de SketchUp y la
> INVESTIGACIÓN con alcance exacto. El plan de validación de la
> sección 5 se EJECUTÓ el 2026-12-26 (pasos 1, 3 y 4; paso 2 adaptado):
> el mapeo clase→entidad IFC4 está validado a NIVEL DE ESQUEMA con el
> lector independiente IfcOpenShell; el flujo SketchUp Pro sigue sin
> probar y nada promete BIM.

Fecha de investigación: 2026-12-26 · versión del documento: 2.0.0.

---

## 1. Niveles de capacidad (lo que se puede afirmar hoy)

### 1.1. Probado con pruebas automatizadas

| Capacidad | Herramienta | Pruebas |
|---|---|---|
| Informes de cantidades CSV/JSON/XLSX | `export_qto_report` | `test_qto_export.py`, `test_e2e_v18.py` |
| Revisiones y comparaciones JSON/Markdown/CSV | `export_revision_report` | `test_qto_revisions.py`, `test_e2e_v110.py` |
| Diccionario de datos de clasificación (JSON abierto) | `export_classification_schema` | `test_interop.py`, E2E |
| Documentación de proyecto (Markdown reproducible) | `generate_project_documentation` | `test_doc_engine.py`, E2E |
| **Validación del mapeo IFC4 (plan §5)** | `validate_ifc_mapping` | `test_ifc_validation.py` (16 tests: unidad + E2E) |
| Determinismo de bytes (mismo contenido → mismo hash) | todos los exports incluido el `.ifc` de referencia | suite completa |

Nada de esto requiere red ni servicios externos (criterio §10 del
ROADMAP): la operación local sigue siendo la vía habitual. La
validación IFC usa IfcOpenShell, dependencia OPCIONAL local
(`pip install 'sketchup-mcp-server[ifc]'`); sin ella,
`validate_ifc_mapping` responde con las instrucciones y el resto del
proyecto funciona igual.

### 1.2. Dependiente de la instalación (no probado aquí)

`export_model` delega en el exportador de SketchUp (`.dae`, `.dwg`,
`.dxf`, `.ifc`, `.obj`, `.stl`, ...). Su disponibilidad y fidelidad
dependen de la VERSIÓN y edición (el exportador IFC exige SketchUp Pro);
este proyecto no ha verificado ninguna exportación real. El estado se
consulta con `get_interop_status` (`installation_dependent:
verified_here=false`).

### 1.3. Mapeo IFC: validado a nivel de esquema (alcance exacto)

El mapeo clase v1.7 → entidad IFC4 de la sección 3 está validado
contra el esquema IFC4 con un lector/escritor independiente (IfcOpenShell
0.9.0.post1, open-source): el archivo de referencia que produce pasa el
validador de reglas EXPRESS, y la lectura independiente conserva la
matriz de entidades, los volúmenes certificados, la agregación por
plantas y los property sets de procedencia. Evidencia reproducible
byte a byte en `tests/fixtures/ifc_validation/`.

Lo que esa validación NO cubre: el exportador `.ifc` de SketchUp Pro
(paso 2 del plan, §5) ni el roundtrip completo. Por eso cada clase viaja
como `ifc_candidate_status="schema_validated"` (nunca «validated» a
secas) y `get_interop_status` mantiene
`sketchup_pro_export_tested=false`.

---

## 2. Clasificación alineada con estándares (verificado 2026-12-26)

La clasificación semántica v1.7 (13 clases: `wall`, `floor`, `roof`,
`ceiling`, `door`, `window`, `beam`, `column`, `slab`, `staircase`,
`room`, `furniture`, `other`) es el VOCABULARIO propio del proyecto,
publicado como diccionario de datos JSON autocontenido
(`sketchup_mcp_classification/1.0`) con definiciones es/en, campos de
metadatos tipados (disciplina, planta, zona, sistema, material,
inclusión, estado de revisión, procedencia y fecha).

**Uniclass 2015 / OmniClass:** quedan PENDIENTES, ahora con las
fuentes comprobadas (2026-12-26):

1. **Uniclass 2015** (NBS): las tablas se descargan de
   `uniclass.thenbs.com/download`, pero están licenciadas
   **CC BY-ND 4.0** (Atribución-SinDerivados): permite redistribuir
   las tablas VERBATIM con atribución, pero PROHÍBE obras derivadas.
   Una tabla de mapeo versiónada clase→código es un derivado: este
   proyecto no la publica sin permiso expreso de NBS.
2. **OmniClass** (CSI, 15 tablas jerárquicas): copyright de
   Construction Specifications Institute; las tablas se solicitan por
   correo (`omniclass@csinet.org`, ver
   `csiresources.org/standards/omniclass`); no existe licencia de
   redistribución de derivados.

Camino de incorporación (sin cambios respecto a v1.9): obtener
permiso/tablas oficiales → añadir la tabla de mapeo VERSIONADA con
fuente y fecha (§8.1) → exponerla como campo opcional del diccionario
de datos SIN romper el contrato v1.7. No se publican códigos inventados.

---

## 3. Mapeo IFC4 por clase (validado a nivel de esquema)

| Clase v1.7 | Entidad IFC4 | Cantidades oficiales | Estado |
|---|---|---|---|
| `wall` | `IfcWall` | `Qto_WallBaseQuantities` (Length/Width/Height/NetVolume) | schema_validated |
| `floor` | `IfcSlab` (`PredefinedType=FLOOR`, verificado) | `Qto_SlabBaseQuantities` | schema_validated |
| `slab` | `IfcSlab` | `Qto_SlabBaseQuantities` | schema_validated |
| `roof` | `IfcRoof` | IFC4 no define NetVolume para cubiertas → `Qto_SketchupMcpQuantities` (propio) | schema_validated |
| `ceiling` | `IfcCovering` (`PredefinedType=CEILING`, verificado) | Width oficial + volumen en `Qto_SketchupMcpQuantities` | schema_validated |
| `door` | `IfcDoor` | `Qto_DoorBaseQuantities` (Width/Height; marcador plano, sin volumen) | schema_validated |
| `window` | `IfcWindow` | `Qto_WindowBaseQuantities` (Width/Height; marcador plano, sin volumen) | schema_validated |
| `beam` | `IfcBeam` | `Qto_BeamBaseQuantities` | schema_validated |
| `column` | `IfcColumn` | `Qto_ColumnBaseQuantities` | schema_validated |
| `staircase` | `IfcStair` | IFC4 no define plantilla oficial → `Qto_SketchupMcpQuantities` | schema_validated |
| `room` | `IfcSpace` (agregación espacial, no contención) | `Qto_SpaceBaseQuantities` | schema_validated |
| `furniture` | `IfcFurniture` | sin plantilla oficial → `Qto_SketchupMcpQuantities` | schema_validated |
| `other` | `IfcBuildingElementProxy` | datums: sin geometría ni cantidades | schema_validated |

Cada nombre de cantidad se comprueba contra las PLANTILLAS OFICIALES
IFC4 que distribuye IfcOpenShell (el generador lo exige antes de
escribir: un nombre que no exista en la plantilla aborta la
generación). Metadatos v1.7 → property sets: procedencia
(`source`, `review_state`, `include`, `classification`) en
`Pset_SketchupMcp` propio; `level` → agregación
`IfcBuildingStorey`; `zone`/`system`/`material`/`discipline` en el
mismo PSet.

---

## 4. Lo que NO se promete (explícito)

1. **No se promete compatibilidad BIM por la vía de SketchUp Pro**: el
   exportador IFC de SketchUp Pro (paso 2 del plan §5) no se ha
   probado; la validación existente es el mapeo a nivel de esquema
   IFC4 con lector independiente (§5.1).
2. **No se promete importación IFC** ni roundtrip de ida y vuelta.
3. **No se promete que SketchUp Free exporte IFC**: depende de la
   edición instalada (Pro).
4. **No se publican códigos Uniclass/OmniClass**: sus tablas
   oficiales tienen licencia que impide redistribuir derivados (§2).

`get_interop_status` devuelve estas no-promesas en
`explicit_non_promises` para que cualquier cliente IA las transmita.

---

## 5. Plan de validación — EJECUTADO (2026-12-26)

### 5.1. Qué se ejecutó y con qué resultado

1. **Modelo de referencia (paso 1):** corpus de las 13 clases
   construido con herramientas MCP reales sobre el mock (muro
   5×3×0,15 con ventana y puerta, suelo, forjado, viga, columna
   circular de 24 lados, escalera maciza, cubierta a dos aguas,
   habitación, mobiliario, retícula y niveles como datums), con
   volúmenes CERTIFICADOS por el teorema de la divergencia del motor
   v1.7. 20 entidades clasificadas en 3 plantas.
2. **Exportación (paso 2, ADAPTADO):** sin SketchUp Pro en el entorno
   de pruebas, el archivo IFC4 lo ESCRIBE IfcOpenShell 0.9.0.post1
   desde el snapshot de medición (`ifc_validation.py`). Los GlobalIds
   son deterministas (UUIDv5), la cabecera lleva fecha fija y los
   conjuntos EXPRESS se ordenan → mismo corpus, mismos bytes.
3. **Lectura independiente (paso 3):** el archivo se RE-ABRE con
   IfcOpenShell y se verifican las cuatro condiciones del plan:
   - **Matriz de entidades 13/13** (clase → entidad candidata +
     `Classification` conservada en `Pset_SketchupMcp`), incluidos los
     `PredefinedType` reales (IfcSlab=FLOOR, IfcCovering=CEILING).
   - **Volúmenes de referencia:** `NetVolume` re-leído == volumen
     certificado (14 comparaciones, tolerancia 1e-9; una alteración
     del ±5 % en el archivo SE DETECTA — prueba anti-manipulación).
   - **Agregación espacial:** cada `IfcBuildingStorey` contiene
     exactamente las entidades de su metadato `level` (contención para
     elementos, `IfcRelAggregates` para `IfcSpace`).
   - **Property sets:** procedencia §8.1 (Classification,
     SketchUpEntityId, Include, Source, Level, Zone, System)
     re-leída y comparada.
   - Además pasa el **validador de reglas EXPRESS** de IfcOpenShell
     contra IFC4 (0 errores; el validador demostró que detecta
     violaciones reales durante el desarrollo).
4. **Informe de diferencias (paso 4):** la sección 5.2 y
   `declared_differences` del propio informe de `validate_ifc_mapping`.

Resultado: **`schema_validated`** — verificado por
`tests/test_ifc_validation.py` (16 pruebas: unidad con snapshot
sintético, E2E por ciclo MCP stdio completo, determinismo de bytes,
anti-manipulación, política de archivos de la escritura `.ifc` y su
auditoría). Evidencia versionada:
`tests/fixtures/ifc_validation/reference_corpus.ifc`
(SHA-256 `902ae2f1…8f56605`, 29 615 bytes) y su
`validation_report.json`; receta de regeneración reproducible:

```
pip install ifcopenshell
python tests/test_ifc_validation.py --regenerate-fixture
```

El estado completo (probado / instalación / investigación con
alcance) se consulta con `get_interop_status`; cada clase del
diccionario de datos (`export_classification_schema`) viaja con
`ifc_candidate_status="schema_validated"`.

### 5.2. Informe de diferencias (desvíos aceptados)

1. **Generador sustituido:** el archivo lo escribe IfcOpenShell, no el
   exportador de SketchUp Pro (paso 2 original). Lo validado es el
   MAPEO (vocabulario, cantidades, agregación, procedencia), no el
   flujo de exportación de una instalación concreta.
2. **Geometría representativa:** extrusiones rectangulares con las
   dimensiones bbox del snapshot, colocadas en rejilla indexada. El
   snapshot no contiene posiciones; la geometría del archivo de
   referencia NO es la del modelo SketchUp.
3. **Puertas/ventanas:** en el proyecto son marcadores planos
   (`include=false`); viajan como IfcDoor/IfcWindow SIN
   `IfcOpeningElement` ni representación (el hueco real lo contiene
   el muro certificado).
4. **Cantidades sin plantilla oficial:** IFC4 no define
   BaseQuantities con volumen para roof/covering/stair/furniture/proxy;
   esos valores certificados viajan en `Qto_SketchupMcpQuantities`
   (nombre propio del proyecto, sin fingir plantilla oficial).
5. **`room` → `IfcSpace`:** agregación espacial (`IfcRelAggregates`),
   no contención de elementos.
6. **`classified_at` no viaja al PSet:** es la fecha de clasificación
   del snapshot (varía por ejecución); sin ella el archivo de
   referencia es reproducible byte a byte (§8.6). El dato queda en el
   snapshot y en el diccionario.

### 5.3. Lo que falta para `validated` a secas

Ejecutar el **paso 2 real** en una instalación de SketchUp Pro
declarada: abrir el modelo de referencia, exportar `.ifc`, y comparar
esa exportación con la referencia ya validada (matriz, cantidades,
agregación, psets) con un lector independiente. Recién entonces el
estado pasará a `validated` y las no-promesas se reducirán más.
Hasta entonces, toda comunicación de este proyecto sobre IFC debe
señalar este documento.

---

## 6. Diferencias conocidas del mock de tests (capa §11.4.3)

- `pushpull` solo registra un evento (no extruye): las herramientas
  v1.9 construyen caras explícitas por eso.
- `punch_hole` del motor booleano usa `add_hole` del mock (v1.7+)
  cuando la división por aristas no aplica; en SketchUp real la vía
  buena es la división por aristas y `add_hole` no existe. La mejora
  v1.10 permite booleanas ENCADENADAS en el mock (muro con ventanas +
  puerta) y no cambia el comportamiento con SketchUp real.
- La validación IFC de §5 usa el mismo mock para el corpus: los
  VOLÚMENES certificados por divergencia son exactos en el mock; la
  geometría del archivo de referencia es representativa (§5.2), así
  que las diferencias mock/SketchUp real no afectan lo validado
  (mapeo y cantidades), aunque sí lo hará la exportación real del
  paso 2 cuando se ejecute.

---

## 7. Fuentes (consultadas el 2026-12-26)

- IfcOpenShell — open-source IFC toolkit (IFC2X3/IFC4/IFC4X3,
  LGPL/GPL): `ifcopenshell.org`, documentación `docs.ifcopenshell.org`,
  código `github.com/IfcOpenShell/IfcOpenShell`. Versión usada:
  0.9.0.post1 (plantillas oficiales de property sets IFC4 ADD2
  incluidas).
- Uniclass 2015 (NBS): descarga y licencia CC BY-ND 4.0 —
  `uniclass.thenbs.com/download`.
- OmniClass (CSI): `csiresources.org/standards/omniclass` (15 tablas;
  contacto `omniclass@csinet.org`).
- buildingSMART, lista de implementaciones IFC:
  `technical.buildingsmart.org/ifc-software-implementations`.
