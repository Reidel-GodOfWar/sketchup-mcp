# commands_booleans.rb — Comandos de operaciones booleanas (v1.3.0):
# unión, resta e intersección entre sólidos, implementadas en Ruby puro
# por solid_ops.rb (la Ruby API de SketchUp no expone los Solid Tools).
#
# Requisitos: ambas entidades deben ser grupos o componentes que SketchUp
# reconozca como sólidos (cerrados). El resultado se crea como grupo nuevo
# en la raíz del modelo y, por defecto, los originales se borran (como los
# Solid Tools nativos; un Ctrl+Z lo devuelve todo).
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
      result_name = args['result_name'].to_s
      result_name = "#{BOOLEAN_OP_NAMES[op]} #{entity_name_safe(entity_a)} + " \
                    "#{entity_name_safe(entity_b)}" if result_name.empty?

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
          originals_kept: keep_originals,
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

      # 5. Borrar originales (como los Solid Tools nativos)
      erased = false
      unless keep_originals
        [entity_a, entity_b].each do |e|
          begin
            e.erase!
          rescue StandardError
            nil
          end
        end
        erased = true
      end

      {
        operation: op.to_s,
        result: entity_ref(group),
        result_name: group.name,
        manifold: res[:manifold],
        volume: res[:volume].round(6),
        faces: created.length,
        kept_from_a: res[:kept_from_a],
        kept_from_b: res[:kept_from_b],
        faces_merged: res[:faces_merged],
        merge_reverted: res[:merge_reverted] == true,
        originals_erased: erased,
        warnings: res[:warnings] + rebuild_warnings
      }
    end
  end
end
