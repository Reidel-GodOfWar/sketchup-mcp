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

  # El servidor TCP escucha en 127.0.0.1 por seguridad (solo conexiones locales).
  DEFAULT_PORT = 9871

  @loaded = false

  unless defined?(EXTENSION_LOADER)
    EXTENSION_LOADER = SketchupExtension.new(
      PLUGIN_NAME,
      File.join(PLUGIN_ROOT, 'sketchup_mcp', 'main')
    )
    EXTENSION_LOADER.description =
      'Conecta SketchUp con modelos de IA mediante MCP (Model Context Protocol). ' \
      'Servidor TCP local + 59 comandos de modelado.'
    EXTENSION_LOADER.version = '1.0.0'
    EXTENSION_LOADER.creator = 'sketchup-mcp'
    EXTENSION_LOADER.copyright = "2026, MIT License"
    Sketchup.register_extension(EXTENSION_LOADER, true)
  end

  def self.loaded?
    @loaded
  end

  def self.mark_loaded!
    @loaded = true
  end
end
