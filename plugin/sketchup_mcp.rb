# sketchup_mcp.rb — Punto de entrada del complemento SketchUp MCP
# Expone SketchUp a servidores MCP (Model Context Protocol) vía TCP local.
# Compatible con SketchUp Pro 2024+ (Windows/macOS).
#
# This software is released under the MIT License.

require 'sketchup.rb'
require 'extensions.rb'

module SketchupMCP
  PLUGIN_ROOT = File.dirname(__FILE__).freeze
  PLUGIN_NAME = 'SketchUp MCP'.freeze
  VERSION = '1.10.0'.freeze

  # ------------------------------------------------------------------
  # Información del desarrollador (se muestra en «Acerca de» y en el
  # Extension Manager de SketchUp).
  # ------------------------------------------------------------------
  DEVELOPER = 'Reidel Alcantara Castellano'.freeze
  DEVELOPER_EMAIL = 'reidelalcantarac@gmail.com'.freeze
  DEVELOPER_GITHUB = 'https://github.com/Reidel-GodOfWar'.freeze
  REPO_URL = 'https://github.com/Reidel-GodOfWar/sketchup-mcp'.freeze

  # El servidor TCP escucha en 127.0.0.1 por seguridad (solo conexiones locales).
  DEFAULT_PORT = 9871

  # Estado de carga. Debe definirse ANTES de Sketchup.register_extension:
  # esa llamada carga main.rb de forma síncrona (extensions.rb:197 → load)
  # mientras este módulo todavía se está definiendo, y main.rb consulta
  # loaded? nada más evaluarse (issue #1: NoMethodError `loaded?' en
  # SketchUp Pro 2024).
  # `||=` para que una re-ejecución manual del punto de entrada (p. ej.
  # `load` desde la consola Ruby) no resetee el estado de carga.
  @loaded ||= false

  def self.loaded?
    @loaded
  end

  def self.mark_loaded!
    @loaded = true
  end

  unless defined?(EXTENSION_LOADER)
    EXTENSION_LOADER = SketchupExtension.new(
      PLUGIN_NAME,
      File.join(PLUGIN_ROOT, 'sketchup_mcp', 'main')
    )
    EXTENSION_LOADER.description =
      'Conecta SketchUp con modelos de IA mediante MCP (Model Context Protocol). ' \
      'Seguridad por defecto (v1.6): protocolo TCP autenticado HMAC-SHA256, ' \
      'permisos por cliente (observador/modelador/editor/admin), auditoría ' \
      'persistente con cadena de hashes, políticas de archivos y execute_ruby ' \
      'deshabilitado por defecto. 99 comandos: modelado, booleanas en Ruby ' \
      'puro, plantillas paramétricas, matrices, selección, cotas, secciones, ' \
      'estilos, sombras, biblioteca, multi-modelo, panel de estado, ' \
      'cancelación de operaciones, mediciones trazables (v1.7) y cantidades ' \
      'con perfiles declarativos e informes CSV/JSON/XLSX (v1.8). ' \
      'HTTP/HTTPS con token para LAN.'
    EXTENSION_LOADER.version = VERSION
    EXTENSION_LOADER.creator = DEVELOPER
    EXTENSION_LOADER.copyright = '© 2026 Reidel Alcantara — MIT License'
    Sketchup.register_extension(EXTENSION_LOADER, true)
  end
end
