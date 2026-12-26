# commands_scene.rb — Comandos de escena, capas, materiales, componentes,
# cámara, selección, exportación y ejecución de Ruby.
#
# This software is released under the MIT License.

module SketchupMCP
  module Commands
    module_function

    # ------------------------------------------------------------------
    # Grupos y componentes
    # ------------------------------------------------------------------

    register('add_group') do |args|
      ents = container_entities(args)
      if args['entity_ids']
        entities = args['entity_ids'].map { |ref| find_entity_by_any(ref) }
        group = ents.add_group(entities)
      else
        group = ents.add_group
      end
      group.name = args['name'] if args['name']
      entity_ref(group)
    end

    register('add_component') do |args|
      require_args(args, 'definition')
      ents = container_entities(args)
      model = Sketchup.active_model
      defn = model.definitions.find { |d| d.name == args['definition'] }
      if defn.nil?
        paths = args['path'] ? [args['path']] : []
        if paths.empty?
          raise ArgumentError,
                "No se encontró la definición '#{args['definition']}' " \
                "#{definitions_hint(model)} " \
                '(proporciona path o usa create_component_definition)'
        end
        defn = model.definitions.load_from_file(paths.first)
      end
      transform = Geom::Transformation.new
      if args['position']
        p = args['position']
        transform = Geom::Transformation.translation(pt(p))
      end
      inst = ents.add_instance(defn, transform)
      entity_ref(inst)
    end

    register('create_component_definition') do |args|
      require_args(args, 'name')
      model = Sketchup.active_model
      if args['entity_ids']
        entities = args['entity_ids'].map { |ref| find_entity_by_any(ref) }
        defn = model.definitions.add(args['name'])
        # Mover geometría a la definición (add_group + move a definition no es
        # directo; se crea grupo y se convierte).
        ents = Sketchup.active_model.entities
        group = ents.add_group(entities)
        defn = group.to_component
        defn.name = args['name']
      else
        defn = model.definitions.add(args['name'])
      end
      { type: 'definition', id: defn.entityID, name: defn.name }
    end

    register('list_component_definitions') do |_args|
      model = Sketchup.active_model
      defs = model.definitions.reject { |d| d.image? }
      {
        definitions: defs.map do |d|
          { id: d.entityID, name: d.name, count: d.count, entities: d.entities.to_a.length }
        end,
        total: defs.length
      }
    end

    # ------------------------------------------------------------------
    # Capas
    # ------------------------------------------------------------------

    register('list_layers') do |_args|
      model = Sketchup.active_model
      {
        layers: model.layers.to_a.map do |l|
          { name: l.name, visible: l.visible?, color: l.color.to_s }
        end,
        active: model.active_layer.name
      }
    end

    register('add_layer') do |args|
      require_args(args, 'name')
      model = Sketchup.active_model
      layer = model.layers.add(args['name'])
      layer.visible = false if args['hidden'] == true
      { name: layer.name, visible: layer.visible? }
    end

    register('set_active_layer') do |args|
      require_args(args, 'name')
      model = Sketchup.active_model
      layer = model.layers.find { |l| l.name == args['name'] }
      raise ArgumentError, "No se encontró la capa '#{args['name']}' #{layers_hint(model)}" if layer.nil?
      model.active_layer = layer
      { active: layer.name }
    end

    register('set_layer_visibility') do |args|
      require_args(args, 'name', 'visible')
      model = Sketchup.active_model
      layer = model.layers.find { |l| l.name == args['name'] }
      raise ArgumentError, "No se encontró la capa '#{args['name']}' #{layers_hint(model)}" if layer.nil?
      layer.visible = args['visible'] == true
      { name: layer.name, visible: layer.visible? }
    end

    register('set_entity_layer') do |args|
      require_args(args, 'entity_id', 'layer')
      entity = find_entity_by_any(args['entity_id'])
      model = Sketchup.active_model
      layer = model.layers.find { |l| l.name == args['layer'] }
      raise ArgumentError, "No se encontró la capa '#{args['layer']}' #{layers_hint(model)}" if layer.nil?
      entity.layer = layer
      { entity: entity_ref(entity), layer: layer.name }
    end

    register('delete_layer') do |args|
      require_args(args, 'name')
      model = Sketchup.active_model
      layer = model.layers.find { |l| l.name == args['name'] }
      raise ArgumentError, "No se encontró la capa '#{args['name']}' #{layers_hint(model)}" if layer.nil?
      model.layers.remove(layer)
      { deleted: args['name'] }
    end

    # ------------------------------------------------------------------
    # Materiales
    # ------------------------------------------------------------------

    register('list_materials') do |_args|
      model = Sketchup.active_model
      {
        materials: model.materials.to_a.map do |m|
          { name: m.name, color: m.color ? m.color.to_s : nil, texture: m.texture ? m.texture.filename : nil }
        end,
        total: model.materials.to_a.length
      }
    end

    register('create_material') do |args|
      require_args(args, 'name')
      model = Sketchup.active_model
      mat = model.materials.add(args['name'])
      if args['color']
        mat.color = parse_color(args['color'])
      end
      if args['texture']
        mat.texture = args['texture']
      end
      { name: mat.name, color: mat.color ? mat.color.to_s : nil }
    end

    register('set_material') do |args|
      require_args(args, 'entity_id', 'material')
      entity = find_entity_by_any(args['entity_id'])
      model = Sketchup.active_model
      # v1.9 (corrección): este handler se despacha con handler.call y un
      # `return` dentro de un bloque lanza LocalJumpError en producción;
      # reestructurado con condicional (mismo contrato).
      if args['material'].nil? || args['material'].to_s.empty?
        entity.material = nil
        { entity: entity_ref(entity), material: nil }
      else
        mat = model.materials.find { |m| m.name == args['material'] }
        raise ArgumentError, "No se encontró el material '#{args['material']}' #{materials_hint(model)}" if mat.nil?
        entity.material = mat
        { entity: entity_ref(entity), material: mat.name }
      end
    end

    def parse_color(value)
      if value.is_a?(Array)
        Sketchup::Color.new(value[0].to_i, value[1].to_i, value[2].to_i)
      elsif value.is_a?(String) && value =~ /\A#?([0-9a-fA-F]{6})\z/
        hex = Regexp.last_match(1)
        Sketchup::Color.new(
          hex[0, 2].to_i(16), hex[2, 2].to_i(16), hex[4, 2].to_i(16)
        )
      elsif value.is_a?(String)
        Sketchup::Color.new(value)
      else
        raise ArgumentError, "Color inválido: #{value.inspect}"
      end
    end

    # Sugerencias en mensajes de error: ayudan a los modelos de IA
    # (en particular a los ligeros) a autocorregirse en el siguiente intento.
    def layers_hint(model)
      names = model.layers.to_a.map(&:name)
      "(capas disponibles: #{names.first(8).join(', ')}#{'…' if names.length > 8})"
    end

    def materials_hint(model)
      names = model.materials.to_a.map(&:name)
      return '(no hay materiales creados: usa create_material)' if names.empty?
      "(materiales disponibles: #{names.first(8).join(', ')}#{'…' if names.length > 8})"
    end

    def scenes_hint(model)
      names = model.pages.to_a.map(&:name)
      return '(no hay escenas: usa add_scene)' if names.empty?
      "(escenas disponibles: #{names.first(8).join(', ')}#{'…' if names.length > 8})"
    end

    def definitions_hint(model)
      names = model.definitions.reject { |d| d.image? }.map(&:name).reject(&:empty?)
      return '(no hay definiciones: usa create_component_definition)' if names.empty?
      "(definiciones disponibles: #{names.first(8).join(', ')}#{'…' if names.length > 8})"
    end

    # ------------------------------------------------------------------
    # Selección
    # ------------------------------------------------------------------

    register('get_selection') do |_args|
      model = Sketchup.active_model
      sel = model.selection
      {
        count: sel.length,
        entities: sel.to_a.map { |e| { id: eid(e), type: entity_type_name(e), name: entity_name_safe(e) } }
      }
    end

    register('select_entities') do |args|
      require_args(args, 'entity_ids')
      model = Sketchup.active_model
      sel = model.selection
      sel.clear
      args['entity_ids'].each do |ref|
        sel.add(find_entity_by_any(ref))
      end
      { count: sel.length }
    end

    register('clear_selection') do |_args|
      Sketchup.active_model.selection.clear
      { count: 0 }
    end

    # ------------------------------------------------------------------
    # Cámara y vista
    # ------------------------------------------------------------------

    register('get_camera') do |_args|
      cam = Sketchup.active_model.active_view.camera
      {
        eye: [cam.eye.x, cam.eye.y, cam.eye.z],
        target: [cam.target.x, cam.target.y, cam.target.z],
        up: [cam.up.x, cam.up.y, cam.up.z],
        fov: cam.fov,
        perspective: cam.perspective?
      }
    end

    register('set_camera') do |args|
      require_args(args, 'eye', 'target')
      view = Sketchup.active_model.active_view
      cam = Sketchup::Camera.new(
        pt(args['eye']), pt(args['target']),
        args['up'] ? pt(args['up']) : Geom::Vector3d.new(0, 0, 1),
        args['perspective'] != false,
        args['fov'] ? num(args['fov']) : 35.0
      )
      view.camera = cam
      { set: true }
    end

    register('zoom_extents') do |_args|
      view = Sketchup.active_model.active_view
      view.zoom_extents
      { zoomed: true }
    end

    register('get_view_screenshot') do |args|
      view = Sketchup.active_model.active_view
      path = File.join(Dir.tmpdir, 'sketchup_mcp_view.png')
      width = args['width'] ? args['width'].to_i : 0   # 0 = tamaño actual de la vista
      height = args['height'] ? args['height'].to_i : 0
      ok = view.write_image(path, width, height, true)
      raise RuntimeError, 'No se pudo generar la captura' unless ok && File.exist?(path)
      { path: path } # el servidor MCP lo lee y lo devuelve como imagen base64
    end

    # ------------------------------------------------------------------
    # Escenas (pages)
    # ------------------------------------------------------------------

    register('list_scenes') do |_args|
      model = Sketchup.active_model
      {
        scenes: model.pages.to_a.map(&:name),
        active: model.pages.selected_page ? model.pages.selected_page.name : nil
      }
    end

    register('add_scene') do |args|
      require_args(args, 'name')
      model = Sketchup.active_model
      page = model.pages.add(args['name'])
      { name: page.name }
    end

    register('update_scene') do |args|
      require_args(args, 'name')
      model = Sketchup.active_model
      page = model.pages.find { |p| p.name == args['name'] }
      raise ArgumentError, "No se encontró la escena '#{args['name']}' #{scenes_hint(model)}" if page.nil?
      model.pages.selected_page = page
      { updated: page.name }
    end

    # ------------------------------------------------------------------
    # Archivos: nuevo / abrir / guardar / exportar / importar
    # ------------------------------------------------------------------

    # v1.5.1: política de documentos modificados. La detección anterior
    # (modified? && !path.empty?) ignoraba los documentos nuevos que nunca
    # se guardaron (sin ruta) — justo los que más se pierden. Ahora basta
    # model.modified?: cubre ambos casos y cierra con force=true sin
    # diálogos bloqueantes (la política de close_model v1.4).
    def unsaved_changes?(model)
      model.respond_to?(:modified?) ? model.modified? == true : false
    end

    # Mensaje accionable común: el cliente puede guardar o descartar a
    # sabiendas, pero NUNCA se descarta en silencio (v1.5.1).
    def refuse_if_unsaved!(model, action, args)
      return false unless unsaved_changes?(model)
      return true if args['discard_changes'] == true
      raise ArgumentError,
            "El modelo actual '#{model.title}' tiene cambios sin guardar y se " \
            "perderían al #{action}. Guárdalo primero (save_model si ya tiene " \
            'ruta, save_model_as con path si no) o repite con discard_changes=true ' \
            'para confirmar el DESCARTE. El plugin no abre diálogos de ' \
            'confirmación desde el servidor MCP (bloquearían SketchUp).'
    end

    register('new_model') do |args|
      model = Sketchup.active_model
      unsaved = unsaved_changes?(model)
      refuse_if_unsaved!(model, 'crear un modelo nuevo', args)
      Sketchup.template = args['template'] if args['template']
      model.close(true) # cierra el actual y deja un modelo nuevo sin título
      fresh = Sketchup.active_model
      {
        created: true,
        title: fresh.title,
        path: fresh.path,
        template_set: !args['template'].nil?,
        had_unsaved_changes: unsaved,
        discarded_changes: unsaved
      }
    end

    register('open_model') do |args|
      require_args(args, 'path')
      raise ArgumentError, "El archivo no existe: #{args['path']}" unless File.exist?(args['path'])
      # v1.6: política de rutas (raíces de lectura, traversal/symlinks).
      Security::FilePolicy.check_read!(args['path'])
      model = Sketchup.active_model
      unsaved = unsaved_changes?(model)
      # Sketchup.open_file cierra el modelo actual sin confirmación; desde
      # v1.5.1 se exige discard_changes explícito si hay cambios sin guardar.
      refuse_if_unsaved!(model, "abrir '#{args['path']}'", args)
      opened = Sketchup.open_file(args['path'])
      { opened: !opened.nil?, path: args['path'],
        had_unsaved_changes: unsaved, discarded_changes: unsaved }
    end

    register('save_model') do |_args|
      model = Sketchup.active_model
      if model.path.empty?
        # v1.5.1: nunca abrir UI.savepanel desde el servidor — un panel modal
        # bloquearía el hilo principal con SketchUp a la espera de un usuario
        # que quizá no está delante (el mismo interbloqueo del ping de v1.5,
        # corregido allí, se reproduciría aquí en llamadas remotas).
        raise ArgumentError,
              'Este modelo nunca se ha guardado y no tiene ruta asignada. ' \
              'Usa save_model_as con un path explícito (p. ej. ' \
              "C:\\Users\\tu_usuario\\Documentos\\proyecto.skp en Windows o " \
              '/home/usuario/proyecto.skp en macOS/Linux); save_model no abre ' \
              'diálogos de archivo desde el servidor MCP'
      end
      model.save
      { saved: true, path: model.path }
    end

    register('save_model_as') do |args|
      require_args(args, 'path')
      model = Sketchup.active_model
      # v1.6: política de rutas + sobrescritura explícita (files.overwrite).
      Security::FilePolicy.check_write!(args['path'],
                                        overwrite: args['overwrite'] == true,
                                        client: current_client)
      model.save_as(args['path'])
      { saved: true, path: model.path }
    end

    register('export_model') do |args|
      require_args(args, 'path')
      model = Sketchup.active_model
      Security::FilePolicy.check_write!(args['path'],
                                        overwrite: args['overwrite'] == true,
                                        client: current_client)
      ext = File.extname(args['path']).downcase
      # model.export soporta según versión: .dae, .dwg, .dxf, .ifc, .obj,
      # .stl, .wrl, .x3d, .fbx, .3ds... (stl/obj pueden requerir opciones).
      options = nil
      if ext == '.stl'
        # Exportar como sólido ayuda a la impresión 3D.
        options = { selection_only: false }
      end
      ok = model.export(args['path'], options)
      { exported: ok == true || ok.to_s == 'true', path: args['path'], format: ext }
    end

    register('import_file') do |args|
      require_args(args, 'path')
      Security::FilePolicy.check_read!(args['path'])
      model = Sketchup.active_model
      status = model.import(args['path'])
      { imported: status, path: args['path'] }
    end

    # ------------------------------------------------------------------
    # Ejecución de Ruby (poder total, usar con cuidado)
    # ------------------------------------------------------------------

    # v1.6: además del permiso ruby.execute del cliente (comprobado en
    # dispatch), requiere la activación LOCAL explícita del usuario
    # (preferencia estricta, fallo cerrado) y audita cada llamada con el
    # hash del código — sin almacenar el código completo por defecto.
    register('execute_ruby') do |args|
      require_args(args, 'code')
      unless Security.ruby_execute_enabled?
        Security::Audit.record('ruby.denied',
          client: current_client ? current_client['id'] : nil,
          reason: 'activacion local ausente')
        raise SecurityError,
              'execute_ruby está BLOQUEADO. El usuario debe activarlo ' \
              'localmente en SketchUp: Extensiones → SketchUp MCP → ' \
              'Seguridad y clientes → «execute_ruby: BLOQUEADO — activar ' \
              '(modo desarrollador)». Prevé que no hay sandbox real. Para ' \
              'casos recurrentes, docs/RECETAS_RUBY.md.'
      end
      code = args['code'].to_s
      result = eval(code, TOPLEVEL_BINDING, 'MCP execute_ruby')
      Security::Audit.record('ruby.executed',
        client: current_client ? current_client['id'] : nil,
        code_sha256: Security.sha256_hex(code), code_len: code.length)
      { result: result.is_a?(String) ? result : result.inspect }
    end

    # ------------------------------------------------------------------
    # Deshacer / rehacer
    # ------------------------------------------------------------------

    register('undo') do |_args|
      # Acciones por nombre (documentadas en la API): multiplataforma,
      # sin depender de IDs de menú de Windows.
      Sketchup.send_action('editUndo')
      { undone: true }
    end

    register('redo') do |_args|
      Sketchup.send_action('editRedo')
      { redone: true }
    end
  end
end
