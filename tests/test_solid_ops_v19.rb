# test_solid_ops_v19.rb — Corpus de regresión del MOTOR HÍBRIDO booleano
# (v1.9.0, ROADMAP §9.2).
#
# Ejercita la selección de motor de boolean_union/subtract/intersect
# (engine=auto|native|csg) sobre el plugin REAL cargado contra el mock
# de SketchUp en modo librería, con la matriz de capacidades VIVA:
#
#   Parte A (instalación SIN booleanas nativas, como Make/versión
#   sin API): auto cae al CSG propio, la matriz reporta nativo no
#   disponible, engine=native falla con error claro e intactos los
#   operandos, y la intersección vacía no borra nada.
#
#   Parte B (booleanas nativas habilitadas en el mock, como SU Pro
#   8.0+): auto usa el nativo con las MISMAS invariantes, native
#   explícito funciona, native con instancias se niega con motivo, y
#   los tres modos de fallo del nativo (nil / excepción / resultado
#   degenerado) hacen fallback al CSG con engine=auto sin ocultar
#   nada (warnings + engine_note) y error accionable con
#   engine=native.
#
# Diferencias documentadas del mock (tests/sketchup_mock.rb): el
# nativo simulado delega el cálculo en el CSG del propio plugin; lo que
# este corpus certifica es la FIABILIDAD DEL CAMINO (selección,
# invariantes comunes, borrado de operandos y fallback), no la
# geometría del motor de Trimble.
#
# Uso: ruby tests/test_solid_ops_v19.rb   (sale con código 0 si todo pasa)

require 'tmpdir'

this_dir = __dir__
ENV['SKETCHUP_MOCK_NO_SERVER'] = '1'
ENV['SKETCHUP_MCP_SECURITY_DIR'] = Dir.mktmpdir('skmcp-solidops-v19')
ARGV.replace(['9397']) # puerto del plugin (evita colisiones con e2e)

require File.expand_path('sketchup_mock', this_dir)

$tests = 0
$failures = []

def run_test(name)
  $tests += 1
  yield
  puts format('  ok   %s', name)
rescue StandardError => e
  $failures << [name, "#{e.class}: #{e.message}"]
  puts format('  FAIL %s -> %s', name, "#{e.class}: #{e.message}")
end

def assert(cond, msg = 'aserción fallida')
  raise msg unless cond
end

def assert_close(a, b, tol = 1e-6, msg = nil)
  raise msg || "esperaba #{b} (±#{tol}), obtuvo #{a}" if (a - b).abs > tol
end

C = SketchupMCP::Commands
SOP = SketchupMCP::SolidOps

def call_cmd(name, args = {})
  handler = C.handler(name)
  raise "comando no registrado: #{name}" if handler.nil?
  handler.call(args)
end

def reset_model!
  $mock_model = MockModel.new
  $mock_native_fail_mode = nil if defined?($mock_native_fail_mode)
end

# Sólido caja (cáscara explícita de 6 quads orientados hacia fuera) en
# un grupo del modelo, con volumen analítico (x1-x0)*(y1-y0)*(z1-z0).
def solid_box!(x0, y0, z0, x1, y1, z1, name = 'Caja')
  model = Sketchup.active_model
  g = model.entities.add_group
  g.name = name
  p = ->(x, y, z) { Geom::Point3d.new(x, y, z) }
  quads = [
    [[x0, y1, z0], [x1, y1, z0], [x1, y0, z0], [x0, y0, z0]],
    [[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]],
    [[x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]],
    [[x1, y1, z0], [x0, y1, z0], [x0, y1, z1], [x1, y1, z1]],
    [[x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0]],
    [[x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]]
  ]
  quads.each { |q| g.entities.add_face(q.map { |pt| p.call(pt[0], pt[1], pt[2]) }) }
  g
end

def present?(entity)
  Sketchup.active_model.entities.to_a.any? { |e| e.equal?(entity) }
end

# Corpus geométrico: A=[0..4]³ (64 in³), B=[2..6]³ (64 in³), solape
# [2..4]³ (8 in³) → unión 120, resta A−B 56, intersección 8.
A_VOL = 64.0
B_VOL = 64.0
UNION_VOL = 120.0
SUBTRACT_VOL = 56.0
INTERSECT_VOL = 8.0

puts '== v1.9: Parte A — instalación SIN booleanas nativas =='

run_test('1. engine=auto sin API nativa: resultado del CSG propio, invariantes y operandos gestionados') do
  reset_model!
  a = solid_box!(0, 0, 0, 4, 4, 4, 'A')
  b = solid_box!(2, 2, 2, 6, 6, 6, 'B')
  res = call_cmd('boolean_union', { 'entity_a' => a, 'entity_b' => b })
  assert res[:engine_used] == 'csg', "esperaba csg, obtuvo #{res[:engine_used]}"
  assert res[:manifold] == true, 'el resultado debe ser manifold'
  assert_close res[:volume], UNION_VOL, 1e-6, "volumen de unión #{res[:volume]} != #{UNION_VOL}"
  assert res[:validated] == true, 'la validación estricta debe pasar'
  assert !present?(a) && !present?(b), 'los operandos se borran tras validar'
  assert res[:originals_erased] == true
end

run_test('2. matriz de capacidades viva: nativo no disponible, CSG informado, política híbrida') do
  reset_model!
  st = call_cmd('get_boolean_engine_status', {})
  assert st[:native][:available] == false, 'sin shim el nativo no está disponible'
  st[:native][:methods].each do |op, available|
    assert available == false, "el método #{op} debe reportarse como ausente"
  end
  assert !st[:csg][:invariants].empty?, 'las invariantes del CSG deben informarse'
  assert st[:policy] =~ /híbrido/, 'la política del motor debe documentar el modo híbrido'
  assert st[:corpus][:regression] == 'tests/test_solid_ops_v19.rb'
end

run_test('3. engine=native en instalación sin nativo: error claro y operandos INTACTOS') do
  reset_model!
  a = solid_box!(0, 0, 0, 4, 4, 4, 'A')
  b = solid_box!(2, 2, 2, 6, 6, 6, 'B')
  begin
    call_cmd('boolean_union', { 'entity_a' => a, 'entity_b' => b, 'engine' => 'native' })
    raise 'engine=native debía fallar sin nativo disponible'
  rescue ArgumentError => e
    assert e.message =~ /no expone las booleanas nativas/, "mensaje poco claro: #{e.message}"
  end
  assert present?(a) && present?(b), 'los operandos no se han tocado'
end

run_test('4. intersección de sólidos disjuntos (CSG directo): empty=true y nada borrado') do
  reset_model!
  a = solid_box!(0, 0, 0, 4, 4, 4, 'A')
  b = solid_box!(20, 20, 20, 24, 24, 24, 'B')
  res = call_cmd('boolean_intersect', { 'entity_a' => a, 'entity_b' => b })
  assert res[:empty] == true, 'la intersección disjunta es vacía'
  assert res[:engine_used] == 'csg'
  assert present?(a) && present?(b), 'los originales quedan intactos'
  assert res[:originals_preserved] == true
end

puts "\n== v1.9: Parte B — booleanas nativas habilitadas (mock ≈ SU Pro 8.0+) =="

# Habilitar el shim del mock equivale a una instalación con API nativa.
MockGroup.enable_native_booleans!

run_test('5. engine=auto con nativo disponible: usa el NATIVO con las mismas invariantes') do
  reset_model!
  a = solid_box!(0, 0, 0, 4, 4, 4, 'A')
  b = solid_box!(2, 2, 2, 6, 6, 6, 'B')
  res = call_cmd('boolean_union', { 'entity_a' => a, 'entity_b' => b })
  assert res[:engine_used] == 'native', "esperaba native, obtuvo #{res[:engine_used]}"
  assert res[:manifold] == true, 'el resultado nativo pasa la validación común'
  assert_close res[:volume], UNION_VOL, 1e-6, "volumen nativo #{res[:volume]} != #{UNION_VOL}"
  assert res[:validated] == true
  assert !present?(a) && !present?(b), 'los operandos se borran solo tras validar'
end

run_test('6. engine=native explícito: resta verificada con volumen analítico') do
  reset_model!
  a = solid_box!(0, 0, 0, 4, 4, 4, 'A')
  b = solid_box!(2, 2, 2, 6, 6, 6, 'B')
  res = call_cmd('boolean_subtract',
                 { 'entity_a' => a, 'entity_b' => b, 'engine' => 'native' })
  assert res[:engine_used] == 'native'
  assert res[:manifold] == true
  assert_close res[:volume], SUBTRACT_VOL, 1e-6, "A−B debe mediar #{SUBTRACT_VOL}"
  assert res[:originals_preserved] == false, 'native con keep_originals por defecto borra'
end

run_test('7. engine=native con INSTANCIA de componente: se niega con motivo, operandos intactos') do
  reset_model!
  a = solid_box!(0, 0, 0, 4, 4, 4, 'A')
  defn = Sketchup.active_model.add_definition('Comp B')
  inst = Sketchup.active_model.entities.add_instance(defn, Geom::Transformation.new)
  begin
    call_cmd('boolean_union', { 'entity_a' => a, 'entity_b' => inst, 'engine' => 'native' })
    raise 'native con instancia debía rechazarse'
  rescue ArgumentError => e
    assert e.message =~ /GRUPOS/, "debe explicar la limitación de operandos: #{e.message}"
  end
  assert present?(a) && present?(inst), 'nada se toca al rechazar'
end

run_test('8. fallback nativo→nil (engine=auto): CSG calcula y el aviso no se oculta') do
  reset_model!
  $mock_native_fail_mode = 'nil'
  a = solid_box!(0, 0, 0, 4, 4, 4, 'A')
  b = solid_box!(2, 2, 2, 6, 6, 6, 'B')
  res = call_cmd('boolean_union', { 'entity_a' => a, 'entity_b' => b })
  assert res[:engine_used] == 'csg', 'el fallback debe ejecutarse con el CSG'
  assert_close res[:volume], UNION_VOL, 1e-6
  assert res[:engine_note] =~ /fallback/, 'engine_note reporta el fallback'
  assert res[:warnings].any? { |w| w =~ /motor nativo falló/ },
         'el aviso del fallo nativo debe llegar al cliente'
  assert !present?(a) && !present?(b), 'el resultado válido sí gestiona los operandos'
end

run_test('9. fallback nativo→excepción (engine=auto): intersección correcta vía CSG') do
  reset_model!
  $mock_native_fail_mode = 'raise'
  a = solid_box!(0, 0, 0, 4, 4, 4, 'A')
  b = solid_box!(2, 2, 2, 6, 6, 6, 'B')
  res = call_cmd('boolean_intersect', { 'entity_a' => a, 'entity_b' => b })
  assert res[:engine_used] == 'csg'
  assert_close res[:volume], INTERSECT_VOL, 1e-6, "la intersección debe ser #{INTERSECT_VOL}"
  assert res[:warnings].any? { |w| w =~ /motor nativo falló/ }
end

run_test('10. nativo degenerado con engine=native: invariantes comunes lo rechazan') do
  reset_model!
  $mock_native_fail_mode = 'degenerate'
  a = solid_box!(0, 0, 0, 4, 4, 4, 'A')
  b = solid_box!(2, 2, 2, 6, 6, 6, 'B')
  begin
    call_cmd('boolean_subtract', { 'entity_a' => a, 'entity_b' => b, 'engine' => 'native' })
    raise 'el resultado nativo degenerado debía rechazarse'
  rescue ArgumentError => e
    assert e.message =~ /boolean_subtract/, "error con contexto: #{e.message}"
    assert e.message =~ /manifold|volumen/, "debe citar la invariante incumplida: #{e.message}"
  end
  assert present?(a) && present?(b), 'los operandos NO se han tocado'
  stray = Sketchup.active_model.entities.to_a.count { |e| e.is_a?(Sketchup::Group) }
  assert stray == 2, "el resultado nativo degenerado se descarta (grupos: #{stray})"
end

run_test('11. nativo degenerado con engine=auto: fallback a CSG con resta exacta') do
  reset_model!
  $mock_native_fail_mode = 'degenerate'
  a = solid_box!(0, 0, 0, 4, 4, 4, 'A')
  b = solid_box!(2, 2, 2, 6, 6, 6, 'B')
  res = call_cmd('boolean_subtract', { 'entity_a' => a, 'entity_b' => b })
  assert res[:engine_used] == 'csg', 'auto debe descartar el nativo y repetir con CSG'
  assert_close res[:volume], SUBTRACT_VOL, 1e-6
  assert res[:manifold] == true
  assert res[:engine_note] =~ /fallback/
end

run_test('12. matriz viva con nativo + intersección vacía por ambos caminos sin borrados') do
  reset_model!
  $mock_native_fail_mode = nil
  st = call_cmd('get_boolean_engine_status', {})
  assert st[:native][:available] == true, 'con el shim el nativo se reporta disponible'
  st[:native][:methods].each do |op, available|
    assert available == true, "el método #{op} debe reportarse presente (SU 8.0+)"
  end
  # disjuntos: el nativo devuelve nil → fallback → CSG también vacío
  a = solid_box!(0, 0, 0, 4, 4, 4, 'A')
  b = solid_box!(20, 20, 20, 24, 24, 24, 'B')
  res = call_cmd('boolean_intersect', { 'entity_a' => a, 'entity_b' => b })
  assert res[:empty] == true, 'intersección disjunta: vacía en cualquier motor'
  assert present?(a) && present?(b), 'la intersección vacía nunca borra operandos'
  assert res[:originals_preserved] == true
end

# ------------------------------------------------------------------
# Resumen
# ------------------------------------------------------------------

puts format("\n%d tests, %d fallos", $tests, $failures.length)
$failures.each { |name, msg| puts "  - #{name}: #{msg}" }
exit($failures.empty? ? 0 : 1)
