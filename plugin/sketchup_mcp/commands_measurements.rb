# commands_measurements.rb — Comandos del motor de mediciones (v1.7.0).
#
# Nueve comandos (ROADMAP §7.7), todos con el contrato de medición de
# §11.2 (identificadores, procedencia, unidad, método, confianza y
# advertencias en cada registro):
#
#   measure_entity · measure_selection · measure_geometry
#   get_model_measurements · validate_measurements
#   classify_entity · set_entity_metadata · get_entity_metadata
#   find_unclassified_entities
#
# Las magnitudes se calculan SIEMPRE en pulgadas internas con precisión
# completa y solo el valor final se convierte/redondea a la unidad
# pedida (`unit`: mm/cm/m/in/ft o área/volumen derivadas como m2, ft3).
#
# This software is released under the MIT License.

require File.join(File.dirname(__FILE__), 'measurements')

module SketchupMCP
  module Commands
    M = SketchupMCP::Measurements
    E = SketchupMCP::Measurements::Extract

    module_function

    # ------------------------------------------------------------------
    # Utilidades compartidas de medición
    # ------------------------------------------------------------------

    def measurement_provenance(base, opts = {})
      {
        plugin: SketchupMCP::VERSION,
        computed_at: Time.now.to_f,
        unit: M::Units.length_unit(base),
        area_unit: M::Units.area_unit(base),
        volume_unit: M::Units.volume_unit(base),
        model_units: M::Units.model_context,
        filters_applied: opts
      }
    end

    def measurement_id(entity, metric, seq)
      eid = entity.respond_to?(:entityID) ? entity.entityID : 'model'
      "meas-#{eid}-#{metric}-#{seq}"
    end

    # Registro métrico completo (§11.2) con id y clasificación.
    def build_metric(entity, path, m, seq)
      h = m.dup
      h[:measurement_id] = measurement_id(entity, h[:metric], seq)
      h[:entity_ref] = E.entity_ref(entity, path)
      cls = M::Classification.metadata(entity)['classification'] rescue nil
      h[:classification] = cls
      h
    end

    # Métricas de una entidad atómica (cara/arista) con transformación
    # acumulada t (nil = raíz del modelo).
    def atomic_metrics(entity, t, path, base, seq)
      metrics = []
      if entity.is_a?(Sketchup::Face)
        rings = M::Api.face_rings_global(entity, t)
        unless rings.empty?
          net = M::Geo.face_area(rings)
          holes = rings.length - 1
          metrics << build_metric(entity, path, M::Extract.metric(
            'area_net', net, M::Units.area_unit(base), 'in2',
            nil,
            holes.positive? ? 'newell_outer_minus_holes' : 'newell_ring',
            'measured', 'verified',
            holes.positive? ? ['face_with_holes'] : []), seq)
          metrics << build_metric(entity, path, M::Extract.metric(
            'area_gross', M::Geo.gross_area(rings),
            M::Units.area_unit(base), 'in2', nil,
            'newell_ring', 'measured', 'verified'), seq)
          metrics << build_metric(entity, path, M::Extract.metric(
            'perimeter', M::Extract.ring_total_perimeter(rings),
            M::Units.length_unit(base), 'in', nil,
            'loop_segment_sum', 'measured', 'verified'), seq)
        end
      elsif entity.is_a?(Sketchup::Edge)
        len = M::Api.edge_length_global(entity, t)
        metrics << build_metric(entity, path, M::Extract.metric(
          'length', len, M::Units.length_unit(base), 'in', nil,
          'transformed_endpoints', 'measured', 'verified'), seq)
      end
      metrics
    end

    # Métricas de un grupo/instancia: volumen certificado de la cáscara
    # + bbox global + estadísticas del subárbol.
    def container_metrics(entity, path, base, seq, include_hidden)
      metrics = []
      stats = subtree_stats(entity, include_hidden)
      solid = M::Extract.solid_record(entity, base, path)
      if solid[:metrics].any?
        m = solid[:metrics].first
        m[:warnings] = (m[:warnings] + solid[:warnings]).uniq
        metrics << build_metric(entity, path, m, seq)
      end
      unless solid[:closed_shell]
        # Cáscara no cerrada: NO se emite métrica de volumen (ni siquiera
        # 0.0, que podría leerse como «volumen cero»). Criterio §7: la
        # geometría no manifold nunca se presenta como volumen; el
        # contrato lo expresa con closed_shell=false + warnings.
      end
      pts = E.global_points(entity, nil, path)
      bb = M::Geo.bbox(pts)
      if bb
        dims = M::Geo.bbox_dimensions(bb)
        metrics << build_metric(entity, path, M::Extract.metric(
          'bbox_width', dims[:width], M::Units.length_unit(base), 'in',
          nil, 'subtree_points_bbox', 'measured', 'verified'), seq)
        metrics << build_metric(entity, path, M::Extract.metric(
          'bbox_depth', dims[:depth], M::Units.length_unit(base), 'in',
          nil, 'subtree_points_bbox', 'measured', 'verified'), seq)
        metrics << build_metric(entity, path, M::Extract.metric(
          'bbox_height', dims[:height], M::Units.length_unit(base), 'in',
          nil, 'subtree_points_bbox', 'measured', 'verified'), seq)
      end
      { metrics: metrics, stats: stats, solid: solid }
    end

    # Estadísticas agregadas del subárbol de un grupo/instancia.
    def subtree_stats(entity, include_hidden)
      stats = { face_count: 0, edge_count: 0, group_count: 0,
                instance_count: 0, face_area: 0.0, edge_length: 0.0 }
      root = { include_hidden: include_hidden ? true : false }
      M::Extract.walk(entity, nil, [], root) do |child, t, _p|
        case
        when child.is_a?(Sketchup::Face)
          rings = M::Api.face_rings_global(child, t)
          stats[:face_count] += 1
          stats[:face_area] += M::Geo.face_area(rings) unless rings.empty?
        when child.is_a?(Sketchup::Edge)
          stats[:edge_count] += 1
          stats[:edge_length] += M::Api.edge_length_global(child, t)
        when child.is_a?(Sketchup::Group)
          stats[:group_count] += 1
        when child.is_a?(Sketchup::ComponentInstance)
          stats[:instance_count] += 1
        end
      end
      stats
    end

    def measure_entity_record(entity, base, seq, include_hidden = false)
      record = {
        entity: E.entity_ref(entity, []),
        name: M::Api.name(entity),
        type: M::Api.type_name(entity),
        layer: M::Api.layer_name(entity),
        hidden: M::Api.hidden?(entity),
        classification: (M::Classification.metadata(entity)['classification'] rescue nil),
        metadata: (M::Classification.metadata(entity) rescue {}),
        metrics: []
      }
      if entity.is_a?(Sketchup::Face) || entity.is_a?(Sketchup::Edge)
        record[:metrics] = atomic_metrics(entity, nil, [], base, seq)
        if entity.is_a?(Sketchup::Face)
          record[:front_material] = M::Api.material_name(entity)
          record[:back_material] = M::Api.back_material_name(entity)
        end
      elsif entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
        data = container_metrics(entity, [], base, seq, include_hidden)
        record[:metrics] = data[:metrics]
        record[:stats] = data[:stats]
        record[:closed_shell] = data[:solid][:closed_shell]
        record[:warnings] = data[:solid][:warnings].uniq
      end
      record
    end

    # ------------------------------------------------------------------
    # COMANDOS
    # ------------------------------------------------------------------

    register('measure_entity') do |args|
      require_args(args, 'entity_id')
      base = M::Units.base!(args['unit'])
      entity = find_entity_by_any(args['entity_id'])
      seq = 0
      record = measure_entity_record(entity, base, seq, args['include_hidden'] == true)
      record[:metrics] = record[:metrics].map do |m|
        seq += 1
        m[:measurement_id] = measurement_id(entity, m[:metric], seq)
        m
      end
      record[:provenance] = measurement_provenance(base, 'measure_entity')
      record
    end

    register('measure_selection') do |args|
      base = M::Units.base!(args['unit'])
      model = Sketchup.active_model
      sel = model.respond_to?(:selection) ? model.selection : nil
      items = sel.respond_to?(:to_a) ? sel.to_a : []
      records = []
      totals = Hash.new(0.0)
      # Solo se totalizan magnitudes aditivas: áreas, perímetros,
      # longitudes y volúmenes certificados (NO dimensiones de bbox).
      additive = %w[area_net area_gross perimeter length volume]
      seq = 0
      items.each do |entity|
        seq += 1
        record = measure_entity_record(entity, base, seq)
        record[:metrics].each do |m|
          totals[m[:metric]] += m[:value_internal].to_f if additive.include?(m[:metric])
        end
        records << record
      end
      total_metrics = totals.map do |metric, value|
        unit = metric.to_s.start_with?('area') ? M::Units.area_unit(base) : metric.to_s.start_with?('volume') ? M::Units.volume_unit(base) : M::Units.length_unit(base)
        {
          measurement_id: "meas-selection-total-#{metric}-0",
          metric: metric.to_s, value: M::Units.convert(value, unit),
          unit: unit, value_internal: value,
          internal_unit: metric.to_s.start_with?('area') ? 'in2' : metric.to_s.start_with?('volume') ? 'in3' : 'in',
          method: 'aggregate_sum', status: 'derived',
          confidence: 'verified', rule_id: nil, warnings: []
        }
      end
      {
        count: items.length,
        entities: records,
        totals: total_metrics,
        provenance: measurement_provenance(base, 'measure_selection')
      }
    end

    register('measure_geometry') do |args|
      base = M::Units.base!(args['unit'])
      parent = args['parent'] ? find_entity(args['parent']) : Sketchup.active_model
      raise ArgumentError, 'Contenedor no encontrado' if parent.nil?
      include_hidden = args['include_hidden'] == true
      filters = {
        'type' => args['type'], 'layer' => args['layer'],
        'material' => args['material'],
        'classification' => args['classification'],
        'include_hidden' => include_hidden
      }.compact
      records = []
      seq = 0
      M::Extract.walk(parent, nil, [],
                      { include_hidden: include_hidden }) do |entity, t, path|
        type = M::Api.type_name(entity)
        next if filters['type'] && filters['type'] != type
        next if filters['layer'] && M::Api.layer_name(entity) != filters['layer']
        cls = M::Classification.metadata(entity)['classification'] rescue nil
        if filters['classification']
          next if filters['classification'] == 'none' ? !cls.nil? : cls != filters['classification']
        end
        seq += 1
        record = {
          entity: E.entity_ref(entity, path),
          name: M::Api.name(entity),
          type: type,
          layer: M::Api.layer_name(entity),
          hidden: M::Api.hidden?(entity),
          classification: cls,
          # v1.8: metadatos de medición por entidad (disciplina, planta,
          # zona, sistema, include) para el snapshot de cantidades. Campo
          # aditivo: los clientes v1.7 pueden ignorarlo.
          metadata: (M::Classification.metadata(entity) rescue {}),
          metrics: []
        }
        if entity.is_a?(Sketchup::Face)
          record[:metrics] = atomic_metrics(entity, t, path, base, seq)
          fm = M::Api.material_name(entity)
          bm = M::Api.back_material_name(entity)
          record[:front_material] = fm
          record[:back_material] = bm
          next if filters['material'] && filters['material'] != fm && filters['material'] != bm
          if args['include_vertices'] == true
            record[:vertices] = M::Api.face_rings_global(entity, t)
          end
        elsif entity.is_a?(Sketchup::Edge)
          record[:metrics] = atomic_metrics(entity, t, path, base, seq)
        elsif entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
          data = container_metrics(entity, path, base, seq, include_hidden)
          record[:metrics] = data[:metrics]
          record[:closed_shell] = data[:solid][:closed_shell]
        end
        records << record
      end
      # Paginación (mismo contrato de cursor que list_entities).
      limit = args['limit'] ? args['limit'].to_i : 100
      raise ArgumentError, 'limit debe ser >= 1' if limit < 1
      total = records.length
      remaining = records
      if args['after']
        cursor = args['after'].to_i
        idx = remaining.index { |r| r[:entity][:id] == cursor }
        raise ArgumentError,
              "El cursor 'after' (#{cursor}) no existe en este resultado " \
              '(¿cambió el modelo? vuelve a medir desde el principio)' if idx.nil?
        remaining = remaining[(idx + 1)..] || []
      end
      page = remaining.first(limit)
      more = remaining.length > limit
      {
        records: page,
        total: total,
        truncated: more,
        next_cursor: more && !page.empty? ? page.last[:entity][:id] : nil,
        provenance: measurement_provenance(base, 'measure_geometry')
      }
    end

    register('get_model_measurements') do |args|
      base = M::Units.base!(args['unit'])
      include_hidden = args['include_hidden'] == true
      model = Sketchup.active_model
      totals = Hash.new(0.0)
      counts = Hash.new(0)
      by_material = Hash.new(0.0)
      by_layer = Hash.new { |h, k| h[k] = { area: 0.0, length: 0.0, count: 0 } }
      by_classification = Hash.new { |h, k| h[k] = { area: 0.0, volume: 0.0, count: 0 } }
      by_definition = Hash.new { |h, k| h[k] = { count: 0, volume: 0.0, certified: 0 } }
      curves = Hash.new(0.0)
      non_manifold = []
      excluded_by_flag = 0
      all_points = []
      warnings = []
      seq = 0
      M::Extract.walk(model, nil, [],
                      { include_hidden: include_hidden }) do |entity, t, path|
        type = M::Api.type_name(entity)
        counts[type] += 1
        seq += 1
        cls = (M::Classification.metadata(entity)['classification'] rescue nil)
        layer = M::Api.layer_name(entity) || '(sin capa)'
        # §7.4: inclusión en mediciones — las entidades marcadas
        # include=false se excluyen de los agregados (y se contabilizan).
        meta_include = (M::Api.get_meta(entity, 'include') rescue nil)
        if meta_include == false
          excluded_by_flag += 1
          next
        end
        if entity.is_a?(Sketchup::Face)
          rings = M::Api.face_rings_global(entity, t)
          next if rings.empty?
          net = M::Geo.face_area(rings)
          totals['face_area_net'] += net
          totals['face_area_gross'] += M::Geo.gross_area(rings)
          by_material["front:#{M::Api.material_name(entity) || 'none'}"] += net
          by_material["back:#{M::Api.back_material_name(entity) || 'none'}"] += net
          by_layer[layer][:area] += net
          by_layer[layer][:count] += 1
          by_classification[cls || 'unclassified'][:area] += net
          by_classification[cls || 'unclassified'][:count] += 1
          warnings << 'face_with_holes_present' if rings.length > 1
          all_points.concat(rings.flatten(1))
        elsif entity.is_a?(Sketchup::Edge)
          len = M::Api.edge_length_global(entity, t)
          totals['edge_length'] += len
          by_layer[layer][:length] += len
          by_layer[layer][:count] += 1
          curve = entity.respond_to?(:curve) ? entity.curve : nil
          if curve.respond_to?(:entityID)
            curves["curve-#{curve.entityID}"] += len
          else
            totals['edge_length_open'] += len
          end
        elsif entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
          data = container_metrics(entity, path, base, seq, include_hidden)
          by_classification[cls || 'unclassified'][:count] += 1
          vol_metric = data[:metrics].find { |m| m[:metric] == 'volume' }
          if vol_metric && data[:solid][:closed_shell]
            totals['volume_certified'] += vol_metric[:value_internal]
            by_classification[cls || 'unclassified'][:volume] += vol_metric[:value_internal]
          elsif data[:solid][:face_count] > 0 && !data[:solid][:closed_shell]
            non_manifold << E.entity_ref(entity, path)
          end
          if entity.is_a?(Sketchup::ComponentInstance)
            d = M::Api.definition_of(entity)
            dname = d.respond_to?(:name) ? d.name : '?'
            did = d.respond_to?(:entityID) ? d.entityID : nil
            key = "#{dname}|#{did}"
            by_definition[key][:count] += 1
            if data[:solid][:closed_shell] && vol_metric
              by_definition[key][:volume] += vol_metric[:value_internal]
              by_definition[key][:certified] += 1
            end
          end
        end
      end
      # Duplicados: caras con el mismo anillo exterior (coordenadas
      # redondeadas). Nunca se deduplican en silencio: solo advertencia.
      ring_seen = Hash.new(0)
      M::Extract.walk(model, nil, [],
                      { include_hidden: include_hidden }) do |entity, t, _p|
        next unless entity.is_a?(Sketchup::Face)
        rings = M::Api.face_rings_global(entity, t)
        next if rings.empty?
        key = rings.first.map { |p| p.map { |v| (v * 1e5).round } }.sort
        ring_seen[key] += 1
      end
      duplicate_sets = ring_seen.count { |_k, c| c > 1 }
      warnings << "duplicate_geometry: #{duplicate_sets} set(s)" if duplicate_sets.positive?
      warnings << 'non_manifold_solids_present' unless non_manifold.empty?
      warnings << "entities_excluded_include_false: #{excluded_by_flag}" if excluded_by_flag.positive?
      bb = M::Geo.bbox(all_points)
      dims = bb ? M::Geo.bbox_dimensions(bb) : nil
      lu = M::Units.length_unit(base)
      au = M::Units.area_unit(base)
      vu = M::Units.volume_unit(base)
      conv_total = lambda do |key, unit, iunit|
        M::Units.convert(totals[key], unit) if totals.key?(key)
      end
      {
        totals: {
          face_area_net: conv_total.call('face_area_net', au, 'in2'),
          face_area_gross: conv_total.call('face_area_gross', au, 'in2'),
          edge_length: conv_total.call('edge_length', lu, 'in'),
          edge_length_open: conv_total.call('edge_length_open', lu, 'in'),
          volume_certified: conv_total.call('volume_certified', vu, 'in3')
        },
        curve_lengths: curves.map do |k, v|
          { id: k, length: M::Units.convert(v, lu), unit: lu }
        end,
        counts: counts,
        by_material: by_material.map do |k, v|
          { side_material: k, area: M::Units.convert(v, au), unit: au }
        end,
        by_layer: by_layer.map do |k, v|
          { layer: k,
            area: M::Units.convert(v[:area], au), unit_area: au,
            length: M::Units.convert(v[:length], lu), unit_length: lu,
            count: v[:count] }
        end,
        by_classification: by_classification.map do |k, v|
          { classification: k,
            area: M::Units.convert(v[:area], au),
            volume: M::Units.convert(v[:volume], vu),
            count: v[:count] }
        end,
        by_definition: by_definition.map do |k, v|
          name, id = k.split('|')
          # Volumen de la DEFINICIÓN en sus coordenadas locales (una vez
          # por definición); el de cada instancia en global sale de
          # measure_entity. Nunca se promedia: instancias escaladas
          # tendrían volúmenes distintos y la media falsearía el dato.
          defn = model.definitions.find do |d_|
            d_.respond_to?(:entityID) && d_.entityID.to_s == id && d_.name == name
          end
          def_volume = nil
          if defn
            rings = []
            M::Extract.walk(defn, nil, [], { include_hidden: false }) do |child, t, _p|
              next unless child.respond_to?(:loops)
              rs = M::Api.face_rings_global(child, t)
              rings << rs unless rs.empty?
            end
            shell = M::Geo.shell_volume(rings)
            def_volume = shell[:volume] ? M::Units.convert(shell[:volume], vu) : nil
          end
          { definition: name, definition_id: id.to_i, instances: v[:count],
            certified_volumes: v[:certified],
            volume_definition: def_volume,
            volume_total: M::Units.convert(v[:volume], vu), unit_v: vu }
        end,
        bbox: bb ? { min: bb[:min], max: bb[:max] } : nil,
        dimensions: dims ? {
          width: M::Units.convert(dims[:width], lu), depth: M::Units.convert(dims[:depth], lu),
          height: M::Units.convert(dims[:height], lu), unit: lu
        } : nil,
        elevations: bb ? {
          min_z: M::Units.convert(bb[:min][2], lu),
          max_z: M::Units.convert(bb[:max][2], lu), unit: lu
        } : nil,
        non_manifold: non_manifold,
        excluded_by_flag: excluded_by_flag,
        duplicate_geometry_sets: duplicate_sets,
        warnings: warnings.uniq,
        provenance: measurement_provenance(
          base, { command: 'get_model_measurements',
                  include_hidden: include_hidden })
      }
    end

    register('classify_entity') do |args|
      require_args(args, 'entity_id', 'classification')
      ids = args['entity_ids'] || [args['entity_id']]
      now = Time.now.utc.strftime('%Y-%m-%dT%H:%M:%SZ')
      updated = []
      ids.each do |ref|
        entity = find_entity_by_any(ref)
        cls = M::Classification.classify!(entity, args, now)
        updated << { entity: E.entity_ref(entity, []), classification: cls }
      end
      Security::Audit.record('measurement.classified',
        client: current_client && current_client['id'],
        entities: updated.length,
        classification: args['classification'].to_s,
        source: args['source'] || 'manual')
      { updated: updated.length, entities: updated,
        classified_at: now, rule_id: args['source'] || 'manual' }
    end

    register('set_entity_metadata') do |args|
      require_args(args, 'entity_id', 'metadata')
      meta = args['metadata']
      raise ArgumentError, "metadata debe ser un objeto" unless meta.is_a?(Hash)
      entity = find_entity_by_any(args['entity_id'])
      now = Time.now.utc.strftime('%Y-%m-%dT%H:%M:%SZ')
      applied = []
      rejected = []
      meta.each do |k, v|
        if M::META_KEYS.key?(k.to_s)
          if valid_meta_value?(k.to_s, v)
            M::Api.set_meta!(entity, k.to_s, normalize_meta_value(v))
            applied << k.to_s
          else
            rejected << { key: k.to_s, reason: 'valor inválido para la clave' }
          end
        else
          rejected << { key: k.to_s, reason: 'clave no permitida' }
        end
      end
      M::Api.set_meta!(entity, 'classified_at', now) unless applied.empty?
      Security::Audit.record('measurement.metadata',
        client: current_client && current_client['id'],
        entity: M::Api.entity_id(entity), keys: applied) unless applied.empty?
      { applied: applied, rejected: rejected, entity: E.entity_ref(entity, []),
        metadata: M::Classification.metadata(entity) }
    end

    def valid_meta_value?(key, value)
      spec = M::META_KEYS[key]
      case spec
      when Regexp then value.is_a?(String) && spec =~ value
      when String then value.is_a?(String)
      when Array then spec.include?(value.class.name.to_sym) ||
                        spec.include?(value)
      else !!spec
      end
    end

    def normalize_meta_value(value)
      value
    end

    register('get_entity_metadata') do |args|
      require_args(args, 'entity_id')
      entity = find_entity_by_any(args['entity_id'])
      {
        entity: E.entity_ref(entity, []),
        name: M::Api.name(entity),
        type: M::Api.type_name(entity),
        classification: M::Classification.metadata(entity)['classification'],
        metadata: M::Classification.metadata(entity)
      }
    end

    register('find_unclassified_entities') do |args|
      include_hidden = args['include_hidden'] == true
      model = Sketchup.active_model
      measurable = [Sketchup::Face, Sketchup::Edge, Sketchup::Group,
                    Sketchup::ComponentInstance]
      entities = []
      M::Extract.walk(model, nil, [],
                      { include_hidden: include_hidden }) do |entity, _t, path|
        next unless measurable.any? { |k| entity.is_a?(k) }
        cls = M::Classification.metadata(entity)['classification'] rescue nil
        next unless cls.nil?
        item = { entity: E.entity_ref(entity, path),
                 name: M::Api.name(entity), type: M::Api.type_name(entity),
                 layer: M::Api.layer_name(entity) }
        if args['suggest'] != false && (entity.is_a?(Sketchup::Group) ||
                                        entity.is_a?(Sketchup::ComponentInstance))
          suggestion = M::Classification.suggest(entity)
          item[:suggestion] = suggestion ? {
            classification: suggestion[:classification],
            rule_id: suggestion[:rule_id], matched: suggestion[:matched]
          } : nil
        end
        entities << item
      end
      limit = args['limit'] ? args['limit'].to_i : 100
      raise ArgumentError, 'limit debe ser >= 1' if limit < 1
      total = entities.length
      remaining = entities
      if args['after']
        cursor = args['after'].to_i
        idx = remaining.index { |r| r[:entity][:id] == cursor }
        raise ArgumentError, "El cursor 'after' (#{cursor}) no existe" if idx.nil?
        remaining = remaining[(idx + 1)..] || []
      end
      page = remaining.first(limit)
      more = remaining.length > limit
      {
        entities: page,
        total: total,
        truncated: more,
        next_cursor: more && !page.empty? ? page.last[:entity][:id] : nil,
        rules: M::Classification.rule_catalog
      }
    end

    register('validate_measurements') do |args|
      base = M::Units.base!(args['unit'])
      model = Sketchup.active_model
      issues = []
      stats = { groups_checked: 0, faces_checked: 0, edges_checked: 0,
                duplicates: 0, unclassified: 0 }
      ring_seen = Hash.new { |h, k| h[k] = [] }
      any_classified = false
      M::Extract.walk(model, nil, [], { include_hidden: false }) do |entity, t, path|
        cls = M::Classification.metadata(entity)['classification'] rescue nil
        any_classified ||= !cls.nil?
        if entity.is_a?(Sketchup::Face)
          stats[:faces_checked] += 1
          rings = M::Api.face_rings_global(entity, t)
          next if rings.empty?
          net = M::Geo.face_area(rings)
          if net < -1e-6
            issues << issue(:error, :negative_area, entity, path,
                            'Área neta negativa: anillos con viento inconsistente.')
          end
          key = rings.first.map { |p| p.map { |v| (v * 1e5).round } }.sort
          ring_seen[key] << entity
        elsif entity.is_a?(Sketchup::Edge)
          stats[:edges_checked] += 1
          len = M::Api.edge_length_global(entity, t)
          if len < 1e-9
            issues << issue(:warning, :zero_length_edge, entity, path,
                            'Arista de longitud cero (vértices coincidentes).')
          end
        elsif M::Api.group_or_instance?(entity)
          stats[:groups_checked] += 1
          stats[:unclassified] += 1 if cls.nil? && entity.is_a?(Sketchup::Group)
          data = container_metrics(entity, path, base, 0, false)
          if data[:solid][:face_count] > 0 && !data[:solid][:closed_shell]
            issues << issue(:warning, :not_manifold, entity, path,
                            'Grupo/instancia con caras pero cáscara no cerrada: ' \
                            'el volumen NO se certifica.')
          end
          if entity.is_a?(Sketchup::ComponentInstance) &&
             entity.respond_to?(:transformation) && entity.transformation
            det = M::Geo.det3(entity.transformation).abs
            if det < 1e-12
              issues << issue(:error, :degenerate_transform, entity, path,
                              'Instancia con transformación degenerada ' \
                              '(determinante ~0): geometría aplastada.')
            end
          end
        end
      end
      # Duplicados exactos.
      ring_seen.each_value do |list|
        next unless list.length > 1
        stats[:duplicates] += 1
        issues << issue(:warning, :duplicate_geometry, list.first, [],
                        "#{list.length} caras con geometría idéntica: " \
                        'posible doble conteo; no se deduplicó en silencio.')
      end
      # Sin clasificar (solo aviso si alguien está clasificando).
      if any_classified && stats[:unclassified].positive?
        issues << issue(:info, :unclassified_entities, nil, [],
                        "#{stats[:unclassified]} grupos sin clasificar " \
                        '(usa find_unclassified_entities).')
      end
      errors = issues.count { |i| i[:severity] == :error }
      warnings = issues.count { |i| i[:severity] == :warning }
      {
        passed: errors.zero?,
        errors: errors, warnings: warnings,
        issues: issues, stats: stats,
        provenance: measurement_provenance(base, 'validate_measurements')
      }
    end

    def issue(severity, code, entity, path, message)
      {
        severity: severity, code: code,
        entity: entity ? E.entity_ref(entity, path) : nil,
        message: message,
        hint: {
          not_manifold: 'Repara el sólido (Solid Inspector) o ignora su volumen.',
          duplicate_geometry: 'Revisa las caras duplicadas antes de medir.',
          degenerate_transform: 'Corrige la escala de la instancia.',
          zero_length_edge: 'Limpia la geometría degenerada.',
          negative_area: 'Invierte la cara o revisa el viento de los anillos.',
          unclassified_entities: 'classify_entity para asignar la clase.'
        }[code]
      }
    end
  end
end
