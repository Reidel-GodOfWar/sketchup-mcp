# test_security_v16.rb — Tests unitarios en Ruby de la v1.6 (Security
# Foundation): almacén de credenciales (fail-closed), sesiones del
# protocolo autenticado v2, autorización central (tabla de permisos
# COMPLETA para todos los comandos), perfiles, registro de auditoría con
# cadena de hashes y política de archivos (raíces/traversal/symlinks/
# sobrescritura).
#
# Carga el plugin REAL por su punto de entrada (como test_panel_v15.rb)
# pero sin poller de despache. El directorio de seguridad se aisla con
# SKETCHUP_MCP_SECURITY_DIR a un tmpdir por ejecución.
#
# Uso: ruby tests/test_security_v16.rb   (sale con código 0 si todo pasa)

require 'fileutils'
require 'tmpdir'

this_dir = __dir__
$LOAD_PATH.unshift(File.join(this_dir, 'stubs'))
$LOAD_PATH.unshift(File.join(this_dir, '..', 'plugin'))

MB_OK = 0
MB_YESNO = 4
IDYES = 6
IDNO = 7

# ------------------------------------------------------------------
# Stubs mínimos de la API de SketchUp (mismo patrón que test_panel_v15)
# ------------------------------------------------------------------
module UI
  @messages = []
  class << self
    attr_reader :messages
  end
  def self.messagebox(msg, type = 0); @messages << msg; end
  def self.inputbox(prompts, defaults, title); defaults.map(&:to_s); end
  def self.menu(name); MenuStub.new; end
  def self.start_timer(_interval, _repeat = false, &_block); nil; end
  def self.stop_timer(_id); end
  def self.savepanel(_title, dir, filename); File.join(dir, filename); end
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

# ------------------------------------------------------------------
# Aislamiento del directorio de seguridad de esta ejecución
# ------------------------------------------------------------------
$sec_dir = Dir.mktmpdir('skmcp-test-sec')
ENV['SKETCHUP_MCP_SECURITY_DIR'] = $sec_dir
$defaults = { ['sketchup_mcp', 'port'] => 9931 }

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
  puts format('  FAIL %s -> %s', name, "#{e.class}: #{e.message}")
end

def assert(cond, msg = 'aserción fallida')
  raise msg unless cond
end

S = SketchupMCP::Security

puts '== v1.6: Almacén de credenciales (Store) =='

run_test 'bootstrap crea el cliente default con perfil admin y secreto 256 bits' do
  store = S.store
  assert !store.nil?, 'store no inicializado'
  assert !store.corrupt, 'store recién creado no puede estar corrupto'
  default = store.find('default')
  assert !default.nil?, 'falta el cliente default'
  assert default['profile'] == 'admin'
  assert default['secret'] =~ /\A[0-9a-f]{64}\z/, 'secreto no es hex de 256 bits'
  # Permisos efectivos del admin: todos los de su perfil.
  perms = store.permissions_of(default)
  assert perms.include?('ruby.execute') && perms.include?('security.manage')
  assert perms.include?('files.overwrite') && perms.include?('model.lifecycle')
end

run_test 'clients.json con permisos 0600 y secretos del tamaño correcto' do
  path = File.join($sec_dir, 'clients.json')
  assert File.exist?(path)
  assert (File.stat(path).mode & 0o777) == 0o600, 'permisos de clients.json != 0600'
end

run_test 'crear/revocar/regenerar cliente con identidad estable' do
  store = S.store
  secret = store.create!('bot', 'Bot de pruebas', 'observador')
  assert secret =~ /\A[0-9a-f]{64}\z/
  assert !store.find('bot').nil?
  # Revocar: la identidad persiste para auditoría pero deja de autenticar.
  store.revoke!('bot')
  assert store.find('bot').nil?, 'revocado sigue activo'
  assert store.all_clients.any? { |c| c['id'] == 'bot' }, 'identidad borrada'
  # Regenerar: secreto nuevo del mismo cliente activo.
  s2 = store.create!('rot', 'Rotación', 'modelador')
  s3 = store.regenerate!('rot')
  assert s2 != s3, 'regenerar no cambió el secreto'
  assert s3 =~ /\A[0-9a-f]{64}\z/
end

run_test 'FALLO CERRADO: clients.json corrupto bloquea toda autenticación' do
  path = File.join($sec_dir, 'clients.json')
  good = File.read(path)
  File.write(path, '{"clients": [{{{ roto')
  store = S::Store.new(path)
  assert store.corrupt, 'no detectó la corrupción'
  assert store.clients.empty?
  assert store.find('default').nil?
  # El archivo corrupto NO se destruye (queda para diagnóstico).
  assert File.read(path).include?('roto')
  # Restaurar para los siguientes tests.
  File.write(path, good)
  store = S::Store.new(path)
  assert !store.corrupt && !store.find('default').nil?
end

run_test 'reset_with_default! restablece y respalda el almacén corrupto' do
  dup = Dir.mktmpdir('skmcp-reset')
  path = File.join(dup, 'clients.json')
  File.write(path, 'no es json')
  store = S::Store.new(path)
  assert store.corrupt
  secret = store.reset_with_default!
  assert secret =~ /\A[0-9a-f]{64}\z/
  assert !store.corrupt
  assert !store.find('default').nil?
  assert !Dir.glob(File.join(dup, 'clients.json.corrupt-*')).empty?,
         'no conservó copia del archivo corrupto'
  FileUtils.remove_entry(dup)
end

puts '== v1.6: Sesiones del protocolo autenticado v2 =='

run_test 'challenge-response HMAC correcto y derivación de clave de sesión' do
  secret_hex = S.generate_secret
  client = { 'id' => 'x', 'secret' => secret_hex }
  session = S::Session.new('x', 'a' * 32)
  challenge = session.challenge_payload
  assert challenge[:auth_challenge][:nonce] == 'a' * 32
  assert challenge[:auth_challenge][:version] == 2
  # MAC que haría un cliente legítimo: HMAC(secret, nonce_srv + nonce_cli).
  client_nonce = 'b' * 32
  secret_bytes = [secret_hex].pack('H*')
  good_mac = OpenSSL::HMAC.hexdigest('SHA256', secret_bytes,
                                     'a' * 32 + client_nonce)
  assert session.verify!(secret_hex, client_nonce, good_mac), 'verificación falló'
  assert session.authed? == false # falta establish!
  session.establish!(secret_hex, client_nonce)
  assert session.authed?
  # La MAC de mensajes usa la clave derivada: vector verificable.
  expected = OpenSSL::HMAC.hexdigest('SHA256', session.instance_variable_get(:@key),
                                     'cmd|1|7|ping|{}')
  assert session.command_mac(1, 7, 'ping', '{}') == expected
  # cancel usa su propio dominio de firma.
  cancel_expected = OpenSSL::HMAC.hexdigest('SHA256',
                                            session.instance_variable_get(:@key),
                                            'cancel|2|7')
  assert session.cancel_mac(2, 7) == cancel_expected
end

run_test 'MAC inválida, nonce vacío o nonce repetido se rechazan' do
  secret_hex = S.generate_secret
  session = S::Session.new('x', 'a' * 32)
  client_nonce = 'b' * 32
  assert !session.verify!(secret_hex, client_nonce, '0' * 64), 'MAC mala aceptada'
  assert !session.verify!(secret_hex, '', '0' * 64), 'nonce vacío aceptado'
  assert !session.verify!(secret_hex, 'a' * 32, '0' * 64), 'nonce del servidor aceptado'
end

run_test 'secuencia monotónica: rechaza repetición y saltos absurdos' do
  session = S::Session.new('x', 'a' * 32)
  session.establish!(S.generate_secret, 'b' * 32)
  assert session.accept_seq!(1)
  assert !session.accept_seq!(1), 'replay aceptado'
  assert !session.accept_seq!(0), 'seq menor aceptado'
  assert session.accept_seq!(2)
  assert !session.accept_seq!(2_000_000), 'salto absurdo aceptado'
end

run_test 'comparación en tiempo constante coincide y diferencia' do
  assert S.secure_compare('abc', 'abc')
  assert !S.secure_compare('abc', 'abd')
  assert !S.secure_compare('abc', 'abcd')
  assert !S.secure_compare('abc', '')
  assert S.secure_compare('x', 'x')
end

puts '== v1.6: Autorización central y perfiles =='

run_test 'la tabla de permisos cubre TODOS los comandos registrados' do
  missing = SketchupMCP::Commands.names.reject do |c|
    S::Authz::PERMISSION_TABLE.key?(c)
  end
  assert missing.empty?, "comandos sin metadatos de permiso: #{missing.inspect}"
end

run_test 'permisos del catálogo: todos válidos y presentes en PROFILES' do
  table_perms = S::Authz::PERMISSION_TABLE.values
              .reject(&:nil?).map(&:first).uniq
  unknown = table_perms - S::PERMISSIONS
  assert unknown.empty?, "permisos fuera del catálogo: #{unknown.inspect}"
  # Todo permiso de la tabla existe en al menos un perfil (o está reservado).
  reserved = %w[measurements.read takeoff.calculate]
  unused = S::PERMISSIONS.reject do |p|
    S::PROFILES.values.flatten.include?(p) || reserved.include?(p)
  end
  assert unused.empty?, "permisos huérfanos: #{unused.inspect}"
end

run_test 'observador solo lee; admin tiene ruby.execute y security.manage' do
  store = S.store
  obs = { 'id' => 'o', 'profile' => 'observador', 'permissions' => [] }
  admin = store.find('default')
  assert S::Store0.permits?(obs, 'model.read')
  assert !S::Store0.permits?(obs, 'geometry.create')
  assert !S::Store0.permits?(obs, 'ruby.execute')
  assert S::Store0.permits?(admin, 'ruby.execute')
  assert S::Store0.permits?(admin, 'security.manage')
  assert !S::Store0.permits?(obs, 'security.manage')
end

run_test 'authorize! permite/deniega con mensajes accionables' do
  store = S.store
  admin = store.find('default')
  assert S::Authz.authorize!('get_context', admin)
  assert S::Authz.authorize!('ping', admin) # sin permiso (solo autenticado)
  obs = { 'id' => 'o', 'profile' => 'observador', 'permissions' => [] }
  begin
    S::Authz.authorize!('add_box', obs)
    raise 'no denegó add_box al observador'
  rescue SketchupMCP::SecurityError => e
    assert e.message.include?("geometry.create"), 'mensaje sin el permiso'
    assert e.message.include?('add_box'), 'mensaje sin el comando'
  end
  # Sin cliente: los comandos CON permiso se deniegan (los de salud no).
  begin
    S::Authz.authorize!('add_box', nil)
    raise 'no denegó sin cliente'
  rescue SketchupMCP::SecurityError
    nil
  end
  assert S::Authz.authorize!('ping', nil)
end

run_test 'v1.7: medir es lectura, clasificar modifica (perfiles correctos)' do
  store = S.store
  admin = store.find('default')
  obs = { 'id' => 'o', 'profile' => 'observador', 'permissions' => [] }
  mod = { 'id' => 'm', 'profile' => 'modelador', 'permissions' => [] }
  # Leer mediciones: todos los perfiles (measurements.read).
  %w[measure_entity measure_selection measure_geometry
     get_model_measurements validate_measurements get_entity_metadata
     find_unclassified_entities].each do |cmd|
    assert S::Authz.authorize!(cmd, obs), "observador debe poder #{cmd}"
    assert S::Authz.authorize!(cmd, admin), "admin debe poder #{cmd}"
  end
  # Clasificar/metadata: measurements.manage — observador denegado,
  # modelador y admin permitidos.
  %w[classify_entity set_entity_metadata].each do |cmd|
    begin
      S::Authz.authorize!(cmd, obs)
      raise "no denegó #{cmd} al observador"
    rescue SketchupMCP::SecurityError => e
      assert e.message.include?('measurements.manage'), 'permiso en el mensaje'
    end
    assert S::Authz.authorize!(cmd, mod), "modelador debe poder #{cmd}"
    assert S::Authz.authorize!(cmd, admin), "admin debe poder #{cmd}"
  end
end

run_test 'extras de permisos por cliente se suman al perfil' do
  client = { 'id' => 'e', 'profile' => 'observador',
             'permissions' => ['geometry.create'] }
  assert S::Store0.permits?(client, 'model.read')
  assert S::Store0.permits?(client, 'geometry.create')
  assert !S::Store0.permits?(client, 'geometry.delete')
end

run_test 'comando fuera de tabla se deniega (fail closed) aunque exista' do
  # Simular un comando registrado a posteriori sin metadatos.
  assert !S::Authz::PERMISSION_TABLE.key?('comando_inventado')
  begin
    S::Authz.authorize!('comando_inventado', S.store.find('default'))
    raise 'no denegó comando desconocido'
  rescue SketchupMCP::SecurityError
    nil
  end
end

puts '== v1.6: Preferencias estrictas (fallo cerrado) =='

run_test 'tcp_auth_mode: solo required/legacy_local; basura → required' do
  $defaults[['sketchup_mcp', 'tcp_auth']] = 'legacy_local'
  assert S.tcp_auth_mode == 'legacy_local'
  $defaults[['sketchup_mcp', 'tcp_auth']] = 'cualquier-cosa'
  assert S.tcp_auth_mode == 'required', 'valor corrupto no cayó en required'
  $defaults[['sketchup_mcp', 'tcp_auth']] = true # tipo incorrecto
  assert S.tcp_auth_mode == 'required'
  $defaults.delete(['sketchup_mcp', 'tcp_auth'])
  assert S.tcp_auth_mode == 'required', 'por defecto no es required'
end

run_test 'ruby_execute_enabled?: estrictamente booleana y false por defecto' do
  $defaults.delete(['sketchup_mcp', 'ruby_execute_enabled'])
  assert !S.ruby_execute_enabled?
  $defaults[['sketchup_mcp', 'ruby_execute_enabled']] = 'true' # string → corrupto
  assert !S.ruby_execute_enabled?, 'string "true" debe cerrar el permiso'
  $defaults[['sketchup_mcp', 'ruby_execute_enabled']] = 1
  assert !S.ruby_execute_enabled?, 'entero 1 debe cerrar el permiso'
  $defaults[['sketchup_mcp', 'ruby_execute_enabled']] = true
  assert S.ruby_execute_enabled?
  $defaults[['sketchup_mcp', 'ruby_execute_enabled']] = false
end

puts '== v1.6: Registro de auditoría con cadena de hashes =='

run_test 'record escribe líneas encadenadas y read_verified las valida' do
  S::Audit.record('test.event', data: 1, client: 'default')
  S::Audit.record('test.event2', data: 2)
  entries, chain_valid, first_bad = S::Audit.read_verified
  assert chain_valid, "cadena inválida (primer fallo en #{first_bad.inspect})"
  assert entries.length >= 2
  assert entries.all? { |e| e['hash'] && e['prev'] }
  # Orden cronológico y enlace prev→hash consecutivos.
  entries.each_cons(2) { |a, b| assert b['prev'] == a['hash'] }
end

run_test 'scrub elimina secretos/tokens y trunca campos gigantes' do
  clean = S::Audit.scrub({ secret: 'x', token: 'y', mac: 'z', password: 'p',
                           detail: 'a' * 500, safe: 'ok' })
  assert !clean.key?('secret') && !clean.key?('token')
  assert !clean.key?('mac') && !clean.key?('password')
  assert clean['detail'].length <= 301
  assert clean['safe'] == 'ok'
end

run_test 'tamper: modificar una línea rompe la cadena (detectable)' do
  path = File.join(S.audit_dir, 'audit.jsonl')
  before = File.read(path)
  lines = before.split("\n")
  obj = SketchupMCP::JsonMin.parse(lines[-1])
  obj['data'] = { 'falsificado' => true } if obj['data'].is_a?(Hash)
  lines[-1] = SketchupMCP::JsonMin.generate(obj)
  File.write(path, lines.join("\n") + "\n")
  _entries, chain_valid, first_bad = S::Audit.read_verified
  assert !chain_valid, 'la manipulación no se detectó'
  assert !first_bad.nil?
  # Restaurar la cadena (escribir de nuevo deja el archivo consistente).
  File.write(path, before)
  _e, valid, = S::Audit.read_verified
  assert valid, 'la restauración no dejó la cadena válida'
end

run_test 'filtros de get_audit_log: por evento y por límite' do
  3.times { |i| S::Audit.record('filtro.probe', i: i) }
  entries, = S::Audit.read_verified(event: 'filtro.probe', limit: 2)
  assert entries.length == 2
  assert entries.all? { |e| e['event'] == 'filtro.probe' }
end

run_test 'rotación: audit.jsonl se rota y la cadena cruza archivos' do
  # Forzar rotación manual (rotate! es idempotente con archivos presentes).
  dir = S.audit_dir
  %w[audit.jsonl.2].each do |f|
    FileUtils.touch(File.join(dir, f))
  end
  S::Audit.record('rotacion.pre', n: 1)
  S::Audit.send(:rotate!)
  assert File.exist?(File.join(dir, 'audit.jsonl.1'))
  assert File.exist?(File.join(dir, 'audit.jsonl.3')), 'no desplazó .2→.3'
  S::Audit.record('rotacion.post', n: 2)
  entries, chain_valid, = S::Audit.read_verified
  assert chain_valid, 'la cadena se rompió tras la rotación'
  assert entries.map { |e| e['event'] }.include?('rotacion.pre')
  assert entries.map { |e| e['event'] }.include?('rotacion.post')
end

puts '== v1.6: Política de archivos (raíces, traversal, symlinks) =='

run_test 'lectura dentro de raíces permitidas y traversal rechazado' do
  ok = File.join($sec_dir, 'modelo.skp')
  FileUtils.touch(ok)
  assert S::FilePolicy.check_read!(ok) == File.expand_path(ok)
  # Restringir las raíces a un directorio propio: el traversal debe caer
  # fuera de TODAS las raíces (con las de por defecto, /tmp también es
  # legítimo y el escape aterrizaba dentro de otra raíz permitida).
  $defaults[['sketchup_mcp', 'file_roots_read']] = $sec_dir
  begin
    S::FilePolicy.check_read!(File.join($sec_dir, '..', 'skmcp_traversal_fuga.skp'))
    raise 'traversal aceptado'
  rescue SketchupMCP::SecurityError => e
    assert e.message.include?('raíces'), 'mensaje poco claro'
  ensure
    $defaults.delete(['sketchup_mcp', 'file_roots_read'])
  end
  begin
    S::FilePolicy.check_read!('/etc/passwd')
    raise 'ruta absoluta fuera de raíces aceptada'
  rescue SketchupMCP::SecurityError
    nil
  end
end

run_test 'symlink que escapa de la raíz se rechaza' do
  outside = Dir.mktmpdir('skmcp-out')
  secret = File.join(outside, 'secreto.txt')
  FileUtils.touch(secret)
  link = File.join($sec_dir, 'enlace')
  FileUtils.ln_s(outside, link)
  $defaults[['sketchup_mcp', 'file_roots_read']] = $sec_dir
  begin
    S::FilePolicy.check_read!(File.join(link, 'secreto.txt'))
    raise 'symlink fuera de raíces aceptado'
  rescue SketchupMCP::SecurityError
    nil
  ensure
    $defaults.delete(['sketchup_mcp', 'file_roots_read'])
    File.delete(link)
    FileUtils.remove_entry(outside)
  end
end

run_test 'escritura: sin sobrescritura silenciosa y permiso files.overwrite' do
  target = File.join($sec_dir, 'export.stl')
  FileUtils.touch(target)
  modelador = { 'id' => 'm', 'profile' => 'modelador', 'permissions' => [] }
  editor = { 'id' => 'e', 'profile' => 'editor', 'permissions' => [] }
  # 1) Existe + overwrite false → denegado (incluso admin, política explícita).
  begin
    S::FilePolicy.check_write!(target, overwrite: false, client: editor)
    raise 'sobrescribió sin autorización'
  rescue SketchupMCP::SecurityError => e
    assert e.message.include?('overwrite'), 'mensaje sin la salida'
  end
  # 2) overwrite=true + cliente SIN files.overwrite → denegado.
  begin
    S::FilePolicy.check_write!(target, overwrite: true, client: modelador)
    raise 'modelador sobrescribió sin permiso'
  rescue SketchupMCP::SecurityError
    nil
  end
  # 3) overwrite=true + editor (files.overwrite) → permitido.
  canon = S::FilePolicy.check_write!(target, overwrite: true, client: editor)
  assert canon == File.expand_path(target)
  # 4) Ruta nueva (no existe) → modelador con files.export puede escribir.
  nuevo = File.join($sec_dir, 'nuevo.stl')
  canon = S::FilePolicy.check_write!(nuevo, client: modelador)
  assert canon == File.expand_path(nuevo)
end

run_test 'raíces configurables por preferencia (file_roots_*)' do
  dir = Dir.mktmpdir('skmcp-root')
  $defaults[['sketchup_mcp', 'file_roots_read']] = dir
  inside = File.join(dir, 'a.skp')
  FileUtils.touch(inside)
  assert S::FilePolicy.check_read!(inside) == File.expand_path(inside)
  begin
    S::FilePolicy.check_read!(File.join($sec_dir, 'modelo.skp'))
    raise 'raíz por defecto sigue activa pese a override'
  rescue SketchupMCP::SecurityError
    nil
  ensure
    $defaults.delete(['sketchup_mcp', 'file_roots_read'])
    FileUtils.remove_entry(dir)
  end
end

puts '== v1.6: Cancelación de sesiones y límites =='

run_test 'revocar un cliente corta sus sesiones activas' do
  store = S.store
  secret = store.create!('sesion-test', 'X', 'observador')
  session = S::Sessions.create('sesion-test')
  session.establish!(secret, 'f' * 32)
  assert S::Sessions.find(session.id)
  store.revoke!('sesion-test')
  assert S::Sessions.find(session.id).nil?, 'la sesión sobrevivió a la revocación'
end

run_test 'límite de sesiones concurrentes (MAX_SESSIONS)' do
  # Limpiar y llenar hasta el tope con sesiones ESTABLECIDAS (las
  # pendientes caducan por timeout de inactividad, no al instante).
  created = []
  overflow = nil
  begin
    (S::Sessions::MAX_SESSIONS + 2).times do |i|
      store = S.store
      id = "bulk-#{i}"
      if store.find(id).nil? && store.all_clients.none? { |c| c['id'] == id }
        secret = store.create!(id, "bulk #{i}", 'observador')
      else
        secret = store.all_clients.find { |c| c['id'] == id }['secret']
      end
      s = S::Sessions.create(id)
      s.establish!(secret, 'e' * 32)
      created << s
    end
  rescue SketchupMCP::SecurityError => e
    overflow = e
  end
  assert !overflow.nil?, 'no aplicó el límite de sesiones'
  assert overflow.message.include?('Demasiadas sesiones')
ensure
  created.each { |s| S::Sessions.drop(s.id) }
end

# ------------------------------------------------------------------
# Resumen
# ------------------------------------------------------------------
puts format("\n%d tests, %d fallos", $tests, $failures.length)
if $failures.empty?
  puts 'OK: tests de seguridad v1.6 pasaron.'
else
  $failures.each { |name, msg| puts "  FALLO: #{name} -> #{msg}" }
  exit 1
end
