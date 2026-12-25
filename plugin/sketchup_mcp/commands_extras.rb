# commands_extras.rb — Comandos añadidos en v1.1.0: follow me, visibilidad,
# nombres de entidades, versiones y batch atómico.
#
# This software is released under the MIT License.

module SketchupMCP
  module Commands
    module_function

    # ------------------------------------------------------------------
    # follow_me: barrido de una cara a lo largo de un camino de aristas
    # (tuberías, molduras, barandillas, zócalos...).
    # ------------------------------------------------------------------

    register('follow_me') do |args|
      require_args(args, 'entity_id', 'path')
      entity = find_entity_by_any(args['entity_id'])
      raise ArgumentError, 'follow_me requiere una cara' unless entity.is_a?(Sketchup::Face)
      raise ArgumentError, "'path' debe ser un array de entidades" unless args['path'].is_a?(Array)
      path = args['path'].map { |ref| find_entity_by_any(ref) }
      raise ArgumentError, 'El camino está vacío' if path.empty?
      entity.followme(path)
      entity_ref(entity)
    end

    # ------------------------------------------------------------------
    # Visibilidad y nombre de entidades
    # ------------------------------------------------------------------

    register('set_entity_visibility') do |args|
      require_args(args, 'entity_id', 'visible')
      entity = find_entity_by_any(args['entity_id'])
      raise ArgumentError, 'La entidad no soporta visibilidad' unless entity.respond_to?(:visible=)
      entity.visible = args['visible'] == true
      { entity: entity_ref(entity), visible: entity.visible? }
    end

    register('set_entity_name') do |args|
      require_args(args, 'entity_id', 'name')
      entity = find_entity_by_any(args['entity_id'])
      raise ArgumentError, 'La entidad no soporta renombrado' unless entity.respond_to?(:name=)
      entity.name = args['name'].to_s
      { entity: entity_ref(entity), name: entity_name_safe(entity) }
    end

    # ------------------------------------------------------------------
    # Versiones (diagnóstico de la instalación)
    # ------------------------------------------------------------------

    register('get_versions') do |_args|
      {
        plugin: SketchupMCP::VERSION,
        sketchup: Sketchup.version,
        ruby: RUBY_VERSION
      }
    end

    # ------------------------------------------------------------------
    # batch: varios comandos en UNA sola operación deshacible (atómica:
    # si falla uno, se revierten todos). Menos viajes de ida y vuelta para
    # el cliente IA y un solo paso en el historial de deshacer.
    # ------------------------------------------------------------------

    register('batch') do |args|
      require_args(args, 'commands')
      list = args['commands']
      unless list.is_a?(Array) && !list.empty?
        raise ArgumentError, "'commands' debe ser un array no vacío de {command, args}"
      end
      results = []
      list.each_with_index do |item, idx|
        unless item.is_a?(Hash) && item.key?('command')
          raise ArgumentError, "commands[#{idx}] debe ser un objeto {command, args}"
        end
        handler = Commands.handler(item['command'])
        if handler.nil?
          raise ArgumentError, "Comando desconocido en batch[#{idx}]: #{item['command']}"
        end
        begin
          results << {
            index: idx, command: item['command'], ok: true,
            result: handler.call(item['args'] || {})
          }
        rescue StandardError => e
          raise ArgumentError,
                "Fallo en batch[#{idx}] (#{item['command']}): #{e.class}: #{e.message}"
        end
      end
      { executed: results.length, results: results }
    end
  end
end
