# test_panel_v110.rb — Tests del panel de ADMINISTRACIÓN (v1.10.0).
#
# ROADMAP §10: extender el panel de estado hacia conexiones, clientes,
# permisos, logs y trabajos. La sección de administración es de SOLO
# LECTURA y JAMÁS expone secretos: estos tests fijan ese contrato:
#
#   • security_admin_summary arrancado: clientes (con perfil y estado
#     de revocación), sesiones, execute_ruby y cadena de auditoría.
#   • NINGÚN secreto viaja en el payload (el JSON del resumen no
#     contiene claves ni valores de secretos de clients.json).
#   • La cola de auditoría se depura igual que Audit#scrub.
#   • gather nunca lanza: un fallo de seguridad se REPORTA en el
#     resumen, no rompe el panel.
#
# Uso: ruby tests/test_panel_v110.rb   (sale con código 0 si todo pasa)

require 'fileutils'
require 'tmpdir'

this_dir = __dir__
$LOAD_PATH.unshift(File.join(this_dir, 'stubs'))
$LOAD_PATH.unshift(File.join(this_dir, '..', 'plugin'))

MB_OK = 0

# ------------------------------------------------------------------
# Stubs mínimos de la API de SketchUp (mismo contrato que v1.5)
# ------------------------------------------------------------------
module UI
  @messages = []
  class << self
    attr_reader :messages
  end
  def self.messagebox(msg, type = 0); @messages << msg; end
  def self.inputbox(prompts, defaults, title); [defaults[0].to_s]; end
  def self.menu(name); MenuStub.new; end
  def self.start_timer(_interval, _repeat = false, &_block); nil; end
  def self.stop_timer(_id); nil; end

  class HtmlDialog
    STYLE_DIALOG = 0
    class << self
      attr_accessor :last
    end
    attr_reader :html, :callbacks
    def initialize(_opts = {})
      @callbacks = {}
      @closed_cb = nil
      @visible = false
      self.class.last = self
    end
    def set_html(html); @html = html.to_s; end
    def add_action_callback(name, &block); @callbacks[name] = block; end
    def set_on_closed(&block); @closed_cb = block; end
    def show; @visible = true; end
    def hide; @visible = false; end
    def close; @visible = false; @closed_cb&.call; end
    def visible?; @visible; end
    def bring_to_front; end
    def execute_script(_js); nil; end
  end
end

class MenuStub
  def add_submenu(_name); self; end
  def add_item(_name, &_block); self; end
  def add_separator; end
end

class SketchupExtension
  attr_reader :load_path
  def initialize(_name, path); @load_path = path; end
  def description=(_d); end
  def version=(_v); end
  def creator=(_c); end
  def copyright=(_c); end
end

module Sketchup
  def self.register_extension(ext, enable)
    return true unless enable
    require(ext.load_path)
    true
  end
  class Model
    def entities; ents = Object.new; end
  end
  def self.active_model
    $model_stub ||= Object.new
  end
  def self.read_default(section, key); ($defaults ||= {})[[section, key]]; end
  def self.write_default(section, key, value); ($defaults ||= {})[[section, key]] = value; end
  def self.version; '2024.0'; end
  def self.send_action(_id); true; end
end

# ------------------------------------------------------------------
# Aislamiento: la seguridad de ESTA ejecución vive en un tmpdir
# ------------------------------------------------------------------
$sec_dir = Dir.mktmpdir('skmcp-v110-sec')
ENV['SKETCHUP_MCP_SECURITY_DIR'] = $sec_dir
$defaults = { ['sketchup_mcp', 'port'] => 9941 }

require File.join(this_dir, '..', 'plugin', 'sketchup_mcp', 'json_min')

require File.join(this_dir, '..', 'plugin', 'sketchup_mcp.rb')

# ------------------------------------------------------------------
# Mini-framework (mismo estilo que test_panel_v15.rb)
# ------------------------------------------------------------------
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

S = SketchupMCP::Security

puts '== v1.10: panel de administración (solo lectura, sin secretos) =='

run_test('security_admin_summary arrancado expone clientes y auditoría') do
  panel = SketchupMCP::StatusPanel.new
  summary = panel.send(:security_admin_summary)
  assert summary['booted'] == true, 'la seguridad arrancó al cargar el plugin'
  assert summary['auth_mode'].is_a?(String) && !summary['auth_mode'].empty?
  assert summary['sessions'].is_a?(Integer)
  assert summary['audit_ok'] == true, 'la auditoría debe estar activa'
  assert summary['audit_chain_valid'] == true, 'cadena recién creada: válida'
  ids = summary['clients'].map { |c| c['id'] }
  assert ids.include?('default'), "falta el cliente default (hay #{ids})"
  default = summary['clients'].find { |c| c['id'] == 'default' }
  assert default['profile'] == 'admin'
  assert default['revoked'] == false
end

run_test('NINGÚN secreto viaja en el resumen del panel') do
  panel = SketchupMCP::StatusPanel.new
  summary = panel.send(:security_admin_summary)
  payload = SketchupMCP::JsonMin.generate(summary)
  assert !payload.include?('secret'), 'el resumen no debe contener secretos'
  assert !payload.include?('token'), 'el resumen no debe contener tokens'
  assert !payload.include?('mac'), 'el resumen no debe contener MACs'
  # el secreto real del cliente default NUNCA aparece
  real = S.store.find('default')['secret']
  assert !payload.include?(real), 'el secreto del cliente default filtró'
  # y las claves del resumen son solo las administrativas
  client_keys = summary['clients'].first.keys.sort
  assert client_keys == %w[id name profile revoked],
         "claves inesperadas: #{client_keys}"
end

run_test('clientes revocados se ven con su estado') do
  S.store.create!('invitado', 'Invitado temporal', 'observador')
  S.store.revoke!('invitado')
  panel = SketchupMCP::StatusPanel.new
  summary = panel.send(:security_admin_summary)
  invitado = summary['clients'].find { |c| c['id'] == 'invitado' }
  assert !invitado.nil?, 'los revocados se LISTAN (no se ocultan)'
  assert invitado['revoked'] == true
end

run_test('la cola de auditoría llega depurada de campos prohibidos') do
  # Audit#scrub elimina secret/token/... del registro; el resumen del
  # panel aplica el mismo filtro defensivo a la cola.
  S::Audit.record('test.event', client: 'default', secret: 'no-debe-salir',
                                 detail: 'visible')
  panel = SketchupMCP::StatusPanel.new
  summary = panel.send(:security_admin_summary)
  assert summary['audit_tail'].any? { |e| e['event'] == 'test.event' },
         'el evento de prueba debe llegar a la cola'
  event = summary['audit_tail'].find { |e| e['event'] == 'test.event' }
  assert !event['data'].key?('secret'), 'scrub debe quitar los secretos'
  assert event['data']['detail'] == 'visible'
end

run_test('gather siempre incluye la sección admin') do
  panel = SketchupMCP::StatusPanel.new
  payload = panel.send(:gather)
  assert payload.is_a?(Hash) && payload.key?(:admin),
         'gather siempre incluye :admin'
  assert payload.key?(:tcp) && payload.key?(:http) && payload.key?(:model)
end

run_test('un fallo interno de seguridad se REPORTA, no rompe el resumen') do
  original = S.store
  S.instance_variable_set(:@store, nil)
  begin
    panel = SketchupMCP::StatusPanel.new
    summary = panel.send(:security_admin_summary)
    assert summary['booted'] == true
    assert !summary['error'].to_s.empty?,
           'el fallo debe aparecer como error, no como nil'
  ensure
    S.instance_variable_set(:@store, original)
  end
  # restaurado: el resumen vuelve a la normalidad
  panel = SketchupMCP::StatusPanel.new
  assert panel.send(:security_admin_summary)['clients'].is_a?(Array)
end

run_test('el HTML del panel incluye la tarjeta de administración') do
  handler = SketchupMCP::Commands.handler('show_status_panel')
  handler.call({})
  html = UI::HtmlDialog.last.html
  assert html.include?('Administración — seguridad'),
         'falta la tarjeta de seguridad'
  assert html.include?('Administración — auditoría'),
         'falta la tarjeta de auditoría'
  assert html.include?('adm-auth'), 'falta el marcador del modo de autenticación'
  assert html.include?('adm-chain'), 'falta el marcador de la cadena'
  assert html.include?('adm-clients'), 'falta el marcador de clientes'
  handler.call({ 'open' => false })
end

run_test('el JS del panel consume data.admin sin secretos') do
  handler = SketchupMCP::Commands.handler('show_status_panel')
  handler.call({})
  html = UI::HtmlDialog.last.html
  assert html.include?('data.admin'), 'el update debe leer data.admin'
  assert html.include?('audit_tail'), 'debe renderizar la cola de auditoría'
  assert html.include?('revocado'), 'debe marcar clientes revocados'
  handler.call({ 'open' => false })
end

run_test('execute_ruby llega al panel como estado de riesgo visible') do
  panel = SketchupMCP::StatusPanel.new
  summary = panel.send(:security_admin_summary)
  assert [true, false].include?(summary['ruby_execute']),
         'ruby_execute es booleano'
end

# ------------------------------------------------------------------
# Limpieza
# ------------------------------------------------------------------
run_test('limpieza del directorio de seguridad de prueba') do
  FileUtils.remove_entry($sec_dir) if File.directory?($sec_dir)
  assert !File.directory?($sec_dir)
end

# ------------------------------------------------------------------
# Resumen
# ------------------------------------------------------------------
puts format("\n%d tests, %d fallos", $tests, $failures.length)
if $failures.empty?
  puts 'OK: tests del panel de administración v1.10 pasaron.'
else
  $failures.each { |name, msg| puts "  FALLO: #{name} -> #{msg}" }
  exit 1
end
