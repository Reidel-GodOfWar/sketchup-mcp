# commands_geometry.rb — Comandos de geometría y dibujo del plugin SketchUp MCP.
#
# This software is released under the MIT License.

module SketchupMCP
  module Commands
    module_function

    # ------------------------------------------------------------------
    # Herramientas de dibujo
    # ------------------------------------------------------------------

    register('draw_edge') do |args|
      require_args(args, 'start', 'end')
      ents = container_entities(args)
      edge = ents.add_line(
        pt(args['start']), pt(args['end'])
      )
      entity_ref(edge)
    end

    register('draw_face') do |args|
      require_args(args, 'points')
      ents = container_entities(args)
      pts = args['points'].map { |p| pt(p) }
      face = ents.add_face(pts)
      entity_ref(face)
    end

    register('draw_rectangle') do |args|
      require_args(args, 'origin', 'width', 'height')
      ents = container_entities(args)
      o = pt(args['origin'])
      w = num(args['width'])
      h = num(args['height'])
      normal_axis = args['plane'] || 'XY'
      pts = case normal_axis
            when 'XY' then [o, Geom::Point3d.new(o.x + w, o.y, o.z),
                            Geom::Point3d.new(o.x + w, o.y + h, o.z),
                            Geom::Point3d.new(o.x, o.y + h, o.z)]
            when 'XZ' then [o, Geom::Point3d.new(o.x + w, o.y, o.z),
                            Geom::Point3d.new(o.x + w, o.y, o.z + h),
                            Geom::Point3d.new(o.x, o.y, o.z + h)]
            when 'YZ' then [o, Geom::Point3d.new(o.x, o.y + w, o.z),
                            Geom::Point3d.new(o.x, o.y + w, o.z + h),
                            Geom::Point3d.new(o.x, o.y, o.z + h)]
            else raise ArgumentError, "Plano inválido: #{normal_axis} (usa XY, XZ o YZ)"
            end
      face = ents.add_face(pts)
      entity_ref(face)
    end

    register('draw_circle') do |args|
      require_args(args, 'center', 'radius')
      ents = container_entities(args)
      c = pt(args['center'])
      r = num(args['radius'])
      segments = args['segments'] ? args['segments'].to_i : 24
      normal = args['normal'] ? pt(args['normal']) : Geom::Vector3d.new(0, 0, 1)
      circle = ents.add_circle(c, normal, r, segments)
      face = ents.add_face(circle.to_a)
      entity_ref(face)
    end

    register('draw_arc') do |args|
      require_args(args, 'center', 'radius', 'start_angle', 'end_angle')
      ents = container_entities(args)
      c = pt(args['center'])
      r = num(args['radius'])
      a1 = num(args['start_angle'])
      a2 = num(args['end_angle'])
      segments = args['segments'] ? args['segments'].to_i : 12
      normal = args['normal'] ? pt(args['normal']) : Geom::Vector3d.new(0, 0, 1)
      arc = ents.add_arc(c, Geom::Vector3d.new(1, 0, 0), normal, r, a1, a2, segments)
      arc.map { |e| entity_ref(e) }
    end

    register('draw_polygon') do |args|
      require_args(args, 'center', 'radius', 'sides')
      ents = container_entities(args)
      c = pt(args['center'])
      r = num(args['radius'])
      sides = args['sides'].to_i
      raise ArgumentError, 'El polígono necesita al menos 3 lados' if sides < 3
      normal = args['normal'] ? pt(args['normal']) : Geom::Vector3d.new(0, 0, 1)
      polygon = ents.add_polygon(c, normal, r, sides)
      face = ents.add_face(polygon.to_a)
      entity_ref(face)
    end

    register('draw_text') do |args|
      require_args(args, 'point', 'text')
      ents = container_entities(args)
      text = ents.add_text(args['text'], pt(args['point']))
      text.height = num(args['height'], 24.0) if args['height']
      # Opciones de estilo (v1.2.0). font=/bold=/italic= pueden no estar
      # implementadas en versiones antiguas de SketchUp: se ignoran con
      # elegancia en lugar de romper el comando.
      if args['color'] && text.respond_to?(:color=)
        text.color = parse_color(args['color'])
      end
      if args['font'] && text.respond_to?(:font=)
        begin
          text.font = args['font'].to_s
        rescue NotImplementedError
          nil
        end
      end
      if args.key?('bold') && text.respond_to?(:bold=)
        begin
          text.bold = args['bold'] == true
        rescue NotImplementedError
          nil
        end
      end
      if args.key?('italic') && text.respond_to?(:italic=)
        begin
          text.italic = args['italic'] == true
        rescue NotImplementedError
          nil
        end
      end
      { type: 'text', id: text.entityID }
    end

    # ------------------------------------------------------------------
    # Herramientas de extrusión (push/pull)
    # ------------------------------------------------------------------

    register('push_pull') do |args|
      require_args(args, 'entity_id', 'distance')
      entity = find_entity_by_any(args['entity_id'])
      raise ArgumentError, 'push_pull requiere una cara' unless entity.is_a?(Sketchup::Face)
      distance = num(args['distance'])
      entity.pushpull(distance)
      entity_ref(entity)
    end

    register('extrude_face') do |args|
      require_args(args, 'entity_id', 'distance')
      entity = find_entity_by_any(args['entity_id'])
      raise ArgumentError, 'extrude_face requiere una cara' unless entity.is_a?(Sketchup::Face)
      distance = num(args['distance'])
      entity.reverse! if args['reverse'] # orienta la cara antes de extruir
      entity.pushpull(distance)
      entity_ref(entity)
    end

    register('get_model_stats') do |_args|
      model = Sketchup.active_model
      ents = model.entities.to_a
      counts = Hash.new(0)
      model.entities.to_a.each { |e| counts[entity_type_name(e)] += 1 }
      walk_all = lambda do |es, acc|
        es.to_a.each do |e|
          acc[:total] += 1
          # v1.10.1 (issue #4): ComponentInstance no responde a #entities;
          # se desciende también a instancias vía definition.entities para
          # que total_nested cuente el interior de los componentes.
          if SketchupMCP::Measurements::Api.group_or_instance?(e)
            walk_all.call(
              SketchupMCP::Measurements::Api.container_entities(e), acc)
          end
        end
      end
      acc = { total: 0 }
      walk_all.call(model.entities, acc)
      {
        top_level: ents.length,
        by_type: counts,
        total_nested: acc[:total]
      }
    end

    # ------------------------------------------------------------------
    # Sólidos primitivos (vía dibujo + pushpull)
    # ------------------------------------------------------------------

    register('add_box') do |args|
      require_args(args, 'origin', 'width', 'depth', 'height')
      ents = container_entities(args)
      o = pt(args['origin'])
      w = num(args['width'])
      d = num(args['depth'])
      h = num(args['height'])
      pts = [o,
             Geom::Point3d.new(o.x + w, o.y, o.z),
             Geom::Point3d.new(o.x + w, o.y + d, o.z),
             Geom::Point3d.new(o.x, o.y + d, o.z)]
      face = ents.add_face(pts)
      face.pushpull(h)
      entity_ref(face)
    end

    register('add_cylinder') do |args|
      require_args(args, 'center', 'radius', 'height')
      ents = container_entities(args)
      c = pt(args['center'])
      r = num(args['radius'])
      h = num(args['height'])
      segments = args['segments'] ? args['segments'].to_i : 24
      circle = ents.add_circle(c, Geom::Vector3d.new(0, 0, 1), r, segments)
      face = ents.add_face(circle.to_a)
      face.pushpull(h)
      entity_ref(face)
    end

    register('add_sphere') do |args|
      require_args(args, 'center', 'radius')
      ents = container_entities(args)
      c = pt(args['center'])
      r = num(args['radius'])
      segments = args['segments'] ? args['segments'].to_i : 24
      model = Sketchup.active_model
      # Crea la esfera como definición de componente (círculo rotado + followme)
      defn = model.definitions.add
      dents = defn.entities
      circle1 = dents.add_circle(c, Geom::Vector3d.new(0, 0, 1), r, segments)
      circle2 = dents.add_circle(c, Geom::Vector3d.new(0, 1, 0), r, segments)
      face = dents.add_face(circle2.to_a)
      face.followme(circle1)
      dents.erase_entities(circle1)
      defn.name = unique_definition_name('MCP Sphere')
      inst = ents.add_instance(defn, Geom::Transformation.new)
      entity_ref(inst)
    end

    register('add_cone') do |args|
      require_args(args, 'center', 'radius', 'height')
      ents = container_entities(args)
      c = pt(args['center'])
      r = num(args['radius'])
      h = num(args['height'])
      segments = args['segments'] ? args['segments'].to_i : 24
      model = Sketchup.active_model
      # Cono real: círculo base + perfil triangular barrido con followme.
      defn = model.definitions.add
      dents = defn.entities
      circle = dents.add_circle(c, Geom::Vector3d.new(0, 0, 1), r, segments)
      base_center = c
      apex = Geom::Point3d.new(c.x, c.y, c.z + h)
      # Perfil: del centro de la base al borde y subiendo a la punta.
      profile = [
        Geom::Point3d.new(c.x, c.y, c.z),
        Geom::Point3d.new(c.x + r, c.y, c.z),
        apex
      ]
      profile_face = dents.add_face(profile)
      profile_face.followme(circle)
      dents.erase_entities(circle)
      defn.name = unique_definition_name('MCP Cone')
      inst = ents.add_instance(defn, Geom::Transformation.new)
      entity_ref(inst)
    end

    def unique_definition_name(base)
      model = Sketchup.active_model
      name = base
      i = 1
      while model.definitions.any? { |d| d.name == name }
        name = "#{base} #{i}"
        i += 1
      end
      name
    end

    # ------------------------------------------------------------------
    # Transformaciones
    # ------------------------------------------------------------------

    register('move_entity') do |args|
      require_args(args, 'entity_id', 'vector')
      entity = find_entity_by_any(args['entity_id'])
      v = args['vector']
      vec = Geom::Vector3d.new(num(v['x']), num(v['y']), num(v['z']))
      ents = entity.parent.entities
      ents.transform_entities(Geom::Transformation.translation(vec), entity)
      entity_ref(entity)
    end

    register('rotate_entity') do |args|
      require_args(args, 'entity_id', 'axis', 'angle')
      entity = find_entity_by_any(args['entity_id'])
      a = args['axis']
      axis = Geom::Vector3d.new(num(a['x']), num(a['y']), num(a['z']))
      angle = num(args['angle'])
      origin = args['origin'] ? pt(args['origin']) : ORIGIN
      tr = Geom::Transformation.rotation(origin, axis, angle)
      entity.parent.entities.transform_entities(tr, entity)
      entity_ref(entity)
    end

    register('scale_entity') do |args|
      require_args(args, 'entity_id', 'scale')
      entity = find_entity_by_any(args['entity_id'])
      s = num(args['scale'])
      sx = args['x'] ? num(args['x']) : s
      sy = args['y'] ? num(args['y']) : s
      sz = args['z'] ? num(args['z']) : s
      origin = args['origin'] ? pt(args['origin']) : ORIGIN
      tr = Geom::Transformation.scaling(origin, sx, sy, sz)
      entity.parent.entities.transform_entities(tr, entity)
      entity_ref(entity)
    end

    register('mirror_entity') do |args|
      require_args(args, 'entity_id', 'axis')
      entity = find_entity_by_any(args['entity_id'])
      axis = args['axis'].to_s
      origin = args['origin'] ? pt(args['origin']) : ORIGIN
      tr = case axis
           when 'x' then Geom::Transformation.scaling(origin, -1, 1, 1)
           when 'y' then Geom::Transformation.scaling(origin, 1, -1, 1)
           when 'z' then Geom::Transformation.scaling(origin, 1, 1, -1)
           else raise ArgumentError, "Eje inválido: #{axis} (usa x, y o z)"
           end
      entity.parent.entities.transform_entities(tr, entity)
      entity_ref(entity)
    end

    # ------------------------------------------------------------------
    # Modificación de geometría
    # ------------------------------------------------------------------

    register('offset_face') do |args|
      require_args(args, 'entity_id', 'distance')
      entity = find_entity_by_any(args['entity_id'])
      raise ArgumentError, 'offset_face requiere una cara' unless entity.is_a?(Sketchup::Face)
      distance = num(args['distance'])
      result = entity.offset(num(distance))
      result ? entity_ref(result) : nil
    end

    register('delete_entity') do |args|
      require_args(args, 'entity_id')
      entity = find_entity_by_any(args['entity_id'])
      info = entity_ref(entity)
      entity.erase!
      { deleted: true, entity: info }
    end

    register('erase_entities') do |args|
      require_args(args, 'entity_ids')
      deleted = []
      args['entity_ids'].each do |ref|
        entity = find_entity_by_any(ref)
        deleted << entity_ref(entity)
        entity.erase!
      end
      { deleted: deleted.length, entities: deleted }
    end

    # ------------------------------------------------------------------
    # Ayudantes
    # ------------------------------------------------------------------

    def pt(hash_or_array)
      if hash_or_array.is_a?(Array)
        Geom::Point3d.new(num(hash_or_array[0]), num(hash_or_array[1]), num(hash_or_array[2]))
      elsif hash_or_array.is_a?(Hash)
        Geom::Point3d.new(num(hash_or_array['x']), num(hash_or_array['y']), num(hash_or_array['z']))
      else
        raise ArgumentError, "Punto inválido: #{hash_or_array.inspect}"
      end
    end

    # Devuelve las entities donde dibujar (modelo raíz o contenedor dado).
    def container_entities(args)
      if args['parent']
        parent = find_entity(args['parent'])
        if parent.respond_to?(:entities)
          parent.entities
        else
          Sketchup.active_model.entities
        end
      else
        Sketchup.active_model.entities
      end
    end
  end
end
