# test_solid_ops_v14.rb — Tests v1.4 del motor booleano (Ruby puro):
# fusión de caras coplanarias, convención de volumen con agujeros,
# aceleraciones por bounding boxes (equivalencia de resultados) y caras
# curvas de alta densidad.
#
# Uso: ruby tests/test_solid_ops_v14.rb   (sale con código 0 si todo pasa)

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

def box_faces(x0, y0, z0, x1, y1, z1)
  p = ->(x, y, z) { [x.to_f, y.to_f, z.to_f] }
  [
    { outer: [p.(x0, y1, z0), p.(x1, y1, z0), p.(x1, y0, z0), p.(x0, y0, z0)], holes: [] },
    { outer: [p.(x0, y0, z1), p.(x1, y0, z1), p.(x1, y1, z1), p.(x0, y1, z1)], holes: [] },
    { outer: [p.(x0, y0, z0), p.(x1, y0, z0), p.(x1, y0, z1), p.(x0, y0, z1)], holes: [] },
    { outer: [p.(x0, y1, z0), p.(x0, y1, z1), p.(x1, y1, z1), p.(x1, y1, z0)], holes: [] },
    { outer: [p.(x0, y0, z0), p.(x0, y0, z1), p.(x0, y1, z1), p.(x0, y1, z0)], holes: [] },
    { outer: [p.(x1, y0, z0), p.(x1, y1, z0), p.(x1, y1, z1), p.(x1, y0, z1)], holes: [] }
  ]
end

# Prisma vertical de n lados (aproxima un cilindro; winding hacia fuera).
def cylinder_faces(cx, cy, r, z0, z1, n)
  faces = []
  n.times do |i|
    a0 = 2.0 * Math::PI * i / n
    a1 = 2.0 * Math::PI * (i + 1) / n
    p0 = [cx + r * Math.cos(a0), cy + r * Math.sin(a0), z0.to_f]
    p1 = [cx + r * Math.cos(a1), cy + r * Math.sin(a1), z0.to_f]
    p2 = [cx + r * Math.cos(a1), cy + r * Math.sin(a1), z1.to_f]
    p3 = [cx + r * Math.cos(a0), cy + r * Math.sin(a0), z1.to_f]
    faces << { outer: [p0, p1, p2, p3], holes: [] }
  end
  top = []
  bot = []
  n.times do |i|
    a = 2.0 * Math::PI * i / n
    top << [cx + r * Math.cos(a), cy + r * Math.sin(a), z1.to_f]
    bot << [cx + r * Math.cos(a), cy + r * Math.sin(a), z0.to_f]
  end
  faces << { outer: top, holes: [] }
  faces << { outer: bot.reverse, holes: [] }
  faces
end

def assert_result(res, expected_volume, label, tol = 1e-3)
  raise "#{label}: resultado vacío" if res[:empty]
  raise "#{label}: no manifold (avisos: #{res[:warnings].inspect})" unless res[:manifold]
  raise "#{label}: volumen #{res[:volume]} != #{expected_volume}" if (res[:volume] - expected_volume).abs > tol
end

def poly_area(n, r)
  0.5 * n * r * r * Math.sin(2.0 * Math::PI / n)
end

# ------------------------------------------------------------------
# v1.4: fusión de caras coplanarias
# ------------------------------------------------------------------

run_test('fusión: placa atravesada por prisma deja tapa con agujero') do
  placa = box_faces(0, 0, 0, 10, 10, 1)
  prisma = box_faces(3, 3, -5, 7, 7, 5)
  res = SOP.boolean(placa, prisma, :subtract)
  esperado = 10 * 10 * 1 - 4 * 4 * 1
  assert_result(res, esperado, 'resta placa-prisma')
  assert(res[:faces_merged] > 0, "esperaba fusión (faces_merged=#{res[:faces_merged]})")
  con_agujero = res[:faces].count { |f| !f[:holes].empty? }
  assert(con_agujero >= 2, "esperaba >=2 caras con agujero (tapa y base), hay #{con_agujero}")
  # Las caras con agujero tienen exactamente 1 agujero de 4x4.
  holed = res[:faces].find { |f| !f[:holes].empty? }
  assert_close(SOP.send(:area2d, holed[:holes2d].first).abs, 16.0, 1e-6, 'área del agujero')
end

run_test('fusión: desactivable con merge: false') do
  placa = box_faces(0, 0, 0, 10, 10, 1)
  prisma = box_faces(3, 3, -5, 7, 7, 5)
  res = SOP.boolean(placa, prisma, :subtract, merge: false)
  assert_result(res, 10 * 10 * 1 - 4 * 4 * 1, 'resta sin fusión')
  assert(res[:faces_merged] == 0, 'sin fusión no debe reportar caras fusionadas')
  res_m = SOP.boolean(box_faces(0, 0, 0, 10, 10, 1), box_faces(3, 3, -5, 7, 7, 5), :subtract)
  assert(res_m[:faces].length < res[:faces].length,
         'la fusión debe reducir el número de caras')
end

run_test('fusión: conserva el volumen exacto (placa + prisma)') do
  vol_merged = SOP.boolean(box_faces(0, 0, 0, 10, 10, 1),
                           box_faces(3, 3, -5, 7, 7, 5), :subtract)[:volume]
  vol_plain = SOP.boolean(box_faces(0, 0, 0, 10, 10, 1),
                          box_faces(3, 3, -5, 7, 7, 5), :subtract,
                          merge: false)[:volume]
  assert_close(vol_merged, vol_plain, 1e-9, 'la fusión no debe cambiar el volumen')
end

run_test('fusión: merge_coplanar_faces directo sobre caras preparadas') do
  # Dos cuadrados coplanarios que comparten una arista -> UNA cara 2x1.
  faces = [
    { outer: [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]], holes: [] },
    { outer: [[1.0, 0.0, 0.0], [2.0, 0.0, 0.0], [2.0, 1.0, 0.0], [1.0, 1.0, 0.0]], holes: [] }
  ]
  faces.each { |f| SOP.send(:prepare_faces, [f]) }
  # La segunda cara comparte la arista x=1 con la primera (direcciones opuestas).
  merged, removed = SOP.send(:merge_coplanar_faces, faces, 1e-6)
  assert(removed == 1, "esperaba eliminar 1 cara por fusión, eliminó #{removed}")
  assert(merged.length == 1, "esperaba 1 cara fusionada, obtuve #{merged.length}")
  SOP.send(:prepare_faces, merged)
  xs = merged.first[:outer].map { |p| p[0] }
  assert_close(xs.min, 0.0, 1e-9)
  assert_close(xs.max, 2.0, 1e-9)
end

run_test('fusión: caras de pliegue (normales opuestas) no se fusionan') do
  # Caso real del motor: pared de cavidad VOLTEADA (reverse + normal
  # negada, como hace boolean() en las restas) coplanaria con una cara
  # exterior. La arista compartida queda en la MISMA dirección y las
  # normales se oponen: no debe fusionarse.
  f1 = { outer: [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]], holes: [] }
  f2 = { outer: [[1.0, 0.0, 0.0], [2.0, 0.0, 0.0], [2.0, 1.0, 0.0], [1.0, 1.0, 0.0]], holes: [] }
  SOP.send(:prepare_faces, [f1])
  SOP.send(:prepare_faces, [f2])
  # Voltear f2 como el motor (cavidad): winding invertido + normal negada.
  f2[:outer].reverse!
  f2[:normal] = SOP.send(:vneg, f2[:normal])
  assert(SOP.send(:dot, f1[:normal], f2[:normal]) < 0.0, 'precondición: normales opuestas')
  merged, removed = SOP.send(:merge_coplanar_faces, [f1, f2], 1e-6)
  assert(removed == 0, 'un pliegue no debe fusionarse')
  assert(merged.length == 2, 'las dos caras deben conservarse')
end

run_test('shell_volume: convención de agujeros (suma algebraica)') do
  # Caja 2x2x1 con agujero pasante 1x1: las tapas son anillos. El volumen
  # correcto es 2*2*1 - 1*1*1 = 3. Se construye a mano para fijar la
  # convención: agujeros con orientación OPUESTA al contorno exterior.
  zt = 1.0
  top_ring = {
    outer: [[0.0, 0.0, zt], [2.0, 0.0, zt], [2.0, 2.0, zt], [0.0, 2.0, zt]],
    holes: [[[0.5, 0.5, zt], [1.5, 0.5, zt], [1.5, 1.5, zt], [0.5, 1.5, zt]]]
  }
  bot_ring = {
    outer: [[0.0, 2.0, 0.0], [2.0, 2.0, 0.0], [2.0, 0.0, 0.0], [0.0, 0.0, 0.0]],
    holes: [[[0.5, 1.5, 0.0], [1.5, 1.5, 0.0], [1.5, 0.5, 0.0], [0.5, 0.5, 0.0]]]
  }
  faces = [top_ring, bot_ring]
  # 4 paredes exteriores + 4 paredes del agujero (invertidas)
  walls = box_faces(0, 0, 0, 2, 2, 1)[2, 4]
  hole_walls = box_faces(0.5, 0.5, 0, 1.5, 1.5, 1)[2, 4]
  hole_walls.each do |f|
    f[:outer].reverse!
    f[:holes] = []
  end
  faces += walls + hole_walls
  SOP.send(:prepare_faces, faces)
  vol = SOP.send(:shell_volume, faces)
  assert_close(vol, 3.0, 1e-9, "volumen del tubo con agujero (obtuvo #{vol})")
  assert(SOP.send(:shell_closed?, faces, 1e-9), 'el tubo debe ser manifold')
end

# ------------------------------------------------------------------
# v1.4: caras curvas de alta densidad (con aceleración por bboxes)
# ------------------------------------------------------------------

run_test('cilindro denso (48 lados) atraviesa placa: volumen exacto') do
  placa = box_faces(0, 0, 0, 20, 20, 2)
  cil = cylinder_faces(10, 10, 4, -3, 5, 48)
  res = SOP.boolean(placa, cil, :subtract)
  area = poly_area(48, 4)
  assert_result(res, 20 * 20 * 2 - area * 2, 'resta cilindro 48', 1e-2)
  assert(res[:faces_merged] > 100, "esperaba mucha fusión (#{res[:faces_merged]})")
  con_agujero = res[:faces].count { |f| !f[:holes].empty? }
  assert(con_agujero == 2, "tapa y base con agujero (hay #{con_agujero})")
end

run_test('cilindro denso (96 lados): equivalencia con/sin fusión') do
  placa = box_faces(0, 0, 0, 30, 30, 2)
  cil = cylinder_faces(15, 15, 6, -3, 5, 96)
  res_m = SOP.boolean(placa, cil, :subtract)
  res_p = SOP.boolean(box_faces(0, 0, 0, 30, 30, 2),
                      cylinder_faces(15, 15, 6, -3, 5, 96), :subtract,
                      merge: false)
  assert(res_m[:manifold] && res_p[:manifold], 'ambos deben ser manifold')
  assert_close(res_m[:volume], res_p[:volume], 1e-6,
               'la fusión no cambia el volumen (96 lados)')
  assert(res_m[:faces].length < res_p[:faces].length / 10,
         "la fusión debe dejar << caras (#{res_m[:faces].length} vs #{res_p[:faces].length})")
end

run_test('unión de dos cilindros densos cruzados (90°)') do
  a = cylinder_faces(0, 0, 3, -5, 5, 32)
  b = cylinder_faces(0, 0, 3, -5, 5, 32)
  # b rotado 90° alrededor de X: eje horizontal en Y
  b = b.map do |f|
    { outer: f[:outer].map { |p| [p[0], p[2], -p[1]] }, holes: [] }
  end
  res = SOP.boolean(a, b, :union)
  # Volumen de dos cilindros ortogonales de radio 3 y largo 10 que se
  # cruzan en el centro (intersección aprox. un cubo-ish de 6x6x6):
  # comprobamos rango razonable en lugar de analítico exacto.
  assert(res[:manifold], "debe ser manifold (avisos: #{res[:warnings].inspect})")
  v_single = Math::PI * 9 * 10
  assert(res[:volume] > v_single * 1.2 && res[:volume] < v_single * 2.0,
         "volumen de unión inesperado: #{res[:volume]}")
end

run_test('bbox_hit_ray: descarta cajas fuera del semirrayo') do
  bbox = [[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]
  assert(SOP.send(:bbox_hit_ray?, bbox, [2.0, 0.5, 0.5], [-1.0, 0.0, 0.0], 1e-6),
         'el rayo hacia -X desde x=2 debe tocar la caja')
  refute = SOP.send(:bbox_hit_ray?, bbox, [2.0, 0.5, 0.5], [1.0, 0.0, 0.0], 1e-6)
  assert(!refute, 'el rayo hacia +X desde x=2 se aleja y no debe tocarla')
end

# ------------------------------------------------------------------
# Resumen
# ------------------------------------------------------------------

puts format("\n%d tests, %d fallos", $tests, $failures.length)
$failures.each { |name, msg| puts "  - #{name}: #{msg}" }
exit($failures.empty? ? 0 : 1)
