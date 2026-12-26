# test_panel_v15.rb — Tests unitarios en Ruby de las novedades v1.5:
# EventLog (log del panel), cancelación cooperativa del Server, comando
# show_status_panel (con stub de HtmlDialog), construcción del servidor
# HTTP con TLS y generación del certificado autofirmado.
#
# Carga el plugin REAL por su punto de entrada (como sketchup_mock.rb)
# pero sin arrancar el poller de despacho (start_timer → nil): solo se
# prueban las piezas unitarias.
#
# Uso: ruby tests/test_panel_v15.rb   (sale con código 0 si todo pasa)

require 'fileutils'
require 'tmpdir'

this_dir = __dir__
$LOAD_PATH.unshift(File.join(this_dir, 'stubs'))
$LOAD_PATH.unshift(File.join(this_dir, '..', 'plugin'))

MB_OK = 0

# ------------------------------------------------------------------
# Stubs mínimos de la API de SketchUp
# ------------------------------------------------------------------
module UI
  @messages = []
  class << self
    attr_reader :messages
    # v1.10.1 (issue #4): último callback registrado por el poller, para
    # poder ejercitarlo (test del sleep que cede el GVL en SketchUp).
    attr_reader :last_timer_block
  end
  def self.messagebox(msg, type = 0); @messages << msg; end
  def self.inputbox(prompts, defaults, title); [defaults[0].to_s]; end
  def self.menu(name); MenuStub.new; end
  # Sin despacho automático (tests unitarios), pero conservando el
  # callback del poller: devuelve nil como antes, sin hilo.
  def self.start_timer(_interval, _repeat = false, &block)
    @last_timer_block = block
    nil
  end
  def self.stop_timer(_id); end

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
  def self.active_model; $model_stub; end
  def self.read_default(section, key); ($defaults ||= {})[[section, key]]; end
  def self.write_default(section, key, value); ($defaults ||= {})[[section, key]] = value; end
  def self.version; '2024.0'; end
  def self.send_action(_id); true; end
end

# Puerto propio para no chocar con nada.
$defaults = { ['sketchup_mcp', 'port'] => 9921 }

require File.join(this_dir, '..', 'plugin', 'sketchup_mcp.rb')

# ------------------------------------------------------------------
# Mini-framework (mismo estilo que test_solid_ops.rb)
# ------------------------------------------------------------------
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

puts '== v1.5: EventLog =='

run_test('event_log registra y lista eventos en orden') do
  log = SketchupMCP::EventLog.new
  log.push(:info, 'uno')
  log.push(:ok, 'dos')
  items = log.items
  assert items.length == 2, "esperaba 2 eventos, hay #{items.length}"
  assert items[0][:message] == 'uno' && items[1][:message] == 'dos'
  assert items[0][:kind] == 'info'
  assert items[0][:time].is_a?(Float)
end

run_test('event_log es un ring buffer de 200 entradas') do
  log = SketchupMCP::EventLog.new
  250.times { |i| log.push(:info, "ev-#{i}") }
  items = log.items
  assert items.length == 200, "esperaba 200 (cap), hay #{items.length}"
  assert items.first[:message] == 'ev-50', 'debe descartar los más antiguos'
  assert items.last[:message] == 'ev-249'
end

run_test('event_log.clear vacía el registro') do
  log = SketchupMCP.event_log
  log.push(:info, 'x')
  log.clear
  assert log.items.empty?
end

puts '== v1.5: cancelación cooperativa =='

run_test('request_cancel marca y clear_cancel limpia por id') do
  srv = SketchupMCP::Server
  srv.request_cancel(101)
  srv.request_cancel(102)
  assert srv.cancel_requested?(101) && srv.cancel_requested?(102)
  assert !srv.cancel_requested?(999), 'un id sin cancelar debe dar false'
  srv.clear_cancel(101)
  assert !srv.cancel_requested?(101), 'clear_cancel debe limpiar solo su id'
  assert srv.cancel_requested?(102), 'clear_cancel no debe tocar otros ids'
  srv.clear_cancel(102)
end

run_test('check_cancel! lanza CancelledError solo con request en curso') do
  srv = SketchupMCP::Server
  req = SketchupMCP::Request.new(nil, 55, 'batch', {})
  srv.request_cancel(55)
  srv.current_request = req
  begin
    srv.check_cancel!
    raise 'check_cancel! debió lanzar CancelledError'
  rescue SketchupMCP::CancelledError
    # esperado
  end
  srv.current_request = nil
  srv.check_cancel! # sin request en curso: no debe lanzar
  srv.clear_cancel(55)
end

run_test('check_cancel! distingue el id del request en curso') do
  srv = SketchupMCP::Server
  srv.request_cancel(77) # cancelación de OTRO comando
  req = SketchupMCP::Request.new(nil, 78, 'ping', {})
  srv.current_request = req
  srv.check_cancel! # 78 no tiene cancelación: no debe lanzar
  srv.current_request = nil
  srv.clear_cancel(77)
end

puts '== v1.5: panel de estado (show_status_panel) =='

run_test('el comando show_status_panel está registrado') do
  assert SketchupMCP::Commands.names.include?('show_status_panel')
end

run_test('abrir el panel construye el diálogo con HTML y callbacks') do
  handler = SketchupMCP::Commands.handler('show_status_panel')
  assert !handler.nil?
  res = handler.call({})
  assert res[:shown] == true
  dlg = UI::HtmlDialog.last
  assert !dlg.nil?, 'debe crear un HtmlDialog'
  assert dlg.html.include?('window.SKMCP'), 'el HTML debe incluir el objeto JS de refresco'
  assert dlg.html.include?('cancel_current'), 'el HTML debe tener botón de cancelar'
  assert dlg.html.include?('skmcp'), 'el HTML debe llamar al callback skmcp'
  assert dlg.callbacks.key?('skmcp'), 'debe registrar el action callback'
  assert dlg.visible?, 'el diálogo queda visible'
end

run_test('cerrar el panel desde el comando') do
  handler = SketchupMCP::Commands.handler('show_status_panel')
  res = handler.call({ 'open' => false })
  assert res[:shown] == false
  dlg = UI::HtmlDialog.last
  assert !dlg.visible?, 'close debe ocultar el diálogo'
end

run_test('el callback skmcp ejecuta acciones del panel') do
  handler = SketchupMCP::Commands.handler('show_status_panel')
  handler.call({})
  dlg = UI::HtmlDialog.last
  SketchupMCP.event_log.push(:info, 'evento-a-borrar')
  dlg.callbacks['skmcp'].call(nil, 'clear_log')
  assert SketchupMCP.event_log.items.empty?, 'clear_log debe vaciar el log'
  # cancel_current sin operación en curso no debe lanzar
  dlg.callbacks['skmcp'].call(nil, 'cancel_current')
  handler.call({ 'open' => false })
end

puts '== v1.5: servidor HTTP con TLS y certificado =='

run_test('generate_certificate! crea un certificado RSA válido y reutiliza') do
  cert_path, key_path = SketchupMCP::HttpServer.generate_certificate!
  assert File.exist?(cert_path) && File.exist?(key_path)
  require 'openssl'
  cert = OpenSSL::X509::Certificate.new(File.read(cert_path))
  key = OpenSSL::PKey::RSA.new(File.read(key_path))
  assert cert.public_key.to_pem == key.public_key.to_pem, 'cert y key deben emparejar'
  assert cert.not_after > Time.now + 9 * 365 * 24 * 3600, 'validez ~10 años'
  san = cert.extensions.find { |e| e.oid == 'subjectAltName' }
  assert !san.nil?, 'debe incluir subjectAltName'
  assert san.value.include?('localhost')
  # Segunda llamada sin force: NO regenera (misma ruta, mismo certificado).
  first_serial = cert.serial
  cert_path2, = SketchupMCP::HttpServer.generate_certificate!
  assert cert_path2 == cert_path
  cert_again = OpenSSL::X509::Certificate.new(File.read(cert_path2))
  assert cert_again.serial == first_serial, 'sin force no debe regenerar'
  # Con force: certificado nuevo.
  SketchupMCP::HttpServer.generate_certificate!(force: true)
  cert_new = OpenSSL::X509::Certificate.new(File.read(cert_path))
  assert cert_new.serial != first_serial, 'con force debe regenerar'
end

run_test('build_http_server lee los ajustes TLS guardados') do
  cert_path, key_path = SketchupMCP::HttpServer.generate_certificate!
  $defaults[['sketchup_mcp', 'https']] = true
  $defaults[['sketchup_mcp', 'https_cert']] = cert_path
  $defaults[['sketchup_mcp', 'https_key']] = key_path
  srv = SketchupMCP.build_http_server
  assert srv.is_a?(SketchupMCP::HttpServer)
  assert srv.tls?, 'debe quedar en modo TLS'
  assert srv.scheme == 'https'
  assert srv.cert_path == cert_path
  $defaults[['sketchup_mcp', 'https']] = false
  srv_plain = SketchupMCP.build_http_server
  assert !srv_plain.tls?
  assert srv_plain.scheme == 'http'
end

run_test('status del servidor expone uptime y comando en curso') do
  srv = SketchupMCP.server
  st = srv.status
  assert st.key?(:uptime) && st.key?(:current_command) && st.key?(:queue)
end

run_test('status del HttpServer expone tls/scheme/uptime') do
  st = SketchupMCP::HttpServer.new(port: 1, token: 'x').status
  assert st.key?(:tls) && st.key?(:scheme) && st.key?(:uptime)
  assert st[:tls] == false && st[:scheme] == 'http'
end

# Limpieza: no dejar certificados de prueba dentro del árbol del plugin.
run_test('limpieza de certificados de prueba') do
  certs_dir = File.join(this_dir, '..', 'plugin', 'sketchup_mcp', 'certs')
  FileUtils.rm_rf(certs_dir)
  assert !File.exist?(certs_dir)
end

# ------------------------------------------------------------------
# v1.10.1 (issue #4): el poller cede el GVL antes de despachar
# ------------------------------------------------------------------
puts ''
puts '== v1.10.1: poller y GVL =='

run_test('el poller duerme 1 ms por vuelta: cede el GVL (issue #4)') do
  # En SketchUp el hilo principal retiene el GVL ocioso y el callback de
  # Ruby puro nunca lo libera: los hilos lectores TCP (handshake, lectura
  # de líneas) se quedan sin turno durante segundos (ping 3-35 s, issue
  # #4). El fix duerme 1 ms al inicio del callback. Aquí se arranca el
  # servidor REAL contra el stub de UI (que conserva el callback), se le
  # dan 20 vueltas con la cola vacía y se mide que ceda esos 20 ms:
  # si alguien quita el sleep, las vueltas tardan microsegundos y el test
  # falla. (El efecto real sobre el GVL solo se observa en SketchUp.)
  server = SketchupMCP::Server.new(0) # puerto efímero libre
  begin
    assert server.start, 'el servidor TCP arranca'
    poller = UI.last_timer_block
    assert poller, 'el callback del poller quedó registrado en UI.start_timer'
    t0 = Time.now
    20.times { poller.call } # cola vacía: despachar no hace nada
    dt = Time.now - t0
    assert dt >= 0.02, "20 vueltas deben dormir >= 20 ms (1 ms por vuelta); medido #{dt}s"
  ensure
    server.stop
  end
end

# ------------------------------------------------------------------
puts ''
if $failures.empty?
  puts "OK: #{$tests} tests pasaron."
else
  puts "FALLOS: #{$failures.length} de #{$tests}"
  $failures.each { |name, err| puts "  - #{name}: #{err}" }
  exit 1
end
