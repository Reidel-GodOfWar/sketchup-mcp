# commands.rb — Registro y comandos del plugin SketchUp MCP.
#
# Cada comando es una función que recibe un Hash de argumentos (ya parseado
# del JSON) y devuelve un valor serializable a JSON. Se ejecutan SIEMPRE en
# el hilo principal de SketchUp, dentro de una operación deshacible.
#
# This software is released under the MIT License.

require File.join(File.dirname(__FILE__), 'json_min')

module SketchupMCP
  module Commands
    @handlers = {}

    module_function

    def register(name, &block)
      @handlers[name.to_s] = block
    end

    def handler(name)
      @handlers[name.to_s]
    end

    def names
      @handlers.keys.sort
    end

    # ------------------------------------------------------------------
    # Utilidades internas
    # ------------------------------------------------------------------

    def require_args(args, *keys)
      keys.each do |k|
        raise ArgumentError, "Falta el argumento '#{k}'" unless args.key?(k.to_s)
      end
    end

    def num(val, default = 0.0)
      return default if val.nil?
      val.is_a?(Numeric) ? val : default
    end

    # v1.9: normaliza referencias {type, id, ...}: llegan del protocolo
    # JSON (claves de cadena) y de llamadas INTERNAS del plugin —
    # entity_ref devuelve símbolos y create_opening, por ejemplo, resuelve
    # su propio resultado con find_entity(sub['result']).
    def entity_ref_args(ref)
      out = {}
      ref.each do |k, v|
        out[k.to_s] = v.is_a?(Hash) ? entity_ref_args(v) : v
      end
      out
    end

    # Resuelve una entidad por entity_id: {model, entities, definition...}
    def find_entity(entity_id)
      model = Sketchup.active_model
      entity_id = entity_ref_args(entity_id) if entity_id.is_a?(Hash)
      case entity_id['type']
      when 'model' then model
      when 'entities'
        container = find_entity(entity_id['parent'])
        container.respond_to?(:entities) ? container.entities : nil
      when 'group'
        # v1.9: además de por entityID, un grupo puede referirse por
        # NOMBRE (entity_ref lo incluye; un cliente que devuelva la ref
        # sin id debe seguir resolviendo). Primero id (más preciso),
        # luego nombre si el id no resuelve.
        g = resolve_group(model, entity_id['id'])
        if g.nil? && entity_id['name'] && !entity_id['name'].to_s.empty?
          walk_entities(model.entities) do |e|
            if e.is_a?(Sketchup::Group) && e.name == entity_id['name']
              g = e
              break
            end
          end
        end
        g
      when 'component'
        container = entity_id['parent'] ? find_entity(entity_id['parent']) : model
        ents = container.respond_to?(:entities) ? container.entities : model.entities
        ents.to_a.find { |e| e.is_a?(Sketchup::ComponentInstance) && eid(e) == entity_id['id'] }
      when 'definition'
        model.definitions.find { |d| d.entityID == entity_id['id'] } ||
          model.definitions.find { |d| d.name == entity_id['name'] }
      when 'face', 'edge', 'text', 'dimension', 'section_plane', 'image'
        # entidades simples: búsqueda por entityID + tipo en cualquier nivel
        # (las devuelve entity_ref y, desde v1.3.0, los $ref de batch)
        wanted = entity_id['type']
        found = nil
        walk_entities(model.entities) do |e|
          if eid(e) == entity_id['id'] && entity_type_name(e) == wanted
            found = e
            break
          end
        end
        found
      else
        raise ArgumentError, "Tipo de entidad desconocido: #{entity_id['type']}"
      end
    end

    # Busca un grupo por entityID en cualquier nivel de anidamiento.
    def resolve_group(model, id)
      found = nil
      walk_entities(model.entities) do |e|
        next unless e.is_a?(Sketchup::Group)
        if e.entityID == id
          found = e
          break
        end
      end
      found
    end

    def walk_entities(ents, &block)
      ents.to_a.each do |e|
        block.call(e)
        # v1.10.1 (issue #4): ComponentInstance no responde a #entities;
        # sus hijos viven en definition.entities. Se desciende también a
        # instancias (Api.container_entities) para que «cualquier nivel de
        # anidamiento» incluya el interior de los componentes.
        if SketchupMCP::Measurements::Api.group_or_instance?(e)
          walk_entities(
            SketchupMCP::Measurements::Api.container_entities(e), &block)
        end
      end
    end

    def eid(entity)
      entity.respond_to?(:entityID) ? entity.entityID : nil
    end

    def entity_ref(entity)
      if entity.is_a?(Sketchup::Group)
        { type: 'group', id: entity.entityID, name: entity.name }
      elsif entity.is_a?(Sketchup::ComponentInstance)
        { type: 'component', id: entity.entityID, name: entity.name,
          definition: entity.definition.name }
      elsif entity.is_a?(Sketchup::Edge)
        { type: 'edge', id: entity.entityID }
      elsif entity.is_a?(Sketchup::Face)
        { type: 'face', id: entity.entityID }
      elsif defined?(Sketchup::Dimension) && entity.is_a?(Sketchup::Dimension)
        { type: 'dimension', id: entity.entityID }
      elsif defined?(Sketchup::SectionPlane) && entity.is_a?(Sketchup::SectionPlane)
        { type: 'section_plane', id: entity.entityID }
      else
        { type: entity.class.name.split('::').last.downcase, id: entity.entityID }
      end
    end

    def bounds_to_h(bounds)
      {
        min: [bounds.min.x, bounds.min.y, bounds.min.z],
        max: [bounds.max.x, bounds.max.y, bounds.max.z]
      }
    end

    def point3d(args, prefix = '')
      k = prefix.to_s
      Geom::Point3d.new(
        num(args[k + 'x']), num(args[k + 'y']), num(args[k + 'z'])
      )
    end

    # Convierte unidades del modelo a metros si el modelo usa otra unidad.
    def to_meters(v)
      v / Sketchup.active_model.options['UnitsOptions']['LengthUnitConversion'] 
    rescue StandardError
      v
    end

    # v1.6: cliente autenticado del comando en curso (para políticas de
    # archivos y auditoría desde dentro de los handlers).
    def current_client
      req = Server.current_request
      req && req.client
    end

    # ------------------------------------------------------------------
    # COMANDOS: contexto del modelo
    # ------------------------------------------------------------------

    register('ping') do |_args|
      { pong: true, time: Time.now.to_f }
    end

    register('get_context') do |_args|
      model = Sketchup.active_model
      {
        title: model.title,
        path: model.path,
        description: model.description,
        units: model.options['UnitsOptions']['LengthUnit'] ,
        entities_count: model.entities.to_a.length,
        selection_count: model.selection.length,
        layers: model.layers.to_a.map(&:name),
        active_layer: model.active_layer.name,
        definitions_count: model.definitions.length,
        modified: model.modified?
      }
    end

    register('get_units') do |_args|
      opts = Sketchup.active_model.options['UnitsOptions']
      {
        length_unit: opts['LengthUnit'],
        precision: opts['LengthPrecision'],
        length_unit_conversion: opts['LengthUnitConversion'],
        format: opts['LengthFormat']
      }
    end

    register('list_entities') do |args|
      parent = args['parent'] ? find_entity(args['parent']) : Sketchup.active_model
      ents = parent.respond_to?(:entities) ? parent.entities : Sketchup.active_model.entities
      limit = args['limit'] ? args['limit'].to_i : 200
      raise ArgumentError, 'limit debe ser >= 1' if limit < 1
      total = ents.to_a.length
      remaining = ents.to_a
      if args['after']
        cursor = args['after'].to_i
        idx = remaining.index { |e| eid(e) == cursor }
        if idx.nil?
          raise ArgumentError,
                "El cursor 'after' (#{cursor}) no existe en este contenedor " \
                '(¿cambió el modelo? vuelve a listar desde el principio)'
        end
        remaining = remaining[(idx + 1)..] || []
      end
      page = remaining.first(limit)
      items = page.map do |e|
        {
          id: eid(e),
          type: entity_type_name(e),
          name: entity_name_safe(e),
          definition: e.respond_to?(:definition) ? e.definition.name : nil,
          hidden: e.respond_to?(:visible?) ? !e.visible? : nil,
          layer: e.respond_to?(:layer) ? e.layer.name : nil
        }
      end
      more = remaining.length > limit
      {
        entities: items,
        total: total,
        truncated: more,
        next_cursor: more && !page.empty? ? eid(page.last) : nil
      }
    end

    def entity_type_name(e)
      if e.is_a?(Sketchup::Group) then 'group'
      elsif e.is_a?(Sketchup::ComponentInstance) then 'component_instance'
      elsif e.is_a?(Sketchup::Face) then 'face'
      elsif e.is_a?(Sketchup::Edge) then 'edge'
      elsif defined?(Sketchup::Text) && e.is_a?(Sketchup::Text) then 'text'
      elsif defined?(Sketchup::Dimension) && e.is_a?(Sketchup::Dimension) then 'dimension'
      elsif defined?(Sketchup::SectionPlane) && e.is_a?(Sketchup::SectionPlane) then 'section_plane'
      elsif e.is_a?(Sketchup::Image) then 'image'
      elsif e.respond_to?(:typename) then e.typename.downcase
      else e.class.name.split('::').last.downcase
      end
    end

    def entity_name_safe(e)
      e.respond_to?(:name) ? (e.name || '') : ''
    end

    register('get_entity_info') do |args|
      require_args(args, 'entity_id')
      entity = find_entity_by_any(args['entity_id'])
      info = {
        id: eid(entity),
        type: entity_type_name(entity),
        name: entity_name_safe(entity),
        layer: entity.respond_to?(:layer) ? entity.layer.name : nil,
        hidden: entity.respond_to?(:visible?) ? !entity.visible? : nil,
        locked: entity.respond_to?(:locked?) ? entity.locked? : nil
      }
      if entity.respond_to?(:definition)
        info[:definition] = entity.definition.name
        info[:definition_id] = entity.definition.entityID
      end
      if entity.respond_to?(:bounds) && entity.bounds
        info[:bounds] = bounds_to_h(entity.bounds)
      end
      if entity.is_a?(Sketchup::Face)
        info[:area] = entity.area
        info[:normal] = [entity.normal.x, entity.normal.y, entity.normal.z]
        pts = entity.outer_loop.vertices.map { |v| [v.position.x, v.position.y, v.position.z] }
        info[:vertices] = pts
      end
      if entity.is_a?(Sketchup::Edge)
        info[:length] = entity.length
        info[:start] = [entity.start.position.x, entity.start.position.y, entity.start.position.z]
        info[:end_pt] = [entity.end.position.x, entity.end.position.y, entity.end.position.z]
      end
      if entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
        # v1.10.1 (issue #4): ComponentInstance no responde a #entities;
        # los hijos viven en definition.entities.
        info[:entities_count] = SketchupMCP::Measurements::Api
                                 .container_entities(entity).to_a.length
        t = entity.transformation
        info[:transformation] = {
          translation: [t.to_a[12], t.to_a[13], t.to_a[14]],
          scale: [t.xscale, t.yscale, t.zscale]
        }
      end
      info
    end

    # Encuentra una entidad por entityID (número) o referencia {type,id}.
    # v1.9: una referencia que NO resuelve lanza error claro — devolver nil
    # en silencio producía fallos confusos aguas abajo (p. ej. "necesita un
    # muro que sea grupo" cuando el problema era un entityID ya borrado).
    def find_entity_by_any(ref)
      return ref if ref.is_a?(Sketchup::Entity)
      if ref.is_a?(Hash)
        entity = find_entity(ref)
        if entity.nil?
          raise ArgumentError,
                "No se encontró la entidad referida por #{ref.inspect} " \
                '(¿se borró o se reemplazó por una operación booleana? ' \
                'vuelve a listar el modelo con list_entities)'
        end
        return entity
      end
      id = ref.to_i
      model = Sketchup.active_model
      result = nil
      walk_entities(model.entities) do |e|
        if eid(e) == id
          result = e
          break
        end
      end
      raise ArgumentError, "No se encontró la entidad #{ref}" if result.nil?
      result
    end
  end
end

require File.join(File.dirname(__FILE__), 'commands_geometry')
require File.join(File.dirname(__FILE__), 'commands_scene')
require File.join(File.dirname(__FILE__), 'commands_extras')
require File.join(File.dirname(__FILE__), 'commands_v12')
require File.join(File.dirname(__FILE__), 'commands_booleans')
require File.join(File.dirname(__FILE__), 'commands_models')
require File.join(File.dirname(__FILE__), 'commands_security')
require File.join(File.dirname(__FILE__), 'commands_measurements')
require File.join(File.dirname(__FILE__), 'commands_reports')
require File.join(File.dirname(__FILE__), 'commands_architectural')
require File.join(File.dirname(__FILE__), 'commands_audit')
