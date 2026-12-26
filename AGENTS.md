# AGENTS.md — Instrucciones para agentes de desarrollo

Este archivo establece las reglas obligatorias para cualquier agente de IA o desarrollador automatizado que trabaje en SketchUp MCP.

**Proyecto:** SketchUp MCP
**Línea base de referencia:** v1.5.0 (la propuesta original de estos documentos citaba v1.4.0; el repositorio ya avanza desde v1.5.0)
**Versión de estas instrucciones:** 1.1.0
**Idioma de trabajo:** español
**Documentación principal:** `ROADMAP.md` (revisión 2.0.0, reanclada a v1.5.0)

---

## 1. Misión y resultado esperado

Desarrollar SketchUp MCP como una plataforma profesional de automatización de SketchUp que combine:

1. Modelado y edición geométrica asistidos por IA.
2. Operaciones paramétricas y automatización de tareas.
3. Mediciones geométricas verificables.
4. Cálculo de cantidades constructivas y reportes configurables.
5. Seguridad, autenticación, autorización y auditoría.
6. Validación geométrica, trazabilidad y protección de documentos.

El objetivo no es aumentar artificialmente el número de herramientas MCP. El objetivo es mejorar la fiabilidad, coherencia, seguridad y utilidad real de las operaciones.

El agente debe trabajar de manera incremental, preservar el contexto del proyecto entre iteraciones y evitar refactorizaciones que no sean necesarias para la tarea aprobada.

---

## 2. Idioma, comunicación y comentarios

### 2.1. Comunicación con el usuario

- Toda interacción dirigida al usuario debe realizarse en español.
- Explicar decisiones técnicas con precisión y sin ocultar limitaciones.
- No afirmar que una función está terminada si solo está implementada parcialmente.
- Diferenciar claramente: implementado, probado con mock, probado en SketchUp real y pendiente de validación.
- No inventar resultados de pruebas, rendimiento, compatibilidad, normas ni comportamiento de la API.
- Ante una decisión ambigua, revisar primero el código y la documentación existentes. Preguntar solo cuando el dato sea indispensable y no pueda deducirse con seguridad.
- Antes de realizar una modificación extensa, presentar un plan breve con archivos afectados, riesgos y pruebas previstas.
- Al finalizar, entregar un resumen en español con los cambios, pruebas ejecutadas, pruebas pendientes, riesgos conocidos y archivos modificados.

### 2.2. Código y documentación

- Los comentarios nuevos en Ruby, Python, JavaScript, JSONC y scripts deben escribirse en español.
- Los comentarios deben explicar intención, invariantes, decisiones no obvias, límites de la API y riesgos; evitar comentarios redundantes que repitan el código.
- Las cadenas visibles al usuario, mensajes de error, menús y documentación del proyecto deben estar en español, salvo términos técnicos estándar o compatibilidad necesaria.
- No traducir identificadores públicos existentes, nombres de herramientas MCP, nombres de parámetros ni claves de protocolo sin una migración explícita.
- Conservar comentarios históricos útiles. No traducir masivamente archivos por estética.
- Usar nombres de variables y funciones descriptivos; mantener consistencia con la convención del módulo.

---

## 3. Reglas de trabajo obligatorias

1. **Inspeccionar antes de modificar.** Leer los archivos involucrados, sus llamadores, registros de comandos, wrappers MCP, pruebas y documentación.
2. **No asumir la versión citada en la documentación como la rama actual.** La propuesta original de estos documentos citaba v1.4.0 y su v1.5.0 planificada; el repositorio ya publicó una v1.5.0 con otro contenido. Consultar `git status`, rama, commit, etiquetas y versión real antes de editar.
3. **No sobrescribir cambios del usuario.** Si hay modificaciones sin commit, identificarlas y preservarlas.
4. **Cambios pequeños y verificables.** Evitar reescrituras completas cuando una modificación localizada resuelve el problema.
5. **No romper contratos MCP sin necesidad.** Mantener nombres, argumentos y respuestas cuando sea seguro. Si un cambio incompatible es imprescindible, crear migración, alias/deprecación y documentación.
6. **No inventar APIs de SketchUp.** Comprobar la documentación oficial y la disponibilidad en cada versión soportada.
7. **No afirmar soporte multiplataforma sin probarlo.** La sintaxis Ruby portable no garantiza que la API ni el comportamiento de SketchUp sean equivalentes.
8. **No hacer trabajo destructivo sin protección.** Archivos, modelos y geometría deben quedar preservados hasta verificar el resultado.
9. **No debilitar seguridad para hacer pasar una prueba.** Las pruebas deben adaptarse a la política segura, no al revés.
10. **Actualizar el contexto del proyecto.** Mantener `ROADMAP.md`, `CHANGELOG.md`, `docs/ARQUITECTURA.md`, catálogo de herramientas y contratos sincronizados.
11. **No añadir dependencias sin justificación.** Evaluar licencia, mantenimiento, tamaño, compatibilidad y superficie de ataque.
12. **No introducir llamadas externas obligatorias.** El funcionamiento local debe seguir siendo viable; cualquier servicio externo será opcional y documentado.
13. **No ocultar errores.** Usar excepciones tipadas, mensajes accionables y logs seguros. Evitar rescates vacíos o silenciosos.
14. **No marcar como completa una fase si quedan criterios de aceptación incumplidos.**

---

## 4. Proceso obligatorio al iniciar una tarea

Antes de escribir código:

1. Revisar `README.md`, `ROADMAP.md`, `CHANGELOG.md` y `docs/ARQUITECTURA.md` si existen y son relevantes.
2. Revisar `git status --short` y no eliminar cambios ajenos.
3. Identificar versión real, rama y commit.
4. Identificar el flujo completo: herramienta MCP (server) → bridge Python → protocolo → servidor Ruby (TCP/HTTP) → comando (`commands_*.rb`) → SketchUp API.
5. Localizar todos los llamadores y usos del contrato afectado.
6. Revisar pruebas unitarias, E2E, mocks y pruebas reales relacionadas (`tests/`).
7. Verificar la documentación vigente de la Ruby API cuando la tarea dependa de un método de SketchUp.
8. Revisar los riesgos de seguridad y de pérdida de datos antes de diseñar cambios.
9. Definir criterios de aceptación observables.
10. Proponer los archivos que se modificarán y evitar cambios fuera de alcance.

No usar una búsqueda global o un reemplazo masivo sin comprender el impacto.

---

## 5. Arquitectura y separación de responsabilidades

El proyecto mantiene dos runtimes principales: Ruby dentro de SketchUp y Python para el servidor MCP. Detalle vigente en `docs/ARQUITECTURA.md`.

### 5.1. Plugin Ruby (`plugin/sketchup_mcp/`)

Responsabilidades:

- Integración con `Sketchup`, `Geom` y `UI`.
- Acceso al modelo y sus entidades.
- Ejecución de operaciones en el hilo principal de SketchUp (cola `Server.queue` + poller con `UI.start_timer`).
- Transacciones deshacibles: `start_operation`/`commit_operation`/`abort_operation` en `dispatch` (server.rb).
- Cancelación cooperativa (`Server.check_cancel!`) y registro de eventos (`SketchupMCP.event_log`).
- Extracción de mediciones que requieran acceso a entidades (v1.7.0: plugin/sketchup_mcp/measurements.rb + commands_measurements.rb).

Reglas:

- No acceder al modelo desde hilos de red o hilos auxiliares: los hilos lectores solo reciben, validan framing y encolan.
- No bloquear indefinidamente el hilo principal; no invocar diálogos modales desde rutas de comandos remotos.
- Toda operación de edición queda dentro de una operación deshacible con política de commit/abort explícita.
- No devolver referencias a entidades ya borradas o invalidadas.

### 5.2. Servidor Python (`server/sketchup_mcp_server/`)

Responsabilidades:

- Definición y exposición de herramientas MCP (FastMCP).
- Validación de esquemas en la frontera del cliente y conversión/normalización de unidades (`core.py`).
- Comunicación con el bridge (`bridge.py`: TCP/HTTP/HTTPS, heartbeat, cancelación).
- Motor declarativo de reglas de cantidades (v1.8.0: qto_engine.py + qto_profiles.py + qto_export.py + tools_qto.py), perfiles, agregación y exportación. Nunca eval/exec (ADR-006, Aceptada).
- Arquitectura y calidad (v1.9.0: tools_architectural.py + tools_audit.py): contratos verificados, clasificación v1.7 heredada, motor booleano híbrido (engine auto/native/csg) y auditorías de solo lectura.

Reglas:

- Python no debe intentar manipular SketchUp directamente.
- No duplicar la lógica geométrica que corresponde a la Ruby API.
- Las reglas de cantidades no deben ejecutarse mediante `eval`, `exec` ni código dinámico.
- Mantener separados los esquemas MCP, la lógica de negocio y los adaptadores de exportación.
- No acoplar los módulos de cantidades a un proveedor de IA.

### 5.3. Bridge y protocolo

Responsabilidades:

- Transporte y reconexión (TCP), heartbeat, TLS opcional (v1.5), correlación por id, progreso y cancelación.

Reglas:

- No aceptar comandos HTTP sin token (política vigente); la autenticación del TCP local llega en v1.6.0.
- No reintentar automáticamente operaciones no idempotentes después de una desconexión si no se conoce el resultado de la primera ejecución.
- Toda solicitud debe tener un identificador y un estado final inequívoco (incluido `cancelled`).

### 5.4. Organización modular

Respetar la estructura existente y evolucionarla de forma incremental:

**Ruby:** `main.rb` (arranque/menú), `server.rb` (TCP), `http_server.rb` (LAN), `commands.rb` (registro) + `commands_*.rb` por familia, `solid_ops.rb` (CSG), `status_panel.rb` (UI), `json_min.rb`.
**Python:** `core.py` (mcp/unidades), `bridge.py`, `tools_*.py` por familia, `templates.py`.

No mover todos los archivos actuales en una sola refactorización. Crear módulos nuevos primero y migrar solo cuando haya pruebas de equivalencia.

---

## 6. Contratos MCP

### 6.1. Calidad de herramientas

Cada herramienta nueva debe tener:

- Nombre estable, específico y sin ambigüedad.
- Descripción en español que explique el resultado y sus limitaciones.
- Parámetros tipados y validados; unidades explícitas para magnitudes físicas.
- Valores predeterminados documentados; límites para arrays, tamaños y operaciones costosas.
- Errores accionables; permiso requerido y nivel de riesgo; política de reversibilidad.
- Pruebas unitarias y del ciclo MCP completo (mock E2E).

### 6.2. Respuestas

Las respuestas deben ser estructuradas y estables. Incluir cuando corresponda: `success`/estado inequívoco, identificador de operación, entidades afectadas, valores y unidades, advertencias, validación, estado de preservación de originales y datos para rastrear cambios.

No devolver `success: true` si el resultado real no ha sido verificado.

### 6.3. Compatibilidad

- No renombrar herramientas públicas solo por uniformidad estética.
- Añadir nuevas herramientas cuando resuelvan casos de uso diferenciados.
- Si se modifica una respuesta, preferir campos aditivos (p. ej. `validated`/`validation_errors`/`originals_preserved` en booleanas v1.5.1).
- Documentar campos obsoletos y política de retirada.
- Versionar el protocolo de transporte independientemente cuando sea necesario.

---

## 7. Seguridad: políticas no negociables

La seguridad se implementa en la extensión Ruby y en el protocolo. Ocultar una herramienta en Python no basta.

> **Estado (v1.6.0, Security Foundation): implementado.** Protocolo TCP
> autenticado (HMAC-SHA256, sesión firmada por mensaje), credenciales por
> cliente con revocación, autorización central antes de despachar (también
> por paso de batch), `execute_ruby` con doble puerta, auditoría persistente
> encadenada, políticas de archivos y cadena de suministro. Implementación:
> `plugin/sketchup_mcp/security.rb`; modelo: `docs/SEGURIDAD.md`; migración:
> `docs/MIGRACION_V160.md`.

### 7.1. Autenticación

- Todos los transportes que aceptan comandos deben exigir autenticación por defecto, incluido loopback (objetivo v1.6.0; hoy el TCP local no la tiene y el HTTP exige token).
- Secretos generados criptográficamente de 256 bits; credenciales por cliente con revocación individual.
- Autenticación mutua por desafío-respuesta HMAC-SHA256 con nonces frescos; comparación en tiempo constante.
- Autenticación de mensajes de sesión con secuencia monotónica contra repetición.
- Nunca transmitir el token como contraseña; nunca guardar tokens en logs, errores, telemetría ni respuestas ordinarias.
- No implementar criptografía propia: primitivas estándar mantenidas (`openssl` de la stdlib Ruby, ya usada por el TLS de v1.5).

### 7.2. Transporte

- TCP loopback autenticado por defecto (v1.6.0).
- HTTP LAN solo con activación local explícita y token; TLS disponible (v1.5) y recomendado con verificación `SKETCHUP_MCP_CAFILE`.
- HTTP sin TLS no debe describirse como seguro frente a observación o manipulación de la red.
- Validar `Host` (v1.5.1), aplicar política de `Origin` si procede y proteger contra DNS rebinding.
- Limitar clientes, solicitudes, cabeceras, líneas, cuerpos y tiempo de inactividad (v1.5.1).
- Rechazar métodos, rutas y framing no soportados; no habilitar CORS amplio.

### 7.3. Autorización

La autorización se comprueba en Ruby inmediatamente antes del despacho (v1.6.0).

Permisos mínimos iniciales:

- `model.read` · `entity.read` · `geometry.create` · `geometry.modify` · `geometry.delete` · `geometry.boolean` · `scene.manage` · `materials.manage` · `measurements.read` · `measurements.manage` · `takeoff.calculate` · `files.read` · `files.export` · `files.overwrite` · `model.lifecycle` · `ruby.execute` · `security.manage`

Cada comando se registra con un permiso requerido. La autorización debe cubrir todos los comandos dentro de `batch`, sin excepción.

### 7.4. Perfiles

Perfiles iniciales configurables: Observador · Modelador · Editor de proyectos · Administrador/desarrollador. Un perfil es un conjunto de permisos, no una sustitución de la autorización por herramienta.

### 7.5. `execute_ruby`

- Mantener compatibilidad de nombre, pero deshabilitar por defecto (v1.6.0).
- Requerir permiso separado `ruby.execute`; activación desde la UI local de SketchUp con advertencia y confirmación.
- Preferencias corruptas, ambiguas o no booleanas deben cerrar el permiso.
- No habilitar automáticamente durante actualizaciones.
- Por defecto, no permitir ejecución arbitraria desde clientes remotos.
- Auditar la invocación sin almacenar el código completo por defecto.
- No considerar listas negras de cadenas un sandbox; no prometer que un timeout detiene cualquier código Ruby arbitrario.
- Crear recetas predefinidas para casos recurrentes (existe `docs/RECETAS_RUBY.md`).
- Revisar la política de distribución de extensiones respecto a `eval` antes de publicar el modo desarrollador en un RBZ de producción.

### 7.6. Operaciones destructivas

Requieren validación de alcance y política explícita: eliminar geometría; reemplazar grupos/componentes; booleanas que borren operandos; cerrar/abrir/crear documentos; descartar cambios sin guardar; sobrescribir archivos; eliminar componentes o bibliotecas; reparar geometría automáticamente.

Las tareas normales autorizadas no deben pedir confirmaciones innecesarias. Para una operación compuesta, resumir el alcance y pedir una confirmación única cuando la política lo exija.

### 7.7. Rutas y archivos

- Definir directorios raíz permitidos; canonicalizar rutas antes de leer/escribir.
- Comprobar enlaces simbólicos y traversal; separar lectura, exportación y sobrescritura.
- Usar archivos temporales y renombrado atómico cuando corresponda; no eliminar el archivo anterior hasta validar el nuevo.
- No permitir que argumentos de IA se interpreten como rutas privilegiadas sin autorización.

### 7.8. Auditoría

Registrar eventos estructurados: autenticación aceptada/rechazada, cliente y sesión, herramienta y permiso, autorización, resultado/error/cancelación, duración y elementos afectados, acciones destructivas y confirmaciones, cambios de configuración de seguridad, uso de `execute_ruby`.

No registrar secretos, tokens, MAC, claves, credenciales, archivos completos ni datos sensibles innecesarios. Aplicar rotación, tamaño máximo y control de integridad.

### 7.9. Preferencias de seguridad

- Validar estrictamente tipo y rango; no convertir cadenas como `"false"` mediante truthiness.
- Si una preferencia que concede privilegios está corrupta, usar `false`.
- Si no se puede persistir un cierre de permiso, mantenerlo cerrado en runtime.
- Persistir de forma segura y atómica; separar valores predeterminados de instalación nueva y migraciones.

---

## 8. Integridad geométrica y transacciones

### 8.1. Reglas generales

- No borrar originales antes de validar el reemplazo.
- Usar `start_operation`, `commit_operation`, `abort_operation` correctamente y en el hilo principal.
- No asumir que un batch es atómico si ejecuta efectos externos irreversibles.
- Identificar referencias a entidades que quedan obsoletas tras borrar/reconstruir geometría.

### 8.2. Booleanas

Para `boolean_union`, `boolean_subtract` y `boolean_intersect` (contrato v1.5.1):

1. Validar operandos y tipo de entidad.
2. Extraer caras (los originales quedan intactos).
3. Ejecutar el motor CSG elegido.
4. Reconstruir el resultado en un grupo nuevo.
5. Validar manifold, volumen, geometría vacía, caras degeneradas y errores de reconstrucción (`strict_validation` activado por defecto).
6. Solo tras superar la validación aplicar la política de eliminación de operandos.
7. Si algo falla: abortar la operación completa y conservar los operandos.

El motor CSG propio (`solid_ops.rb`) se mantiene mientras aporte cobertura demostrable (la Ruby API no expone los Solid Tools).

### 8.3. Reparación

- Auditoría sin modificar por defecto; reparación con plan y alcance identificable.
- Guardar estado recuperable cuando sea posible; aplicar cambios en una operación deshacible; verificar el resultado.
- Devolver problemas resueltos y no resueltos.

---

## 9. Mediciones y cantidades

Este módulo es una capacidad de primera clase (v1.7.0/v1.8.0). No debe implementarse como fórmulas improvisadas dentro de herramientas geométricas.

### 9.1. Separación de capas

**Ruby / SketchUp:** recorrer geometría real; aplicar transformaciones globales; medir caras, aristas y sólidos válidos; identificar instancias y rutas anidadas; leer materiales, etiquetas y metadatos; devolver resultados compactos con referencias.

**Python:** normalizar y validar unidades; aplicar filtros y perfiles; ejecutar reglas declarativas; calcular cantidades derivadas; agrupar por proyecto/edificio/nivel/zona/disciplina/partida; generar Excel, CSV, JSON y (cuando exista infraestructura) PDF.

### 9.2. Magnitudes geométricas

Como mínimo: longitud de aristas/curvas/recorridos; área de caras y superficies; perímetro; volumen de sólidos manifold; caja envolvente; elevaciones y distancias; recuento de entidades e instancias; áreas por material, capa/etiqueta y clasificación.

Usar métodos oficiales de la API y transformaciones correctas. No calcular volumen de sólidos no-manifold como si fuera exacto.

### 9.3. Clasificación semántica

Metadatos en diccionarios de atributos: clase (wall, floor, roof, door, window, beam, column, slab, stair, pipe, cable, fixture, furniture...), disciplina, edificio/nivel, zona/habitación, sistema constructivo, material, inclusión en mediciones, estado de revisión, procedencia.

La IA puede sugerir clasificación, pero no confirmar silenciosamente una inferencia ambigua.

### 9.4. Tipos de resultados

Distinguir siempre: `exact_geometry` · `derived` · `estimated` · `purchase_quantity`. No etiquetar una estimación como medición exacta.

### 9.5. Reglas declarativas

- No ejecutar fórmulas con `eval` ni `exec`; parser/evaluador limitado a operaciones y funciones permitidas.
- Validar unidades y tipos; rechazar referencias circulares; precisión y redondeo por regla.
- Versionar las reglas y registrar fuente, autor, fecha y observaciones.
- Rendimientos, desperdicios, dosificaciones, formatos y precios configurables; no incrustar valores normativos como universales sin fuente confirmada y vigencia aplicable.

### 9.6. Partidas iniciales

Albañilería (superficie, volumen, unidades de bloque/ladrillo y mortero según formato/dosificación configurados) · Hormigón (volumen geométrico y factores aprobados) · Encofrado (superficies según reglas del sistema) · Pintura (superficies por tipo, manos y rendimiento configurados) · Pavimentos/revestimientos (superficie neta, cortes y desperdicio) · Carpintería (unidades, dimensiones y áreas) · Instalaciones (longitudes y recuentos modelados) · Acero (despiece real o regla explícita autorizada; no deducir cuantía automáticamente).

### 9.7. Trazabilidad de resultados

Cada medición/cantidad debe permitir conocer: entidades de origen; identificador persistente y ruta de instancias cuando estén disponibles; método de extracción; transformación aplicada; filtros y exclusiones; unidad y precisión; regla y versión; parámetros; deducciones y desperdicios; estado exacto/derivado/estimado/compra; advertencias y validación.

### 9.8. Herramientas MCP previstas (catálogo propuesto; comprobar duplicidad antes de registrar)

`measure_entity` · `measure_selection` · `measure_geometry` · `get_model_measurements` · `classify_entity` · `set_entity_metadata` · `get_entity_metadata` · `find_unclassified_entities` · `validate_measurements` · `list_quantity_rules` · `create_takeoff_profile` · `compute_takeoff` · `export_takeoff` · `compare_takeoffs`

---

## 10. Modelado arquitectónico y calidad (v1.9.0)

Herramientas candidatas: `create_wall` · `create_floor` · `create_roof` · `create_opening` · `create_staircase` · `create_beam` · `create_column` · `create_slab` · `create_room` · `create_grid` · `create_building_level` · `create_array_pattern`. Comparar antes con las plantillas paramétricas existentes (`build_from_template`).

Cada herramienta debe crear geometría organizada, metadatos, identificadores y validaciones. No crear geometría suelta en la raíz del modelo cuando deba formar parte de un objeto lógico.

Herramientas de validación candidatas: `validate_model` · `validate_solids` · `find_open_edges` · `find_duplicate_geometry` · `find_unclassified_entities` · `find_unused_components` · `find_unassigned_materials` · `inspect_model_structure` · `analyze_model_complexity` · `preview_operation` · `repair_model`.

Las herramientas de auditoría son de solo lectura por defecto. La reparación debe tener un flujo separado y autorizado.

---

## 11. `batch`, progreso y cancelación

- Validar que el lote es un array válido y que cada paso tiene comando y argumentos (ya implementado).
- Comprobar referencias `$ref`: deben apuntar a pasos previos con resultados válidos (ya implementado).
- Validar todos los permisos antes de ejecutar el primer paso (v1.6.0).
- Establecer límites configurables de pasos, tamaño de argumentos y tiempo.
- Emitir progreso con estado (ya implementado) y cancelación cooperativa en puntos seguros (ya implementado en v1.5).
- No afirmar rollback completo si ya se ejecutaron efectos externos irreversibles.
- No reintentar automáticamente un lote no idempotente tras perder la conexión si no se conoce su resultado.
- Resumir cambios y referencias creadas al terminar.

---

## 11-bis. Flujo profesional (v1.10.0)

Reglas de las familias de revisiones, sistemas constructivos,
documentación e interoperabilidad. (Sin renumerar las secciones
siguientes: §12+ conserva sus números citados por otras guías.)

### Revisiones

1. Una revisión es EVIDENCIA: incrusta el snapshot completo y el
   informe con sus hashes; el hash de contenido (`revision_hash`)
   excluye identidad (nombre/autor/fecha) para detectar duplicados.
2. La lectura VERIFICA el hash de cada archivo del almacén; corrupta
   o manipulada se rechaza con error claro y se lista `unreadable`.
3. `compare_revisions` exige la MISMA base de unidades; los cambios de
   reglas se declaran (`rule_changes`) ANTES de interpretar el resto
   (§8.7); las partidas omitidas se tratan como ausentes.
4. El almacén vive en disco local (`SKETCHUP_MCP_REVISIONS_DIR` o
   `~/.sketchup_mcp/revisions`): NUNCA un servicio externo.

### Sistemas constructivos

5. Cada sistema se expande a comandos base EXISTENTES en un batch
   atómico; encadena con `{"$ref": N, "path": "..."}` (extensión
   v1.10: la forma corta es idéntica a v1.3).
6. Cada `create_opening` RECREA el muro: la abertura siguiente
   referencia el muro renovado del paso ANTERIOR, no el original.
7. Orden de corte: ventanas primero (agujeros interiores), puerta al
   final (partir el contorno al final da geometría más limpia); las
   ventanas NUNCA solapan el vano de la puerta (reparto proporcional
   entre tramos libres).
8. Rangos del catálogo en METROS; valores del usuario en la unidad
   pedida; los valores por defecto se interpretan en metros.

### Documentación e interoperabilidad

9. El asistente ENSAMBLA, no calcula: lo que falta se declara «No
   disponible» con la herramienta que lo consigue; jamás se rellena.
10. El mapeo IFC viaja SIEMPRE con su estado de validación EXPLÍCITO y
    con alcance: `schema_validated` desde la ejecución del plan §5
    (docs/INTEROPERABILIDAD.md; validado a nivel de esquema IFC4 con
    el lector independiente IfcOpenShell, evidencia reproducible en
    tests/fixtures/ifc_validation/); el flujo SketchUp Pro (paso 2) y
    el roundtrip siguen SIN validar. Ningún texto del proyecto
    promete compatibilidad BIM, roundtrip ni códigos
    Uniclass/OmniClass sin las tablas oficiales y la licencia que
    permita redistribuirlos o derivarlos.
11. El panel de administración es de SOLO LECTURA y sin secretos: el
    payload se depura con el mismo criterio que `Audit#scrub`.

---

## 12. Identidad y referencias de entidades

- Evaluar `persistent_id` y `InstancePath` cuando estén disponibles.
- Mantener compatibilidad con referencias `{type, id, ...}` actuales (hoy `entityID`).
- Incluir modelo, tipo, ID persistente y ruta de instancias en referencias nuevas.
- Validar que el objeto pertenece al documento esperado; error claro ante referencia obsoleta o modelo cerrado.
- No asumir que `entityID` permanece estable entre sesiones; no confundir definición de componente con instancia colocada.

---

## 13. Gestión de errores

- Errores por categoría: autenticación, autorización, validación, geometría, documento, archivos, transporte, timeout y error interno.
- Mensajes en español, breves y accionables (convención vigente: incluir sugerencias de autocorrección).
- No incluir rutas privadas, tokens, código sensible ni trazas internas completas en respuestas MCP ordinarias.
- Registrar detalles técnicos en logs locales (`SketchupMCP.event_log` hoy; auditoría persistente en v1.6.0).
- Distinguir error lógico de pérdida de conexión; no reconectar y re-ejecutar automáticamente una operación no idempotente ante error ambiguo.
- Evitar `rescue Exception` salvo razón de seguridad/protocolo específica y documentada; no capturar señales de proceso ni condiciones irrecuperables.
- No usar `rescue StandardError; nil` para ocultar fallos importantes.

---

## 14. Pruebas obligatorias

### 14.1. Por cada cambio

- Prueba unitaria de la nueva lógica; prueba de validación de argumentos; prueba de error y comportamiento límite.
- Prueba MCP/bridge si se modifica un contrato o protocolo (patrón vigente: E2E contra `tests/sketchup_mock.rb`).
- Actualizar mocks solo para modelar una API real verificada.
- Ejecutar pruebas relacionadas y la suite completa (`python -m unittest discover -s tests` + suites Ruby).
- Declarar expresamente si no se pudo ejecutar SketchUp real.

### 14.2. Seguridad

Probar como mínimo: cliente sin token; token inválido; nonce repetido (v1.6.0); mensaje repetido; cliente revocado; permiso insuficiente; lote con un comando no autorizado; Ruby deshabilitado; preferencia corrupta/no booleana; Host/Origin no permitido; DNS rebinding conforme al diseño; conexión lenta; exceso de conexiones; cuerpo/cabecera excesivos; ruta fuera de directorio permitido; traversal y symlink; sobrescritura no autorizada; documento modificado cerrado sin confirmación.

### 14.3. Geometría

Cubos y prismas; sólidos disjuntos, solapados y tangentes; caras coplanares y con normales opuestas; cortes con huecos; curvas con densidades distintas; geometría cóncava y convexa; caras degeneradas y tolerancias; operaciones encadenadas; rollback y preservación de operandos; grupos/componentes anidados.

### 14.4. Mediciones

Casos de referencia (ver tabla del corpus en `ROADMAP.md` §11.5): cubo 1 m (1 m³ y 6 m²), pavimento 5×4 (20 m²), muro 5×3×0,15 (2,25 m³), muro con abertura, componente escalado, diez instancias, grupo anidado, sólido no manifold, cara con agujero, entidad oculta, geometría repetida, material frontal/posterior.

### 14.5. Pruebas en SketchUp real

- Las pruebas con mock no prueban compatibilidad real (hoy toda la suite es mock/Ruby puro).
- Mantener smoke tests sobre las versiones declaradas.
- Probar instalación limpia, actualización, reinicio, conexión, operaciones básicas, booleanas, mediciones, guardado y reapertura.
- Documentar versión de SketchUp, sistema operativo y versión Ruby utilizadas.

---

## 15. Dependencias y cadena de suministro

- No añadir librerías sin explicar por qué son necesarias.
- Fijar versiones reproducibles mediante pin exacto (`fastmcp==4.1.8` desde v1.6.1; antes de v1.6.0 el límite era abierto).
- Revisar licencias, mantenimiento y vulnerabilidades; auditoría automatizada de dependencias; SBOM en releases.
- No descargar ni ejecutar código remoto desde la extensión sin consentimiento y validación.
- Mantener el funcionamiento local básico sin servicios externos obligatorios.

---

## 16. Rendimiento y experiencia de uso

- No bloquear la interfaz de SketchUp por cálculos evitables.
- Preferir agregados geométricos en Ruby y transferencia compacta; paginar resultados grandes (`list_entities` ya lo hace).
- Permitir progreso y cancelación cooperativa (v1.5); medir latencia y consumo con modelos de referencia.
- Evitar una herramienta MCP por cada operación elemental si una herramienta semántica reduce llamadas y errores.
- No sobrecargar al modelo IA con listas gigantes: filtros, resúmenes y consultas específicas.
- Mantener mensajes de error que orienten la autocorrección del agente.

---

## 17. Documentación y versionado

Al cambiar una capacidad, actualizar según corresponda:

- `README.md` · `ROADMAP.md` · `CHANGELOG.md` · `docs/ARQUITECTURA.md` · `docs/HERRAMIENTAS.md` · documentación de seguridad · configuración de clientes (`clients/`) · recetas Ruby (`docs/RECETAS_RUBY.md`) · pruebas y fixtures.

Antes de publicar:

1. Verificar versión única y sincronizada (puntos exactos en `ROADMAP.md` §4.2).
2. Ejecutar la suite de pruebas pertinente (Python + Ruby).
3. Construir RBZ (`scripts/build_rbz.sh`) e inspeccionar el contenido.
4. Probar instalación limpia y actualización desde versión anterior (SketchUp real).
5. Actualizar CHANGELOG con añadidos, cambios, correcciones, seguridad y migración.
6. Verificar enlaces y ejemplos de configuración.
7. No publicar cifras de herramientas o pruebas que no correspondan al estado real.

### 17.1. Esquema de versiones

- PATCH: correcciones y endurecimiento compatible.
- MINOR: capacidades nuevas compatibles.
- MAJOR: cambios incompatibles de protocolo o contrato.

Secuencia de referencia del roadmap (reanclada; ver `ROADMAP.md` §4.1):

- v1.5.1: integridad y correcciones críticas.
- v1.6.0: Security Foundation.
- v1.7.0: Measurement Engine.
- v1.8.0: Quantity Takeoff.
- v1.9.0: Advanced Modeling & Quality.
- v1.10.0: Professional Workflow.

No saltar una fase ni declarar una versión terminada sin cumplir sus criterios.

### 17.2. Publicación escalonada: cada paso terminado se etiqueta y se instala

El usuario prueba el progreso **instalando cada entrega encima de la anterior** (Extension Manager de SketchUp → *Install Extension* con el `.rbz` nuevo; la actualización sustituye la versión instalada). Por eso el desarrollo se cierra así en cada paso/fase:

1. Cumplir los criterios de aceptación de la fase (§ 14 y `ROADMAP.md`), suite completa en verde (Python + Ruby) y documentación sincronizada (§ 17).
2. Commit final de la fase con la versión sincronizada en todos los puntos (`ROADMAP.md` §4.2).
3. Etiqueta anotada `vX.Y.Z` sobre ese commit y push de `main` y de la etiqueta.
4. El push de la etiqueta `v*` dispara `.github/workflows/release.yml`: ejecuta TODA la suite como puerta, construye el `.rbz` (`scripts/build_rbz.sh`) y el `wheel`+`sdist` del servidor (`python -m build`), y publica la Release de GitHub con los tres artefactos adjuntos.
5. Nunca etiquetar un commit con CI en rojo ni reutilizar un número de versión ya publicado; si algo falla tras etiquetar, corregir y publicar `X.Y.Z+1`.

Artefactos de cada Release: `sketchup_mcp_plugin-X.Y.Z.rbz` (instalable en SketchUp), `sketchup_mcp_server-X.Y.Z-py3-none-any.whl` y `sketchup_mcp_server-X.Y.Z.tar.gz` (servidor MCP vía `pip install`).

---

## 18. Plantilla obligatoria para implementar una función

Antes de implementar, documentar:

```text
Nombre de la función:
Problema que resuelve:
Usuario/flujo de trabajo:
Herramienta MCP afectada o nueva:
Permiso requerido:
Nivel de riesgo:
Entradas y unidades:
Validaciones:
Comportamiento esperado:
Errores y advertencias:
Efectos sobre el modelo:
Reversibilidad:
Impacto en protocolo/compatibilidad:
Archivos que se modificarán:
Pruebas unitarias:
Pruebas de integración:
Pruebas en SketchUp real:
Documentación que se actualizará:
Criterios de aceptación:
```

No implementar una nueva herramienta cuando la necesidad pueda resolverse mejor ampliando de forma compatible una herramienta existente.

---

## 19. Plantilla de cierre de tarea

Al finalizar, el agente debe entregar:

```text
RESUMEN
- Qué se implementó y por qué.

ARCHIVOS
- Lista de archivos modificados y motivo.

COMPATIBILIDAD
- Herramientas/contratos conservados o modificados.
- Migraciones requeridas.

SEGURIDAD
- Permisos aplicados.
- Riesgos introducidos o mitigados.

PRUEBAS
- Comandos ejecutados.
- Resultado real de cada suite.
- Pruebas no ejecutadas y motivo.

LIMITACIONES
- Casos no cubiertos.
- Diferencias mock / SketchUp real.

DOCUMENTACIÓN
- Archivos actualizados.

ESTADO
- Completo / Parcial / Bloqueado.
- Criterios de aceptación satisfechos y pendientes.
```

Nunca afirmar que una prueba pasó si no fue ejecutada. Nunca afirmar compatibilidad con SketchUp real basándose únicamente en un mock.

---

## 20. Referencias de consulta

- Repositorio: <https://github.com/Reidel-GodOfWar/sketchup-mcp>
- Línea base v1.5.0: <https://github.com/Reidel-GodOfWar/sketchup-mcp/releases/tag/v1.5.0>
- Hoja de ruta: `ROADMAP.md` (revisión 2.0.0)
- API Ruby SketchUp: <https://ruby.sketchup.com/>
- Portal de desarrolladores SketchUp: <https://developer.sketchup.com/>
- Especificación MCP: <https://modelcontextprotocol.io/specification/>
- Comparativa de autenticación y permisos: <https://github.com/zinin/sketchup-mcp2>

La documentación oficial vigente debe consultarse cuando se utilice una API, característica de protocolo o política de distribución que pueda haber cambiado.

---

## 21. Regla final

**No sacrificar compatibilidad, seguridad ni precisión para terminar más rápido.**

Priorizar correcciones críticas y migraciones seguras (v1.5.1); después construir la seguridad (v1.6.0) y el motor de mediciones y cantidades (v1.7.0/v1.8.0); finalmente ampliar el modelado arquitectónico y los flujos profesionales. Cada cambio debe ser pequeño, trazable, probado y documentado.
