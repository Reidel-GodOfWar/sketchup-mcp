# measurements.rb — Motor de mediciones de v1.7 (Measurement Engine).
#
# Convierte la geometría de SketchUp en mediciones exactas, trazables y
# reutilizables (ROADMAP §7). Diseño:
#
#   • Unidades (§7.3): familia completa desde una base de longitud
#     (mm/cm/m/in/ft → m2/ft3/... derivadas). El cálculo SIEMPRE se hace
#     en pulgadas internas con precisión completa; solo el valor final
#     se redondea para presentación. Conversión y validación en UN solo
#     sitio (Units) compartida por todos los comandos.
#
#   • Geometría (§7.1): caras y aristas se miden desde los ANILLOS de
#     vértices transformados a coordenadas globales (transformaciones
#     acumuladas a través de grupos/componentes anidados). Área por
#     Newell (exacta para polígonos planos con agujeros, sumando cada
#     anillo con su viento nativo: los agujeros se restan solos).
#     Volumen por teorema de la divergencia sobre la cáscara cerrada
#     (Σ det(p1,p2,p3)/6): exacto para sólidos de caras planas, sea cual
#     sea la escala de la instancia. La cáscara se verifica cerrada por
#     incidencia de aristas (cada segmento exactamente 2 veces, una por
#     dirección): si no es manifold NO se emite volumen certificado
#     (criterio de aceptación §7).
#
#   • Trazabilidad (§11.2): cada registro lleva measurement_id,
#     entity_ref con persistent_id e instance_path, métrica, valor con
#     unidad y valor interno, método, estado, confianza, regla y
#     advertencias.
#
#   • Clasificación (§7.4): diccionario de atributos 'skmcp_measure'
#     (clase, disciplina, nivel, zona, sistema, inclusión, revisión,
#     procedencia, fecha). Las reglas por nombre SOLO sugieren — nunca
#     escriben sin confirmación (criterio: la clasificación no depende
#     solo del nombre visual).
#
# Todo el núcleo es Ruby puro y portable (los mismos tests valen fuera
# de SketchUp, como solid_ops.rb); solo los adaptadores tocan la API de
# SketchUp y siempre con respond_to? — el motor funciona también contra
# el mock de los tests.
#
# This software is released under the MIT License.

require File.join(File.dirname(__FILE__), 'json_min')

module SketchupMCP
  module Measurements
    # Diccionario de atributos de clasificación/metadata de medición.
    DICT = 'skmcp_measure'

    # Claves permitidas en el diccionario (§7.4) y su validación.
    META_KEYS = {
      'classification' => /\A[a-z][a-z0-9_]*\z/, # wall, floor, roof...
      'discipline' => String,
      'level' => String,
      'zone' => String,
      'system' => String,        # sistema constructivo
      'include' => [TrueClass, FalseClass],      # inclusión en mediciones
      'review_state' => %w[proposed confirmed rejected],
      'source' => String,        # procedencia: manual, rule:<id>, ai_suggestion
      'classified_at' => String   # ISO-8601
    }.freeze

    CLASSIFICATIONS = %w[
      wall floor roof ceiling door window beam column slab staircase
      room furniture other
    ].freeze

    module_function

    # ==================================================================
    # Unidades (§7.3)
    # ==================================================================
    module Units
      # Pulgadas por unidad de longitud (SketchUp trabaja en pulgadas):
      # 1 in = 25.4 mm → 1 mm = 1/25.4 in; 1 m = 1000/25.4 in ≈ 39.37 in.
      LENGTH_FACTOR = {
        'mm' => 1.0 / 25.4, 'cm' => 1.0 / 2.54, 'm' => 1000.0 / 25.4,
        'in' => 1.0, 'ft' => 12.0
      }.freeze

      # Decimales de presentación por unidad (no se usa para calcular,
      # solo para redondear el valor final que ve el cliente).
      LENGTH_DECIMALS = {
        'mm' => 1, 'cm' => 2, 'm' => 4, 'in' => 4, 'ft' => 5
      }.freeze

      # Famila completa válida: base + área (2) + volumen (3).
      ALL = (%w[mm cm m in ft] +
            %w[mm cm m in ft].flat_map { |u| ["#{u}2", "#{u}3"] }).freeze

      module_function

      # Valida y devuelve la base de longitud: 'm2' → 'm', 'ft3' → 'ft'.
      def base!(unit)
        return 'in' if unit.nil? || unit.to_s.strip.empty?
        u = unit.to_s.strip.downcase
        return u if LENGTH_FACTOR.key?(u)
        if u.length > 1 && u.end_with?('2') && LENGTH_FACTOR.key?(u[0..-2])
          return u[0..-2]
        end
        if u.length > 1 && u.end_with?('3') && LENGTH_FACTOR.key?(u[0..-2])
          return u[0..-2]
        end
        raise ArgumentError,
              "Unidad inválida '#{unit}'. Usa: mm, cm, m, in, ft " \
              '(o área/volumen derivadas: m2, ft2, m3, cm3, ...)'
      end

      def valid?(unit)
        base!(unit)
        true
      rescue ArgumentError
        false
      end

      # Unidad final por clase de magnitud a partir de la base.
      def length_unit(base); base; end
      def area_unit(base); base + '2'; end
      def volume_unit(base); base + '3'; end

      # Factor pulgadas → unidad. Para área/volumen se deriva de la base:
      # 1 in = f unidades → 1 in² = f² (y f³ para volumen).
      def factor(unit)
        u = unit.to_s.strip.downcase
        b = base!(u)
        return LENGTH_FACTOR[b] if u == b
        return LENGTH_FACTOR[b]**2 if u.end_with?('2')
        LENGTH_FACTOR[b]**3
      end

      # Pulgadas → unidad, redondeado para presentación.
      def convert(value_in_inches, unit)
        u = unit.to_s.strip.downcase
        b = base!(u)
        decimals = LENGTH_DECIMALS[b] + (u.end_with?('2') ? 2 : u.end_with?('3') ? 3 : 0)
        raw = value_in_inches.to_f / factor(u)
        round(raw, decimals)
      end

      def round(value, decimals)
        (value.to_f * (10.0**decimals)).round / (10.0**decimals)
      end

      # Contexto de unidades del modelo (para trazabilidad §7.3).
      def model_context
        opts = Sketchup.active_model.options['UnitsOptions']
        code = opts['LengthUnit']
        conv = opts['LengthUnitConversion']
        {
          length_unit_code: code,
          length_unit_name: { 0 => 'in', 1 => 'ft', 2 => 'mm', 3 => 'cm',
                              4 => 'm' }[code.to_i],
          inches_per_model_unit: conv.to_f
        }
      rescue StandardError
        { length_unit_code: nil, length_unit_name: nil,
          inches_per_model_unit: 1.0 }
      end
    end

    # ==================================================================
    # Geometría pura (arrays [x,y,z] en pulgadas globales)
    # ==================================================================
    module Geo
      EPS = 1e-9
      # Resolución de las claves de aristas: 1e-6 pulgadas (las posiciones
      # compartidas de SketchUp son exactas, así que solo filtra ruido de
      # coma flotante).
      SEG_SCALE = 1e6

      module_function

      # Vector de área de Newell de un anillo: |v| = área, dirección =
      # normal según el viento. Exacto para polígonos planos.
      def ring_area_vector(pts)
        nx = 0.0; ny = 0.0; nz = 0.0
        n = pts.length
        (0...n).each do |i|
          p1 = pts[i]; p2 = pts[(i + 1) % n]
          nx += (p1[1] - p2[1]) * (p1[2] + p2[2])
          ny += (p1[2] - p2[2]) * (p1[0] + p2[0])
          nz += (p1[0] - p2[0]) * (p1[1] + p2[1])
        end
        [nx / 2.0, ny / 2.0, nz / 2.0]
      end

      # Área neta de una cara con anillos [exterior, agujero1, ...]:
      # los agujeros se restan (su viento es opuesto al del contorno).
      def face_area(rings)
        total = 0.0
        rings.each_with_index do |pts, i|
          v = ring_area_vector(pts)
          a = Math.sqrt(v[0]**2 + v[1]**2 + v[2]**2)
          total += i.zero? ? a : -a
        end
        total
      end

      # Área bruta (solo el contorno exterior).
      def gross_area(rings)
        v = ring_area_vector(rings.first || [])
        Math.sqrt(v[0]**2 + v[1]**2 + v[2]**2)
      end

      def ring_perimeter(pts)
        n = pts.length
        total = 0.0
        (0...n).each do |i|
          p1 = pts[i]; p2 = pts[(i + 1) % n]
          total += dist(p1, p2)
        end
        total
      end

      def dist(p1, p2)
        Math.sqrt((p1[0] - p2[0])**2 + (p1[1] - p2[1])**2 +
                  (p1[2] - p2[2])**2)
      end

      def point_dist(p1, p2)
        dist([p1.x, p1.y, p1.z], [p2.x, p2.y, p2.z])
      end

      # Determinante 3x3 del bloque lineal de la transformación.
      # Invariante a la disposición row/column-major (det M = det Mᵀ),
      # así que es idéntico en el mock y en SketchUp real.
      def det3(t)
        a = t.to_a
        a[0] * (a[5] * a[10] - a[9] * a[6]) -
          a[4] * (a[1] * a[10] - a[9] * a[2]) +
          a[8] * (a[1] * a[6] - a[5] * a[2])
      end

      # ¿El anillo es convexo? (todos los cruces del mismo signo)
      def convex?(pts)
        n = pts.length
        return true if n < 4
        v = ring_area_vector(pts)
        axis = dominant_axis(v)
        i1, i2 = plane_coords(axis)
        sign = 0
        (0...n).each do |i|
          a = pts[i]; b = pts[(i + 1) % n]; c = pts[(i + 2) % n]
          cr = (b[i1] - a[i1]) * (c[i2] - a[i2]) -
                (b[i2] - a[i2]) * (c[i1] - a[i1])
          s = cr > EPS ? 1 : cr < -EPS ? -1 : 0
          next if s.zero?
          sign = s if sign.zero?
          return false if s != sign
        end
        true
      end

      def dominant_axis(v)
        ax, ay, az = v.map(&:abs)
        return 2 if az >= ay && az >= ax
        return 0 if ax >= ay
        1
      end

      def plane_coords(axis)
        case axis
        when 0 then [1, 2]
        when 1 then [0, 2]
        else [0, 1]
        end
      end

      # Triangula un anillo simple (sin autointersecciones) devolviendo
      # triples de índices. Abanico para convexos; ear-clipping para
      # cóncavos. El área total es exacta con cualquier triangulación.
      def triangulate(pts)
        n = pts.length
        return [] if n < 3
        return [[0, 1, 2]] if n == 3
        return fan(n) if convex?(pts)
        ear_clip(pts)
      end

      def fan(n)
        (1...(n - 1)).map { |i| [0, i, i + 1] }
      end

      def ear_clip(pts)
        n = pts.length
        v = ring_area_vector(pts)
        axis = dominant_axis(v)
        i1, i2 = plane_coords(axis)
        p2d = pts.map { |p| [p[i1], p[i2]] }
        # Signo del viento (shoelace en el plano de proyección).
        area2 = 0.0
        (0...n).each do |i|
          a = p2d[i]; b = p2d[(i + 1) % n]
          area2 += a[0] * b[1] - b[0] * a[1]
        end
        sign = area2 >= 0 ? 1.0 : -1.0
        idx = (0...n).to_a
        tris = []
        guard = 0
        max_guard = 4 * n * n
        while idx.length > 3 && guard < max_guard
          guard += 1
          clipped = false
          idx.each_with_index do |cur, k|
            prev = idx[(k - 1) % idx.length]
            nxt = idx[(k + 1) % idx.length]
            a = p2d[prev]; b = p2d[cur]; c = p2d[nxt]
            cr = (b[0] - a[0]) * (c[1] - a[1]) -
                  (b[1] - a[1]) * (c[0] - a[0])
            next if cr * sign <= EPS # cóncavo o degenerado
            # ¿Algún otro vértice dentro del triángulo candidato?
            has_inside = idx.any? do |j|
              next false if j == prev || j == cur || j == nxt
              point_in_triangle?(p2d[j], a, b, c)
            end
            next if has_inside
            tris << [prev, cur, nxt]
            idx.delete_at(k)
            clipped = true
            break
          end
          unless clipped
            # Anillo degenerado/autointersectado: recortar a la fuerza
            # manteniendo el triángulo menos arriesgado (primera oreja
            # válida o, si no, fan). Se marca como advertencia aguas
            # arriba con convex? == false.
            tris << [idx[0], idx[1], idx[2]]
            idx.delete_at(1)
          end
        end
        tris << [idx[0], idx[1], idx[2]] if idx.length == 3
        tris
      end

      def point_in_triangle?(p, a, b, c)
        d1 = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        d2 = (c[0] - b[0]) * (p[1] - b[1]) - (c[1] - b[1]) * (p[0] - b[0])
        d3 = (a[0] - c[0]) * (p[1] - c[1]) - (a[1] - c[1]) * (p[0] - c[0])
        neg = (d1 < -EPS) || (d2 < -EPS) || (d3 < -EPS)
        pos = (d1 > EPS) || (d2 > EPS) || (d3 > EPS)
        !(neg && pos)
      end

      # ----------------------------------------------------------------
      # Cáscara cerrada: volumen exacto por divergencia. rings_by_face =
      # [anillos por cara] donde anillos = [exterior, agujeros...].
      # Devuelve {volume, closed, warnings, face_count, concave}:
      # volume nil si la cáscara no está cerrada.
      # ----------------------------------------------------------------
      def shell_volume(rings_by_face)
        warnings = []
        concave = false
        dir_count = Hash.new(0)
        volume = 0.0
        face_count = 0
        rings_by_face.each do |rings|
          next if rings.nil? || rings.empty?
          face_count += 1
          rings.each do |pts|
            concave ||= !convex?(pts)
            n = pts.length
            (0...n).each do |i|
              p1 = pts[i]; p2 = pts[(i + 1) % n]
              dir_count[seg_key(p1, p2)] += 1
            end
            triangulate(pts).each do |i, j, k|
              p1 = pts[i]; p2 = pts[j]; p3 = pts[k]
              volume += det_tri(p1, p2, p3) / 6.0
            end
          end
        end
        closed = closed_shell?(dir_count)
        if concave
          warnings << 'concave_face_triangulated'
        end
        if closed
          { volume: volume.abs, closed: true, warnings: warnings,
            face_count: face_count, concave: concave }
        else
          { volume: nil, closed: false, warnings: warnings + ['not_manifold'],
            face_count: face_count, concave: concave }
        end
      end

      def det_tri(p1, p2, p3)
        p1[0] * (p2[1] * p3[2] - p2[2] * p3[1]) -
          p1[1] * (p2[0] * p3[2] - p2[2] * p3[0]) +
          p1[2] * (p2[0] * p3[1] - p2[1] * p3[0])
      end

      def seg_key(p1, p2)
        k1 = [p1[0], p1[1], p1[2]].map { |v| (v * SEG_SCALE).round }
        k2 = [p2[0], p2[1], p2[2]].map { |v| (v * SEG_SCALE).round }
        [k1, k2]
      end

      # Cáscara cerrada = cada segmento no dirigido aparece exactamente
      # 2 veces y una por dirección (orientación consistente).
      def closed_shell?(dir_count)
        undirected = Hash.new(0)
        dir_count.each do |(a, b), count|
          return false if count != 1 # duplicado dirigido: arista no manifold
          undirected[[a, b].sort] += count
        end
        undirected.each_value { |c| return false unless c == 2 }
        true
      end

      # Bounding box de un conjunto de puntos [x,y,z].
      def bbox(points)
        return nil if points.empty?
        xs = points.map { |p| p[0] }
        ys = points.map { |p| p[1] }
        zs = points.map { |p| p[2] }
        { min: [xs.min, ys.min, zs.min], max: [xs.max, ys.max, zs.max] }
      end

      def bbox_dimensions(bb)
        return nil unless bb
        {
          width: bb[:max][0] - bb[:min][0],
          depth: bb[:max][1] - bb[:min][1],
          height: bb[:max][2] - bb[:min][2]
        }
      end
    end

    # ==================================================================
    # Adaptadores de la API de SketchUp (guardados con respond_to? para
    # que el motor funcione igual contra el mock de los tests)
    # ==================================================================
    module Api
      module_function

      def position(v)
        p = v.position rescue nil
        p ? [p.x, p.y, p.z] : nil
      end

      # Anillos de una cara en coordenadas LOCALES de su contenedor:
      # [exterior, agujero1, ...] (face.loops incluye al exterior).
      def face_rings(face)
        rings = []
        if face.respond_to?(:loops)
          face.loops.each do |loop|
            pts = loop.vertices.map { |v| position(v) }.compact
            rings << pts if pts.length >= 3
          end
        else
          pts = face.vertices.map { |v| position(v) }.compact
          rings << pts if pts.length >= 3
        end
        rings.reject(&:empty?)
      end

      # Anillos transformados a coordenadas globales.
      def face_rings_global(face, t)
        face_rings(face).map { |ring| ring.map { |p| t ? tp(t, p) : p } }
      end

      # Transformation#*(Geom::Point3d) en la API real; en el mock se
      # añadió el mismo contrato (multiplicación columna).
      def tp(t, p3)
        return p3 if t.nil?
        if t.respond_to?(:*)
          begin
            p = t * Geom::Point3d.new(p3[0], p3[1], p3[2])
            return [p.x, p.y, p.z]
          rescue StandardError
            nil
          end
        end
        p3
      end

      def edge_length_global(edge, t)
        s = position(edge.respond_to?(:start) ? edge.start : nil)
        e = position(edge.respond_to?(:end) ? edge.send(:end) : nil)
        return 0.0 if s.nil? || e.nil?
        s = t ? tp(t, s) : s
        e = t ? tp(t, e) : e
        Geo.dist(s, e)
      end

      def entity_id(e)
        e.respond_to?(:entityID) ? e.entityID : nil
      end

      def persistent_id(e)
        return e.persistent_id.to_s if e.respond_to?(:persistent_id)
        nil
      rescue StandardError
        nil
      end

      def name(e)
        e.respond_to?(:name) ? (e.name || '').to_s : ''
      end

      def layer_name(e)
        return nil unless e.respond_to?(:layer)
        e.layer.respond_to?(:name) ? e.layer.name : nil
      rescue StandardError
        nil
      end

      def hidden?(e)
        return false unless e.respond_to?(:visible?)
        !e.visible?
      rescue StandardError
        false
      end

      def material_name(e)
        return nil unless e.respond_to?(:material)
        m = e.material
        return nil if m.nil?
        m.respond_to?(:name) ? m.name : m.to_s
      rescue StandardError
        nil
      end

      def back_material_name(face)
        return nil unless face.respond_to?(:back_material)
        m = face.back_material
        return nil if m.nil?
        m.respond_to?(:name) ? m.name : m.to_s
      rescue StandardError
        nil
      end

      def definition_of(e)
        return nil unless e.respond_to?(:definition)
        e.definition
      rescue StandardError
        nil
      end

      def type_name(e)
        SketchupMCP::Commands.entity_type_name(e)
      end

      def group_or_instance?(e)
        (defined?(Sketchup::Group) && e.is_a?(Sketchup::Group)) ||
          (defined?(Sketchup::ComponentInstance) &&
           e.is_a?(Sketchup::ComponentInstance))
      end

      # Entidades hijas de un contenedor. Ojo: Sketchup::ComponentInstance
      # no responde a #entities (issue #4, v1.10.1); sus hijos viven en
      # definition.entities. Los grupos, en cambio, sí responden a
      # #entities (público y documentado), y se prefieren directos.
      def container_entities(container)
        if container.respond_to?(:entities)
          container.entities
        elsif container.respond_to?(:definition) &&
              container.definition.respond_to?(:entities)
          container.definition.entities
        else
          container
        end
      end

      # Diccionarios de atributos (entidad o instancia: la API real los
      # guarda por instancia, no por definición).
      def set_meta!(e, key, value)
        e.set_attribute(DICT, key, value)
      end

      def get_meta(e, key, default = nil)
        v = e.get_attribute(DICT, key, default) if e.respond_to?(:get_attribute)
        v.nil? ? default : v
      rescue StandardError
        default
      end

      def classification(e)
        get_meta(e, 'classification')
      end
    end

    # ==================================================================
    # Extracción (§7.1): recorrido con transformaciones acumuladas
    # ==================================================================
    module Extract
      module_function

      # Recorre un contenedor (model, group, instance o entities) y
      # produce cada entidad hijo (nunca el contenedor) con:
      #   • transform: transformación ACUMULADA hasta el contenedor
      #     (el propio contenedor grupo/instancia aporta la suya aquí),
      #   • path: ruta de instancias desde el contenedor hasta la
      #     entidad (nodos de grupos/instancias, §11.2 instance_path).
      # El arranque directo en un grupo/instancia (shell_rings,
      # measure_geometry con parent=grupo) compone su transformación y
      # añade su nodo a la ruta — y al descender por sus hijos nunca se
      # compone dos veces: la recursión pasa el grupo TAL CUAL.
      def walk(container, transform = nil, path = [], opts = {}, &block)
        if Api.group_or_instance?(container)
          transform = compose(transform, container)
          path = path + [path_node(container)]
          container = Api.container_entities(container)
        end
        ents = container.respond_to?(:entities) ? container.entities : container
        ents.to_a.each do |e|
          next if opts[:include_hidden] == false && Api.hidden?(e)
          block.call(e, transform, path)
          walk(e, transform, path, opts, &block) if Api.group_or_instance?(e)
        end
      end

      def compose(t, entity)
        et = entity.respond_to?(:transformation) ? entity.transformation : nil
        return t if et.nil?
        return et if t.nil?
        begin
          t * et
        rescue StandardError
          et
        end
      end

      def path_node(e)
        node = {
          id: Api.entity_id(e), type: Api.type_name(e), name: Api.name(e)
        }
        d = Api.definition_of(e)
        node[:definition] = d.name if d.respond_to?(:name)
        node
      end

      # Referencia completa de una entidad (§11.2 entity_ref).
      def entity_ref(e, path = [])
        ref = SketchupMCP::Commands.entity_ref(e)
        ref = { type: Api.type_name(e), id: Api.entity_id(e) } unless ref.is_a?(Hash)
        pid = Api.persistent_id(e)
        ref[:persistent_id] = pid if pid
        ref[:instance_path] = path
        ref
      end

      # Puntos de una entidad en global (para bbox): caras (anillos),
      # aristas (extremos), grupos/instancias (subárbol).
      def global_points(e, t, path)
        if e.is_a?(defined?(Sketchup::Face) ? Sketchup::Face : nil.class) ||
           e.respond_to?(:loops) || (e.respond_to?(:vertices) &&
                                     e.respond_to?(:normal))
          Api.face_rings_global(e, t).flatten(1)
        elsif e.respond_to?(:start) && e.respond_to?(:end)
          [position_start(e, t), position_end(e, t)].compact
        elsif Api.group_or_instance?(e)
          # walk ya compone la transformación del propio grupo/instancia:
          # se le pasa la acumulada hasta aquí y los hijos llegan en
          # coordenadas globales (nunca doble).
          pts = []
          walk(e, t, path,
               { include_hidden: true }) do |child, ct, _cp|
            pts.concat(global_points(child, ct, []))
          end
          pts
        else
          []
        end
      end

      def position_start(e, t)
        s = Api.position(e.start)
        s ? Api.tp(t, s) : nil
      end

      def position_end(e, t)
        x = e.respond_to?(:end) ? e.send(:end) : nil
        s = x ? Api.position(x) : nil
        s ? Api.tp(t, s) : nil
      end

      # Anillos de una cara en global, con material frontal/trasero.
      def face_record(e, t, path, base)
        rings = Api.face_rings_global(e, t)
        return nil if rings.empty?
        net = Geo.face_area(rings)
        gross = Geo.gross_area(rings)
        holes = rings.length - 1
        record = {
          entity: entity_ref(e, path),
          metrics: [
            metric('area_net', net, Units.area_unit(base), 'in2', :area,
                   holes.positive? ? 'newell_outer_minus_holes' : 'newell_ring',
                   'measured', 'verified'),
            metric('area_gross', gross, Units.area_unit(base), 'in2', :area,
                   'newell_ring', 'measured', 'verified'),
            metric('perimeter', ring_total_perimeter(rings),
                  Units.length_unit(base), 'in', :length,
                  'loop_segment_sum', 'measured', 'verified')
          ],
          warnings: []
        }
        record[:warnings] << 'face_with_holes' if holes.positive?
        fm = Api.material_name(e)
        bm = Api.back_material_name(e)
        record[:front_material] = fm
        record[:back_material] = bm
        record
      end

      def ring_total_perimeter(rings)
        rings.sum { |r| Geo.ring_perimeter(r) }
      end

      def metric(metric_name, value_in_inches, unit, internal_unit, _kind,
                method, status, confidence, warnings = [], rule_id = nil)
        {
          metric: metric_name,
          value: Units.convert(value_in_inches, unit),
          unit: unit,
          value_internal: value_in_inches,
          internal_unit: internal_unit,
          method: method,
          status: status,
          confidence: confidence,
          rule_id: rule_id,
          warnings: warnings
        }
      end

      # Cáscara de un grupo/instancia: anillos de TODAS las caras del
      # subárbol en coordenadas globales del propio grupo.
      def shell_rings(e)
        rings = []
        concave = false
        walk(e, nil, [], { include_hidden: false }) do |child, t, _p|
          next unless child.respond_to?(:loops) || child.respond_to?(:normal)
          rs = Api.face_rings_global(child, t)
          rings << rs unless rs.empty?
        end
        rings
      end

      # Volumen certificado de un grupo/instancia (o nil con advertencias).
      def solid_record(e, base, path)
        rings_by_face = shell_rings(e)
        result = Geo.shell_volume(rings_by_face)
        warnings = result[:warnings].dup
        api_manifold = api_manifold?(e)
        if api_manifold == false && result[:closed]
          warnings << 'api_reports_not_manifold'
        end
        metrics = []
        if result[:volume]
          metrics << metric('volume', result[:volume], Units.volume_unit(base),
                            'in3', :volume, 'divergence_closed_shell',
                            'measured', result[:concave] ? 'verified_with_warnings' : 'verified',
                            result[:concave] ? ['concave_face_triangulated'] : [])
        end
        {
          entity: entity_ref(e, path),
          metrics: metrics,
          warnings: warnings.uniq,
          closed_shell: result[:closed],
          face_count: result[:face_count]
        }
      end

      def api_manifold?(e)
        return nil unless e.respond_to?(:manifold?)
        e.manifold?
      rescue StandardError
        nil
      end
    end

    # ==================================================================
    # Clasificación (§7.4) — reglas por nombre que SOLO sugieren
    # ==================================================================
    module Classification
      # Reglas por nombre/etiqueta: patrón → clase sugerida. Nunca se
      # aplican solas (find_unclassified_entities las devuelve como
      # sugerencias con rule_id; el cliente debe confirmarlas con
      # classify_entity). v1 de la heurística.
      NAME_RULES = [
        { rule_id: 'name_heuristic_v1', pattern: /\A(muro|wall)/i,
          classification: 'wall' },
        { rule_id: 'name_heuristic_v1', pattern: /\A(suelo|piso|floor)/i,
          classification: 'floor' },
        { rule_id: 'name_heuristic_v1', pattern: /\A(techo|roof|cubierta)/i,
          classification: 'roof' },
        { rule_id: 'name_heuristic_v1', pattern: /\A(ventana|window)/i,
          classification: 'window' },
        { rule_id: 'name_heuristic_v1', pattern: /\A(puerta|door)/i,
          classification: 'door' },
        { rule_id: 'name_heuristic_v1', pattern: /\A(viga|beam)/i,
          classification: 'beam' },
        { rule_id: 'name_heuristic_v1', pattern: /\A(columna|column)/i,
          classification: 'column' },
        { rule_id: 'name_heuristic_v1', pattern: /\A(losa|slab)/i,
          classification: 'slab' },
        { rule_id: 'name_heuristic_v1', pattern: /\A(escalera|stair)/i,
          classification: 'staircase' },
        { rule_id: 'name_heuristic_v1', pattern: /\A(habitacion|sala|room)/i,
          classification: 'room' }
      ].freeze

      module_function

      # Sugerencia por nombre (y definición); nil si no hay patrón.
      def suggest(e)
        candidates = [Api.name(e)]
        d = Api.definition_of(e)
        candidates << d.name if d.respond_to?(:name)
        candidates.compact.each do |n|
          next if n.to_s.empty?
          NAME_RULES.each do |rule|
            return rule.merge(matched: n) if rule[:pattern] =~ n.to_s
          end
        end
        nil
      end

      # Metadatos de la regla (§7.6: nombre y versión, procedimiento...).
      def rule_catalog
        [{
          rule_id: 'name_heuristic_v1',
          name: 'Heurística de nombre/definición',
          version: '1',
          entity_types: %w[group component_instance],
          procedure: 'coincidencia de prefijo del nombre de la entidad ' \
                     'o de su definición con el vocabulario es/en',
          output: 'classification',
          confidence: 'low',
          assumption: 'solo sugiere; la confirmación es siempre explícita ' \
                      '(classify_entity)'
        }]
      end

      def validate_classification!(value)
        unless CLASSIFICATIONS.include?(value.to_s)
          raise ArgumentError,
                "Clasificación '#{value}' no está en el catálogo: " \
                "#{CLASSIFICATIONS.join(', ')}"
        end
        value.to_s
      end

      # Escribe el bloque completo de clasificación con procedencia.
      def classify!(e, args, now)
        cls = validate_classification!(args['classification'])
        Api.set_meta!(e, 'classification', cls)
        %w[discipline level zone system].each do |k|
          next unless args[k]
          Api.set_meta!(e, k, args[k].to_s)
        end
        Api.set_meta!(e, 'include', args.key?('include') ? !!args['include'] : true)
        Api.set_meta!(e, 'review_state',
                      args['review_state'] || 'confirmed')
        Api.set_meta!(e, 'source', args['source'] || 'manual')
        Api.set_meta!(e, 'classified_at', now)
        cls
      end

      # Lee todo el diccionario de una entidad.
      def metadata(e)
        out = {}
        META_KEYS.each_key do |k|
          out[k] = Api.get_meta(e, k)
        end
        out
      end
    end
  end
end
