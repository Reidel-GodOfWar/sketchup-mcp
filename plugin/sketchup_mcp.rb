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
  VERSION = '1.0.1'.freeze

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
      'Servidor TCP local + 58 comandos de modelado.'
    EXTENSION_LOADER.version = VERSION
    EXTENSION_LOADER.creator = 'sketchup-mcp'
    EXTENSION_LOADER.copyright = "2026, MIT License"
    Sketchup.register_extension(EXTENSION_LOADER, true)
  end
end
