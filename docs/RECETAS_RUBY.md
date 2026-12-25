# Recetas Ruby para casos degenerados (execute_ruby)

Recetas listas para copiar: cubren los casos que las herramientas no
resuelven solas (o que conviene atacar por código directo). Todas se
ejecutan con la herramienta `execute_ruby` desde tu cliente IA, o pegándolas
en la consola Ruby de SketchUp (*Window → Ruby Console*).

Contexto: SketchUp trabaja internamente en **pulgadas**; `1 m ≈ 39.37 in`.
Todas las recetas devuelven un valor (última expresión) para que la IA
pueda leer el resultado.

---

## 1. Verificar si un grupo es un sólido real (manifold)

El requisito de las booleanas. `manifold?` existe en la API:

```ruby
model = Sketchup.active_model
g = model.entities.grep(Sketchup::Group).first
{ es_solido: g.manifold?, nombre: g.name, caras: g.entities.grep(Sketchup::Face).size }
```

> Truco: en Entity Info, SketchUp marca los sólidos como «Solid Group».

## 2. Encontrar las aristas que impiden que un grupo sea sólido

Un grupo no-manifold tiene aristas compartidas por ≠ 2 caras ("bordes
abiertos"). Esta receta las lista y las selecciona para verlas:

```ruby
g = Sketchup.active_model.entities.grep(Sketchup::Group).first
ents = g.entities
bordes = ents.grep(Sketchup::Edge).select { |e| e.faces.size != 2 }
Sketchup.active_model.selection.clear
bordes.each { |e| Sketchup.active_model.selection.add(e) }
{ grupo: g.name, bordes_abiertos: bordes.size, seleccionados: true }
```

Arreglos habituales: borra caras sueltas tapando huecos (`e.faces.size == 1`
que sobran), o dibuja la cara que falta en el aro abierto:

```ruby
# Tapar el primer aro abierto que se encuentre con una cara:
aro = bordes.first.vertices.map(&:position) rescue nil
ents.add_face(aro) if aro
```

## 3. Caras coplanarias sueltas en geometría antigua (limpieza manual)

Aunque las booleanas de v1.4 ya fusionan su resultado, un modelo importado
puede traer caras coplanarias troceadas. Fusionarlas a mano (borrar la
arista compartida une las caras automáticamente):

```ruby
ents = Sketchup.active_model.active_entities
unidas = 0
ents.grep(Sketchup::Edge).each do |e|
  next unless e.valid?
  f1, f2 = e.faces
  next unless f1 && f2
  # coplanarias: misma normal (±) y mismo punto en el plano
  n = f1.normal
  next if (n.dot(f2.normal)).abs < 0.999999
  next if (f1.vertices.first.position.on_plane?([f2.normal, f2.vertices.first.position]) rescue false)
  begin
    e.erase!
    unidas += 1
  rescue StandardError
    nil
  end
end
{ aristas_borradas: unidas }
```

> Cuidado: prueba primero en una copia (Ctrl+Z revierte). Para limpiar
> TODO el modelo de golpe, itera también dentro de grupos anidados.

## 4. Reducir los segmentos de círculos/arcos existentes

El motor booleano soporta altas densidades (96+ lados), pero si una resta
con un cilindro muy denso va lenta, reducir los segmentos de la herramienta
acelera todo (y es la opción más limpia si el detalle no importa):

```ruby
# Detectar la densidad de las curvas de un grupo:
g = Sketchup.active_model.entities.grep(Sketchup::Group).first
densidades = g.entities.grep(Sketchup::Edge)
              .map(&:curve).compact.uniq
              .map { |c| c.is_a?(Sketchup::Curve) ? c.edges.size : nil }.compact
{ segmentos_por_curva: densidades.uniq }
```

Para redibujar con menos segmentos, lo más fiable es recrear la herramienta:
`add_circle`/`add_polygon` con `segments` explícito y volver a lanzar la
booleana (las herramientas `add_cylinder` del plugin aceptan `segments`).

## 5. Sólidos que solo se tocan (caras coplanarias exactas)

Restar dos sólidos que comparten una cara EXACTA coplanaria es el caso más
degenerado del motor (la paridad de rayos puede empatar). Recetas:

> **Nota v1.5.1:** si el resultado de una booleana sale no-manifold (p. ej.
> unir dos sólidos que solo se tocan por una arista), la herramienta ahora
> REVIERTE la operación y conserva los operandos en lugar de borrarlos
> (`strict_validation` activada por defecto). Para aceptar ese resultado a
> sabiendas, llama con `strict_validation: false` (se conservan además los
> originales). Las recetas de esta sección siguen siendo la mejor opción
> cuando quieres un resultado limpio y manifold.

- **Solapa un pelo la herramienta**: mueve la herramienta 0,01 in (0,25 mm)
  hacia dentro del target antes de restar — el resultado es idéntico a la
  vista y el motor trabaja en caso genérico:

```ruby
# Mover el grupo-herramienta 0.25 mm hacia -X antes de la resta:
g = Sketchup.active_model.entities.grep(Sketchup::Group).last
tr = Geom::Transformation.translation(Geom::Vector3d.new(-0.01, 0, 0))
g.transform!(tr)
:movida
```

- **O usa la intersección** para quedarte solo con la parte común en lugar
  de restar caras coincidentes.

## 6. Cadena de huecos en un muro (patrón batch + booleanas)

Varias ventanas en un muro con UNA sola operación deshacible. Las
herramientas lo hacen directo; por código, el patrón es restar cajas
sucesivas sobre el resultado anterior (así lo hace la plantilla `casa`):

```ruby
model = Sketchup.active_model
muro = model.entities.add_group
model.start_operation('Muro con huecos', true)
pts = [[0,0,0],[400,0,0],[400,10,0],[0,10,0]].map { |p| Geom::Point3d.new(*p) }
muro.entities.add_face(pts).push_pull(-280)
[ [80, 40, 180], [160, 40, 180], [240, 40, 180] ].each do |x, y, z|
  hueco = muro.entities.add_group
  hp = [[x, y, z], [x+60, y, z], [x+60, y+20, z], [x, y+20, z]].map { |p| Geom::Point3d.new(*p) }
  hueco.entities.add_face(hp).push_pull(-40)
  # (en la práctica: boolean_subtract muro - hueco, ver tools_booleans)
  hueco.erase!
end
model.commit_operation
:ok
```

> Para el flujo real usa `run_batch` con `add_group` + `add_box` +
> `boolean_subtract` y `$ref`: queda TODO en un paso deshacible y sin
> código frágil.

## 7. Inspeccionar el resultado de una booleana (volumen y solidez)

Tras `boolean_subtract`, la herramienta ya reporta `manifold` y `volume`
(en in³; también `volume_m3`/`volume_ft3`). Por código:

```ruby
g = Sketchup.active_model.entities.grep(Sketchup::Group).first
{ solido: g.manifold?,
  volumen_m3: (g.volume * 0.0254**3).round(6),  # Group#volume (in³)
  caras: g.entities.grep(Sketchup::Face).size }
```

`Group#volume` es de la API (SketchUp 2020+); para versiones anteriores
usa `SolidOps.shell_volume(SolidOps.extract_faces(g, 'g'))`.

## 8. Voltear caras azul (normales hacia dentro)

Si tras una operación el resultado muestra caras oscuras (normales
invertidas), voltéalas:

```ruby
g = Sketchup.active_model.entities.grep(Sketchup::Group).first
volteadas = 0
g.entities.grep(Sketchup::Face).each do |f|
  # Heurística para sólidos convexos: la normal de una cara exterior apunta
  # ALEJÁNDOSE del centro del grupo; si apunta hacia él, está volteada.
  centro = g.bounds.center
  c = f.bounds.center
  next if c == centro
  if f.normal.samedirection?(c.vector_to(centro))
    f.reverse!
    volteadas += 1
  end
end
{ volteadas: volteadas }
```

> Heurística para sólidos convexos; para formas cóncavas revísala en
> pantalla (vista *Monochrome* muestra las traseras en azul).

## 9. Timeout/caída: comprobar los servidores del plugin

Si la IA no logra conectarse, diagnostica en una línea:

```ruby
{ tcp: SketchupMCP.server.status,
  http: SketchupMCP.http_server ? SketchupMCP.http_server.status : { running: false },
  version: SketchupMCP::VERSION }
```

---

¿Falta una receta? Abre un issue en
[github.com/Reidel-GodOfWar/sketchup-mcp](https://github.com/Reidel-GodOfWar/sketchup-mcp).
