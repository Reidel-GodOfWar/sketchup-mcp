# commands_audit.rb — Auditoría y reparación geométrica (v1.9.0).
#
# Doce comandos (ROADMAP §9.3 + estado del motor §9.2):
#
#   Lectura (NO modifican el modelo, criterio de aceptación v1.9):
#     validate_model · validate_solids · find_open_edges ·
#     find_duplicate_geometry · find_unclassified_entities ·
#     find_unused_components · find_unassigned_materials ·
#     inspect_model_structure · analyze_model_complexity ·
#     preview_operation
#
#   Reparación (solo con autorización explícita; deshacible):
#     repair_model
#
#   Estado del motor booleano (§9.2):
#     get_boolean_engine_status
#
# Contratos:
#   • Las auditorías son de SOLO LECTURA: ningún comando de esta familia
#     toca el modelo. repair_model solo actúa con authorize=true, y sus
#     acciones se ejecutan dentro de la operación deshacible del propio
#     despacho (un Ctrl+Z devuelve todo).
#   • repair_model SIN authorize devuelve exactamente el mismo plan que
#     preview_operation (alcance, afectados y reversibilidad) más la
#     instrucción de autorización.
#   • Los recorridos deduplican por entityID: una definición compartida
#     por varias instancias se audita UNA vez (su geometría interna no
#     depende de la instancia que la referencie).
#
# This software is released under the MIT License.

require File.join(File.dirname(__FILE__), 'solid_ops')

module SketchupMCP
  module Commands
    module_function

    MAX_AUDIT_ISSUES = 100        # issues devueltos por validate_model
    MAX_AUDIT_ENTITIES = 100     # elementos por lista de auditoría
    MAX_STRUCTURE_NODES = 200    # nodos del árbol de inspect_model_structure
    MAX_STRUCTURE_DEPTH = 10
    AUDIT_MAX_WALK = 10_000      # techo del recorrido (protección)
    TINY_EDGE_IN = 0.01          # 0,01 in ≈ 0,25 mm: arista casi puntual
    DEGENERATE_AREA_IN2 = 1e-9
    MAX_EXPLOSION = 20_000       # instancias × entidades internas
    REPAIR_OPERATIONS = %w[
      purge_unused_definitions purge_unused_materials
      apply_classification_suggestions delete_entities
    ].freeze

    # ------------------------------------------------------------------
    # Recorridos comunes
    # ------------------------------------------------------------------

    def audit_container?(e)
      (defined?(Sketchup::Group) && e.is_a?(Sketchup::Group)) ||
        (defined?(Sketchup::ComponentInstance) && e.is_a?(Sketchup::ComponentInstance))
    end

    # Recorrido BFS con deduplicación por entityID. Cede (entidad, nivel).
    # No desciende más de MAX_STRUCTURE_DEPTH niveles ni recorre más de
    # AUDIT_MAX_WALK entidades.
    def audit_walk(include_hidden: false)
      model = Sketchup.active_model
      seen = {}
      queue = [[model.entities, 0]]
      walked = 0
      until queue.empty?
        ents, depth = queue.shift
        ents.to_a.each do |e|
          next if !include_hidden && e.respond_to?(:visible?) && !e.visible?
          key = eid(e)
          next if key && seen.key?(key)
          seen[key] = true if key
          walked += 1
          break if walked > AUDIT_MAX_WALK
          yield(e, depth)
          if audit_container?(e) && depth < MAX_STRUCTURE_DEPTH
            # v1.10.1 (issue #4): ComponentInstance no responde a
            # #entities; sus hijos viven en definition.entities.
            queue << [SketchupMCP::Measurements::Api.container_entities(e),
                       depth + 1]
          end
        end
        break if walked > AUDIT_MAX_WALK
      end
    end

    # Auditoría de solidez de un contenedor (misma técnica que valida los
    # resultados booleanos desde v1.5.1). Un contenedor de sub-grupos sin
    # caras directas (p. ej. la habitación de create_room) es
    # ORGANIZATIVO: se auditan sus hijos, no él.
    def audit_solid(entity)
      faces = SolidOps.extract_faces(entity, "'#{entity_name_safe(entity)}'")
      tol = [SolidOps.faces_diagonal(faces) * 1e-6, 1e-5].max
      tol = 1e-2 if tol > 1e-2
      prepared = SolidOps.prepare_faces(faces)
      SolidOps.normalize_orientation!(prepared)
      {
        faces: prepared.length,
        manifold: SolidOps.shell_closed?(prepared, tol),
        volume: SolidOps.shell_volume(prepared),
        bounds: SolidOps.faces_bounds(prepared),
        open_edges: SolidOps.open_edges(prepared, tol)
      }
    rescue ArgumentError => e
      children = entity.respond_to?(:entities) ? entity.entities.to_a : []
      if children.any? && children.none? { |c| c.is_a?(Sketchup::Face) }
        { container: true }
      else
        { error: e.message }
      end
    end

    def audit_ref(e)
      ref = entity_ref(e)
      ref[:name] = entity_name_safe(e) unless ref[:name]
      ref
    end

    def audit_meta(e)
      SketchupMCP::Measurements::Classification.metadata(e)
    end

    # ------------------------------------------------------------------
    # Solidez y aristas abiertas
    # ------------------------------------------------------------------

    register('validate_solids') do |args|
      include_hidden = args['include_hidden'] == true
      limit = args['limit'] ? args['limit'].to_i : 50
      raise ArgumentError, 'limit debe ser >= 1' if limit < 1
      solids = []
      non_solids = []
      containers = 0
      organizational = 0
      empty = 0
      errors = []
      audit_walk(include_hidden: include_hidden) do |e, _depth|
        next unless audit_container?(e)
        containers += 1
        info = audit_solid(e)
        if info[:container]
          organizational += 1
          next
        end
        if info[:error]
          empty += 1
          errors << { entity: audit_ref(e), error: info[:error] } if errors.length < limit
          next
        end
        entry = {
          entity: audit_ref(e),
          name: entity_name_safe(e),
          classification: audit_meta(e)['classification'],
          faces: info[:faces],
          manifold: info[:manifold],
          volume: info[:volume].round(9),
          open_edge_count: info[:open_edges].length
        }
        if info[:manifold] && info[:volume].abs > 1e-9
          solids << entry
        else
          non_solids << entry
        end
      end
      {
        tool: 'validate_solids',
        containers: containers,
        solids: solids.length,
        non_solids: non_solids.length,
        organizational: organizational,
        empty_containers: empty,
        solids_list: solids.first(limit),
        non_solids_list: non_solids.first(limit),
        extraction_errors: errors.first(limit),
        truncated: non_solids.length + solids.length > limit * 2,
        model_modified: false
      }
    end

    register('find_open_edges') do |args|
      include_hidden = args['include_hidden'] == true
      limit = args['limit'] ? args['limit'].to_i : 50
      raise ArgumentError, 'limit debe ser >= 1' if limit < 1
      sections = []
      total = 0
      truncated = false
      # Sección 1: caras sueltas en la raíz del modelo (bocetos 2D: se
      # informan como contexto, sin juicio de solidez)
      model = Sketchup.active_model
      root_faces = model.entities.to_a.select { |e| e.is_a?(Sketchup::Face) }
      unless root_faces.empty?
        faces = root_faces.map do |f|
          loop_pts = f.outer_loop.vertices.map do |v|
            p = v.position
            [p.x, p.y, p.z]
          end
          { outer: loop_pts, holes: [] }
        end
        tol = 1e-5
        open = SolidOps.open_edges(SolidOps.prepare_faces(faces), tol)
        total += open.length
        sections << {
          context: 'raíz del modelo (caras sueltas)',
          entity: nil,
          faces: faces.length,
          open_edges: open.length,
          sample: open.first(limit).map { |s| { start: s[:start], end_pt: s[:end_pt] } },
          note: 'las caras sueltas de un boceto 2D siempre tienen borde ' \
                'libre; es informativo, no un defecto'
        }
      end
      # Sección 2: cada contenedor con caras
      audit_walk(include_hidden: include_hidden) do |e, _depth|
        next unless audit_container?(e)
        info = audit_solid(e)
        next if info[:error] || info[:container] # sin caras directas: nada que auditar aquí
        next if info[:open_edges].empty?
        total += info[:open_edges].length
        sections << {
          context: 'contenedor',
          entity: audit_ref(e),
          name: entity_name_safe(e),
          classification: audit_meta(e)['classification'],
          faces: info[:faces],
          manifold: info[:manifold],
          open_edges: info[:open_edges].length,
          sample: info[:open_edges].first(limit).map do |s|
            { start: s[:start], end_pt: s[:end_pt] }
          end
        }
        truncated = true if sections.length >= MAX_AUDIT_ENTITIES
        break if truncated
      end
      {
        tool: 'find_open_edges',
        open_edges_total: total,
        contexts: sections.length,
        sections: sections.first(MAX_AUDIT_ENTITIES),
        truncated: truncated,
        model_modified: false
      }
    end

    # ------------------------------------------------------------------
    # Duplicados, componentes y materiales sin uso
    # ------------------------------------------------------------------

    register('find_duplicate_geometry') do |args|
      include_hidden = args['include_hidden'] == true
      limit = args['limit'] ? args['limit'].to_i : 50
      raise ArgumentError, 'limit debe ser >= 1' if limit < 1
      signatures = {}
      audit_walk(include_hidden: include_hidden) do |e, depth|
        next unless audit_container?(e) && depth == 0
        info = audit_solid(e)
        next if info[:error] || info[:container]
        sig = [
          info[:bounds][0].map { |v| v.round(6) },
          info[:bounds][1].map { |v| v.round(6) },
          info[:volume].round(6),
          info[:faces]
        ]
        (signatures[sig] ||= []) << { entity: audit_ref(e), name: entity_name_safe(e),
                                       volume: info[:volume].round(9) }
      end
      duplicates = signatures.values.select { |v| v.length > 1 }
      {
        tool: 'find_duplicate_geometry',
        duplicate_groups: duplicates.length,
        duplicates: duplicates.first(limit),
        truncated: duplicates.length > limit,
        note: 'mismas dimensiones, volumen y número de caras NO implica ' \
              'error (puede ser intencional: muros medianeros duplicados); ' \
              'confirma con el usuario antes de borrar',
        model_modified: false
      }
    end

    def audit_used_definition_ids
      used = {}
      audit_walk(include_hidden: true) do |e, _depth|
        if audit_container?(e) && e.respond_to?(:definition)
          d = e.definition rescue nil
          used[eid(d)] = true if d
        end
      end
      used
    end

    register('find_unused_components') do |_args|
      model = Sketchup.active_model
      used = audit_used_definition_ids
      unused = []
      model.definitions.to_a.each do |d|
        next if d.respond_to?(:image?) && d.image?
        next if used[eid(d)]
        unused << {
          definition: d.name,
          id: eid(d),
          entities: d.entities.to_a.length
        }
      end
      {
        tool: 'find_unused_components',
        definitions_total: model.definitions.to_a.length,
        unused_count: unused.length,
        unused: unused.first(MAX_AUDIT_ENTITIES),
        truncated: unused.length > MAX_AUDIT_ENTITIES,
        note: 'las definiciones sin instancias aumentan el tamaño del ' \
              'archivo; repair_model puede purgarlas (reversible)',
        model_modified: false
      }
    end

    def audit_used_material_names
      used = {}
      audit_walk(include_hidden: true) do |e, _depth|
        # adaptadores v1.7: aceptan Material (API real) y nombre plano
        # (instalaciones minimalistas); nil si la entidad no los define
        fm = SketchupMCP::Measurements::Api.material_name(e)
        bm = SketchupMCP::Measurements::Api.back_material_name(e) rescue nil
        used[fm] = true if fm && !fm.to_s.empty?
        used[bm] = true if bm && !bm.to_s.empty?
      end
      used
    end

    register('find_unassigned_materials') do |_args|
      model = Sketchup.active_model
      used = audit_used_material_names
      unused = []
      model.materials.to_a.each do |m|
        next if used[m.name]
        unused << { material: m.name }
      end
      {
        tool: 'find_unassigned_materials',
        materials_total: model.materials.to_a.length,
        unassigned_count: unused.length,
        unassigned: unused.first(MAX_AUDIT_ENTITIES),
        truncated: unused.length > MAX_AUDIT_ENTITIES,
        model_modified: false
      }
    end

    # NOTA (§9.3): find_unclassified_entities existe desde v1.7 en
    # commands_measurements.rb (contrato con paginación e include_hidden);
    # las auditorías de este archivo lo reutilizan vía validate_model sin
    # redefinir el comando.

    # ------------------------------------------------------------------
    # Estructura y complejidad
    # ------------------------------------------------------------------

    register('inspect_model_structure') do |args|
      include_hidden = args['include_hidden'] == true
      depth_limit = args['depth'] ? args['depth'].to_i : 5
      limit = args['limit'] ? args['limit'].to_i : MAX_STRUCTURE_NODES
      raise ArgumentError, 'depth debe estar entre 0 y 10' unless depth_limit >= 0 && depth_limit <= MAX_STRUCTURE_DEPTH
      raise ArgumentError, 'limit debe ser >= 1' if limit < 1
      model = Sketchup.active_model
      nodes = []
      truncated = false
      counts = Hash.new(0)

      walk_node = nil
      walk_node = lambda do |ents, depth, path|
        ents.to_a.each do |e|
          next if !include_hidden && e.respond_to?(:visible?) && !e.visible?
          if nodes.length >= limit
            truncated = true
            next
          end
          counts[entity_type_name(e)] += 1
          node = {
            id: eid(e),
            type: entity_type_name(e),
            name: entity_name_safe(e),
            layer: e.respond_to?(:layer) ? e.layer.name : nil,
            hidden: e.respond_to?(:visible?) ? !e.visible? : nil,
            classification: audit_meta(e)['classification'],
            depth: depth
          }
          if audit_container?(e)
            # v1.10.1 (issue #4): ComponentInstance no responde a
            # #entities; los hijos viven en definition.entities.
            children = SketchupMCP::Measurements::Api.container_entities(e)
            node[:children] = children.to_a.length
            if depth < depth_limit
              nodes << node
              walk_node.call(children, depth + 1, path + [node[:id]])
              next
            end
            node[:truncated_children] = true
          end
          nodes << node
        end
      end
      walk_node.call(model.entities, 0, [])
      {
        tool: 'inspect_model_structure',
        top_level: model.entities.to_a.length,
        by_type: counts,
        nodes: nodes.length,
        truncated: truncated,
        structure: nodes,
        model_modified: false
      }
    end

    register('analyze_model_complexity') do |args|
      include_hidden = args['include_hidden'] == true
      model = Sketchup.active_model
      totals = Hash.new(0)
      max_depth = 0
      tiny_edges = 0
      degenerate_faces = 0
      hidden = 0
      definition_usage = Hash.new(0)
      audit_walk(include_hidden: true) do |e, depth|
        max_depth = depth if depth > max_depth
        totals[entity_type_name(e)] += 1
        hidden += 1 if e.respond_to?(:visible?) && !e.visible?
        if e.is_a?(Sketchup::Edge)
          tiny_edges += 1 if e.length < TINY_EDGE_IN
        end
        if e.is_a?(Sketchup::Face) && e.area < DEGENERATE_AREA_IN2
          degenerate_faces += 1
        end
        if audit_container?(e) && e.respond_to?(:definition)
          d = e.definition rescue nil
          definition_usage[d.entityID] += 1 if d
        end
      end
      explosion = 0
      heavy_definitions = []
      model.definitions.to_a.each do |d|
        n = d.entities.to_a.length
        inst = definition_usage[eid(d)].to_i
        prod = n * inst
        explosion += prod
        heavy_definitions << { definition: d.name, entities: n, instances: inst } if prod > 2000
      end
      heavy_definitions.sort! { |a, b| b[:entities] * b[:instances] <=> a[:entities] * a[:instances] }
      recommendations = []
      if explosion > MAX_EXPLOSION
        recommendations << 'muchas instancias de definiciones densas: la ' \
                           'carga de renderizado crece con instancias × ' \
                           'entidades internas; valora simplificar la ' \
                           'definición más instanciada'
      end
      if tiny_edges > 100
        recommendations << "hay #{tiny_edges} aristas de menos de " \
                           "#{TINY_EDGE_IN} in: suelen venir de " \
                           'intersecciones casi tangentes y dificultan el ' \
                           'seleccionado/medido'
      end
      if max_depth > 6
        recommendations << "anidamiento de #{max_depth} niveles: agrupa en " \
                           'niveles de edificio (create_building_level) en ' \
                           'lugar de cajas dentro de cajas'
      end
      {
        tool: 'analyze_model_complexity',
        totals: totals,
        faces: totals['face'].to_i,
        edges: totals['edge'].to_i,
        groups: totals['group'].to_i,
        component_instances: totals['component_instance'].to_i,
        max_depth: max_depth,
        hidden_entities: hidden,
        tiny_edges: tiny_edges,
        degenerate_faces: degenerate_faces,
        instance_explosion: explosion,
        heavy_definitions: heavy_definitions.first(5),
        recommendations: recommendations,
        model_modified: false
      }
    end

    # ------------------------------------------------------------------
    # validate_model: síntesis de todas las auditorías
    # ------------------------------------------------------------------

    register('validate_model') do |args|
      include_hidden = args['include_hidden'] == true
      model = Sketchup.active_model
      issues = []
      summary = {
        containers: 0, non_manifold: 0, open_edge_containers: 0,
        open_edges: 0, duplicates: 0, unused_definitions: 0,
        unassigned_materials: 0, unclassified: 0, tiny_edges: 0,
        degenerate_faces: 0
      }

      add_issue = lambda do |code, severity, detail, entity = nil|
        return if issues.length >= MAX_AUDIT_ISSUES
        issue = { code: code, severity: severity, detail: detail }
        issue[:entity] = audit_ref(entity) if entity
        issues << issue
      end

      # solidez + aristas abiertas por contenedor
      signatures = {}
      audit_walk(include_hidden: include_hidden) do |e, depth|
        summary[:containers] += 1 if audit_container?(e)
        if e.is_a?(Sketchup::Edge) && e.length < TINY_EDGE_IN
          summary[:tiny_edges] += 1
        end
        if e.is_a?(Sketchup::Face) && e.area < DEGENERATE_AREA_IN2
          summary[:degenerate_faces] += 1
        end
        next unless audit_container?(e)
        # clasificación ausente: aplica a TODOS los contenedores, incluso
        # vacíos u organizativos (v1.9: antes el `next` del análisis de
        # solidez se saltaba el aviso en los contenedores sin caras)
        if audit_meta(e)['classification'].nil?
          summary[:unclassified] += 1
          sug = SketchupMCP::Measurements::Classification.suggest(e)
          detail = "el contenedor '#{entity_name_safe(e)}' no tiene " \
                   'clasificación v1.7 (impide medirlo y cuantificarlo ' \
                   'con los perfiles QTO)'
          detail += "; el nombre sugiere '#{sug[:classification]}' " \
                    "(regla #{sug[:rule_id]})" if sug
          add_issue.call('unclassified_entity', 'warning', detail, e)
        end
        info = audit_solid(e)
        next if info[:error] || info[:container]
        # include=false declara contenedores NO medibles (datum, marcadores
        # planos, agrupadores): su falta de solidez es informativa — un
        # marcador de abertura o una retícula de ejes NUNCA invalidan el
        # modelo; un sólido a medio modelar (include=true por defecto) sí.
        excluded_2d = audit_meta(e)['include'] == false
        if !info[:manifold] && info[:faces] > 0
          summary[:non_manifold] += 1
          if excluded_2d
            add_issue.call('non_manifold_solid', 'info',
                           "el contenedor '#{entity_name_safe(e)}' está " \
                           'marcado include=false (datum/marcador) y no ' \
                           'es un sólido cerrado: no afecta a mediciones ' \
                           'ni partidas', e)
          else
            add_issue.call('non_manifold_solid', 'error',
                           "el contenedor '#{entity_name_safe(e)}' no es un " \
                           "sólido cerrado (#{info[:faces]} caras, volumen " \
                           "#{info[:volume].round(6)} in³)", e)
          end
        end
        if !info[:open_edges].empty?
          summary[:open_edge_containers] += 1
          summary[:open_edges] += info[:open_edges].length
          add_issue.call('open_edges', excluded_2d ? 'info' : 'error',
                         "el contenedor '#{entity_name_safe(e)}' tiene " \
                         "#{info[:open_edges].length} aristas de frontera " \
                         '(usadas por una sola cara)', e)
        end
        next unless depth == 0
        sig = [info[:bounds][0].map { |v| v.round(6) },
               info[:bounds][1].map { |v| v.round(6) },
               info[:volume].round(6), info[:faces]]
        (signatures[sig] ||= []) << e
      end
      signatures.each_value do |group|
        next unless group.length > 1
        summary[:duplicates] += group.length - 1
        add_issue.call('duplicate_geometry', 'warning',
                       "#{group.length} contenedores con la misma huella, " \
                       'volumen y número de caras (posible duplicado; ' \
                       'confírmalo antes de borrar)', group.first)
      end

      # definiciones y materiales sin uso
      used_defs = audit_used_definition_ids
      model.definitions.to_a.each do |d|
        next if d.respond_to?(:image?) && d.image?
        next if used_defs[eid(d)]
        summary[:unused_definitions] += 1
        add_issue.call('unused_component_definition', 'warning',
                       "la definición '#{d.name}' no tiene instancias " \
                       '(pesa en el archivo sin aportar geometría)')
      end
      used_mats = audit_used_material_names
      model.materials.to_a.each do |m|
        next if used_mats[m.name]
        summary[:unassigned_materials] += 1
        add_issue.call('unassigned_material', 'info',
                       "el material '#{m.name}' no está aplicado a ninguna " \
                       'entidad')
      end
      if summary[:tiny_edges] > 100
        add_issue.call('tiny_edges', 'warning',
                       "#{summary[:tiny_edges]} aristas de menos de " \
                       "#{TINY_EDGE_IN} in (geometría frágil para booleans " \
                       'y mediciones)')
      end

      {
        tool: 'validate_model',
        valid: issues.none? { |i| i[:severity] == 'error' },
        issue_count: issues.length,
        truncated: issues.length >= MAX_AUDIT_ISSUES,
        issues: issues,
        summary: summary,
        model_modified: false
      }
    end

    # ------------------------------------------------------------------
    # preview_operation / repair_model
    # ------------------------------------------------------------------

    # Plan de una operación de reparación SIN ejecutarla.
    def repair_plan(operation, entity_ids)
      unless REPAIR_OPERATIONS.include?(operation.to_s)
        raise ArgumentError,
              "operación inválida: '#{operation}' (usa una de: " \
              "#{REPAIR_OPERATIONS.join(', ')})"
      end
      model = Sketchup.active_model
      steps = []
      case operation.to_s
      when 'purge_unused_definitions'
        used = audit_used_definition_ids
        model.definitions.to_a.each do |d|
          next if d.respond_to?(:image?) && d.image?
          next if used[eid(d)]
          break if steps.length >= MAX_AUDIT_ENTITIES
          steps << { action: 'remove_definition',
                     definition: d.name,
                     entities: d.entities.to_a.length }
        end
      when 'purge_unused_materials'
        used = audit_used_material_names
        model.materials.to_a.each do |m|
          next if used[m.name]
          break if steps.length >= MAX_AUDIT_ENTITIES
          steps << { action: 'remove_material', material: m.name }
        end
      when 'apply_classification_suggestions'
        audit_walk(include_hidden: false) do |e, _depth|
          next unless audit_container?(e)
          next if audit_meta(e)['classification']
          sug = SketchupMCP::Measurements::Classification.suggest(e)
          next unless sug
          break if steps.length >= MAX_AUDIT_ENTITIES
          steps << { action: 'classify',
                     entity: audit_ref(e),
                     name: entity_name_safe(e),
                     classification: sug[:classification],
                     rule_id: sug[:rule_id],
                     review_state_to_apply: 'proposed' }
        end
      when 'delete_entities'
        raise ArgumentError,
              "delete_entities requiere 'entity_ids' (pásalos de la " \
              'auditoría, p. ej. de find_duplicate_geometry)' if entity_ids.nil? || entity_ids.empty?
        entity_ids.each do |ref|
          break if steps.length >= MAX_AUDIT_ENTITIES
          begin
            e = find_entity_by_any(ref)
            info = audit_solid(e) if audit_container?(e)
            steps << {
              action: 'delete_entity',
              entity: audit_ref(e),
              name: entity_name_safe(e),
              type: entity_type_name(e),
              children: e.respond_to?(:entities) ? e.entities.to_a.length : 0,
              volume: info && info[:volume] ? info[:volume].round(9) : nil
            }
          rescue StandardError => ex
            steps << { action: 'delete_entity', entity: ref, error: ex.message }
          end
        end
      end
      {
        operation: operation.to_s,
        reversible: true, # dentro de la operación deshacible del despacho
        authorization_required: true,
        affected_count: steps.length,
        steps: steps,
        model_modified: false
      }
    end

    register('preview_operation') do |args|
      require_args(args, 'operation')
      repair_plan(args['operation'], args['entity_ids'])
    end

    register('repair_model') do |args|
      operations = args['operations'] || [args['operation']]
      raise ArgumentError,
            "falta 'operations' (una o varias de: " \
            "#{REPAIR_OPERATIONS.join(', ')})" if operations.nil? || operations.empty?
      operations = [operations] unless operations.is_a?(Array)
      plans = operations.map { |op| repair_plan(op, args['entity_ids']) }
      # v1.9 (corrección): el handler se despacha con handler.call; un
      # `return` dentro del bloque lanza LocalJumpError en producción.
      # Rama sin autorizar: el MISMO plan que preview, sin tocar nada.
      if args['authorize'] != true
        {
          authorized: false,
          plans: plans,
          model_modified: false,
          message: 'repair_model NO ha tocado el modelo. Revisa el plan ' \
                   '(alcance y afectados de cada operación) y vuelve a ' \
                   'llamar con authorize=true para ejecutarlo; quedará ' \
                   'registrado en la auditoría y deshacible con Ctrl+Z'
        }
      else
        model = Sketchup.active_model
        results = []
        plans.each do |plan|
          op = plan[:operation]
          result = { operation: op, affected_count: 0, details: [] }
          case op
          when 'purge_unused_definitions'
            before = model.definitions.to_a.length
            defs = model.definitions
            if defs.respond_to?(:purge_unused)
              defs.purge_unused
            else
              plan[:steps].each do |st|
                d = model.definitions.to_a.find { |dd| dd.name == st[:definition] }
                defs.remove(d) if d && defs.respond_to?(:remove)
              end
            end
            removed = before - model.definitions.to_a.length
            result[:removed] = removed
            result[:affected_count] = removed
            result[:details] = plan[:steps].map { |s| s[:definition] }.first(50)
          when 'purge_unused_materials'
            removed = 0
            plan[:steps].each do |st|
              mats = model.materials
              if mats.respond_to?(:remove)
                begin
                  mats.remove(st[:material])
                  removed += 1
                rescue StandardError => e
                  result[:details] << "no se pudo quitar '#{st[:material]}': #{e.message}"
                end
              else
                result[:unsupported] = 'este SketchUp no expone Materials#remove'
                break
              end
            end
            result[:removed] = removed
            result[:affected_count] = removed
          when 'apply_classification_suggestions'
            now = Time.now.utc.strftime('%Y-%m-%dT%H:%M:%SZ')
            applied = []
            plan[:steps].each do |st|
              begin
                e = find_entity_by_any(st[:entity])
                SketchupMCP::Measurements::Classification.classify!(e, {
                  'classification' => st[:classification],
                  'source' => "rule:#{st[:rule_id]}",
                  'review_state' => 'proposed',
                  'include' => true
                }, now)
                applied << { entity: st[:entity], classification: st[:classification] }
              rescue StandardError => ex
                result[:details] << ex.message
              end
            end
            result[:applied] = applied.length
            result[:affected_count] = applied.length
            result[:details] = result[:details].first(20)
            result[:note] = 'las clasificaciones se aplican como PROPOSED ' \
                           '(propuesta de la regla de nombre v1.7): ' \
                           'confírmalas con classify_entity'
          when 'delete_entities'
            deleted = 0
            missing = 0
            plan[:steps].each do |st|
              next if st[:error]
              begin
                e = find_entity_by_any(st[:entity])
                e.erase!
                deleted += 1
              rescue StandardError
                missing += 1
              end
            end
            result[:deleted] = deleted
            result[:missing] = missing
            result[:affected_count] = deleted
          end
          results << result
        end
        Security::Audit.record('model.repair',
          client: current_client && current_client['id'],
          operations: results.map { |r| { r[:operation] => r[:affected_count] } })
        {
          authorized: true,
          operations: results,
          total_affected: results.sum { |r| r[:affected_count].to_i },
          model_modified: results.any? { |r| r[:affected_count].to_i > 0 },
          undo_hint: 'todo repair_model se ejecuta dentro de una única ' \
                     'operación: un Ctrl+Z lo revierte completo',
          model_modified_flag: model.modified?
        }
      end
    end

    # ------------------------------------------------------------------
    # Estado del motor booleano (§9.2: matriz de capacidades viva)
    # ------------------------------------------------------------------

    register('get_boolean_engine_status') do |_args|
      group_class = defined?(Sketchup::Group) ? Sketchup::Group : nil
      probe = lambda do |sym|
        group_class ? group_class.method_defined?(sym) : false
      end
      methods = {
        union: probe.call(:union),
        subtract: probe.call(:subtract),
        intersect: probe.call(:intersect),
        trim: probe.call(:trim),
        split: probe.call(:split),
        outer_shell: probe.call(:outer_shell)
      }
      {
        tool: 'get_boolean_engine_status',
        sketchup_version: (Sketchup.version.to_s rescue 'desconocida'),
        native: {
          available: methods[:union] && methods[:subtract] && methods[:intersect],
          methods: methods,
          constraints: [
            'solo operandos GRUPO (no instancias de componente)',
            'ambos operandos deben ser sólidos manifold',
            'solo SketchUp Pro (las herramientas equivalentes de Make no ' \
            'exponen estos métodos)'
          ]
        },
        csg: {
          engine: 'solid_ops.rb (CSG propio, Ruby 100% puro)',
          supports: 'grupos e instancias, cualquier versión soportada',
          invariants: [
            'resultado validado (manifold + volumen + reconstrucción) ANTES ' \
            'de tocar los operandos',
            'si la validación falla con strict_validation, todo se revierte ' \
            'y los operandos quedan intactos',
            'operandos conservados hasta aceptar el resultado (v1.5.1)'
          ]
        },
        policy: 'híbrido: engine=auto usa el nativo cuando está disponible ' \
                'y ambos operandos son grupos; CSG para instancias o ' \
                'versiones sin API nativa; fallback automático a CSG si el ' \
                'resultado nativo no supera la validación común',
        corpus: {
          regression: 'tests/test_solid_ops_v19.rb',
          cases: 12,
          doc: 'docs/MOTOR_BOOLEANO.md'
        }
      }
    end
  end
end
