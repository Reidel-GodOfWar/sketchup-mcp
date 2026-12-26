# test_measurements.rb — Tests del motor de mediciones v1.7 (Ruby puro).
#
# Carga el plugin REAL contra el mock de SketchUp en modo librería
# (SKETCHUP_MOCK_NO_SERVER=1: sin servidor de escucha) y ejercita el
# corpus geométrico de referencia del ROADMAP §11.5 con valores
# analíticos exactos: cubo 1x1x1 m (1 m3 / 6 m2), pavimento 5x4 m
# (20 m2), muro sólido 5x3x0,15 m (2,25 m3), muro con abertura (área
# neta), componente escalado, 10 instancias, grupos anidados,
# sólido no manifold (volumen NO certificado), cara con agujero,
# entidades ocultas con filtro, materiales opuestos y geometría
# duplicada.
#
# Uso: ruby tests/test_measurements.rb   (sale con código 0 si todo pasa)

require 'tmpdir'

this_dir = __dir__
ENV['SKETCHUP_MOCK_NO_SERVER'] = '1'
ENV['SKETCHUP_MCP_SECURITY_DIR'] = Dir.mktmpdir('skmcp-measurements')
ARGV.replace(['9391']) # puerto del plugin (evita colisiones con e2e)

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
  raise msg || "esperaba #{b}, obtuvo #{a}" if (a - b).abs > tol
end

M = SketchupMCP::Measurements
C = SketchupMCP::Commands

# ------------------------------------------------------------------
# Helpers de geometría (todo en PULGADAS, la unidad interna)
# ------------------------------------------------------------------

# metros → pulgadas
def m_to_in(v)
  v / 0.0254
end

def reset_model!
  $mock_model = MockModel.new
end

def ents
  $mock_model.entities
end

# Cara cuadrilátera con los cuatro puntos dados.
def quad(p1, p2, p3, p4, container = nil)
  (container || ents).add_face([p1, p2, p3, p4])
end

# Cara rectangular en el plano XY (viento CCW visto desde +Z).
def rect(x0, y0, x1, y1, z = 0.0, container = nil)
  quad(Geom::Point3d.new(x0, y0, z), Geom::Point3d.new(x1, y0, z),
       Geom::Point3d.new(x1, y1, z), Geom::Point3d.new(x0, y1, z), container)
end

# Cubo sólido de lado s en el origen con las 6 caras orientadas hacia
# fuera (viento consistente → cáscara cerrada).
def add_cube(s, container = nil)
  c000 = Geom::Point3d.new(0, 0, 0)
  c100 = Geom::Point3d.new(s, 0, 0)
  c110 = Geom::Point3d.new(s, s, 0)
  c010 = Geom::Point3d.new(0, s, 0)
  c001 = Geom::Point3d.new(0, 0, s)
  c101 = Geom::Point3d.new(s, 0, s)
  c111 = Geom::Point3d.new(s, s, s)
  c011 = Geom::Point3d.new(0, s, s)
  target = container || ents
  quad(c000, c010, c110, c100, target) # fondo (-z)
  quad(c001, c101, c111, c011, target) # tapa (+z)
  quad(c000, c100, c101, c001, target) # y=0 (-y)
  quad(c110, c010, c011, c111, target) # y=s (+y)
  quad(c000, c001, c011, c010, target) # x=0 (-x)
  quad(c100, c110, c111, c101, target) # x=s (+x)
  target
end

def call_cmd(name, args = {})
  handler = C.handler(name)
  raise "comando no registrado: #{name}" if handler.nil?
  handler.call(args)
end

def find_metric(record, metric)
  (record[:metrics] || record['metrics']).find { |m| m[:metric] == metric.to_s }
end

puts '== v1.7: Unidades (§7.3) =='

run_test 'familia de unidades desde una base (m → m2/m3)' do
  assert M::Units.base!('m') == 'm'
  assert M::Units.base!('m2') == 'm'
  assert M::Units.base!('ft3') == 'ft'
  assert M::Units.base!(nil) == 'in'
  assert M::Units.area_unit('m') == 'm2'
  assert M::Units.volume_unit('cm') == 'cm3'
end

run_test 'unidades inválidas se rechazan con mensaje accionable' do
  begin
    M::Units.base!('legua')
    raise 'debió lanzar ArgumentError'
  rescue ArgumentError => e
    assert e.message.include?('mm'), 'el mensaje lista las unidades válidas'
  end
end

run_test 'conversión pulgadas → m/mm/ft con redondeo documentado' do
  # 1 m en pulgadas → exactamente 1.0 m (4 decimales de presentación)
  assert_close M::Units.convert(m_to_in(1), 'm'), 1.0, 1e-9
  assert_close M::Units.convert(m_to_in(1), 'mm'), 1000.0, 1e-6
  assert_close M::Units.convert(12.0, 'ft'), 1.0, 1e-9
  assert_close M::Units.convert(m_to_in(1) * m_to_in(1), 'm2'), 1.0, 1e-9
  # Volumen: 1 m³ → 1e9 mm³
  assert_close M::Units.convert(m_to_in(1)**3, 'mm3'), 1_000_000_000.0, 1e-3
  # No redondear antes de acumular: la conversión usa el valor completo
  raw = m_to_in(0.1) + m_to_in(0.2)
  assert_close M::Units.convert(raw, 'm'), 0.3, 5e-5
end

puts '== v1.7: Geometría pura (Newell, ear-clip, divergencia) =='

run_test 'área de Newell: cuadrado 1 m² y triángulo' do
  s = m_to_in(1.0)
  ring = [[0, 0, 0], [s, 0, 0], [s, s, 0], [0, s, 0]]
  assert_close M::Geo.face_area([ring]), s * s, 1e-9
  tri = [[0, 0, 0], [s, 0, 0], [s / 2.0, s / 2.0, 0]]
  assert_close M::Geo.face_area([tri]), s * s / 4.0, 1e-9
end

run_test 'cara con agujero: área neta = bruta − agujero' do
  s = m_to_in(1.0)
  outer = [[0, 0, 0], [s, 0, 0], [s, s, 0], [0, s, 0]]
  hole = [[s * 0.25, s * 0.25, 0], [s * 0.75, s * 0.25, 0],
          [s * 0.75, s * 0.75, 0], [s * 0.25, s * 0.75, 0]]
  net = M::Geo.face_area([outer, hole])
  assert_close net, s * s * 0.75, 1e-9
  assert_close M::Geo.gross_area([outer, hole]), s * s, 1e-9
end

run_test 'perímetro por suma de segmentos del anillo' do
  s = m_to_in(1.0)
  ring = [[0, 0, 0], [s, 0, 0], [s, s, 0], [0, s, 0]]
  assert_close M::Geo.ring_perimeter(ring), 4 * s, 1e-9
end

run_test 'ear-clipping: anillo cóncavo (L 3x3 − 1x1) se triangula entero' do
  # Muesca de 1x1 en la esquina superior derecha: área 8.
  ring = [[0, 0, 0], [3, 0, 0], [3, 2, 0], [2, 2, 0], [2, 3, 0], [0, 3, 0]]
  tris = M::Geo.triangulate(ring)
  assert tris.length == 4, "esperaba 4 triángulos, obtuve #{tris.length}"
  # La suma de áreas de los triángulos = área del anillo (8)
  total = tris.sum do |i, j, k|
    p1 = ring[i]; p2 = ring[j]; p3 = ring[k]
    v = M::Geo.ring_area_vector([p1, p2, p3])
    Math.sqrt(v[0]**2 + v[1]**2 + v[2]**2)
  end
  assert_close total, 8.0, 1e-9
  assert !M::Geo.convex?(ring), 'el anillo en L es cóncavo'
  assert M::Geo.convex?(ring[0, 4] + [ring[0]]), 'un cuadrado es convexo'
end

run_test 'volumen por divergencia: cubo 1 m³ exacto (6 quads)' do
  s = m_to_in(1.0)
  faces = []
  add_cube(s)
  ents.to_a.each do |e|
    faces << M::Api.face_rings_global(e, nil) if e.is_a?(Sketchup::Face)
  end
  assert faces.length == 6, "esperaba 6 caras, obtuve #{faces.length}"
  result = M::Geo.shell_volume(faces)
  assert result[:closed], 'la cáscara del cubo debe estar cerrada'
  assert_close result[:volume], s**3, 1e-9
end

run_test 'cáscara abierta (5 de 6 caras): NO certifica volumen' do
  s = m_to_in(1.0)
  c000 = Geom::Point3d.new(0, 0, 0)
  c100 = Geom::Point3d.new(s, 0, 0)
  c110 = Geom::Point3d.new(s, s, 0)
  c010 = Geom::Point3d.new(0, s, 0)
  c001 = Geom::Point3d.new(0, 0, s)
  c101 = Geom::Point3d.new(s, 0, s)
  c111 = Geom::Point3d.new(s, s, s)
  c011 = Geom::Point3d.new(0, s, s)
  faces = []
  [[c000, c010, c110, c100], [c001, c101, c111, c011], [c000, c100, c101, c001],
   [c110, c010, c011, c111], [c000, c001, c011, c010]].each do |pts|
    faces << [pts.map { |p| [p.x, p.y, p.z] }]
  end
  result = M::Geo.shell_volume(faces)
  assert !result[:closed], 'la cáscara abierta no puede certificarse'
  assert result[:volume].nil?, 'no se emite volumen sin cáscara cerrada'
end

puts '== v1.7: Corpus §11.5 con los comandos reales =='

# ------------------------------------------------------------------
# Corpus: cubo 1 m³ y pavimento 20 m²
# ------------------------------------------------------------------
reset_model!

run_test 'measure_entity: cubo de grupo 1x1x1 m → 1 m³ y bbox 1 m' do
  g = ents.add_group
  add_cube(m_to_in(1.0), g.entities)
  res = call_cmd('measure_entity', { 'entity_id' => g.entityID, 'unit' => 'm' })
  vol = find_metric(res, :volume)
  assert vol, 'el cubo debe tener métrica de volumen'
  assert_close vol[:value], 1.0, 1e-4, "volumen: #{vol[:value]}"
  assert vol[:unit] == 'm3'
  assert vol[:method] == 'divergence_closed_shell'
  assert vol[:status] == 'measured' && vol[:confidence] == 'verified'
  assert_close find_metric(res, :bbox_width)[:value], 1.0, 1e-4
  assert res[:entity][:persistent_id].to_s.start_with?('pid-'),
         'persistent_id presente'
  assert res[:closed_shell] == true
end

run_test 'measure_entity: pavimento 5x4 m → área 20 m²' do
  face = rect(0, 0, m_to_in(5), m_to_in(4))
  res = call_cmd('measure_entity', { 'entity_id' => face.entityID, 'unit' => 'm' })
  net = find_metric(res, :area_net)
  assert_close net[:value], 20.0, 1e-4, "área: #{net[:value]}"
  assert net[:unit] == 'm2'
  assert_close find_metric(res, :perimeter)[:value], 18.0, 1e-4
end

run_test 'measure_selection: totales aditivos de la selección' do
  $mock_model.selection.list.clear
  ents.to_a.each { |e| $mock_model.selection.add(e) } # grupo cubo + pavimento
  res = call_cmd('measure_selection', { 'unit' => 'm' })
  assert res[:count] == 2
  total_net = res[:totals].find { |t| t[:metric] == 'area_net' }
  assert total_net, 'área total presente'
  assert_close total_net[:value], 20.0, 1e-3 # el cubo va como grupo: volumen
  total_vol = res[:totals].find { |t| t[:metric] == 'volume' }
  assert_close total_vol[:value], 1.0, 1e-3
  assert total_net[:status] == 'derived' && total_net[:method] == 'aggregate_sum'
end

run_test 'get_model_measurements: totales, bbox y elevaciones del modelo' do
  res = call_cmd('get_model_measurements', { 'unit' => 'm' })
  assert_close res[:totals][:face_area_net], 26.0, 1e-3
  assert_close res[:dimensions][:width], 5.0, 1e-3
  assert_close res[:dimensions][:depth], 4.0, 1e-3
  assert_close res[:dimensions][:height], 1.0, 1e-3
  assert_close res[:elevations][:min_z], 0.0, 1e-3
  assert_close res[:elevations][:max_z], 1.0, 1e-3
  assert_close res[:totals][:volume_certified], 1.0, 1e-3
  assert res[:provenance][:unit] == 'm'
  assert res[:provenance][:area_unit] == 'm2'
end

# ------------------------------------------------------------------
# Corpus: muro sólido 2,25 m³ y muro con abertura (área neta)
# ------------------------------------------------------------------
reset_model!

run_test 'muro sólido 5x3x0,15 m → volumen 2,25 m³ (grupo cerrado)' do
  # Cubo escalado: base 5 x 0,15 m y altura 3 m
  g = ents.add_group
  s = m_to_in(1.0)
  c000 = Geom::Point3d.new(0, 0, 0)
  c100 = Geom::Point3d.new(m_to_in(5), 0, 0)
  c110 = Geom::Point3d.new(m_to_in(5), m_to_in(0.15), 0)
  c010 = Geom::Point3d.new(0, m_to_in(0.15), 0)
  c001 = Geom::Point3d.new(0, 0, m_to_in(3))
  c101 = Geom::Point3d.new(m_to_in(5), 0, m_to_in(3))
  c111 = Geom::Point3d.new(m_to_in(5), m_to_in(0.15), m_to_in(3))
  c011 = Geom::Point3d.new(0, m_to_in(0.15), m_to_in(3))
  [quad(c000, c010, c110, c100, g.entities),
   quad(c001, c101, c111, c011, g.entities),
   quad(c000, c100, c101, c001, g.entities),
   quad(c110, c010, c011, c111, g.entities),
   quad(c000, c001, c011, c010, g.entities),
   quad(c100, c110, c111, c101, g.entities)]
  res = call_cmd('measure_entity', { 'entity_id' => g.entityID, 'unit' => 'm' })
  vol = find_metric(res, :volume)
  assert_close vol[:value], 2.25, 1e-3, "volumen muro: #{vol[:value]}"
end

run_test 'muro con abertura: área neta = bruta − abertura' do
  # Cara 5x3 con hueco 1x2 → 15 − 2 = 13 m²
  face = rect(0, 0, m_to_in(5), m_to_in(3))
  hole = [Geom::Point3d.new(m_to_in(2), m_to_in(0.5), 0),
          Geom::Point3d.new(m_to_in(2), m_to_in(2.5), 0),
          Geom::Point3d.new(m_to_in(3), m_to_in(2.5), 0),
          Geom::Point3d.new(m_to_in(3), m_to_in(0.5), 0)]
  face.add_hole(hole)
  res = call_cmd('measure_entity', { 'entity_id' => face.entityID, 'unit' => 'm' })
  net = find_metric(res, :area_net)
  gross = find_metric(res, :area_gross)
  assert_close net[:value], 13.0, 1e-3, "área neta: #{net[:value]}"
  assert_close gross[:value], 15.0, 1e-3
  assert net[:warnings].include?('face_with_holes')
end

# ------------------------------------------------------------------
# Corpus: instancias repetidas y escalado en coordenadas globales
# ------------------------------------------------------------------
reset_model!

run_test 'componente escalado x2: volumen x8 y bbox x2 en globales' do
  model = $mock_model
  defn = model.add_definition('Cubo')
  add_cube(m_to_in(1.0), defn.entities)
  t = Geom::Transformation.scaling(Geom::Point3d.new(0, 0, 0), 2.0)
  inst = ents.add_instance(defn, t)
  res = call_cmd('measure_entity', { 'entity_id' => inst.entityID, 'unit' => 'm' })
  vol = find_metric(res, :volume)
  assert_close vol[:value], 8.0, 1e-3, "volumen escalado: #{vol[:value]}"
  assert_close find_metric(res, :bbox_width)[:value], 2.0, 1e-3
end

run_test '10 instancias de un componente → contadas y totalizadas' do
  model = $mock_model
  defn = model.definitions_list.find { |d| d.name == 'Cubo' }
  10.times do |i|
    t = Geom::Transformation.translation(
      Geom::Vector3d.new(m_to_in(5) * (i + 1), 0, 0))
    ents.add_instance(defn, t)
  end
  res = call_cmd('get_model_measurements', { 'unit' => 'm' })
  row = res[:by_definition].find { |r| r[:definition] == 'Cubo' }
  assert row, 'la definición aparece en el desglose'
  assert row[:instances] == 11, "11 instancias (1 escalada + 10), hay #{row[:instances]}"
  assert_close row[:volume_definition].to_f, 1.0, 1e-3
  assert_close row[:volume_total], 18.0, 1e-2 # 10 + 8 escalado
  assert row[:certified_volumes] == 11
end

run_test 'grupo anidado: transformación compuesta a coordenadas globales' do
  outer = ents.add_group
  inner = outer.entities.add_group
  add_cube(m_to_in(1.0), inner.entities)
  inner.transformation = Geom::Transformation.translation(
    Geom::Vector3d.new(m_to_in(10), 0, 0))
  outer.transformation = Geom::Transformation.translation(
    Geom::Vector3d.new(0, m_to_in(20), 0))
  res = call_cmd('measure_entity', { 'entity_id' => outer.entityID, 'unit' => 'm' })
  # bbox del subárbol global: x ∈ [10, 11], y ∈ [20, 21]
  assert_close find_metric(res, :bbox_width)[:value], 1.0, 1e-3
  res2 = call_cmd('measure_geometry',
                  { 'parent' => { 'type' => 'group', 'id' => outer.entityID },
                    'unit' => 'm', 'type' => 'group' })
  inner_record = res2[:records].first
  assert inner_record, 'registro del grupo anidado'
  assert inner_record[:entity][:instance_path].length == 1,
         'la ruta de instancias lleva al contenedor del anidado'
  assert_close find_metric(inner_record, :volume)[:value], 1.0, 1e-3,
               'volumen del interior pese al doble desplazamiento'
end

# ------------------------------------------------------------------
# Corpus: no manifold, ocultas, materiales opuestos, duplicadas
# ------------------------------------------------------------------
reset_model!

run_test 'sólido no manifold: sin volumen certificado y con aviso' do
  g = ents.add_group
  s = m_to_in(1.0)
  c000 = Geom::Point3d.new(0, 0, 0)
  c100 = Geom::Point3d.new(s, 0, 0)
  c110 = Geom::Point3d.new(s, s, 0)
  c010 = Geom::Point3d.new(0, s, 0)
  c001 = Geom::Point3d.new(0, 0, s)
  c101 = Geom::Point3d.new(s, 0, s)
  c111 = Geom::Point3d.new(s, s, s)
  c011 = Geom::Point3d.new(0, s, s)
  # 5 caras de 6: cáscara abierta
  quad(c000, c010, c110, c100, g.entities)
  quad(c001, c101, c111, c011, g.entities)
  quad(c000, c100, c101, c001, g.entities)
  quad(c110, c010, c011, c111, g.entities)
  quad(c000, c001, c011, c010, g.entities)
  res = call_cmd('measure_entity', { 'entity_id' => g.entityID, 'unit' => 'm' })
  assert find_metric(res, :volume).nil?,
         'no se emite volumen para la cáscara abierta'
  assert res[:closed_shell] == false
  assert res[:warnings].include?('not_manifold')
  val = call_cmd('validate_measurements', { 'unit' => 'm' })
  nm = val[:issues].find { |i| i[:code] == :not_manifold }
  assert nm, 'validate_reporta not_manifold'
  assert nm[:severity] == :warning
end

run_test 'entidades ocultas: filtro explícito include_hidden' do
  visible = rect(0, 0, m_to_in(2), m_to_in(2))
  hidden_face = rect(m_to_in(10), 0, m_to_in(11), m_to_in(1))
  hidden_face.visible = false
  # El modelo conserva las 5 caras del grupo no manifold (5 m²)
  res_default = call_cmd('get_model_measurements', { 'unit' => 'm' })
  assert_close res_default[:totals][:face_area_net], 9.0, 1e-3
  res_hidden = call_cmd('get_model_measurements',
                        { 'unit' => 'm', 'include_hidden' => true })
  assert_close res_hidden[:totals][:face_area_net], 10.0, 1e-3
end

run_test 'materiales opuestos: área separada por cara frontal/trasera' do
  face = rect(0, 0, m_to_in(3), m_to_in(3))
  face.material = 'Ladrillo'
  face.back_material = 'Yeso'
  res = call_cmd('get_model_measurements', { 'unit' => 'm' })
  fm = res[:by_material].find { |r| r[:side_material] == 'front:Ladrillo' }
  bm = res[:by_material].find { |r| r[:side_material] == 'back:Yeso' }
  assert fm && bm, 'materiales frontal y trasero presentes'
  assert_close fm[:area], 9.0, 1e-3
  assert_close bm[:area], 9.0, 1e-3
end

run_test 'geometría duplicada: advertencia sin deduplicación silenciosa' do
  a = rect(m_to_in(50), m_to_in(50), m_to_in(51), m_to_in(51))
  b = rect(m_to_in(50), m_to_in(50), m_to_in(51), m_to_in(51))
  res = call_cmd('get_model_measurements', { 'unit' => 'm' })
  assert res[:duplicate_geometry_sets] >= 1,
         'detecta el conjunto duplicado'
  assert res[:warnings].any? { |w| w.to_s.start_with?('duplicate_geometry') }
  val = call_cmd('validate_measurements', { 'unit' => 'm' })
  dup = val[:issues].find { |i| i[:code] == :duplicate_geometry }
  assert dup, 'validate_reporta duplicate_geometry'
end

puts '== v1.7: Clasificación y metadatos (§7.4) =='

reset_model!

run_test 'classify_entity escribe el diccionario con procedencia' do
  g = ents.add_group
  add_cube(m_to_in(1.0), g.entities)
  res = call_cmd('classify_entity',
                 { 'entity_id' => g.entityID, 'classification' => 'wall',
                   'discipline' => 'arquitectura', 'level' => 'PB',
                   'zone' => 'A', 'system' => 'mamposteria' })
  assert res[:updated] == 1
  assert res[:entities].first[:entity][:id] == g.entityID
  assert res[:rule_id] == 'manual'
  meta = call_cmd('get_entity_metadata', { 'entity_id' => g.entityID })
  assert meta[:classification] == 'wall'
  assert meta[:metadata]['discipline'] == 'arquitectura'
  assert meta[:metadata]['level'] == 'PB'
  assert meta[:metadata]['zone'] == 'A'
  assert meta[:metadata]['system'] == 'mamposteria'
  assert meta[:metadata]['include'] == true
  assert meta[:metadata]['review_state'] == 'confirmed'
  assert meta[:metadata]['source'] == 'manual'
  assert !meta[:metadata]['classified_at'].to_s.empty?
end

run_test 'classify_entity: clasificación fuera de catálogo se rechaza' do
  g = ents.add_group
  begin
    call_cmd('classify_entity', { 'entity_id' => g.entityID,
                                  'classification' => 'ovni' })
    raise 'debió lanzar ArgumentError'
  rescue ArgumentError => e
    assert e.message.include?('wall'), 'el mensaje lista el catálogo'
  end
end

run_test 'set_entity_metadata: claves permitidas sí, desconocidas no' do
  face = rect(0, 0, m_to_in(1), m_to_in(1))
  res = call_cmd('set_entity_metadata',
                 { 'entity_id' => face.entityID,
                   'metadata' => { 'zone' => 'B', 'color_favorito' => 'azul' } })
  assert res[:applied] == ['zone']
  assert res[:rejected].length == 1
  assert res[:rejected].first[:key] == 'color_favorito'
  assert res[:rejected].first[:reason].include?('no permitida')
end

run_test 'find_unclassified: sugerencia por nombre, nunca autoaplicada' do
  g = ents.add_group
  g.name = 'Muro norte'
  res = call_cmd('find_unclassified_entities', {})
  item = res[:entities].find { |e| e[:name] == 'Muro norte' }
  assert item, 'el grupo sin clasificar aparece'
  assert item[:suggestion][:classification] == 'wall'
  assert item[:suggestion][:rule_id] == 'name_heuristic_v1'
  # La sugerencia NO escribió nada
  meta = call_cmd('get_entity_metadata', { 'entity_id' => g.entityID })
  assert meta[:classification].nil?, 'la sugerencia no se aplica sola'
  # Tras confirmar con la procedencia de la regla, queda registrada
  call_cmd('classify_entity', { 'entity_id' => g.entityID,
                                'classification' => 'wall',
                                'source' => 'rule:name_heuristic_v1' })
  meta2 = call_cmd('get_entity_metadata', { 'entity_id' => g.entityID })
  assert meta2[:metadata]['source'] == 'rule:name_heuristic_v1'
end

run_test 'entidades con include=false se excluyen de los agregados' do
  face = rect(m_to_in(100), 0, m_to_in(101), m_to_in(1)) # 1 m²
  face.set_attribute('skmcp_measure', 'include', false)
  res = call_cmd('get_model_measurements', { 'unit' => 'm' })
  assert res[:excluded_by_flag] == 1
  assert res[:warnings].any? { |w| w.to_s.include?('include_false') }
end

puts '== v1.7: measure_geometry (extracción detallada §7.1) =='

reset_model!

run_test 'medición detallada con filtros, paginación y vértices' do
  5.times { |i| rect(0, m_to_in(i), m_to_in(1), m_to_in(i + 0.5)) }
  res = call_cmd('measure_geometry', { 'unit' => 'm', 'type' => 'face' })
  assert res[:total] == 5
  page1 = call_cmd('measure_geometry',
                   { 'unit' => 'm', 'type' => 'face', 'limit' => 2 })
  assert page1[:records].length == 2
  assert page1[:truncated] == true
  page2 = call_cmd('measure_geometry',
                   { 'unit' => 'm', 'type' => 'face', 'limit' => 2,
                     'after' => page1[:next_cursor] })
  assert page2[:records].length == 2
  assert page2[:records].first[:entity][:id] != page1[:records].first[:entity][:id]
  with_verts = call_cmd('measure_geometry',
                        { 'unit' => 'm', 'type' => 'face',
                          'include_vertices' => true })
  assert with_verts[:records].first[:vertices].is_a?(Array)
  assert with_verts[:records].first[:vertices].first.length == 4
end

run_test 'filter por clasificación y por capa' do
  f1 = rect(0, 0, m_to_in(1), m_to_in(1))
  f2 = rect(m_to_in(10), 0, m_to_in(11), m_to_in(1))
  call_cmd('classify_entity', { 'entity_id' => f1.entityID,
                                'classification' => 'floor' })
  by_cls = call_cmd('measure_geometry',
                   { 'unit' => 'm', 'classification' => 'floor' })
  assert by_cls[:total] == 1
  none_cls = call_cmd('measure_geometry',
                      { 'unit' => 'm', 'classification' => 'none' })
  assert none_cls[:total] >= 1
  # Capa propia para filtrar sin depender de geometría previa
  new_layer = $mock_model.layers.add('CapaFiltro')
  f2.layer = new_layer
  by_layer = call_cmd('measure_geometry',
                      { 'unit' => 'm', 'layer' => 'CapaFiltro' })
  assert by_layer[:total] == 1, "esperaba 1 en CapaFiltro, hay #{by_layer[:total]}"
end

run_test 'validate_measurements: resumen y conteos coherentes' do
  res = call_cmd('validate_measurements', { 'unit' => 'm' })
  assert res.key?(:passed) && res.key?(:stats) && res.key?(:issues)
  assert res[:stats][:faces_checked] >= 2
  assert res[:issues].is_a?(Array)
end

# ------------------------------------------------------------------
# v1.10.1 (issue #4): el mock debe seguir modelando la API real
# ------------------------------------------------------------------
run_test 'mock fiel a la API real: ComponentInstance SIN #entities' do
  defn = $mock_model.add_definition('GuardApiReal')
  inst = ents.add_instance(defn, Geom::Transformation.new)
  # La API real verificada (issue #4, SketchUp 2024): las instancias NO
  # responden a #entities; sus hijos viven en definition.entities. Si
  # alguien vuelve a añadir #entities al mock, los tests dejarían de
  # detectar código que la API real rompe (el walk de v1.10.0 llegó a
  # producción precisamente por ese #entities fingido).
  assert !inst.respond_to?(:entities), 'el mock volvió a fingir #entities'
  assert inst.definition.respond_to?(:entities), 'definition.entities debe existir'
end

run_test 'get_model_measurements recorre el interior de una instancia (issue #4)' do
  # Regresión directa del error reportado: NoMethodError undefined method
  # 'entities' para ComponentInstance en walk (v1.10.0). Se coloca una
  # instancia nueva y su interior debe medirse (1 m³) sin excepción.
  defn = $mock_model.add_definition('GuardWalk')
  add_cube(m_to_in(1.0), defn.entities)
  ents.add_instance(defn, Geom::Transformation.new)
  res = call_cmd('get_model_measurements', { 'unit' => 'm' })
  row = res[:by_definition].find { |r| r[:definition] == 'GuardWalk' }
  assert row, 'la instancia nueva aparece en el desglose'
  assert row[:instances] == 1, "1 instancia, hay #{row[:instances]}"
  assert_close row[:volume_definition].to_f, 1.0, 1e-3
end

# ------------------------------------------------------------------
puts
if $failures.empty?
  puts "OK: #{$tests} tests de mediciones v1.7 pasaron."
else
  puts "FAIL: #{$failures.length} de #{$tests} tests fallaron:"
  $failures.each { |name, msg| puts "  - #{name}: #{msg}" }
  exit 1
end
