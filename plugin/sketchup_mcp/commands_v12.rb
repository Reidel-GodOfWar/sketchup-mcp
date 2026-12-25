# commands_v12.rb — Comandos añadidos en v1.2.0: matrices de copias
# (lineal y radial), selección avanzada, cotas, planos de sección, estilos,
# sombras, opciones de renderizado, biblioteca de componentes y paginación
# (la paginación vive en list_entities, commands.rb).
#
# This software is released under the MIT License.

module SketchupMCP
  module Commands
    module_function

    # ------------------------------------------------------------------
    # Matrices de copias: columnas, vallas, escaleras, pilares alrededor
    # de una mesa redonda...
    # ------------------------------------------------------------------

    MAX_ARRAY_COPIES = 1000

    register('array_copy') do |args|
      require_args(args, 'entity_id', 'vector', 'count')
      entity = find_entity_by_any(args['entity_id'])
      count = args['count'].to_i
      raise ArgumentError, 'count debe ser >= 1' if count < 1
      raise ArgumentError, "count demasiado grande (máx. #{MAX_ARRAY_COPIES})" if count > MAX_ARRAY_COPIES
      vec = vec3(args['vector'])
      raise ArgumentError, 'El vector de desplazamiento no puede ser nulo' if vec.length == 0
      ents = entity.parent.entities
      copies = []
      count.times do |i|
        step = Geom::Vector3d.new(vec.x * (i + 1), vec.y * (i + 1), vec.z * (i + 1))
        copies << duplicate_entity(ents, entity, Geom::Transformation.translation(step))
      end
      {
        original: entity_ref(entity),
        copies: copies.map { |c| entity_ref(c) },
        count: copies.length
      }
    end

    register('array_copy_radial') do |args|
      require_args(args, 'entity_id', 'count')
      entity = find_entity_by_any(args['entity_id'])
      count = args['count'].to_i
      raise ArgumentError, 'count debe ser >= 1' if count < 1
      raise ArgumentError, "count demasiado grande (máx. #{MAX_ARRAY_COPIES})" if count > MAX_ARRAY_COPIES
      total = args['total_angle'].nil? ? 360.0 : num(args['total_angle'])
      raise ArgumentError, 'total_angle debe ser > 0' if total <= 0
      axis = args['axis'] ? vec3(args['axis']) : Geom::Vector3d.new(0, 0, 1)
      raise ArgumentError, 'El eje de rotación no puede ser nulo' if axis.length == 0
      center = args['center'] ? pt(args['center']) : ORIGIN
      ents = entity.parent.entities
      step_rad = total * Math::PI / 180.0 / count
      copies = []
      count.times do |i|
        tr = Geom::Transformation.rotation(center, axis, step_rad * (i + 1))
        copies << duplicate_entity(ents, entity, tr)
      end
      {
        original: entity_ref(entity),
        copies: copies.map { |c| entity_ref(c) },
        count: copies.length,
        total_angle: total
      }
    end

    # Vector 3D a partir de [x, y, z] o {x, y, z} (mismo contrato que pt()).
    def vec3(hash_or_array)
      if hash_or_array.is_a?(Array)
        Geom::Vector3d.new(num(hash_or_array[0]), num(hash_or_array[1]), num(hash_or_array[2]))
      elsif hash_or_array.is_a?(Hash)
        Geom::Vector3d.new(num(hash_or_array['x']), num(hash_or_array['y']), num(hash_or_array['z']))
      else
        raise ArgumentError, "Vector inválido: #{hash_or_array.inspect} (usa [x,y,z] o {x,y,z})"
      end
    end

    # Duplica un grupo o componente aplicándole una transformación adicional.
    # Las copias de grupos se insertan como instancias de componente (misma
    # geometría): es el único mecanismo que la Ruby API ofrece para copiar.
    def duplicate_entity(ents, entity, transform)
      unless entity.is_a?(Sketchup::ComponentInstance) || entity.is_a?(Sketchup::Group)
        raise ArgumentError,
              'Las matrices solo soportan grupos y componentes ' \
              '(agrupa la geometría primero con add_group o create_component_definition)'
      end
      defn = entity.respond_to?(:definition) ? entity.definition : nil
      raise ArgumentError, 'No se pudo obtener la definición de la entidad' if defn.nil?
      ents.add_instance(defn, transform * entity.transformation)
    end

    # ------------------------------------------------------------------
    # Selección avanzada (operaciones masivas)
    # ------------------------------------------------------------------

    SELECTABLE_TYPES = %w[
      group component_instance face edge text image dimension section_plane
    ].freeze

    # Recorre todas las entidades (incluidas anidadas) una sola vez por
    # entityID: una definición compartida por varias instancias no debe
    # duplicar sus entidades internas en el recorrido.
    def each_unique_entity
      seen = {}
      walk_entities(Sketchup.active_model.entities) do |e|
        key = eid(e)
        if key
          next if seen[key]
          seen[key] = true
        end
        yield e
      end
    end

    register('select_by_type') do |args|
      require_args(args, 'type')
      wanted = args['type'].to_s.downcase
      wanted = 'component_instance' if wanted == 'component'
      unless SELECTABLE_TYPES.include?(wanted)
        raise ArgumentError,
              "Tipo inválido: #{args['type']} (tipos válidos: #{SELECTABLE_TYPES.join(', ')})"
      end
      model = Sketchup.active_model
      sel = model.selection
      sel.clear unless args['add'] == true
      matched = 0
      each_unique_entity do |e|
        next unless entity_type_name(e) == wanted
        sel.add(e)
        matched += 1
      end
      { type: wanted, matched: matched, selected: sel.length }
    end

    register('select_by_layer') do |args|
      require_args(args, 'layer')
      model = Sketchup.active_model
      layer = model.layers.find { |l| l.name == args['layer'] }
      raise ArgumentError, "No se encontró la capa '#{args['layer']}' #{layers_hint(model)}" if layer.nil?
      sel = model.selection
      sel.clear unless args['add'] == true
      matched = 0
      each_unique_entity do |e|
        next unless e.respond_to?(:layer) && e.layer.name == args['layer']
        sel.add(e)
        matched += 1
      end
      { layer: layer.name, matched: matched, selected: sel.length }
    end

    register('select_by_bounds') do |args|
      require_args(args, 'min', 'max')
      bmin = pt(args['min'])
      bmax = pt(args['max'])
      partial = args['partial'] == true
      model = Sketchup.active_model
      sel = model.selection
      sel.clear unless args['add'] == true
      matched = 0
      each_unique_entity do |e|
        next unless e.respond_to?(:bounds) && e.bounds
        eb = e.bounds
        next if eb.respond_to?(:empty?) && eb.empty?
        next unless bounds_matches?(bmin, bmax, eb, partial)
        sel.add(e)
        matched += 1
      end
      {
        matched: matched, selected: sel.length, partial: partial,
        bounds: { min: [bmin.x, bmin.y, bmin.z], max: [bmax.x, bmax.y, bmax.z] }
      }
    end

    # partial=false: la entidad debe estar COMPLETAMENTE dentro de la caja.
    # partial=true: basta con que intersecte la caja.
    def bounds_matches?(bmin, bmax, eb, partial)
      emin = eb.min
      emax = eb.max
      if partial
        !(emax.x < bmin.x || emin.x > bmax.x ||
          emax.y < bmin.y || emin.y > bmax.y ||
          emax.z < bmin.z || emin.z > bmax.z)
      else
        emin.x >= bmin.x && emax.x <= bmax.x &&
          emin.y >= bmin.y && emax.y <= bmax.y &&
          emin.z >= bmin.z && emax.z <= bmax.z
      end
    end

    # ------------------------------------------------------------------
    # Cotas y planos de sección (documentación: plantas, cortes, alzados)
    # ------------------------------------------------------------------

    register('add_dimension') do |args|
      require_args(args, 'start', 'end')
      ents = container_entities(args)
      s = pt(args['start'])
      e = pt(args['end'])
      off = if args['offset']
              vec3(args['offset'])
            else
              Geom::Vector3d.new(0, 0, 12) # 12 pulgadas por encima, por defecto
            end
      dim = ents.add_dimension_linear(s, e, off)
      { type: 'dimension', id: eid(dim) }
    end

    register('add_section_plane') do |args|
      require_args(args, 'point')
      ents = container_entities(args)
      normal = args['normal'] ? vec3(args['normal']) : Geom::Vector3d.new(0, 0, 1)
      raise ArgumentError, 'La normal no puede ser nula' if normal.length == 0
      sp = ents.add_section_plane(pt(args['point']), normal)
      { type: 'section_plane', id: eid(sp) }
    end

    # ------------------------------------------------------------------
    # Estilos
    # ------------------------------------------------------------------

    register('list_styles') do |_args|
      styles = Sketchup.active_model.styles
      selected = styles.selected_style
      {
        styles: styles.to_a.map(&:name),
        selected: selected ? selected.name : nil,
        count: styles.to_a.length
      }
    end

    register('set_style') do |args|
      require_args(args, 'name')
      styles = Sketchup.active_model.styles
      style = styles.to_a.find { |s| s.name == args['name'] }
      if style.nil?
        names = styles.to_a.map(&:name)
        raise ArgumentError,
              "No se encontró el estilo '#{args['name']}' " \
              "(estilos disponibles: #{names.first(10).join(', ')}#{'…' if names.length > 10})"
      end
      styles.selected_style = style
      { style: style.name }
    end

    # ------------------------------------------------------------------
    # Sombras
    # ------------------------------------------------------------------

    SUN_KEYS = %w[
      SunJanuary1 SunFebruary1 SunMarch1 SunApril1 SunMay1 SunJune1
      SunJuly1 SunAugust1 SunSeptember1 SunOctober1 SunNovember1 SunDecember1
    ].freeze

    register('get_shadow_info') do |_args|
      si = Sketchup.active_model.shadow_info
      result = {}
      si.each_pair do |k, v|
        result[k] = v.is_a?(Time) ? v.strftime('%Y-%m-%d %H:%M:%S') : v
      end
      result
    end

    register('set_shadows') do |args|
      si = Sketchup.active_model.shadow_info
      if args.key?('enabled')
        si['ShadowsOn'] = args['enabled'] == true
      end
      if args.key?('time_seconds')
        secs = num(args['time_seconds'], -1)
        raise ArgumentError, 'time_seconds debe estar en [0, 86400)' if secs.negative? || secs >= 86_400
        si['TimeSeconds'] = secs
      elsif args.key?('time')
        si['TimeSeconds'] = parse_time_of_day(args['time'])
      end
      if args.key?('date')
        t = parse_date(args['date'])
        SUN_KEYS.each { |k| si[k] = t }
      end
      si['NorthAngle'] = num(args['north_angle']) if args.key?('north_angle')
      if args.key?('display_on_faces')
        si['DisplayOnAllFaces'] = args['display_on_faces'] == true
      end
      if args.key?('display_on_ground')
        si['DisplayOnGroundPlane'] = args['display_on_ground'] == true
      end
      {
        shadows_on: si['ShadowsOn'],
        time_seconds: si['TimeSeconds'],
        north_angle: si['NorthAngle'],
        display_on_faces: si['DisplayOnAllFaces'],
        display_on_ground: si['DisplayOnGroundPlane']
      }
    end

    def parse_time_of_day(str)
      parts = str.to_s.split(':').map { |p| p.to_i }
      unless parts.length.between?(2, 3)
        raise ArgumentError, "Hora inválida: #{str} (usa 'HH:MM' o 'HH:MM:SS')"
      end
      h = parts[0]
      m = parts[1]
      s = parts[2] || 0
      if h.negative? || h > 23 || m.negative? || m > 59 || s.negative? || s > 59
        raise ArgumentError, "Hora inválida: #{str} (usa 'HH:MM' o 'HH:MM:SS')"
      end
      h * 3600 + m * 60 + s
    end

    def parse_date(str)
      m = str.to_s.match(/\A(\d{4})-(\d{2})-(\d{2})\z/)
      raise ArgumentError, "Fecha inválida: #{str} (usa 'YYYY-MM-DD')" if m.nil?
      Time.local(m[1].to_i, m[2].to_i, m[3].to_i, 12, 0, 0)
    end

    # ------------------------------------------------------------------
    # Opciones de renderizado
    # ------------------------------------------------------------------

    register('get_rendering_options') do |_args|
      ro = Sketchup.active_model.rendering_options
      result = {}
      ro.each_pair do |k, v|
        result[k] = json_safe_value(v)
      end
      result
    end

    # Los valores de RenderingOptions pueden ser objetos (colores): se
    # conservan los tipos básicos y el resto se convierte a String.
    def json_safe_value(v)
      case v
      when TrueClass, FalseClass, Integer, Float, String, NilClass then v
      else v.respond_to?(:to_s) ? v.to_s : v
      end
    end

    register('set_rendering_options') do |args|
      require_args(args, 'options')
      unless args['options'].is_a?(Hash)
        raise ArgumentError, "'options' debe ser un objeto {clave: valor}"
      end
      ro = Sketchup.active_model.rendering_options
      applied = []
      failed = []
      args['options'].each do |k, v|
        begin
          ro[k.to_s] = v
          applied << k.to_s
        rescue StandardError => e
          failed << { key: k.to_s, error: "#{e.class}: #{e.message}" }
        end
      end
      { applied: applied, failed: failed }
    end

    # ------------------------------------------------------------------
    # Biblioteca de componentes (carpeta Components del usuario)
    # ------------------------------------------------------------------

    register('save_component') do |args|
      require_args(args, 'definition')
      model = Sketchup.active_model
      defn = model.definitions.find { |d| d.name == args['definition'] }
      if defn.nil?
        raise ArgumentError,
              "No se encontró la definición '#{args['definition']}' #{definitions_hint(model)}"
      end
      path = args['path']
      if path.nil?
        dir = Sketchup.find_support_file('Components') || File.join(Dir.home, 'Documents')
        safe = defn.name.gsub(%r{[^0-9A-Za-z_\-.]}, '_')
        path = File.join(dir, "#{safe}.skp")
      end
      # v1.6: política de rutas + sobrescritura explícita (AGENTS.md §7.7).
      Security::FilePolicy.check_write!(path,
                                        overwrite: args['overwrite'] == true,
                                        client: current_client)
      ok = false
      begin
        ok = defn.save_as(path)
      rescue StandardError
        ok = false
      end
      { saved: ok ? true : false, path: path, definition: defn.name }
    end

    register('load_component') do |args|
      require_args(args, 'path')
      raise ArgumentError, "El archivo no existe: #{args['path']}" unless File.exist?(args['path'])
      # v1.6: política de rutas de lectura (raíces, traversal, symlinks).
      Security::FilePolicy.check_read!(args['path'])
      model = Sketchup.active_model
      defn = nil
      begin
        defn = model.definitions.load_from_file(args['path'])
      rescue StandardError => e
        raise RuntimeError, "No se pudo cargar el componente: #{e.message}"
      end
      raise RuntimeError, "No se pudo cargar el componente de #{args['path']}" if defn.nil?
      result = { definition: defn.name, definition_id: defn.entityID }
      if args['position']
        tr = Geom::Transformation.translation(pt(args['position']))
        inst = model.entities.add_instance(defn, tr)
        result[:instance] = entity_ref(inst)
      end
      result
    end

    register('list_component_library') do |args|
      dir = args['dir'] || Sketchup.find_support_file('Components')
      raise ArgumentError, 'No se encontró la carpeta Components (proporciona dir)' if dir.nil?
      raise ArgumentError, "La carpeta no existe: #{dir}" unless Dir.exist?(dir)
      files = Dir.glob(File.join(dir, '**', '*.skp')).first(500).map { |f| f[dir.length + 1..] }.sort
      { dir: dir, count: files.length, components: files }
    end
  end
end
