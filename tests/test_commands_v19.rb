# test_commands_v19.rb — Contratos de los comandos v1.9.0 (Ruby puro):
# herramientas arquitectónicas (§9.1) y auditoría/reparación (§9.3).
#
# Carga el plugin REAL contra el mock en modo librería y verifica:
#   • cada pieza arquitectónica nace en su grupo, clasificada v1.7 y
#     con volumen CERTIFICADO analítico (cáscaras explícitas, no
#     pushpull del mock),
#   • metadatos heredados por herramientas y patrones, exclusiones de
#     medición (datum/contenedores organizativos),
#   • límites y validaciones de contrato (direcciones, lados del
#     polígono, peldaños, copias, habitaciones, aberturas),
#   • auditorías de SOLO LECTURA (model_modified=false SIEMPRE),
#     síntesis validate_model, plan de reparación idéntico entre
#     preview y repair sin autorizar, y reparación autorizada
#     efectiva y deshacible.
#
# Uso: ruby tests/test_commands_v19.rb   (sale con código 0 si todo pasa)

require 'tmpdir'

this_dir = __dir__
ENV['SKETCHUP_MOCK_NO_SERVER'] = '1'
ENV['SKETCHUP_MCP_SECURITY_DIR'] = Dir.mktmpdir('skmcp-commands-v19')
ARGV.replace(['9398'])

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

def assert_raises_argument_error(pattern)
  yield
  raise 'esperaba un ArgumentError'
rescue ArgumentError => e
  raise "mensaje inesperado: #{e.message}" unless e.message =~ pattern
end

C = SketchupMCP::Commands

def call_cmd(name, args = {})
  handler = C.handler(name)
  raise "comando no registrado: #{name}" if handler.nil?
  handler.call(args)
end

def reset_model!
  $mock_model = MockModel.new
end

def m_to_in(v)
  v / 0.0254
end

# metros cúbicos → pulgadas cúbicas (para comparar volúmenes del plugin)
def m3_to_in3(v)
  v / (0.0254**3)
end

puts '== v1.9 §9.1: Herramientas arquitectónicas =='

run_test('create_wall: muro 5×3×0,15 m con 2,25 m³ certificados y clasificación wall') do
  reset_model!
  res = call_cmd('create_wall', {
    'origin' => [0, 0, 0], 'length' => m_to_in(5), 'height' => m_to_in(3),
    'thickness' => m_to_in(0.15), 'level' => 'PB', 'zone' => 'Ala norte'
  })
  assert res[:classification] == 'wall'
  assert res[:manifold] == true, 'el muro debe ser un sólido cerrado'
  assert_close res[:volume], m3_to_in3(2.25), 1e-6, "volumen #{res[:volume]}"
  assert res[:name] == 'Muro', 'nombre por defecto del grupo'
  md = res[:metadata]
  assert md['classification'] == 'wall'
  assert md['level'] == 'PB'
  assert md['zone'] == 'Ala norte'
  assert md['source'] == 'tool:create_wall', "procedencia: #{md['source']}"
  assert md['review_state'] == 'confirmed'
  assert md['include'] == true
  bmin, bmax = res[:bounds][:min], res[:bounds][:max]
  assert_close bmax[0] - bmin[0], m_to_in(5), 1e-9
  assert_close bmax[1] - bmin[1], m_to_in(0.15), 1e-9
  assert_close bmax[2] - bmin[2], m_to_in(3), 1e-9
end

run_test('create_wall en dirección y: la huella se orienta en Y') do
  reset_model!
  res = call_cmd('create_wall', {
    'origin' => [0, 0, 0], 'length' => m_to_in(5), 'height' => m_to_in(3),
    'thickness' => m_to_in(0.15), 'direction' => 'y'
  })
  bmin, bmax = res[:bounds][:min], res[:bounds][:max]
  assert_close bmax[0] - bmin[0], m_to_in(0.15), 1e-9, 'X lleva el grosor'
  assert_close bmax[1] - bmin[1], m_to_in(5), 1e-9, 'Y lleva la longitud'
end

run_test('create_floor y create_slab: misma geometría, clasificaciones distintas (pavimento vs estructura)') do
  reset_model!
  floor = call_cmd('create_floor', {
    'origin' => [0, 0, 0], 'width' => m_to_in(5), 'depth' => m_to_in(4),
    'thickness' => m_to_in(0.1)
  })
  slab = call_cmd('create_slab', {
    'origin' => [0, 0, 0], 'width' => m_to_in(5), 'depth' => m_to_in(4),
    'thickness' => m_to_in(0.1)
  })
  assert floor[:classification] == 'floor'
  assert slab[:classification] == 'slab'
  assert_close floor[:volume], slab[:volume], 1e-9
  assert floor[:manifold] && slab[:manifold]
end

run_test('create_beam: viga según dirección con dimensiones del prisma') do
  reset_model!
  res = call_cmd('create_beam', {
    'origin' => [0, 0, 0], 'length' => m_to_in(6), 'width' => m_to_in(0.2),
    'height' => m_to_in(0.4), 'direction' => 'y'
  })
  assert res[:classification] == 'beam'
  bmin, bmax = res[:bounds][:min], res[:bounds][:max]
  assert_close bmax[1] - bmin[1], m_to_in(6), 1e-9
  assert_close bmax[0] - bmin[0], m_to_in(0.2), 1e-9
  assert_close bmax[2] - bmin[2], m_to_in(0.4), 1e-9
  assert_close res[:volume], m3_to_in3(6 * 0.2 * 0.4), 1e-6
end

run_test('create_column circular: prisma de N lados con volumen analítico') do
  reset_model!
  r = m_to_in(0.15)
  h = m_to_in(2.7)
  sides = 24
  res = call_cmd('create_column', {
    'origin' => [0, 0, 0], 'width' => m_to_in(0.3), 'depth' => m_to_in(0.3),
    'height' => h, 'shape' => 'circular', 'radius' => r, 'segments' => sides
  })
  assert res[:classification] == 'column'
  assert res[:manifold] == true
  expected = 0.5 * sides * r * r * Math.sin(2.0 * Math::PI / sides) * h
  assert_close res[:volume], expected, 1e-6, "prisma regular de #{sides} lados"
end

run_test('create_roof flat con alero: huella ampliada y volumen con canto') do
  reset_model!
  res = call_cmd('create_roof', {
    'origin' => [0, 0, 0], 'width' => m_to_in(5), 'depth' => m_to_in(4),
    'roof_type' => 'flat', 'thickness' => m_to_in(0.12), 'overhang' => m_to_in(0.5),
    'height' => m_to_in(3)
  })
  assert res[:classification] == 'roof'
  assert res[:manifold] == true
  assert_close res[:volume], m3_to_in3((5 + 1.0) * (4 + 1.0) * 0.12), 1e-6
  assert res[:warnings].any? { |w| w =~ /ignora 'height'/ }, 'avisa de height ignorado'
end

run_test('create_roof gable: prisma a dos aguas con volumen (w+2a)(d+2a)·rise/2') do
  reset_model!
  res = call_cmd('create_roof', {
    'origin' => [0, 0, 0], 'width' => m_to_in(6), 'depth' => m_to_in(4),
    'roof_type' => 'gable', 'height' => m_to_in(1.5), 'overhang' => m_to_in(0.5)
  })
  assert res[:manifold] == true
  assert_close res[:volume], m3_to_in3((6 + 1.0) * (4 + 1.0) * 1.5 / 2.0), 1e-6
  assert res[:warnings].any? { |w| w =~ /caballete paralelo al eje/ }
end

run_test('create_staircase: macizo escalonado con expected_volume = run·w·riser·Σi') do
  reset_model!
  steps = 12
  run_m = 0.28
  width_m = 1.1
  rise_total = 2.7
  res = call_cmd('create_staircase', {
    'origin' => [0, 0, 0], 'width' => m_to_in(width_m),
    'total_rise' => m_to_in(rise_total), 'steps' => steps,
    'step_run' => m_to_in(run_m), 'direction' => 'x'
  })
  assert res[:classification] == 'staircase'
  assert res[:manifold] == true
  riser = rise_total / steps
  expected = run_m * width_m * riser * steps * (steps + 1) / 2.0
  assert_close res[:volume], m3_to_in3(expected), 1e-6, 'volumen del macizo'
  assert_close res[:expected_volume], res[:volume], 1e-6, 'certificado == medido'
  assert_close res[:riser], m_to_in(riser), 1e-9
end

run_test('create_room: 4 muros sin duplicar esquinas + suelo opcional, cada pieza verificada') do
  reset_model!
  w_m = 4.0; d_m = 5.0; h_m = 2.7; t_m = 0.15; ft_m = 0.1
  res = call_cmd('create_room', {
    'origin' => [0, 0, 0], 'width' => m_to_in(w_m), 'depth' => m_to_in(d_m),
    'height' => m_to_in(h_m), 'wall_thickness' => m_to_in(t_m),
    'floor_thickness' => m_to_in(ft_m)
  })
  assert res[:classification] == 'room'
  assert res[:manifold] == true, 'todas las piezas manifold'
  assert res[:walls].length == 4
  assert res[:floor], 'suelo opcional creado'
  assert res[:pieces].length == 5
  # volumen sin duplicar esquinas: 2·(w·t·h) + 2·(t·(d−2t)·h) + w·d·ft
  expected = 2 * (w_m * t_m * h_m) + 2 * (t_m * (d_m - 2 * t_m) * h_m) + w_m * d_m * ft_m
  assert_close res[:volume], m3_to_in3(expected), 1e-6, 'esquinas acuadas una sola vez'
  # el contenedor es organizativo: excluido de mediciones
  md = res[:metadata]
  assert md['include'] == false, 'la habitación (contenedor) no se mide'
  assert md['system'] == nil || md['system'] != 'level'
end

run_test('create_grid: retícula datum excluida de mediciones con líneas y etiquetas') do
  reset_model!
  res = call_cmd('create_grid', {
    'origin' => [0, 0, 0], 'cols' => 5, 'rows' => 4,
    'col_spacing' => m_to_in(6), 'row_spacing' => m_to_in(6)
  })
  assert res[:lines] == 6 + 5, 'cols+1 vertical + rows+1 horizontal'
  assert res[:labels] == 6 + 5, 'numeración y letras A..'
  md = res[:metadata]
  assert md['classification'] == 'other'
  assert md['include'] == false, 'un datum no suma a los cómputos'
  assert_close res[:extent][:x], m_to_in(30), 1e-9
end

run_test('create_building_level: capa con elevación, contenedor con system=level') do
  reset_model!
  res = call_cmd('create_building_level', {
    'elevation' => m_to_in(3.0), 'height' => m_to_in(2.7), 'name' => 'N1'
  })
  assert res[:layer][:name] == 'N1 (+3.00 m)', "capa: #{res[:layer][:name]}"
  assert_close res[:elevation_m], 3.0, 1e-9
  assert res[:warnings].any? { |w| w =~ /level=/ }, 'indica cómo etiquetar las piezas'
  md = res[:metadata]
  assert md['include'] == false, 'el contenedor de nivel es organizativo'
  # repetir la misma capa → error claro
  assert_raises_argument_error(/ya existe la capa/) do
    call_cmd('create_building_level', {
      'elevation' => m_to_in(3.0), 'name' => 'N1'
    })
  end
end

run_test('create_array_pattern: hereda la clasificación en cada copia (lineal y grid)') do
  reset_model!
  wall = call_cmd('create_wall', {
    'origin' => [0, 0, 0], 'length' => m_to_in(2), 'height' => m_to_in(1),
    'thickness' => m_to_in(0.1), 'level' => 'PB'
  })
  lin = call_cmd('create_array_pattern', {
    'entity_id' => wall[:entity], 'pattern' => 'linear', 'count' => 3,
    'col_spacing' => m_to_in(0.5)
  })
  assert lin[:count] == 3
  assert lin[:classification] == 'wall', 'hereda la clasificación del original'
  grid = call_cmd('create_array_pattern', {
    'entity_id' => wall[:entity], 'pattern' => 'grid', 'cols' => 2, 'rows' => 2,
    'col_spacing' => m_to_in(0.5), 'row_spacing' => m_to_in(0.5)
  })
  assert grid[:count] == 4
end

run_test('create_opening: ventana con resta verificada y marcador clasificado') do
  reset_model!
  wall = call_cmd('create_wall', {
    'origin' => [0, 0, 0], 'length' => m_to_in(5), 'height' => m_to_in(3),
    'thickness' => m_to_in(0.15), 'level' => 'PB'
  })
  res = call_cmd('create_opening', {
    'entity_id' => wall[:entity], 'opening_type' => 'window',
    'width' => m_to_in(1.2), 'height' => m_to_in(1.5), 'sill' => m_to_in(1.0),
    'centered' => true
  })
  assert res[:verified] == true, 'volumen antes−después == width·height·grosor'
  assert_close res[:expected_removed], m3_to_in3(1.2 * 1.5 * 0.15), 1e-6
  assert_close res[:volume_before] - res[:volume_after], res[:expected_removed], 1e-6
  assert res[:opening_type] == 'window'
  assert res[:opening], 'marcador del hueco presente'
  assert res[:classification] == 'wall', 'el muro sigue clasificado'
  # el marcador hereda el nivel del muro y queda excluido de volúmenes
  marker = C.find_entity_by_any(res[:opening])
  md = SketchupMCP::Measurements::Classification.metadata(marker)
  assert md['classification'] == 'window'
  assert md['level'] == 'PB', 'el marcador hereda el nivel del muro'
  assert md['include'] == false, 'una cara plana no aporta volumen'
  assert md['source'] == 'tool:create_opening'
end

run_test('validaciones arquitectónicas: dirección, lados, peldaños, copias, aberturas') do
  reset_model!
  assert_raises_argument_error(/Dirección inválida/) do
    call_cmd('create_wall', { 'origin' => [0, 0, 0], 'length' => 10,
                              'height' => 10, 'thickness' => 1, 'direction' => 'z' })
  end
  assert_raises_argument_error(/'length' debe ser un número > 0/) do
    call_cmd('create_wall', { 'origin' => [0, 0, 0], 'length' => -1,
                              'height' => 10, 'thickness' => 1 })
  end
  assert_raises_argument_error(/segments debe ser un entero entre 3 y 96/) do
    call_cmd('create_column', { 'origin' => [0, 0, 0], 'width' => 1, 'depth' => 1,
                                'height' => 1, 'shape' => 'circular',
                                'radius' => 1, 'segments' => 2 })
  end
  assert_raises_argument_error(/steps debe estar entre 2 y 50/) do
    call_cmd('create_staircase', { 'origin' => [0, 0, 0], 'width' => 1,
                                   'total_rise' => 10, 'steps' => 1, 'step_run' => 1 })
  end
  assert_raises_argument_error(/cols y rows deben estar entre 1 y 50/) do
    call_cmd('create_grid', { 'origin' => [0, 0, 0], 'cols' => 99, 'rows' => 1,
                              'col_spacing' => 10, 'row_spacing' => 10 })
  end
  wall = call_cmd('create_wall', { 'origin' => [0, 0, 0], 'length' => 100,
                                   'height' => 100, 'thickness' => 1 })
  assert_raises_argument_error(/el máximo es 200/) do
    call_cmd('create_array_pattern', { 'entity_id' => wall[:entity],
                                       'pattern' => 'linear', 'count' => 201,
                                       'col_spacing' => 1 })
  end
  assert_raises_argument_error(/habitación debe ser mayor que el doble de wall_thickness/) do
    call_cmd('create_room', { 'origin' => [0, 0, 0], 'width' => 1, 'depth' => 1,
                              'height' => 1, 'wall_thickness' => 5 })
  end
  assert_raises_argument_error(/puerta arranca en el suelo/) do
    call_cmd('create_opening', { 'entity_id' => wall[:entity],
                                 'opening_type' => 'door', 'width' => 10,
                                 'height' => 20, 'sill' => 5 })
  end
  assert_raises_argument_error(/se sale del muro/) do
    call_cmd('create_opening', { 'entity_id' => wall[:entity],
                                 'opening_type' => 'door', 'width' => 500,
                                 'height' => 20, 'offset' => 10 })
  end
  assert_raises_argument_error(/falta la posición de la abertura/) do
    call_cmd('create_opening', { 'entity_id' => wall[:entity],
                                 'opening_type' => 'door', 'width' => 10,
                                 'height' => 20 })
  end
end

puts "\n== v1.9 §9.3: Auditoría y reparación =="

run_test('validate_solids: muro certificado es sólido; auditoría de solo lectura') do
  reset_model!
  call_cmd('create_wall', { 'origin' => [0, 0, 0], 'length' => 100,
                            'height' => 100, 'thickness' => 10 })
  res = call_cmd('validate_solids', {})
  assert res[:solids] >= 1, 'el muro certificado es manifold con volumen'
  assert res[:non_solids] == 0
  assert res[:model_modified] == false, 'las auditorías no tocan el modelo'
end

run_test('find_open_edges: grupo con fuga de cáscara reportado por contexto') do
  reset_model!
  g = Sketchup.active_model.entities.add_group
  g.name = 'Fuga'
  g.entities.add_face([Geom::Point3d.new(0, 0, 0), Geom::Point3d.new(1, 0, 0),
                       Geom::Point3d.new(0, 1, 0)])
  res = call_cmd('find_open_edges', {})
  assert res[:open_edges_total] > 0, 'la cara suelta tiene borde libre'
  ctx = res[:sections].find { |s| s[:entity] && s[:entity][:name] == 'Fuga' }
  assert ctx, 'el contexto apunta al grupo con fuga'
  assert res[:model_modified] == false
end

run_test('find_duplicate_geometry: muros gemelos detectados sin juicio') do
  reset_model!
  args = { 'origin' => [0, 0, 0], 'length' => 100, 'height' => 100, 'thickness' => 10 }
  call_cmd('create_wall', args)
  call_cmd('create_wall', args)
  res = call_cmd('find_duplicate_geometry', {})
  assert res[:duplicate_groups] >= 1
  assert res[:note] =~ /NO implica error/, 'no acusa: pide confirmación'
  assert res[:model_modified] == false
end

run_test('find_unused_components: definición huérfana listada') do
  reset_model!
  Sketchup.active_model.add_definition('Huerfana')
  res = call_cmd('find_unused_components', {})
  assert res[:unused_count] == 1
  assert res[:unused].first[:definition] == 'Huerfana'
  assert res[:model_modified] == false
end

run_test('find_unassigned_materials: material sin aplicar listado') do
  reset_model!
  Sketchup.active_model.materials.add('Verde sin usar')
  res = call_cmd('find_unassigned_materials', {})
  assert res[:unassigned_count] == 1
  assert res[:unassigned].first[:material] == 'Verde sin usar'
  assert res[:model_modified] == false
end

run_test('inspect_model_structure y analyze_model_complexity: lectura con recuentos') do
  reset_model!
  call_cmd('create_wall', { 'origin' => [0, 0, 0], 'length' => 100,
                            'height' => 100, 'thickness' => 10 })
  st = call_cmd('inspect_model_structure', {})
  assert st[:top_level] == 1
  assert st[:by_type]['group'] >= 1
  assert st[:model_modified] == false
  cx = call_cmd('analyze_model_complexity', {})
  assert cx[:groups] >= 1
  assert cx[:faces] >= 6, 'el muro aporta 6 caras'
  assert cx[:model_modified] == false
end

run_test('validate_model: síntesis con issues (unclassified + unused definition)') do
  reset_model!
  call_cmd('create_wall', { 'origin' => [0, 0, 0], 'length' => 100,
                            'height' => 100, 'thickness' => 10 })
  Sketchup.active_model.add_definition('Huerfana 2')
  g = Sketchup.active_model.entities.add_group
  g.name = 'Muro sin clasificar' # heurística de nombre sugerirá 'wall'
  res = call_cmd('validate_model', {})
  assert res[:model_modified] == false
  codes = res[:issues].map { |i| i[:code] }
  assert codes.include?('unused_component_definition')
  assert codes.include?('unclassified_entity'), 'el grupo sin clasificación es un aviso'
  unclass = res[:issues].find { |i| i[:code] == 'unclassified_entity' }
  assert unclass[:detail] =~ /wall/, 'la heurística de nombre sugiere wall'
  assert res[:summary][:containers] >= 2
end

run_test('preview_operation == repair_model sin autorizar: mismo plan, modelo intacto') do
  reset_model!
  Sketchup.active_model.add_definition('Huerfana 3')
  preview = call_cmd('preview_operation',
                     { 'operation' => 'purge_unused_definitions' })
  unauthorized = call_cmd('repair_model',
                          { 'operations' => ['purge_unused_definitions'] })
  assert unauthorized[:authorized] == false
  assert unauthorized[:model_modified] == false
  plan = unauthorized[:plans].first
  assert plan[:affected_count] == preview[:affected_count]
  assert plan[:steps].length == preview[:steps].length
  assert plan[:reversible] == true
  assert plan[:authorization_required] == true
  assert preview[:model_modified] == false
  names = Sketchup.active_model.definitions.to_a.map(&:name)
  assert names.include?('Huerfana 3'), 'sin authorize NO se purga nada'
end

run_test('repair_model autorizado: purga la definición huérfana y queda auditado/deshacible') do
  reset_model!
  Sketchup.active_model.add_definition('Huerfana 4')
  res = call_cmd('repair_model', {
    'operations' => ['purge_unused_definitions'], 'authorize' => true
  })
  assert res[:authorized] == true
  op = res[:operations].first
  assert op[:removed] == 1, "debe purgar exactamente la huérfana (obtuvo #{op[:removed]})"
  names = Sketchup.active_model.definitions.to_a.map(&:name)
  assert !names.include?('Huerfana 4'), 'la definición huérfana desaparece'
  assert res[:undo_hint] =~ /Ctrl\+Z/, 'la reparación es deshacible en una sola vez'
end

run_test('repair_model delete_entities: borra lo planificado y solo eso') do
  reset_model!
  args = { 'origin' => [0, 0, 0], 'length' => 100, 'height' => 100, 'thickness' => 10 }
  a = call_cmd('create_wall', args)
  b = call_cmd('create_wall', args)
  before = Sketchup.active_model.entities.to_a.length
  res = call_cmd('repair_model', {
    'operations' => ['delete_entities'],
    'entity_ids' => [b[:entity]], 'authorize' => true
  })
  op = res[:operations].first
  assert op[:deleted] == 1
  assert op[:missing] == 0
  assert Sketchup.active_model.entities.to_a.length == before - 1
  ids = Sketchup.active_model.entities.to_a.map(&:entityID)
  assert ids.include?(a[:entity][:id]), 'el muro conservado sigue'
end

run_test('repair_model apply_classification_suggestions: clasifica como proposed') do
  reset_model!
  g = Sketchup.active_model.entities.add_group
  g.name = 'Muro sugerido'
  preview = call_cmd('preview_operation',
                     { 'operation' => 'apply_classification_suggestions' })
  assert preview[:steps].length == 1
  assert preview[:steps].first[:classification] == 'wall'
  assert preview[:steps].first[:review_state_to_apply] == 'proposed'
  res = call_cmd('repair_model', {
    'operations' => ['apply_classification_suggestions'], 'authorize' => true
  })
  op = res[:operations].first
  assert op[:applied] == 1
  assert op[:note] =~ /PROPOSED/, 'la sugerencia nunca se confirma sola'
  md = SketchupMCP::Measurements::Classification.metadata(g)
  assert md['classification'] == 'wall'
  assert md['review_state'] == 'proposed'
end

run_test('repair_model y preview: operaciones inválidas rechazadas de raíz') do
  reset_model!
  assert_raises_argument_error(/operación inválida/) do
    call_cmd('preview_operation', { 'operation' => 'borra_todo' })
  end
  assert_raises_argument_error(/delete_entities requiere 'entity_ids'/) do
    call_cmd('repair_model', { 'operations' => ['delete_entities'] })
  end
end

# ------------------------------------------------------------------
# Resumen
# ------------------------------------------------------------------

puts format("\n%d tests, %d fallos", $tests, $failures.length)
$failures.each { |name, msg| puts "  - #{name}: #{msg}" }
exit($failures.empty? ? 0 : 1)
