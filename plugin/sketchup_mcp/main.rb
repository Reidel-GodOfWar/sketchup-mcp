# main.rb — Arranque, menú y panel del plugin SketchUp MCP.
#
# This software is released under the MIT License.

require File.join(File.dirname(__FILE__), 'json_min')
require File.join(File.dirname(__FILE__), 'server')
require File.join(File.dirname(__FILE__), 'commands')
require File.join(File.dirname(__FILE__), 'commands_geometry')
require File.join(File.dirname(__FILE__), 'commands_scene')
require File.join(File.dirname(__FILE__), 'commands_booleans')

module SketchupMCP
  # Se ejecuta al cargar el plugin en cada arranque de SketchUp.
  def self.bootstrap
    @server = Server.new(load_setting('port', DEFAULT_PORT))
    build_menu
    start_if_configured
    true
  end

  def self.server
    @server
  end

  # ------------------------------------------------------------------
  # Menú Extensions → SketchUp MCP
  # ------------------------------------------------------------------

  def self.build_menu
    menu = UI.menu('Plugins').add_submenu(PLUGIN_NAME)

    menu.add_item('Iniciar servidor MCP') { start_server }
    menu.add_item('Detener servidor MCP') { stop_server }
    menu.add_separator
    menu.add_item('Estado del servidor...') { show_status }
    menu.add_item('Cambiar puerto...') { change_port }
    menu.add_separator
    menu.add_item('Probar conexión (ping)') { test_ping }
    menu.add_separator
    menu.add_item('Acerca de SketchUp MCP') { show_about }
  end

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

  def self.show_status
    s = @server.status
    state = s[:running] ? "ACTIVO" : "DETENIDO"
    UI.messagebox(
      "Servidor MCP: #{state}\n" \
      "Puerto: #{s[:port]}\n" \
      "Clientes conectados: #{s[:clients]}\n\n" \
      "Comandos disponibles: #{Commands.names.length}",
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

  def self.test_ping
    require 'socket'
    begin
      sock = TCPSocket.new('127.0.0.1', @server.port)
      sock.puts(JsonMin.generate({ id: 1, command: 'ping', args: {} }))
      response = sock.gets
      sock.close
      data = JsonMin.parse(response)
      if data['ok']
        UI.messagebox("Conexión correcta ✓\n\nRespuesta: #{response.strip}", MB_OK)
      else
        UI.messagebox("El servidor respondió con error:\n#{response}", MB_OK)
      end
    rescue StandardError => e
      UI.messagebox("No se pudo conectar: #{e.message}", MB_OK)
    end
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
  # Autoarranque y persistencia de ajustes
  # ------------------------------------------------------------------

  def self.start_if_configured
    @server.start if load_setting('autostart', true)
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

