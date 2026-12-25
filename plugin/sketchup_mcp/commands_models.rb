# commands_models.rb — Comandos multi-modelo y de estado del servidor (v1.4).
#
# Multi-modelo: SketchUp puede tener varios documentos abiertos en una misma
# instancia (multi-documento en macOS; en Windows según versión). La Ruby API
# NO ofrece un método documentado para cambiar el modelo activo: activate_model
# lo intenta por cascada (activate! / active_model= si existieran en la
# versión) y, si no es posible, explica cómo hacerlo (enfocar la ventana del
# modelo o abrirlo en esta instancia).
#
# This software is released under the MIT License.

module SketchupMCP
  module Commands
    module_function

    # ------------------------------------------------------------------
    # list_models: documentos abiertos en esta instancia de SketchUp
    # ------------------------------------------------------------------

    register('list_models') do |_args|
      models = if Sketchup.respond_to?(:models)
                 Sketchup.models.to_a
               else
                 [Sketchup.active_model]
               end
      active = Sketchup.active_model
      {
        models: models.each_with_index.map do |m, i|
          {
            index: i,
            title: m.title.to_s,
            path: m.path.to_s,
            active: m.equal?(active),
            modified: m.respond_to?(:modified?) ? m.modified? == true : false,
            entities_count: m.respond_to?(:entities) ? m.entities.to_a.length : 0
          }
        end,
        active_index: models.index { |m| m.equal?(active) } || 0,
        multi_document: Sketchup.respond_to?(:models),
        note: Sketchup.respond_to?(:models) ? nil :
                'Esta versión de SketchUp no expone Sketchup.models; ' \
                'solo se ve el modelo activo'
      }
    end

    # ------------------------------------------------------------------
    # activate_model: hacer activo otro documento abierto (best-effort)
    # ------------------------------------------------------------------

    register('activate_model') do |args|
      models = Sketchup.respond_to?(:models) ? Sketchup.models.to_a : [Sketchup.active_model]
      active = Sketchup.active_model
      index = args['index']
      title = args['title'].to_s
      path = args['path'].to_s

      target = nil
      if !index.nil?
        index = index.to_i
        raise ArgumentError,
              "Índice de modelo fuera de rango (0..#{models.length - 1}); " \
              'usa list_models para ver los documentos abiertos' unless index.between?(0, models.length - 1)
        target = models[index]
      elsif !title.empty? || !path.empty?
        target = models.find do |m|
          (!title.empty? && m.title.to_s == title) ||
            (!path.empty? && m.path.to_s == path)
        end
        raise ArgumentError,
              "No hay ningún documento abierto con título '#{title}' o ruta " \
              "'#{path}' (documentos: #{models.map { |m| m.title.to_s }.inspect})" if target.nil?
      else
        raise ArgumentError,
              "activate_model requiere 'index', 'title' o 'path' (consulta " \
              'list_models para ver los documentos abiertos)'
      end

      if target.equal?(active)
        { activated: true, already_active: true,
          title: target.title.to_s, path: target.path.to_s }
      else
        # Cascada best-effort: la API documentada no permite cambiar el
        # modelo activo; probamos los candidatos que han existido/existen
        # en algunas versiones antes de rendirnos con una guía accionable.
        if target.respond_to?(:activate!)
          target.activate!
        elsif Sketchup.respond_to?(:active_model=)
          Sketchup.active_model = target
        else
          raise ArgumentError,
                'Esta versión de SketchUp no permite cambiar el modelo activo ' \
                'por API. Opciones: 1) en multi-documento, haz clic en la ' \
                'ventana del modelo que quieres controlar (el plugin opera ' \
                'siempre sobre el modelo enfocado) y reintenta; 2) abre el ' \
                'archivo en ESTA instancia con open_model; 3) si cada modelo ' \
                'está en su propia instancia de SketchUp, ejecuta el servidor ' \
                'MCP en esa instancia (cada instancia tiene su propio puerto).'
        end
        now_active = Sketchup.active_model
        {
          activated: now_active.equal?(target),
          title: target.title.to_s,
          path: target.path.to_s,
          active_title: now_active.title.to_s
        }
      end
    end

    # ------------------------------------------------------------------
    # close_model: cerrar un documento (con protección de cambios sin guardar)
    # ------------------------------------------------------------------

    register('close_model') do |args|
      models = Sketchup.respond_to?(:models) ? Sketchup.models.to_a : [Sketchup.active_model]
      active = Sketchup.active_model
      force = args['force'] == true
      index = args['index']
      title = args['title'].to_s

      target = nil
      if !index.nil?
        index = index.to_i
        raise ArgumentError,
              "Índice de modelo fuera de rango (0..#{models.length - 1})" unless index.between?(0, models.length - 1)
        target = models[index]
      elsif !title.empty?
        target = models.find { |m| m.title.to_s == title }
        raise ArgumentError,
              "No hay ningún documento abierto con título '#{title}' " \
              "(documentos: #{models.map { |m| m.title.to_s }.inspect})" if target.nil?
      else
        target = active # sin argumentos: el modelo activo
      end

      if target.respond_to?(:modified?) && target.modified? && !force
        raise ArgumentError,
              "El documento '#{target.title}' tiene cambios sin guardar. " \
              'Guárdalo primero (save_model / save_model_as) o repite con ' \
              "force=true para descartarlos (close_model no pedirá confirmación)"
      end

      was_active = target.equal?(active)
      title = target.title.to_s
      # close(true): sin diálogos de UI (un prompt bloquearía el hilo
      # principal del plugin). En Windows mono-documento equivale a File/New,
      # igual que new_model.
      target.close(true)
      {
        closed: true,
        title: title,
        was_active: was_active,
        active_title: Sketchup.active_model.title.to_s,
        models_remaining: Sketchup.respond_to?(:models) ? Sketchup.models.to_a.length : 1
      }
    end

    # ------------------------------------------------------------------
    # get_server_status: estado TCP + HTTP del plugin (diagnóstico)
    # ------------------------------------------------------------------

    register('get_server_status') do |_args|
      server = SketchupMCP.server
      http = SketchupMCP.respond_to?(:http_server) ? SketchupMCP.http_server : nil
      {
        tcp: server ? server.status : { running: false },
        http: http ? http.status : { running: false },
        http_token_set: !SketchupMCP.load_setting('http_token', '').to_s.empty?,
        commands: Commands.names.length,
        # v1.6: estado de seguridad (sin secretos). El TCP ya incluye
        # auth_mode/sessions/security_clients dentro de tcp.status.
        http_client_id: Security.http_client_id,
        ruby_execute_enabled: Security.ruby_execute_enabled?,
        audit_ok: Security::Audit.ok,
        audit_path: File.join(Security.audit_dir, 'audit.jsonl'),
        versions: {
          plugin: SketchupMCP::VERSION,
          sketchup: Sketchup.version,
          ruby: RUBY_VERSION
        }
      }
    end
  end
end
