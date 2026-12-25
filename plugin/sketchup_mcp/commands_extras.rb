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
    #
    # Desde v1.3.0 los argumentos de cada paso pueden referenciar el
    # resultado de un paso anterior con el placeholder {"$ref": N}
    # (N = índice del paso, 0-based). Se sustituye por la referencia de
    # entidad devuelta por ese paso ({type, id, ...}), lo que permite
    # encadenar p. ej. draw_face -> push_pull({"$ref": 0}).
    # ------------------------------------------------------------------

    register('batch') do |args|
      require_args(args, 'commands')
      list = args['commands']
      unless list.is_a?(Array) && !list.empty?
        raise ArgumentError, "'commands' debe ser un array no vacío de {command, args}"
      end
      wants_progress = !Server.current_request.nil? && Server.current_request.wants_progress
      bypass = !Server.current_request.nil? && Server.current_request.auth_bypass
      results = []
      list.each_with_index do |item, idx|
        unless item.is_a?(Hash) && item.key?('command')
          raise ArgumentError, "commands[#{idx}] debe ser un objeto {command, args}"
        end
        handler = Commands.handler(item['command'])
        if handler.nil?
          raise ArgumentError, "Comando desconocido en batch[#{idx}]: #{item['command']}"
        end
        # v1.6: la autorización cubre CADA paso del lote, no solo el
        # batch (AGENTS.md §7.3). Un cliente limitado no puede colar
        # comandos prohibidos dentro de un batch permitido.
        unless bypass
          begin
            Security::Authz.authorize!(item['command'], Commands.current_client)
          rescue SecurityError => e
            raise SecurityError,
                  "batch[#{idx}] (#{item['command']}): #{e.message}"
          end
        end
        # v1.5: cancelación cooperativa — el cliente puede pedir abortar el
        # batch en cualquier momento (línea {"cancel": id}); se comprueba
        # entre pasos y el dispatch revierte TODO el batch (atómico).
        Server.check_cancel!
        # v1.4: notificación de progreso por paso (solo si el cliente la
        # pidió con "progress": true en la petición).
        if wants_progress
          Server.emit_progress(
            step: idx + 1,
            total: list.length,
            command: item['command'],
            percent: ((idx).to_f / list.length * 100.0).round(1)
          )
        end
        begin
          resolved = resolve_refs(item['args'] || {}, results, idx)
          results << {
            index: idx, command: item['command'], ok: true,
            result: handler.call(resolved)
          }
        rescue SketchupMCP::CancelledError
          raise # no se envuelve: dispatch la convierte en aborto limpio
        rescue SketchupMCP::SecurityError
          raise # denegación (permiso del paso o política de archivos): dispatch
                # la reporta como denied sin abortar el resto del mensaje
        rescue StandardError => e
          raise ArgumentError,
                "Fallo en batch[#{idx}] (#{item['command']}): #{e.class}: #{e.message}"
        end
      end
      { executed: results.length, results: results }
    end

    # Convierte claves symbol a string (los resultados internos usan
    # symbols; los args llegan como strings desde el JSON).
    def stringify_keys(obj)
      case obj
      when Hash
        obj.each_with_object({}) { |(k, v), h| h[k.to_s] = stringify_keys(v) }
      when Array
        obj.map { |v| stringify_keys(v) }
      else
        obj
      end
    end

    # Sustituye recursivamente {"$ref": N} por la referencia de entidad
    # devuelta por el paso N del mismo batch.
    def resolve_refs(obj, results, current_idx)
      case obj
      when Hash
        if obj.key?('$ref') && obj.length == 1
          ref = obj['$ref']
          unless ref.is_a?(Integer) && ref >= 0
            raise ArgumentError,
                  "$ref inválido en batch[#{current_idx}]: #{ref.inspect} " \
                  '(usa {"$ref": <índice 0-based de un paso anterior>)'
          end
          if ref >= current_idx
            raise ArgumentError,
                  "$ref #{ref} en batch[#{current_idx}] solo puede apuntar a pasos " \
                  "anteriores (#{current_idx} resultados disponibles)"
          end
          res = results[ref][:result]
          has_ref = res.is_a?(Hash) &&
                    (res[:type] || res['type']) && (res[:id] || res['id'])
          unless has_ref
            raise ArgumentError,
                  "batch[#{ref}] (#{results[ref][:command]}) no devolvió una " \
                  'referencia de entidad usable por $ref'
          end
          stringify_keys(res)
        else
          obj.each_with_object({}) { |(k, v), h| h[k] = resolve_refs(v, results, current_idx) }
        end
      when Array
        obj.map { |v| resolve_refs(v, results, current_idx) }
      else
        obj
      end
    end
  end
end
