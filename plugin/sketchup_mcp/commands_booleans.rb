# commands_booleans.rb — Operaciones booleanas (v1.3.0; MOTOR HÍBRIDO v1.9.0):
# unión, resta e intersección entre sólidos. La Ruby API de SketchUp Pro
# expone booleanas NATIVAS de Group desde SketchUp 8.0 (union/subtract/
# intersect/trim/split/outer_shell; solo Pro, solo grupos); este plugin
# añade además su motor CSG propio (solid_ops.rb), que funciona con grupos
# E instancias en cualquier versión soportada.
#
# v1.9.0 — MOTOR HÍBRIDO: el parámetro `engine` elige el camino:
#   • 'auto' (por defecto): nativo si la instalación lo expone Y ambos
#     operandos son grupos; CSG en el resto,
#   • 'native': exige el nativo (error claro si no es aplicable),
#   • 'csg': motor propio siempre.
# El resultado de AMBOS caminos pasa por las MISMAS invariantes (manifold
# + volumen no degenerado) ANTES de tocar los operandos; si el nativo
# falla, auto descarta su resultado y cae al CSG (la respuesta reporta el
# camino usado en engine_used).
#
# Requisitos: ambas entidades deben ser grupos o componentes que SketchUp
# reconozca como sólidos (cerrados). El resultado se crea como grupo nuevo
# en la raíz del modelo y, por defecto, los originales se borran (como los
# Solid Tools nativos; un Ctrl+Z lo devuelve todo).
#
# v1.5.1: los originales SOLO se borran si el resultado supera la
# validación (strict_validation, activada por defecto): manifold, volumen
# no degenerado y reconstrucción sin caras omitidas. Si la validación
# falla, la operación entera se aborta (abort_operation en dispatch) y los
# operandos quedan intactos. Con strict_validation=false el resultado se
# conserva PERO también los originales, y la respuesta lo reporta con
# validated=false y validation_errors en warnings.
#
# This software is released under the MIT License.

require File.join(File.dirname(__FILE__), 'solid_ops')

module SketchupMCP
  module Commands
    module_function

    register('boolean_union') do |args|
      boolean_op(:union, args)
    end

    register('boolean_subtract') do |args|
      boolean_op(:subtract, args)
    end

    register('boolean_intersect') do |args|
      boolean_op(:intersect, args)
    end

    BOOLEAN_OP_NAMES = {
      union: 'Unión',
      subtract: 'Diferencia',
      intersect: 'Intersección'
    }.freeze

    def boolean_op(op, args)
      require_args(args, 'entity_a', 'entity_b')
      entity_a = find_entity_by_any(args['entity_a'])
      entity_b = find_entity_by_any(args['entity_b'])
      if entity_a.equal?(entity_b)
        raise ArgumentError, 'Las operaciones booleanas requieren dos entidades distintas'
      end
      [ ['entity_a', entity_a], ['entity_b', entity_b] ].each do |label, e|
        unless e.is_a?(Sketchup::Group) || e.is_a?(Sketchup::ComponentInstance)
          raise ArgumentError,
                "boolean_#{op}: '#{label}' debe ser un grupo o componente sólido " \
                "(recibió #{entity_type_name(e)}; agrupa la geometría con add_group " \
                'primero)'
        end
      end

      keep_originals = args['keep_originals'] == true
      strict = args['strict_validation'] != false
      result_name = args['result_name'].to_s
      result_name = "#{BOOLEAN_OP_NAMES[op]} #{entity_name_safe(entity_a)} + " \
                    "#{entity_name_safe(entity_b)}" if result_name.empty?

      engine = (args['engine'] || 'auto').to_s.downcase
      unless %w[auto native csg].include?(engine)
        raise ArgumentError,
              "engine inválido: '#{args['engine']}' (usa 'auto', 'native' o 'csg')"
      end
      native_usable = engine != 'csg' &&
                      SolidOps.native_booleans_available? &&
                      entity_a.is_a?(Sketchup::Group) &&
                      entity_b.is_a?(Sketchup::Group)
      if engine == 'native' && !native_usable
        reasons = []
        unless SolidOps.native_booleans_available?
          reasons << 'esta instalación de SketchUp no expone las booleanas ' \
                    'nativas de Group'
        end
        unless entity_a.is_a?(Sketchup::Group) && entity_b.is_a?(Sketchup::Group)
          reasons << 'ambos operandos deben ser GRUPOS (el nativo no acepta ' \
                    'instancias de componente)'
        end
        raise ArgumentError,
              "boolean_#{op} (engine=native) no es aplicable: " \
              "#{reasons.join('; ')}. Usa engine=auto (el CSG propio hará el " \
              'trabajo) o engine=csg'
      end

      # ----------------------------------------------------------------
      # v1.9: camino NATIVO (Group#union/subtract/intersect, SU 8.0+ Pro).
      # Mismas invariantes que el CSG antes de tocar un solo operando.
      # ----------------------------------------------------------------
      native_group = nil
      native_fail = nil
      if native_usable
        begin
          native_group = case op
                         when :union then entity_a.union(entity_b)
                         when :subtract then entity_a.subtract(entity_b)
                         when :intersect then entity_a.intersect(entity_b)
                         end
          if native_group.nil?
            native_fail = 'la operación nativa devolvió nil ' \
                          '(operandos no manifold o sin solape)'
          end
        rescue StandardError => e
          native_fail = "la operación nativa lanzó #{e.class}: #{e.message}"
        end
      end

      if native_group
        native_errors = []
        nmanifold = false
        nvolume = 0.0
        nprepared = []
        begin
          nfaces = SolidOps.extract_faces(native_group, 'el resultado nativo')
          ntol = [SolidOps.faces_diagonal(nfaces) * 1e-6, 1e-5].max
          ntol = 1e-2 if ntol > 1e-2
          nprepared = SolidOps.prepare_faces(nfaces)
          SolidOps.normalize_orientation!(nprepared)
          nmanifold = SolidOps.shell_closed?(nprepared, ntol)
          nvolume = SolidOps.shell_volume(nprepared)
          native_errors << 'el resultado no es un sólido cerrado (manifold)' unless nmanifold
          if nvolume.abs <= 1e-9 && op != :intersect
            native_errors << 'volumen del resultado nulo o casi nulo ' \
                             '(geometría degenerada)'
          end
        rescue StandardError => e
          native_errors << "no se pudo verificar el resultado nativo " \
                           "(#{e.class}: #{e.message})"
        end
        if native_errors.empty?
          native_group.name = result_name
          erased = false
          if !keep_originals
            [entity_a, entity_b].each do |e|
              begin
                e.erase!
              rescue StandardError
                nil
              end
            end
            erased = true
          end
          return {
            operation: op.to_s,
            result: entity_ref(native_group),
            result_name: native_group.name,
            engine_used: 'native',
            engine_note: 'booleanas nativas de Group (SketchUp Pro), ' \
                         'validadas con las mismas invariantes que el CSG',
            manifold: nmanifold,
            volume: nvolume.round(6),
            faces: nprepared.length,
            kept_from_a: nil,
            kept_from_b: nil,
            faces_merged: nil,
            merge_reverted: false,
            originals_erased: erased,
            validated: true,
            validation_errors: [],
            originals_preserved: keep_originals,
            warnings: []
          }
        elsif engine == 'native'
          begin
            native_group.erase!
          rescue StandardError
            nil
          end
          raise ArgumentError,
                "boolean_#{op} (engine=native): #{native_errors.join('; ')}. " \
                'Los operandos NO se han tocado; usa engine=auto para dejar ' \
                'que el CSG propio calcule el resultado'
        else
          begin
            native_group.erase!
          rescue StandardError
            nil
          end
          native_fail = native_errors.join('; ')
        end
      end

      # 1. Extraer las caras de ambos sólidos (coords de mundo)
      faces_a = SolidOps.extract_faces(entity_a, "'#{entity_name_safe(entity_a)}' (entity_a)")
      faces_b = SolidOps.extract_faces(entity_b, "'#{entity_name_safe(entity_b)}' (entity_b)")

      # 2. Motor CSG (v1.4: fusión de caras coplanarias del resultado,
      #    activable/desactivable con merge_faces; por defecto activada)
      res = SolidOps.boolean(faces_a, faces_b, op,
                             merge: args['merge_faces'] != false)

      # 3. Resultado vacío (p. ej. intersección de sólidos disjuntos)
      if res[:empty]
        return {
          operation: op.to_s,
          empty: true,
          manifold: false,
          volume: 0.0,
          faces: 0,
          kept_from_a: 0,
          kept_from_b: 0,
          faces_merged: 0,
          engine_used: 'csg',
          engine_note: native_fail ? "fallback desde el nativo (#{native_fail})" : nil,
          originals_kept: keep_originals,
          validated: false,
          validation_errors: ['la operación no produce geometría'],
          originals_preserved: true,
          note: 'La operación no produce geometría (¿los sólidos no se tocan?)'
        }
      end

      # 4. Reconstruir en un grupo nuevo en la raíz del modelo
      model = Sketchup.active_model
      group = model.entities.add_group
      created, rebuild_warnings = SolidOps.rebuild_faces(res[:faces], group.entities)
      group.name = result_name

      if created.empty?
        begin
          group.erase!
        rescue StandardError
          nil
        end
        raise ArgumentError,
              'No se pudo reconstruir el resultado (geometría degenerada); ' \
              'prueba con sólidos más simples'
      end

      # 5. v1.5.1: validar ANTES de tocar los originales. Si falla con la
      #    validación estricta, se eleva el error y dispatch aborta la
      #    operación completa: el grupo reconstruido desaparece y los
      #    operandos quedan intactos.
      validated, validation_errors = validate_boolean_result(op, res, created, rebuild_warnings)
      if !validated && strict
        raise ArgumentError,
              "boolean_#{op}: el resultado no superó la validación " \
              "(#{validation_errors.join('; ')}). Se conserva el modelo " \
              'original y los operandos NO se han borrado. Revisa la geometría ' \
              'de los sólidos (p. ej. sólidos que solo se tocan por una arista ' \
              'producen resultados no manifold) o repite con ' \
              'strict_validation=false para aceptarlo conservando además los ' \
              'originales'
      end

      # 6. Borrar originales (como los Solid Tools nativos) — solo tras
      #    superar la validación o tras un escapamiento explícito (en cuyo
      #    caso también se conservan).
      erased = false
      if validated && !keep_originals
        [entity_a, entity_b].each do |e|
          begin
            e.erase!
          rescue StandardError
            nil
          end
        end
        erased = true
      end

      warnings = res[:warnings] + rebuild_warnings
      warnings += ['validación desactivada por el cliente ' \
                   "(strict_validation=false): #{validation_errors.join('; ')}"] if !validated && !strict
      # v1.9: si el nativo se intentó y falló, el CSG lo sustituye y se
      # reporta (nada se oculta al cliente)
      if native_fail
        warnings << "el motor nativo falló (#{native_fail}); el resultado " \
                   'lo ha calculado el CSG propio'
      end

      {
        operation: op.to_s,
        result: entity_ref(group),
        result_name: group.name,
        engine_used: 'csg',
        engine_note: native_fail ? 'fallback desde el nativo' : nil,
        manifold: res[:manifold],
        volume: res[:volume].round(6),
        faces: created.length,
        kept_from_a: res[:kept_from_a],
        kept_from_b: res[:kept_from_b],
        faces_merged: res[:faces_merged],
        merge_reverted: res[:merge_reverted] == true,
        originals_erased: erased,
        # v1.5.1: contrato aditivo de validación y preservación
        validated: validated,
        validation_errors: validation_errors,
        originals_preserved: keep_originals || !validated,
        warnings: warnings
      }
    end

    # v1.5.1: comprobaciones de integridad del resultado booleano antes de
    # permitir el borrado de los operandos. Devuelve [validado?, errores[]].
    # La tolerancia de volumen (1e-9 in³ ≈ 1.6e-17 m³) solo destapa
    # resultados realmente degenerados; el motor ya avisa con su propia
    # tolerancia para casos límite menos graves.
    def validate_boolean_result(op, res, created, rebuild_warnings)
      errors = []
      errors << 'el resultado no es un sólido cerrado (manifold)' if res[:manifold] != true
      if res[:volume].to_f.abs <= 1e-9 && op != :intersect
        errors << 'volumen del resultado nulo o casi nulo (geometría degenerada)'
      end
      if created.length < res[:faces].to_a.length
        errors << 'caras del resultado que no se pudieron reconstruir'
      end
      errors.concat(rebuild_warnings.map { |w| "reconstrucción: #{w}" })
      [errors.empty?, errors]
    end
  end
end
