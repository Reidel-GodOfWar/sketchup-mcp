# test_solid_ops.rb — Tests unitarios del motor booleano (CSG) en Ruby puro.
#
# No necesita SketchUp ni el mock: alimenta caras 3D directamente al motor
# (solid_ops.rb) y verifica volúmenes, manifold-ness y casos degenerados con
# valores analíticos exactos.
#
# Uso: ruby tests/test_solid_ops.rb   (sale con código 0 si todo pasa)

$LOAD_PATH.unshift(File.join(__dir__, '..', 'plugin'))
require 'sketchup_mcp/solid_ops'

SOP = SketchupMCP::SolidOps

$tests = 0
$failures = []

def run_test(name)
  $tests += 1
  yield
  puts format('  ok   %s', name)
rescue StandardError => e
  $failures << [name, "#{e.class}: #{e.message}"]
  puts format('  FAIL %s -> %s', name, e.message)
end

def assert(cond, msg = 'aserción fallida')
  raise msg unless cond
end

def assert_close(a, b, tol = 1e-6, msg = nil)
  raise msg || "esperaba #{b} (±#{tol}), obtuvo #{a}" if (a - b).abs > tol
end

# ------------------------------------------------------------------
# Constructores de geometría
# ------------------------------------------------------------------

# Caja axis-aligned como 6 caras con winding hacia fuera.
def box_faces(x0, y0, z0, x1, y1, z1)
  p = ->(x, y, z) { [x.to_f, y.to_f, z.to_f] }
  [
    { outer: [p.(x0, y1, z0), p.(x1, y1, z0), p.(x1, y0, z0), p.(x0, y0, z0)], holes: [] }, # abajo  (-z)
    { outer: [p.(x0, y0, z1), p.(x1, y0, z1), p.(x1, y1, z1), p.(x0, y1, z1)], holes: [] }, # arriba (+z)
    { outer: [p.(x0, y0, z0), p.(x1, y0, z0), p.(x1, y0, z1), p.(x0, y0, z1)], holes: [] }, # frente  (-y)
    { outer: [p.(x0, y1, z0), p.(x0, y1, z1), p.(x1, y1, z1), p.(x1, y1, z0)], holes: [] }, # atrás   (+y)
    { outer: [p.(x0, y0, z0), p.(x0, y0, z1), p.(x0, y1, z1), p.(x0, y1, z0)], holes: [] }, # izq.    (-x)
    { outer: [p.(x1, y0, z0), p.(x1, y1, z0), p.(x1, y1, z1), p.(x1, y0, z1)], holes: [] }  # der.    (+x)
  ]
end

# Caja rotada alrededor del eje Z (ángulo en radianes, centro [cx, cy]).
def box_faces_rotated(x0, y0, z0, x1, y1, z1, angle, cx, cy)
  box_faces(x0, y0, z0, x1, y1, z1).map do |f|
    {
      outer: f[:outer].map do |p|
        dx = p[0] - cx; dy = p[1] - cy
        [cx + dx * Math.cos(angle) - dy * Math.sin(angle),
         cy + dx * Math.sin(angle) + dy * Math.cos(angle),
         p[2]]
      end,
      holes: []
    }
  end
end

def assert_result(res, volume, name, expect_manifold: true, expect_faces: nil)
  assert(!res[:empty], "#{name}: el resultado no debería estar vacío")
  assert_close(res[:volume], volume, 1e-6, "#{name}: volumen")
  assert(res[:manifold] == expect_manifold,
         "#{name}: manifold=#{res[:manifold]} (esperaba #{expect_manifold}); " \
         "avisos: #{res[:warnings].join(' | ')}")
  if expect_faces
    assert(res[:faces].length == expect_faces,
           "#{name}: #{res[:faces].length} caras (esperaba #{expect_faces})")
  end
end

# ------------------------------------------------------------------
# Utilidades 2D puras
# ------------------------------------------------------------------

run_test('pip2d dentro/fuera/borde') do
  cuadrado = [[0, 0], [4, 0], [4, 4], [0, 4]]
  assert(SOP.pip2d([2, 2], cuadrado, 1e-9) == :in)
  assert(SOP.pip2d([6, 2], cuadrado, 1e-9) == :out)
  assert(SOP.pip2d([4, 2], cuadrado, 1e-9) == :on)
  # forma de "C": cuerpo [0,6]x[0,3] + columna derecha [3,6]x[3,6]
  concavo = [[0, 0], [6, 0], [6, 6], [3, 6], [3, 3], [0, 3]]
  assert(SOP.pip2d([1, 1], concavo, 1e-9) == :in)   # cuerpo inferior
  assert(SOP.pip2d([1, 4.5], concavo, 1e-9) == :out) # muesca izquierda
  assert(SOP.pip2d([5, 5], concavo, 1e-9) == :in)   # columna derecha
  assert(SOP.pip2d([2, 5], concavo, 1e-9) == :out)  # muesca
  assert(SOP.pip2d([4.5, 4.5], concavo, 1e-9) == :in)
end

run_test('pip2d_holes respeta agujeros') do
  outer = [[0, 0], [4, 0], [4, 4], [0, 4]]
  hole = [[1, 1], [3, 1], [3, 3], [1, 3]]
  assert(SOP.pip2d_holes([2, 2], outer, [hole], 1e-9) == :out)
  assert(SOP.pip2d_holes([0.5, 0.5], outer, [hole], 1e-9) == :in)
  assert(SOP.pip2d_holes([2, 1], outer, [hole], 1e-9) == :on)
end

run_test('split_poly2d divide un cuadrado por la diagonal') do
  cuadrado = [[0, 0], [4, 0], [4, 4], [0, 4]]
  partes = SOP.split_poly2d(cuadrado, [0, 0], [4, 4], 1e-9)
  assert(partes.length == 2, "esperaba 2 partes, obtuve #{partes.length}")
  total = partes.sum { |p| SOP.area2d(p).abs }
  assert_close(total, 16.0)
end

run_test('line_clip_poly2d con polígono cóncavo (2 tramos)') do
  # forma de "U": a media altura la línea cruza dos brazos separados
  forma_u = [[0, 0], [6, 0], [6, 6], [4, 6], [4, 2], [2, 2], [2, 6], [0, 6]]
  segs = SOP.line_clip_poly2d([0, 1.5], [1, 0], forma_u, 1e-9)
  assert(segs.length == 1, "esperaba 1 tramo en y=1.5, obtuve #{segs.inspect}")
  segs = SOP.line_clip_poly2d([0, 4.5], [1, 0], forma_u, 1e-9)
  assert(segs.length == 2, "esperaba 2 tramos en y=4.5, obtuve #{segs.inspect}")
  assert_close(segs[0][0], 0.0); assert_close(segs[0][1], 2.0)
  assert_close(segs[1][0], 4.0); assert_close(segs[1][1], 6.0)
end

# ------------------------------------------------------------------
# Uniones
# ------------------------------------------------------------------

run_test('unión: cajas solapadas (volumen analítico)') do
  a = box_faces(0, 0, 0, 2, 2, 2)
  b = box_faces(1, 1, 1, 3, 3, 3)
  res = SOP.boolean(a, b, :union)
  assert_result(res, 15.0, 'unión solapada') # 8 + 8 - 1
end

run_test('unión: cajas disjuntas (volumen = suma)') do
  a = box_faces(0, 0, 0, 1, 1, 1)
  b = box_faces(5, 5, 5, 6, 6, 6)
  res = SOP.boolean(a, b, :union)
  assert_result(res, 2.0, 'unión disjunta')
end

run_test('unión: cajas que se tocan por una cara (sin muro interior)') do
  a = box_faces(0, 0, 0, 1, 1, 1)
  b = box_faces(1, 0, 0, 2, 1, 1)
  res = SOP.boolean(a, b, :union)
  assert_result(res, 2.0, 'unión tocando')
end

run_test('unión: caja rotada 45° dentro de otra') do
  a = box_faces(0, 0, 0, 6, 6, 6)
  b = box_faces_rotated(2, 2, 1, 4, 4, 5, Math::PI / 4, 3, 3)
  res = SOP.boolean(a, b, :union)
  assert_result(res, 216.0, 'unión rotada contenida') # B dentro de A
end

run_test('unión: coplanares misma normal (penetración, sin caras duplicadas)') do
  a = box_faces(0, 0, 0, 1, 1, 1)
  b = box_faces(0, 0, 0, 1, 0.5, 2)
  res = SOP.boolean(a, b, :union)
  assert_result(res, 1.5, 'unión coplanar misma normal') # 1 + 1 - 0.5
end

run_test('unión: solape parcial en L') do
  a = box_faces(0, 0, 0, 2, 1, 1)
  b = box_faces(1, 0, 0, 2, 2, 1) # solapan en x[1,2] y[0,1]
  res = SOP.boolean(a, b, :union)
  assert_result(res, 3.0, 'unión en L') # 2 + 2 - 1
end

# ------------------------------------------------------------------
# Restas
# ------------------------------------------------------------------

run_test('resta: caja menos caja interior (cavidad, manifold)') do
  a = box_faces(0, 0, 0, 4, 4, 4)
  b = box_faces(1, 1, 1, 3, 3, 3)
  res = SOP.boolean(a, b, :subtract)
  assert_result(res, 56.0, 'resta interior') # 64 - 8
end

run_test('resta: cajas disjuntas (A queda igual)') do
  a = box_faces(0, 0, 0, 1, 1, 1)
  b = box_faces(5, 5, 5, 6, 6, 6)
  res = SOP.boolean(a, b, :subtract)
  assert_result(res, 1.0, 'resta disjunta')
end

run_test('resta: herramienta apoyada encima (sin paredes invertidas)') do
  a = box_faces(0, 0, 0, 2, 2, 2)
  b = box_faces(0.5, 0.5, 2, 1.5, 1.5, 3) # toca la cara superior de A
  res = SOP.boolean(a, b, :subtract)
  assert_result(res, 8.0, 'resta tocando')
end

run_test('resta: hueco de ventana en muro (caras con agujeros)') do
  muro = box_faces(0, 0, 0, 5, 0.3, 3)
  ventana = box_faces(2, -0.5, 1, 3, 0.8, 2)
  res = SOP.boolean(muro, ventana, :subtract)
  assert_result(res, 4.2, 'resta ventana') # 4.5 - 0.3
  # la región de la ventana queda como hueco entre fragmentos coplanarios
  # (equivalente a una cara con agujero, mismo volumen y mismo cierre)
  assert(res[:faces].length >= 10, 'el muro debe fragmentarse alrededor del hueco')
end

run_test('resta: caja rotada 45° interior') do
  a = box_faces(0, 0, 0, 6, 6, 6)
  b = box_faces_rotated(2, 2, 1, 4, 4, 5, Math::PI / 4, 3, 3)
  res = SOP.boolean(a, b, :subtract)
  assert_result(res, 216.0 - 16.0, 'resta rotada')
end

run_test('resta: coplanares misma normal') do
  a = box_faces(0, 0, 0, 1, 1, 1)
  b = box_faces(0, 0, 0, 1, 0.5, 2)
  res = SOP.boolean(a, b, :subtract)
  assert_result(res, 0.5, 'resta coplanar misma normal')
end

# ------------------------------------------------------------------
# Intersecciones
# ------------------------------------------------------------------

run_test('intersección: cajas solapadas') do
  a = box_faces(0, 0, 0, 2, 2, 2)
  b = box_faces(1, 1, 1, 3, 3, 3)
  res = SOP.boolean(a, b, :intersect)
  assert_result(res, 1.0, 'intersección solapada')
end

run_test('intersección: disjuntas -> vacío') do
  a = box_faces(0, 0, 0, 1, 1, 1)
  b = box_faces(5, 5, 5, 6, 6, 6)
  res = SOP.boolean(a, b, :intersect)
  assert(res[:empty], 'la intersección disjunta debe estar vacía')
  assert(res[:faces].empty?)
end

run_test('intersección: caja rotada contenida (= B)') do
  a = box_faces(0, 0, 0, 6, 6, 6)
  b = box_faces_rotated(2, 2, 1, 4, 4, 5, Math::PI / 4, 3, 3)
  res = SOP.boolean(a, b, :intersect)
  assert_result(res, 16.0, 'intersección rotada')
end

run_test('intersección: coplanares misma normal') do
  a = box_faces(0, 0, 0, 1, 1, 1)
  b = box_faces(0, 0, 0, 1, 0.5, 2)
  res = SOP.boolean(a, b, :intersect)
  assert_result(res, 0.5, 'intersección coplanar misma normal')
end

# ------------------------------------------------------------------
# Casos degenerados y validación
# ------------------------------------------------------------------

run_test('error: shell abierto (falta una cara)') do
  a = box_faces(0, 0, 0, 1, 1, 1)
  b = box_faces(2, 2, 2, 3, 3, 3)
  a.pop # quitar la cara superior: shell abierto
  begin
    SOP.boolean(a, b, :union)
    raise 'debía lanzar ArgumentError'
  rescue ArgumentError => e
    assert(e.message.include?('manifold'), "mensaje inesperado: #{e.message}")
  end
end

run_test('error: volumen nulo (una sola cara)') do
  a = [{ outer: [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], holes: [] }]
  b = box_faces(2, 2, 2, 3, 3, 3)
  begin
    SOP.boolean(a, b, :union)
    raise 'debía lanzar ArgumentError'
  rescue ArgumentError => e
    assert(e.message.include?('manifold') || e.message.include?('volumen'),
           "mensaje inesperado: #{e.message}")
  end
end

run_test('error: operación inválida') do
  a = box_faces(0, 0, 0, 1, 1, 1)
  b = box_faces(2, 2, 2, 3, 3, 3)
  begin
    SOP.boolean(a, b, :xor)
    raise 'debía lanzar ArgumentError'
  rescue ArgumentError => e
    assert(e.message.include?('Operación'))
  end
end

run_test('orientación invertida se normaliza sola') do
  a = box_faces(0, 0, 0, 2, 2, 2)
  a.each { |f| f[:outer].reverse! } # winding hacia dentro
  b = box_faces(1, 1, 1, 3, 3, 3)
  res = SOP.boolean(a, b, :union)
  assert_result(res, 15.0, 'unión con orientación invertida')
end

run_test('resta doble: ventana y puerta en el mismo muro') do
  muro = box_faces(0, 0, 0, 6, 0.3, 3)
  ventana = box_faces(3.5, -0.5, 1.4, 4.5, 0.8, 2.4)
  paso1 = SOP.boolean(muro, ventana, :subtract)
  assert_result(paso1, 6 * 0.3 * 3 - 1 * 0.3 * 1, 'resta ventana (paso 1)')
  puerta = box_faces(1, -0.5, 0, 2, 0.8, 2.1)
  paso2 = SOP.boolean(paso1[:faces], puerta, :subtract)
  assert_result(paso2, 6 * 0.3 * 3 - 0.3 * (1.0 + 2.1), 'resta puerta (paso 2)')
end

# ------------------------------------------------------------------
# Resumen
# ------------------------------------------------------------------

puts format("\n%d tests, %d fallos", $tests, $failures.length)
$failures.each { |name, msg| puts "  - #{name}: #{msg}" }
exit($failures.empty? ? 0 : 1)
