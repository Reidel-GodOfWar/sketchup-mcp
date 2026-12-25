# main.rb — Arranque, menú y panel del plugin SketchUp MCP.
#
# v1.4: además del servidor TCP local (127.0.0.1), puede arrancar un
# servidor HTTP autenticado con token para usar el plugin desde otra
# máquina de la LAN (Extensiones → SketchUp MCP → Servidor HTTP (LAN)).
#
# This software is released under the MIT License.

require File.join(File.dirname(__FILE__), 'json_min')
require File.join(File.dirname(__FILE__), 'server')
require File.join(File.dirname(__FILE__), 'http_server')
require File.join(File.dirname(__FILE__), 'security')
require File.join(File.dirname(__FILE__), 'commands')
require File.join(File.dirname(__FILE__), 'status_panel')

module SketchupMCP
  # Se ejecuta al cargar el plugin en cada arranque de SketchUp.
  def self.bootstrap
    # v1.6: primero la seguridad (credenciales + auditoría), antes de
    # arrancar cualquier servidor que despache comandos.
    Security.bootstrap!
    @server = Server.new(load_setting('port', DEFAULT_PORT))
    build_menu
    start_if_configured
    start_http_if_configured
    true
  end

  def self.server
    @server
  end

  def self.http_server
    @http_server
  end

  # ------------------------------------------------------------------
  # Menú Extensions → SketchUp MCP
  # ------------------------------------------------------------------

  def self.build_menu
    menu = UI.menu('Plugins').add_submenu(PLUGIN_NAME)

    menu.add_item('Iniciar servidor MCP') { start_server }
    menu.add_item('Detener servidor MCP') { stop_server }
    menu.add_separator
    menu.add_item('Panel de estado') { StatusPanel.toggle }
    menu.add_item('Estado del servidor...') { show_status }
    menu.add_item('Cambiar puerto...') { change_port }
    menu.add_separator

    http = menu.add_submenu('Servidor HTTP (LAN)')
    http.add_item('Activar servidor HTTP') { start_http_server }
    http.add_item('Detener servidor HTTP') { stop_http_server }
    http.add_separator
    http.add_item('Configurar token de acceso...') { configure_http_token }
    http.add_item('Cambiar puerto HTTP...') { change_http_port }
    http.add_item('Ver dirección y token...') { show_http_info }
    http.add_separator
    http.add_item('Activar HTTPS (certificado propio)') { enable_https }
    http.add_item('Desactivar HTTPS') { disable_https }

    menu.add_separator
    # v1.6: gestión de seguridad (credenciales, perfiles, auditoría).
    sec = menu.add_submenu('Seguridad y clientes')
    sec.add_item('Ver credenciales de un cliente...') { security_show_secret }
    sec.add_item('Crear cliente...') { security_create_client }
    sec.add_item('Cambiar perfil de un cliente...') { security_change_profile }
    sec.add_separator
    sec.add_item('Revocar cliente...') { security_revoke_client }
    sec.add_item('Regenerar secreto de un cliente...') { security_regenerate_client }
    sec.add_separator
    sec.add_item('Vincular cliente HTTP (LAN)...') { security_link_http_client }
    sec.add_item('Exportar registro de auditoría...') { security_export_audit }
    sec.add_separator
    sec.add_item(TCP_LEGACY_ITEM_LABEL.call) { security_toggle_legacy_tcp }
    sec.add_item(RUBY_GATE_ITEM_LABEL.call) { security_toggle_ruby_execute }
    sec.add_separator
    sec.add_item('Restablecer credenciales (peligroso)...') { security_reset_store }

    menu.add_separator
    menu.add_item('Probar conexión (ping)') { test_ping }
    menu.add_separator
    menu.add_item('Acerca de SketchUp MCP') { show_about }
  end

  # Etiquetas dinámicas de los interruptores de seguridad (muestran el
  # estado actual para que el modo legado y execute_ruby sean VISIBLES).
  TCP_LEGACY_ITEM_LABEL = lambda {
    enabled = Security.tcp_auth_mode == 'legacy_local'
    enabled ? 'Modo legado TCP: ACTIVADO (sin autenticar) — desactivar' :
              'Modo legado TCP: DESACTIVADO — activar (no recomendado)'
  }
  RUBY_GATE_ITEM_LABEL = lambda {
    enabled = Security.ruby_execute_enabled?
    enabled ? 'execute_ruby: PERMITIDO — desactivar' :
              'execute_ruby: BLOQUEADO — activar (modo desarrollador)'
  }

  def self.start_server
    if @server.running
      UI.messagebox("El servidor MCP ya está activo en el puerto #{@server.port}.", MB_OK)
      return
    end
    # Recrea el servidor por si cambió el puerto guardado.
    @server = Server.new(load_setting('port', DEFAULT_PORT))
    if @server.start
      save_setting('autostart', true)
      UI.messagebox(
        "Servidor MCP activo en 127.0.0.1:#{@server.port}\n\n" \
        'Conecta tu cliente IA (Claude Desktop, opencode, etc.) y listo.',
        MB_OK
      )
    end
  end

  def self.stop_server
    if @server.stop
      save_setting('autostart', false)
      UI.messagebox('Servidor MCP detenido.', MB_OK)
    end
  end

  # ------------------------------------------------------------------
  # Servidor HTTP (LAN) — v1.4 · HTTPS/TLS — v1.5
  # ------------------------------------------------------------------

  # Construye el servidor HTTP con los ajustes guardados: puerto, token,
  # interfaz y modo TLS (certificado autofirmado propio). v1.5.1: límites
  # de clientes/lectura y validación de Host (anti DNS rebinding); las
  # preferencias de seguridad fallan cerrado — solo un false booleano
  # explícito desactiva la validación de Host; corrupto/ausente la mantiene.
  def self.build_http_server
    tls = load_setting('https', false) == true
    cert = load_setting('https_cert', '').to_s
    key = load_setting('https_key', '').to_s
    HttpServer.new(
      port: load_setting('http_port', DEFAULT_HTTP_PORT).to_i,
      token: load_setting('http_token', '').to_s,
      bind: load_setting('http_bind', '0.0.0.0').to_s,
      tls: tls,
      cert_path: tls && !cert.empty? ? cert : nil,
      key_path: tls && !key.empty? ? key : nil,
      read_timeout: load_setting('http_read_timeout', HTTP_READ_TIMEOUT).to_f,
      max_clients: load_setting('http_max_clients', HTTP_MAX_CLIENTS).to_i,
      validate_host: load_setting('http_validate_host', true) != false
    )
  end

  def self.start_http_server(interactive = true)
    token = load_setting('http_token', '').to_s
    if token.empty?
      token = prompt_http_token
      return if token.nil? # cancelado
      save_setting('http_token', token)
    end
    # v1.6: el HTTP necesita además un cliente vinculado que determine
    # permisos. Al activarlo DESDE EL MENÚ (acción local explícita) se
    # crea y vincula un cliente 'lan' con perfil editor si no existe.
    link_http_client_if_needed(interactive)
    @http_server = build_http_server
    if @http_server.start
      save_setting('http_enabled', true)
      if interactive
        scheme = @http_server.scheme
        linked = Security.http_client
        UI.messagebox(
          "Servidor #{scheme.upcase} activo en #{@http_server.bind}:#{@http_server.port}\n\n" \
          "Desde otra máquina de la LAN:\n" \
          "  GET  #{scheme}://#{lan_ip}:#{@http_server.port}/health\n" \
          "  POST #{scheme}://#{lan_ip}:#{@http_server.port}/command\n" \
          "  Cabecera: Authorization: Bearer <token>\n\n" \
          "Cliente vinculado: #{linked ? linked['id'] + ' (perfil ' + linked['profile'] + ')' : 'NINGUNO — los comandos se denegarán'}\n" \
          'Consulta el token en «Ver dirección y token...».',
          MB_OK
        )
      end
    elsif interactive
      UI.messagebox('No se pudo activar el servidor HTTP (¿puerto en uso?).', MB_OK)
    end
  end

  # Crea (si falta) y vincula el cliente de identidad del HTTP con perfil
  # 'editor' — menos privilegios que 'admin': la LAN es una superficie
  # mayor que el loopback local.
  def self.link_http_client_if_needed(interactive = true)
    return if Security.store.nil? || Security.store.corrupt
    current = Security.http_client
    return current unless current.nil?
    if Security.store.find('lan').nil? && Security.store.all_clients.none? { |c| c['id'] == 'lan' }
      Security.store.create!('lan', 'Cliente HTTP de la LAN', 'editor')
    end
    save_setting('http_client_id', 'lan')
    Security::Audit.record('sec.config', change: 'http_client_linked',
                                        client: 'lan')
    Security.http_client
  end

  def self.stop_http_server(interactive = true)
    if @http_server && @http_server.stop
      save_setting('http_enabled', false)
      UI.messagebox('Servidor HTTP detenido.', MB_OK) if interactive
    elsif interactive
      UI.messagebox('El servidor HTTP no estaba activo.', MB_OK)
    end
  end

  def self.configure_http_token
    result = UI.inputbox(
      ['Token de acceso (mínimo 8 caracteres):'],
      [load_setting('http_token', '').to_s],
      'Token del servidor HTTP (LAN)'
    )
    return if result.nil? # cancelado
    token = result[0].to_s.strip
    if token.length < 8
      UI.messagebox('El token debe tener al menos 8 caracteres.', MB_OK)
      return
    end
    save_setting('http_token', token)
    was_running = @http_server && @http_server.running?
    @http_server.stop if was_running
    @http_server = build_http_server
    @http_server.start if was_running
    UI.messagebox(
      "Token guardado.\n\n#{'Servidor HTTP reiniciado con el nuevo token.' if was_running}",
      MB_OK
    )
  end

  def self.change_http_port
    result = UI.inputbox(
      ['Puerto HTTP (1024-65535):'],
      [load_setting('http_port', DEFAULT_HTTP_PORT).to_s],
      'Puerto del servidor HTTP (LAN)'
    )
    return if result.nil?
    port = result[0].to_i
    unless port.between?(1024, 65_535)
      UI.messagebox('Puerto inválido: debe estar entre 1024 y 65535.', MB_OK)
      return
    end
    save_setting('http_port', port)
    was_running = @http_server && @http_server.running?
    @http_server.stop if was_running
    @http_server = build_http_server if was_running
    @http_server.start if was_running
    UI.messagebox("Puerto HTTP cambiado a #{port}.", MB_OK)
  end

  def self.show_http_info
    running = @http_server && @http_server.running?
    tls = load_setting('https', false) == true
    scheme = tls ? 'https' : 'http'
    token = load_setting('http_token', '').to_s
    cert = load_setting('https_cert', '').to_s
    UI.messagebox(
      "Servidor HTTP (LAN): #{running ? 'ACTIVO' : 'DETENIDO'}\n" \
      "Esquema: #{scheme.upcase}\n" \
      "Puerto: #{load_setting('http_port', DEFAULT_HTTP_PORT)}\n" \
      "Interfaz: #{load_setting('http_bind', '0.0.0.0')}\n" \
      "IP de esta máquina: #{lan_ip}\n\n" \
      "Endpoint: #{scheme}://#{lan_ip}:#{load_setting('http_port', DEFAULT_HTTP_PORT)}/command\n" \
      "Token: #{token.empty? ? '(sin configurar)' : token}\n" +
      (tls && !cert.empty? ? "\nCertificado TLS: #{cert}\n" \
        'Cópialo al equipo cliente y úsalo con SKETCHUP_MCP_CAFILE.' : '') +
      "\nUsa el token en la configuración del cliente IA " \
      '(SKETCHUP_MCP_TOKEN).',
      MB_OK
    )
  end

  def self.prompt_http_token
    require 'securerandom'
    suggestion = SecureRandom.hex(12)
    result = UI.inputbox(
      ['Token de acceso para la LAN:'],
      [suggestion],
      'Token del servidor HTTP (LAN)'
    )
    return nil if result.nil?
    token = result[0].to_s.strip
    UI.messagebox('El token debe tener al menos 8 caracteres.', MB_OK) if token.length < 8
    token.length >= 8 ? token : nil
  end

  # ------------------------------------------------------------------
  # HTTPS/TLS (v1.5): certificado autofirmado propio para el servidor LAN
  # ------------------------------------------------------------------

  def self.enable_https
    begin
      cert_path, key_path = HttpServer.generate_certificate!
    rescue StandardError => e
      UI.messagebox("No se pudo generar el certificado TLS: #{e.message}", MB_OK)
      return
    end
    save_setting('https', true)
    save_setting('https_cert', cert_path)
    save_setting('https_key', key_path)
    was_running = @http_server && @http_server.running?
    @http_server.stop if was_running
    @http_server = build_http_server
    @http_server.start if was_running
    SketchupMCP.event_log.push(:info, 'HTTPS activado para el servidor LAN')
    UI.messagebox(
      "HTTPS activado para el servidor HTTP (LAN).\n\n" \
      "Certificado: #{cert_path}\n\n" \
      "La URL pasa a ser https://#{lan_ip}:#{load_setting('http_port', DEFAULT_HTTP_PORT)}\n\n" \
      "Para verificación estricta en el cliente, copia el archivo .crt al " \
      'equipo remoto y configúralo con SKETCHUP_MCP_CAFILE (o --sketchup-cafile).\n\n' +
      (was_running ? 'El servidor se ha reiniciado en modo HTTPS.' : 'Se usará HTTPS la próxima vez que actives el servidor HTTP.'),
      MB_OK
    )
  end

  def self.disable_https
    save_setting('https', false)
    was_running = @http_server && @http_server.running?
    @http_server.stop if was_running
    @http_server = build_http_server
    @http_server.start if was_running
    SketchupMCP.event_log.push(:info, 'HTTPS desactivado (HTTP plano)')
    UI.messagebox(
      "HTTPS desactivado#{'. Servidor HTTP reiniciado en HTTP plano.' if was_running}",
      MB_OK
    )
  end

  # Primera IPv4 no-loopback de esta máquina (informativo; puede fallar en
  # equipos sin red — se ignora con elegancia).
  def self.lan_ip
    Socket.ip_address_list.find { |a| a.ipv4? && !a.ip_address.start_with?('127.') }
          .ip_address.to_s
  rescue StandardError
    '(desconocida)'
  end

  def self.show_status
    s = @server.status
    h = @http_server ? @http_server.status : { running: false }
    state = s[:running] ? 'ACTIVO' : 'DETENIDO'
    hstate = h[:running] ? 'ACTIVO' : 'DETENIDO'
    UI.messagebox(
      "Servidor MCP (TCP local): #{state}\n" \
      "Puerto: #{s[:port]}\n" \
      "Clientes conectados: #{s[:clients]}\n" \
      "Comando en curso: #{s[:current_command] || 'ninguno'}\n\n" \
      "Servidor HTTP (LAN): #{hstate}\n" \
      "Esquema: #{(h[:scheme] || 'http').upcase}\n" \
      "Puerto HTTP: #{h[:port] || DEFAULT_HTTP_PORT}\n\n" \
      "Comandos disponibles: #{Commands.names.length}\n\n" \
      'Consejo: el «Panel de estado» muestra esta información en vivo.',
      MB_OK
    )
  end

  def self.change_port
    result = UI.inputbox(
      ['Puerto TCP (1024-65535):'],
      [@server.port.to_s],
      'Puerto del servidor MCP'
    )
    return if result.nil? # cancelado
    port = result[0].to_i
    unless port.between?(1024, 65_535)
      UI.messagebox('Puerto inválido: debe estar entre 1024 y 65535.', MB_OK)
      return
    end
    save_setting('port', port)
    was_running = @server.running
    @server.stop if was_running
    @server = Server.new(port)
    @server.start if was_running
    UI.messagebox("Puerto cambiado a #{port}.", MB_OK)
  end

  # Ping SIN bloquear el hilo principal: el despacho de comandos corre en
  # el hilo principal (poller), así que un gets sincrónico aquí sería un
  # interbloqueo. El hilo hace el ping y el resultado se muestra con un
  # timer de un solo disparo (que sí corre en el hilo principal).
  def self.test_ping
    require 'socket'
    port = @server.port
    Thread.new do
      result = nil
      begin
        t0 = Time.now.to_f
        sock = TCPSocket.new('127.0.0.1', port)
        sock.puts(JsonMin.generate({ id: -99_000, command: 'ping', args: {} }))
        response = sock.gets
        sock.close
        ms = ((Time.now.to_f - t0) * 1000.0).round(1)
        data = begin
          JsonMin.parse(response.to_s)
        rescue StandardError
          {}
        end
        result = if data['ok']
                   "Conexión correcta ✓ (#{ms} ms)\n\nRespuesta: #{response.to_s.strip}"
                 else
                   "El servidor respondió con error:\n#{response}"
                 end
      rescue StandardError => e
        result = "No se pudo conectar: #{e.message}"
      end
      SketchupMCP.event_log.push(:ok, "Ping de menú completado (#{result.include?('correcta') ? 'OK' : 'fallo'})")
      UI.start_timer(0, false) { UI.messagebox(result, MB_OK) }
    end
    nil
  end

  def self.show_about
    UI.messagebox(
      "#{PLUGIN_NAME} v#{VERSION}\n\n" \
      'Conecta SketchUp con modelos de IA mediante MCP ' \
      "(Model Context Protocol).\n\n" \
      "Desarrollador: #{DEVELOPER}\n" \
      "Contacto: #{DEVELOPER_EMAIL}\n" \
      "GitHub: #{DEVELOPER_GITHUB}\n" \
      "Repositorio: #{REPO_URL}\n\n" \
      "Comandos: #{Commands.names.length}\n" \
      'Licencia: MIT — código abierto',
      MB_OK
    )
  end

  # ------------------------------------------------------------------
  # v1.6: Seguridad y clientes (UI local; AGENTS.md §7)
  # ------------------------------------------------------------------

  def self.security_guard!
    if Security.store.nil?
      UI.messagebox('La seguridad no está inicializada (¿plugin a medio cargar?).', MB_OK)
      return false
    end
    if Security.store.corrupt
      UI.messagebox(
        "El almacén de credenciales está DAÑADO:\n\n#{Security.store.error}\n\n" \
        'La autenticación está bloqueada (fallo cerrado) hasta que lo ' \
        'restablezcas. Usa «Restablecer credenciales (peligroso)...» para ' \
        'empezar de cero (revocará TODOS los clientes).',
        MB_OK
      )
      return false
    end
    true
  end

  # Muestra el secreto de un cliente SOLO bajo petición local explícita.
  def self.security_show_secret
    return unless security_guard!
    ids = Security.store.clients.map { |c| c['id'] }.join(', ')
    res = UI.inputbox(
      ["Id del cliente (existentes: #{ids.empty? ? 'ninguno' : ids})"],
      ['default'], 'Ver credenciales de un cliente'
    )
    return if res.nil?
    client = Security.store.find(res[0].to_s)
    if client.nil?
      UI.messagebox("Cliente desconocido o revocado: #{res[0]}", MB_OK)
      return
    end
    UI.messagebox(
      "Cliente: #{client['id']} (#{client['name']})\n" \
      "Perfil: #{client['profile']}\n\n" \
      "SECRETO (guárdalo con cuidado; no lo compartas):\n\n#{client['secret']}\n\n" \
      "Configura tu cliente MCP con:\n" \
      "  SKETCHUP_MCP_CLIENT_ID=#{client['id']}\n" \
      "  SKETCHUP_MCP_SECRET=<el secreto de arriba>\n\n" \
      'El secreto nunca viaja por la red: se usa para firmar (HMAC-SHA256).',
      MB_OK
    )
  end

  def self.security_create_client
    return unless security_guard!
    res = UI.inputbox(
      ['Id (estable, p. ej. claude-desktop)', 'Nombre descriptivo',
       "Perfil (#{Security::PROFILES.keys.join(' / ')})"],
      ['', 'Cliente nuevo', 'modelador'], 'Crear cliente'
    )
    return if res.nil?
    begin
      secret = Security.store.create!(res[0].to_s, res[1].to_s, res[2].to_s.strip)
    rescue SecurityError => e
      UI.messagebox("No se pudo crear el cliente:\n\n#{e.message}", MB_OK)
      return
    end
    UI.messagebox(
      "Cliente '#{res[0]}' creado con perfil '#{res[2]}'.\n\n" \
      "SECRETO (se muestra UNA sola vez; cópialo ahora):\n\n#{secret}\n\n" \
      'Si lo pierdes, regenera el secreto desde este mismo menú.',
      MB_OK
    )
  end

  def self.security_change_profile
    return unless security_guard!
    ids = Security.store.clients.map { |c| c['id'] }.join(', ')
    res = UI.inputbox(
      ["Id del cliente (existentes: #{ids.empty? ? 'ninguno' : ids})",
       "Perfil nuevo (#{Security::PROFILES.keys.join(' / ')})"],
      ['default', 'modelador'], 'Cambiar perfil de un cliente'
    )
    return if res.nil?
    begin
      Security.store.set_profile!(res[0].to_s, res[1].to_s.strip)
    rescue SecurityError => e
      UI.messagebox("No se pudo cambiar el perfil:\n\n#{e.message}", MB_OK)
      return
    end
    UI.messagebox("Perfil de '#{res[0]}' actualizado a '#{res[1]}'.\n\n" \
                  'Los permisos cambian en la próxima petición.', MB_OK)
  end

  def self.security_revoke_client
    return unless security_guard!
    ids = Security.store.clients.map { |c| c['id'] }.join(', ')
    res = UI.inputbox(
      ["Id del cliente a REVOCAR (existentes: #{ids.empty? ? 'ninguno' : ids})"],
      [''], 'Revocar cliente'
    )
    return if res.nil?
    confirm = UI.messagebox(
      "¿Revocar '#{res[0]}'? Sus sesiones activas se cortarán y dejará " \
      'de autenticarse. La identidad se conserva para la auditoría.',
      MB_YESNO
    )
    return unless confirm == IDYES
    begin
      Security.store.revoke!(res[0].to_s)
    rescue SecurityError => e
      UI.messagebox("No se pudo revocar:\n\n#{e.message}", MB_OK)
      return
    end
    UI.messagebox("Cliente '#{res[0]}' revocado.", MB_OK)
  end

  def self.security_regenerate_client
    return unless security_guard!
    res = UI.inputbox(['Id del cliente'], ['default'],
                      'Regenerar secreto de un cliente')
    return if res.nil?
    confirm = UI.messagebox(
      "¿Regenerar el secreto de '#{res[0]}'? El secreto anterior dejará " \
      'de funcionar (rotación). Tendrás que actualizar tu cliente MCP.',
      MB_YESNO
    )
    return unless confirm == IDYES
    begin
      secret = Security.store.regenerate!(res[0].to_s)
    rescue SecurityError => e
      UI.messagebox("No se pudo regenerar:\n\n#{e.message}", MB_OK)
      return
    end
    UI.messagebox(
      "Nuevo secreto de '#{res[0]}' (se muestra UNA sola vez):\n\n#{secret}",
      MB_OK
    )
  end

  def self.security_link_http_client
    return unless security_guard!
    ids = Security.store.clients.map { |c| c['id'] }.join(', ')
    res = UI.inputbox(
      ["Id del cliente que usará el HTTP de la LAN (existentes: #{ids.empty? ? 'ninguno' : ids})"],
      ['lan'], 'Vincular cliente HTTP (LAN)'
    )
    return if res.nil?
    client = Security.store.find(res[0].to_s)
    if client.nil?
      UI.messagebox("Cliente desconocido o revocado: #{res[0]}", MB_OK)
      return
    end
    save_setting('http_client_id', client['id'])
    Security::Audit.record('sec.config', change: 'http_client_linked',
                                        client: client['id'])
    UI.messagebox(
      "HTTP vinculado al cliente '#{client['id']}' (perfil #{client['profile']}).\n\n" \
      'Si el servidor HTTP ya estaba activo, el cambio surte efecto en la ' \
      'próxima petición. Recuerda: el token Bearer sigue siendo obligatorio.',
      MB_OK
    )
  end

  # Exportación local del registro de auditoría (hilo principal → panel OK).
  def self.security_export_audit
    path = UI.savepanel('Exportar registro de auditoría', Dir.home,
                        "sketchup_mcp_auditoria_#{Time.now.strftime('%Y%m%d_%H%M%S')}.json")
    return if path.nil?
    begin
      result = Security::Audit.export!(path)
      UI.messagebox(
        "Auditoría exportada a:\n#{result[:path]}\n\n" \
        "Eventos: #{result[:events]}\n" \
        "Cadena de hashes válida: #{result[:chain_valid] ? 'SÍ' : 'NO (¡revisar!)'}",
        MB_OK
      )
    rescue StandardError => e
      UI.messagebox("No se pudo exportar:\n\n#{e.class}: #{e.message}", MB_OK)
    end
  end

  # Modo legado TCP: opt-in explícito, VISIBLE en el menú, registrado en
  # auditoría y desactivado por defecto. Nunca se reactiva solo.
  def self.security_toggle_legacy_tcp
    enabled = Security.tcp_auth_mode == 'legacy_local'
    if enabled
      save_setting('tcp_auth', 'required')
      Security::Audit.record('sec.config', change: 'legacy_tcp_off')
      UI.messagebox('Modo legado DESACTIVADO. El TCP vuelve a exigir el ' \
                    'handshake autenticado v2.', MB_OK)
    else
      confirm = UI.messagebox(
        "¿Activar el MODO LEGADO del TCP (sin autenticar)?\n\n" \
        "CUALQUIER proceso local podrá ejecutar comandos con TODOS los " \
        'permisos (incluido borrar geometría o abrir/guardar archivos) ' \
        'mientras esté activo.\n\n' \
        'Úsalo SOLO para migrar clientes antiguos unos minutos y vuelve a ' \
        'desactivarlo. Cada comando quedará registrado en la auditoría.',
        MB_YESNO
      )
      return unless confirm == IDYES
      save_setting('tcp_auth', 'legacy_local')
      Security::Audit.record('sec.config', change: 'legacy_tcp_on')
      UI.messagebox('Modo legado ACTIVADO. Recuerda desactivarlo cuando ' \
                    'tus clientes hablen el protocolo v2.', MB_OK)
    end
  end

  # execute_ruby: activación local con advertencia; preferencia estricta.
  def self.security_toggle_ruby_execute
    enabled = Security.ruby_execute_enabled?
    if enabled
      save_setting('ruby_execute_enabled', false)
      Security::Audit.record('sec.config', change: 'ruby_execute_off')
      UI.messagebox('execute_ruby BLOQUEADO de nuevo.', MB_OK)
    else
      confirm = UI.messagebox(
        "¿Permitir execute_ruby (modo desarrollador)?\n\n" \
        'Permitirá ejecutar CÓDIGO RUBY ARBITRARIO dentro de SketchUp ' \
        'a los clientes con el permiso ruby.execute (perfil admin). ' \
        'No hay sandbox real: puede leer/escribir archivos, lanzar ' \
        'procesos o congelar SketchUp.\n\n' \
        'Los privilegios del cliente se comprueban igualmente en cada ' \
        'llamada, y cada ejecución queda auditada (hash del código).',
        MB_YESNO
      )
      return unless confirm == IDYES
      save_setting('ruby_execute_enabled', true)
      Security::Audit.record('sec.config', change: 'ruby_execute_on')
      UI.messagebox('execute_ruby PERMITIDO para clientes con permiso ' \
                    'ruby.execute.', MB_OK)
    end
  end

  # Restablecimiento total: único camino de recuperación con almacén
  # corrupto. Doble confirmación; revoca todo (identidades y sesiones).
  def self.security_reset_store
    msg = "¿Restablecer TODAS las credenciales?\n\n" \
          'Se creará un único cliente «default» nuevo (perfil admin) y ' \
          'TODOS los clientes y sesiones actuales dejarán de funcionar. ' \
          'El archivo dañado se conserva como copia .corrupt-*.'
    return unless UI.messagebox(msg, MB_YESNO) == IDYES
    msg2 = 'Última confirmación: ¿de verdad quieres descartar todos los clientes?'
    return unless UI.messagebox(msg2, MB_YESNO) == IDYES
    begin
      secret = Security.store.reset_with_default!
    rescue StandardError => e
      UI.messagebox("No se pudo restablecer:\n\n#{e.class}: #{e.message}", MB_OK)
      return
    end
    UI.messagebox(
      "Almacén restablecido. Nuevo cliente 'default' (admin).\n\n" \
      "SECRETO nuevo (se muestra UNA sola vez):\n\n#{secret}",
      MB_OK
    )
  end

  # ------------------------------------------------------------------
  # Autoarranque y persistencia de ajustes
  # ------------------------------------------------------------------

  def self.start_if_configured
    @server.start if load_setting('autostart', true)
  end

  def self.start_http_if_configured
    return unless load_setting('http_enabled', false)
    token = load_setting('http_token', '').to_s
    return if token.empty? # sin token no hay servidor HTTP (seguridad)
    if Security.http_client.nil?
      # v1.6: el servidor arranca IGUALMENTE (diagnóstico remoto: /health
      # responde y /command explica el 403), pero SIN cliente vinculado no
      # se despacha nada: un token válido ya no basta para ser admin. El
      # vínculo se crea solo con la acción local explícita del menú.
      SketchupMCP.event_log.push(:warn,
        'HTTP: sin cliente vinculado, TODOS los comandos se denegarán (403). ' \
        'Vincula uno en Extensiones → SketchUp MCP → Seguridad y clientes → ' \
        'Vincular cliente HTTP (LAN)... (docs/MIGRACION_V160.md)')
    end
    @http_server = build_http_server
    @http_server.start
  end

  def self.load_setting(key, default)
    val = Sketchup.read_default('sketchup_mcp', key)
    val.nil? ? default : val
  end

  def self.save_setting(key, value)
    Sketchup.write_default('sketchup_mcp', key, value)
  end
end

# Arranque (una sola vez). loaded?/mark_loaded! se definen en
# sketchup_mcp.rb ANTES de Sketchup.register_extension, que carga este
# archivo de forma síncrona mientras el módulo aún se está definiendo
# (issue #1: NoMethodError `loaded?' en SketchUp Pro 2024).
unless SketchupMCP.loaded?
  SketchupMCP.mark_loaded!
  SketchupMCP.bootstrap
end
