# Motor booleano híbrido (v1.9.0)

Este documento es la referencia del motor booleano del plugin: la matriz de
capacidades, la política híbrida y el corpus de regresión. La herramienta
`get_boolean_engine_status` sondea ESTA instalación en tiempo de ejecución y
reporta el estado vivo; lo que sigue es el contrato general.

## 1. Los dos motores

| | Nativo de Group | CSG propio (`solid_ops.rb`) |
|---|---|---|
| Origen | Ruby API de SketchUp (Pro 8.0+) | Este plugin, Ruby 100 % puro |
| Métodos | `union · subtract · intersect · trim · split · outer_shell` | `boolean(faces_a, faces_b, :union/:subtract/:intersect)` |
| Operandos | SOLO grupos (no instancias de componente) | Grupos E instancias de componente |
| Requisito | Ambos operandos sólidos manifold; solo SketchUp Pro | Cualquier versión soportada |
| Sondeo | `SketchupMCP::SolidOps.native_booleans_available?` (¿la clase cargada responde a los métodos? NUNCA se asume por número de versión) | Siempre disponible |

La Ruby API NO expone los Solid Tools de la interfaz como operaciones de
`Entities` genéricas: desde SketchUp 8.0 Pro, `Sketchup::Group` incorpora
`union/subtract/intersect/trim/split/outer_shell`. En SketchUp Make y en
versiones donde la clase no los defina, el plugin usa su propio CSG.

## 2. Política híbrida

El parámetro `engine` de `boolean_union` / `boolean_subtract` /
`boolean_intersect` (v1.9) elige el camino:

| `engine` | Comportamiento |
|---|---|
| `auto` (por defecto) | Nativo si la instalación lo expone Y ambos operandos son grupos; CSG en el resto. Si el resultado nativo NO supera las invariantes comunes, se descarta y el CSG lo recalcula: la respuesta lo reporta (`engine_used`, `engine_note` y un `warning` — nunca se oculta un fallback). |
| `native` | Exige el nativo. Si no es aplicable (instalación sin API nativa o un operando no es grupo) falla con error claro SIN tocar los operandos; si el resultado nativo no supera la validación, se descarta y se explica cómo proceder. |
| `csg` | Motor propio siempre, sin sondear el nativo. |

`create_opening` (v1.9) usa internamente `boolean_op(:subtract, …)` con la
política `auto`: en una instalación Pro el hueco lo abre el nativo y en el
resto el CSG propio, con la misma verificación de volumen del resultado.

## 3. Invariantes comunes (ambos caminos)

El resultado de AMBOS motores pasa por las MISMAS comprobaciones ANTES de
tocar un solo operando (v1.5.1):

1. **Manifold**: cada arista dirigida del shell aparece exactamente una vez
   y su inversa también (`shell_closed?`).
2. **Volumen no degenerado** (> 1e-9 in³; la intersección vacía se reporta
   como `empty=true` sin borrar nada).
3. **Reconstrucción completa** en el grupo resultante (sin cara perdida).

Si la validación falla con `strict_validation=true` (por defecto), la
operación entera se revierte y los operandos quedan intactos. Con
`keep_originals=true` los originales se conservan siempre. El resultado
validado se reporta con `validated`, `manifold`, `volume` (in³; las
herramientas MCP añaden `volume_m3`/`volume_ft3`) y `engine_used`.

## 4. Corpus de regresión (criterio de aceptación §9.2)

`tests/test_solid_ops_v19.rb` — 12 casos sobre el plugin real cargado contra
el mock, con el corpus geométrico A=[0..4]³, B=[2..6]³ (unión 120 in³,
resta 56, intersección 8):

| # | Caso | Verifica |
|---|---|---|
| 1 | `auto` sin API nativa | CSG propio: manifold, volumen exacto, operandos borrados tras validar |
| 2 | Matriz de capacidades | Nativo no disponible + CSG informado + política híbrida |
| 3 | `native` sin nativo | Error claro, operandos INTACTOS |
| 4 | Intersección disjunta | `empty=true`, nada borrado (CSG directo) |
| 5 | `auto` con nativo | Camino nativo con las mismas invariantes |
| 6 | `native` explícito | Resta verificada con volumen analítico |
| 7 | `native` con instancia | Se niega con motivo (solo grupos), operandos intactos |
| 8 | Fallback nativo→`nil` | CSG recalcula, `engine_note` + warning del fallback |
| 9 | Fallback nativo→excepción | Intersección correcta vía CSG con aviso |
| 10 | Nativo degenerado + `native` | Las invariantes comunes lo rechazan; nada se toca |
| 11 | Nativo degenerado + `auto` | Descarte y resta exacta vía CSG |
| 12 | Matriz viva con nativo | Los 6 métodos presentes + intersección vacía sin borrados |

Los casos 8–11 usan los modos de fallo simulados del mock
(`--native-fail nil|raise|degenerate`, ver §5).

Complementos: `tests/test_solid_ops.rb` (25 casos v1.3: cortes planos,
agujeros, orientaciones) y `tests/test_solid_ops_v14.rb` (10 casos v1.4:
fusión coplanaria, aceleraciones por bbox).

## 5. Diferencias del mock (documentación de pruebas)

El mock de los tests (`tests/sketchup_mock.rb`) NO define las booleanas de
Group por defecto (emula una instalación sin API nativa); con el flag
`--native-booleans` las define para ejercitar el camino nativo:

- El «nativo» del mock delega el cálculo en el CSG del propio plugin: simula
  un motor nativo ideal. Lo que el corpus certifica es la fiabilidad del
  CAMINO (selección de motor, invariantes comunes, borrado de operandos,
  fallback), no la geometría del motor de Trimble.
- `--native-fail nil|raise|degenerate` fuerza los modos de fallo del nativo
  para los casos 8–11 del corpus.
- `trim`/`split`/`outer_shell` existen para que `get_boolean_engine_status`
  los reporte, con implementaciones aproximadas (el plugin no los usa).
- El mock pierde los anillos de agujero al reconstruir caras booleanas
  (`punch_hole` lo documenta): los resultados con hueco validan en el nivel
  del motor (manifold, volumen) pero el grupo reconstruido en el mock queda
  sin el anillo perforado. En SketchUp real el agujero sí se perfora (el
  contorno divide la cara y la tapa se borra).

## 6. Recomendaciones de uso

- Deja `engine=auto`: en una instalación Pro con grupos como operandos usará
  el nativo (más rápido en caras curvas) y caerá al CSG cuando toque.
- Usa `engine=csg` para resultados reproducibles entre instalaciones
  (p. ej. flujos con componentes instanciados como operandos).
- Audita el resultado con `validate_solids` / `validate_model` y clasifica
  los sólidos nuevos con `classify_entity`: un resultado booleano es una
  entidad NUEVA y no hereda la clasificación de sus operandos (salvo
  `create_opening`, que transfiere la clasificación del muro al resultado).
