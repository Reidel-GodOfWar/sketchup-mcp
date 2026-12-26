# commands_architectural.rb — Herramientas arquitectónicas (v1.9.0).
#
# Doce comandos (ROADMAP §9.1): create_wall · create_floor · create_roof ·
# create_opening · create_staircase · create_beam · create_column ·
# create_slab · create_room · create_grid · create_building_level ·
# create_array_pattern.
#
# Contrato común (el mismo que exige el ROADMAP para cada herramienta):
#   • unidades EXPLÍCITAS: el servidor MCP convierte todo a pulgadas
#     (unidad interna) antes de llamar; aquí solo se validan rangos,
#   • cada pieza nace dentro de su propio GRUPO con nombre,
#   • METADATOS de clasificación v1.7 (diccionario skmcp_measure:
#     classification, level, zone, system, source='tool:<nombre>',
#     review_state='confirmed') — la cadena v1.7/v1.8 (mediciones y
#     cantidades) las reconoce SIN pasos extra,
#   • resultado VERIFICABLE: volumen por teorema de la divergencia,
#     cierre manifold y bounding box calculados tras crear la geometría.
#
# Construcción geométrica: sólidos como CÁSCARAS EXPLÍCITAS de caras
# orientadas hacia fuera (misma convención que el cubo del corpus
# §11.5), en lugar de pushpull. Motivo: las caras explícitas se cosen
# solas en SketchUp real Y son una cáscara cerrada medible en el mock
# de los tests (donde pushpull solo registra un evento), de modo que
# todo volumen queda certificado analíticamente en la integración.
#
# This software is released under the MIT License.

module SketchupMCP
  module Commands
    module_function

    # ------------------------------------------------------------------
    # Constantes de validación
    # ------------------------------------------------------------------

    MAX_STAIRCASE_STEPS = 50
    MAX_GRID_LINES = 50          # por eje
    MAX_PATTERN_COPIES = 200
    MAX_POLYGON_SIDES = 96
    MIN_POLYGON_SIDES = 3

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------

    # Valida una dimensión positiva (en pulgadas ya convertidas).
    def arch_dim!(value, name)
      v = num(value)
      raise ArgumentError, "'#{name}' debe ser un número > 0" unless v > 0.0
      v
    end

    def arch_opt_dim(value, name)
      return nil if value.nil?
      v = num(value)
      raise ArgumentError, "'#{name}' debe ser un número > 0" unless v > 0.0
      v
    end

    # Dirección del eje longitudinal ('x' o 'y').
    def arch_direction!(value)
      dir = value.to_s.downcase
      raise ArgumentError,
            "Dirección inválida: '#{value}' (usa 'x' o 'y')" unless %w[x y].include?(dir)
      dir
    end

    # Escribe el bloque de clasificación v1.7 con procedencia de
    # herramienta (review_state 'confirmed': la geometría la genera una
    # herramienta con contrato, no una heurística).
    def arch_classify!(entity, classification, tool, args, include: true)
      now = Time.now.utc.strftime('%Y-%m-%dT%H:%M:%SZ')
      payload = {
        'classification' => classification,
        'source' => "tool:#{tool}",
        'review_state' => 'confirmed',
        'include' => include
      }
      %w[level zone system].each do |k|
        payload[k] = args[k].to_s if args[k] && !args[k].to_s.empty?
      end
      SketchupMCP::Measurements::Classification.classify!(entity, payload, now)
      now
    end

    # Verifica la geometría creada: caras, cierre manifold, volumen y
    # bbox (en pulgadas). Reutiliza el núcleo de solid_ops (mismo motor
    # que valida los resultados booleanos).
    def arch_verify(entity, label = 'la geometría creada')
      faces = SolidOps.extract_faces(entity, label)
      tol = [SolidOps.faces_diagonal(faces) * 1e-6, 1e-5].max
      tol = 1e-2 if tol > 1e-2
      prepared = SolidOps.prepare_faces(faces)
      SolidOps.normalize_orientation!(prepared)
      {
        faces: prepared.length,
        manifold: SolidOps.shell_closed?(prepared, tol),
        volume: SolidOps.shell_volume(prepared),
        bounds: SolidOps.faces_bounds(prepared)
      }
    end

    # Respuesta verificable estándar de las herramientas arquitectónicas.
    def arch_result(group, classification, tool, args, extra = {})
      verify = arch_verify(group, "'#{group.name}' (#{tool})")
      result = {
        entity: entity_ref(group),
        name: group.name,
        tool: tool,
        classification: classification,
        faces: verify[:faces],
        manifold: verify[:manifold],
        volume: verify[:volume].round(9),
        bounds: { min: verify[:bounds][0], max: verify[:bounds][1] },
        metadata: SketchupMCP::Measurements::Classification.metadata(group),
        warnings: extra[:warnings] || []
      }
      result.merge!(extra[:extra] || {})
      result
    end

    # ------------------------------------------------------------------
    # Constructores de sólidos (cáscaras explícitas orientadas hacia
    # fuera; convención de viento del corpus §11.5)
    # ------------------------------------------------------------------

    # Caja sólida [o.x..o.x+w, o.y..o.y+d, o.z..o.z+h]: 6 caras.
    def arch_solid_box(ents, o, w, d, h)
      x0 = o.x; y0 = o.y; z0 = o.z
      x1 = x0 + w; y1 = y0 + d; z1 = z0 + h
      quads = [
        [[x0, y0, z0], [x0, y1, z0], [x1, y1, z0], [x1, y0, z0]], # fondo (-Z)
        [[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], # tapa (+Z)
        [[x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]], # frente (-Y)
        [[x1, y1, z0], [x0, y1, z0], [x0, y1, z1], [x1, y1, z1]], # fondo (+Y)
        [[x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0]], # izquierda (-X)
        [[x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]]  # derecha (+X)
      ]
      quads.map { |q| ents.add_face(q.map { |p| Geom::Point3d.new(p[0], p[1], p[2]) }) }
    end

    # Prisma de sección triangular (cubierta a dos aguas, cuerpo macizo).
    # Caballete paralelo al eje `ridge` (:x o :y); `rise` es la altura del
    # caballete sobre la base; `overhang` extiende la huella en las 4
    # direcciones. 5 caras: 2 frontones + 2 faldones + base.
    def arch_gable_solid(ents, o, w, d, rise, overhang, ridge)
      x0 = o.x - overhang; x1 = o.x + w + overhang
      y0 = o.y - overhang; y1 = o.y + d + overhang
      z0 = o.z; zr = o.z + rise
      if ridge == :x
        # caballete paralelo a X: sección triangular en el plano YZ
        ymid = (y0 + y1) / 2.0
        faces = [
          [[x0, y0, z0], [x0, y1, z0], [x0, ymid, zr]],                   # frontón x0
          [[x1, y0, z0], [x1, ymid, zr], [x1, y1, z0]],                   # frontón x1
          [[x0, y0, z0], [x0, ymid, zr], [x1, ymid, zr], [x1, y0, z0]],   # faldón y0
          [[x0, y1, z0], [x1, y1, z0], [x1, ymid, zr], [x0, ymid, zr]],   # faldón y1
          [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0]]        # base
        ]
      else
        # caballete paralelo a Y: sección triangular en el plano XZ
        xmid = (x0 + x1) / 2.0
        faces = [
          [[x0, y0, z0], [xmid, y0, zr], [x1, y0, z0]],                   # frontón y0
          [[x0, y1, z0], [x1, y1, z0], [xmid, y1, zr]],                   # frontón y1
          [[x0, y0, z0], [x0, y1, z0], [x0, y1, zr], [xmid, y0, zr]],     # faldón x0
          [[x1, y0, z0], [xmid, y0, zr], [xmid, y1, zr], [x1, y1, z0]],   # faldón x1
          [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0]]        # base
        ]
      end
      faces.map { |f| ents.add_face(f.map { |p| Geom::Point3d.new(p[0], p[1], p[2]) }) }
    end

    # Prisma regular de N lados (columna/pilar circular aproximado por
    # polígono): centro (cx, cy), base z0, altura h, radio r.
    # Volumen = área del N-gono × h (certificado analítico).
    # Cada cara lateral es un elemento INDEPENDIENTE de la lista (v1.9:
    # la versión anidada dentro de un map producía anillos anidados y
    # Geom::Point3d.new recibía Arrays).
    def arch_ngon_solid(ents, cx, cy, z0, h, r, sides)
      unless sides.is_a?(Integer) && sides >= MIN_POLYGON_SIDES &&
             sides <= MAX_POLYGON_SIDES
        raise ArgumentError,
              "segments debe ser un entero entre #{MIN_POLYGON_SIDES} y " \
              "#{MAX_POLYGON_SIDES}"
      end
      z1 = z0 + h
      bottom = (0...sides).map do |i|
        a = 2.0 * Math::PI * i / sides
        [cx + r * Math.cos(a), cy + r * Math.sin(a), z0]
      end
      top = bottom.map { |p| [p[0], p[1], z1] }
      # Apareamiento de aristas dirigidas (shell_closed?): cada segmento
      # debe recorrerse UNA vez en cada sentido. Base en orden, tapa
      # invertida y lateral [Bj, Bi, Ti, Tj] cumplen el contrato.
      faces = [bottom, top.reverse] # tapas
      (0...sides).each do |i|
        j = (i + 1) % sides
        faces << [bottom[j], bottom[i], top[i], top[j]] # lateral i
      end
      faces.map { |f| ents.add_face(f.map { |p| Geom::Point3d.new(p[0], p[1], p[2]) }) }
    end

    def arch_ngon_area(r, sides)
      0.5 * sides * r * r * Math.sin(2.0 * Math::PI / sides)
    end

    # Escalera maciza como UN PRISMA de sección escalonada (v1.9): el
    # contorno 2D de la sección (huella total × altura total con los
    # peldaños como escalones del polígono) se extruye a lo ancho. Las
    # cajas apiladas dejan aristas de T-junction entre pasos vecinos
    # (caras parcialmente coincidentes que ni SketchUp ni el validador
    # dividen: shell no manifold); el prisma cierra limpio y certifica
    # manifold=true con el MISMO volumen run·w·riser·Σi.
    def arch_stair_solid(ents, o, direction, width, run, riser, steps)
      length = steps * run
      total = steps * riser
      # Perfil del macizo en el plano de subida: base, cara trasera y
      # los peldaños descendentes (cada paso: huella horizontal +
      # contrahuilla vertical).
      profile = [[0.0, 0.0], [length, 0.0], [length, total]]
      x = length
      z = total
      (steps - 1).downto(1) do |_k|
        x -= run
        profile << [x, z]
        z -= riser
        profile << [x, z]
      end
      profile << [0.0, riser]
      # Apareamiento de aristas dirigidas (shell_closed?): cada segmento
      # una vez en cada sentido. Tapa cercana en orden del perfil, tapa
      # lejana invertida y lateral [Pj@cerca, Pi@cerca, Pi@lejos, Pj@lejos].
      faces = []
      if direction == 'x'
        y0 = o.y
        y1 = o.y + width
        faces << profile.map { |a, b| Geom::Point3d.new(o.x + a, y0, o.z + b) }
        faces << profile.reverse.map { |a, b| Geom::Point3d.new(o.x + a, y1, o.z + b) }
        profile.each_index do |i|
          j = (i + 1) % profile.length
          ax, az = profile[i]
          bx, bz = profile[j]
          faces << [Geom::Point3d.new(o.x + bx, y0, o.z + bz),
                    Geom::Point3d.new(o.x + ax, y0, o.z + az),
                    Geom::Point3d.new(o.x + ax, y1, o.z + az),
                    Geom::Point3d.new(o.x + bx, y1, o.z + bz)]
        end
      else
        x0 = o.x
        x1 = o.x + width
        faces << profile.map { |a, b| Geom::Point3d.new(x0, o.y + a, o.z + b) }
        faces << profile.reverse.map { |a, b| Geom::Point3d.new(x1, o.y + a, o.z + b) }
        profile.each_index do |i|
          j = (i + 1) % profile.length
          ax, az = profile[i]
          bx, bz = profile[j]
          faces << [Geom::Point3d.new(x0, o.y + bx, o.z + bz),
                    Geom::Point3d.new(x0, o.y + ax, o.z + az),
                    Geom::Point3d.new(x1, o.y + ax, o.z + az),
                    Geom::Point3d.new(x1, o.y + bx, o.z + bz)]
        end
      end
      faces.map { |f| ents.add_face(f) }
    end

    # ------------------------------------------------------------------
    # Muro, suelo, losa, viga, columna
    # ------------------------------------------------------------------

    register('create_wall') do |args|
      require_args(args, 'origin', 'length', 'height', 'thickness')
      o = pt(args['origin'])
      length = arch_dim!(args['length'], 'length')
      height = arch_dim!(args['height'], 'height')
      thickness = arch_dim!(args['thickness'], 'thickness')
      direction = arch_direction!(args['direction'] || 'x')
      model = Sketchup.active_model
      group = model.entities.add_group
      group.name = (args['name'] && !args['name'].to_s.empty? ? args['name'] : 'Muro')
      w, d = direction == 'x' ? [length, thickness] : [thickness, length]
      arch_solid_box(group.entities, o, w, d, height)
      arch_classify!(group, 'wall', 'create_wall', args)
      arch_result(group, 'wall', 'create_wall', args)
    end

    register('create_floor') do |args|
      require_args(args, 'origin', 'width', 'depth', 'thickness')
      o = pt(args['origin'])
      w = arch_dim!(args['width'], 'width')
      d = arch_dim!(args['depth'], 'depth')
      h = arch_dim!(args['thickness'], 'thickness')
      group = Sketchup.active_model.entities.add_group
      group.name = (args['name'] && !args['name'].to_s.empty? ? args['name'] : 'Suelo')
      arch_solid_box(group.entities, o, w, d, h)
      arch_classify!(group, 'floor', 'create_floor', args)
      arch_result(group, 'floor', 'create_floor', args)
    end

    register('create_slab') do |args|
      require_args(args, 'origin', 'width', 'depth', 'thickness')
      o = pt(args['origin'])
      w = arch_dim!(args['width'], 'width')
      d = arch_dim!(args['depth'], 'depth')
      h = arch_dim!(args['thickness'], 'thickness')
      group = Sketchup.active_model.entities.add_group
      group.name = (args['name'] && !args['name'].to_s.empty? ? args['name'] : 'Losa')
      arch_solid_box(group.entities, o, w, d, h)
      arch_classify!(group, 'slab', 'create_slab', args)
      arch_result(group, 'slab', 'create_slab', args)
    end

    register('create_beam') do |args|
      require_args(args, 'origin', 'length', 'width', 'height')
      o = pt(args['origin'])
      length = arch_dim!(args['length'], 'length')
      w = arch_dim!(args['width'], 'width')
      h = arch_dim!(args['height'], 'height')
      direction = arch_direction!(args['direction'] || 'x')
      group = Sketchup.active_model.entities.add_group
      group.name = (args['name'] && !args['name'].to_s.empty? ? args['name'] : 'Viga')
      bw, bd = direction == 'x' ? [length, w] : [w, length]
      arch_solid_box(group.entities, o, bw, bd, h)
      arch_classify!(group, 'beam', 'create_beam', args)
      arch_result(group, 'beam', 'create_beam', args)
    end

    register('create_column') do |args|
      require_args(args, 'origin', 'width', 'depth', 'height')
      o = pt(args['origin'])
      w = arch_dim!(args['width'], 'width')
      d = arch_dim!(args['depth'], 'depth')
      h = arch_dim!(args['height'], 'height')
      shape = (args['shape'] || 'rectangular').to_s.downcase
      group = Sketchup.active_model.entities.add_group
      group.name = (args['name'] && !args['name'].to_s.empty? ? args['name'] : 'Columna')
      if shape == 'rectangular'
        arch_solid_box(group.entities, o, w, d, h)
      elsif shape == 'circular'
        r = arch_dim!(args['radius'], 'radius (obligatoria con shape=circular)')
        sides = args['segments'] ? args['segments'].to_i : 24
        arch_ngon_solid(group.entities, o.x, o.y, o.z, h, r, sides)
      else
        raise ArgumentError,
              "shape inválida: '#{shape}' (usa 'rectangular' o 'circular')"
      end
      arch_classify!(group, 'column', 'create_column', args)
      arch_result(group, 'column', 'create_column', args)
    end

    # ------------------------------------------------------------------
    # Cubierta
    # ------------------------------------------------------------------

    register('create_roof') do |args|
      require_args(args, 'origin', 'width', 'depth')
      o = pt(args['origin'])
      w = arch_dim!(args['width'], 'width')
      d = arch_dim!(args['depth'], 'depth')
      roof_type = (args['roof_type'] || 'flat').to_s.downcase
      overhang = args['overhang'] ? num(args['overhang']) : 0.0
      raise ArgumentError, "'overhang' debe ser >= 0" if overhang < 0.0
      warnings = []
      group = Sketchup.active_model.entities.add_group
      group.name = (args['name'] && !args['name'].to_s.empty? ? args['name'] : 'Cubierta')
      if roof_type == 'flat'
        thickness = arch_dim!(args['thickness'],
                              "thickness (obligatoria con roof_type=flat)")
        if args['height'] && num(args['height']) > 0.0
          warnings << "roof_type=flat ignora 'height'; la cubierta se apoya " \
                      'en origin.z (sube origin.z para elevarla)'
        end
        arch_solid_box(group.entities,
                       Geom::Point3d.new(o.x - overhang, o.y - overhang, o.z),
                       w + 2 * overhang, d + 2 * overhang, thickness)
      elsif roof_type == 'gable'
        rise = arch_dim!(args['height'],
                         "height (altura del caballete, obligatoria con roof_type=gable)")
        if args['thickness'] && num(args['thickness']) > 0.0
          warnings << "roof_type=gable no aplica 'thickness': el cuerpo es " \
                      'macizo (los faldones van hasta el canto)'
        end
        ridge = w >= d ? :x : :y
        arch_gable_solid(group.entities, o, w, d, rise, overhang, ridge)
        warnings << "caballete paralelo al eje #{ridge == :x ? 'X (ancho)' : 'Y (fondo)'} " \
                    '(el eje mayor de la huella)'
      else
        raise ArgumentError,
              "roof_type inválido: '#{roof_type}' (usa 'flat' o 'gable')"
      end
      arch_classify!(group, 'roof', 'create_roof', args)
      arch_result(group, 'roof', 'create_roof', args, warnings: warnings)
    end

    # ------------------------------------------------------------------
    # Escalera (macizo escalonado)
    # ------------------------------------------------------------------

    register('create_staircase') do |args|
      require_args(args, 'origin', 'width', 'total_rise', 'steps', 'step_run')
      o = pt(args['origin'])
      width = arch_dim!(args['width'], 'width')
      total_rise = arch_dim!(args['total_rise'], 'total_rise')
      steps = args['steps'].to_i
      unless steps >= 2 && steps <= MAX_STAIRCASE_STEPS
        raise ArgumentError,
              "steps debe estar entre 2 y #{MAX_STAIRCASE_STEPS}"
      end
      run = arch_dim!(args['step_run'], 'step_run')
      direction = arch_direction!(args['direction'] || 'x')
      riser = total_rise / steps
      group = Sketchup.active_model.entities.add_group
      group.name = (args['name'] && !args['name'].to_s.empty? ? args['name'] : 'Escalera')
      arch_stair_solid(group.entities, o, direction, width, run, riser, steps)
      arch_classify!(group, 'staircase', 'create_staircase', args)
      # Volumen esperado del macizo escalonado: run*width*riser*Σi
      expected = (run * width * riser * steps * (steps + 1) / 2.0).round(9)
      arch_result(group, 'staircase', 'create_staircase', args,
                  extra: { steps: steps, riser: riser, step_run: run,
                           expected_volume: expected,
                           solid_body: true })
    end

    # ------------------------------------------------------------------
    # Habitación: 4 muros (sin doble conteo en esquinas) + suelo opcional
    # ------------------------------------------------------------------

    register('create_room') do |args|
      require_args(args, 'origin', 'width', 'depth', 'height', 'wall_thickness')
      o = pt(args['origin'])
      w = arch_dim!(args['width'], 'width')
      d = arch_dim!(args['depth'], 'depth')
      h = arch_dim!(args['height'], 'height')
      t = arch_dim!(args['wall_thickness'], 'wall_thickness')
      ft = arch_opt_dim(args['floor_thickness'], 'floor_thickness')
      unless w > 2 * t && d > 2 * t
        raise ArgumentError,
              "la habitación debe ser mayor que el doble de wall_thickness " \
              "(width y depth > #{2 * t})"
      end
      model = Sketchup.active_model
      room = model.entities.add_group
      room.name = (args['name'] && !args['name'].to_s.empty? ? args['name'] : 'Habitación')
      walls = [
        ['Muro frente', Geom::Point3d.new(o.x, o.y, o.z), w, t],
        ['Muro fondo', Geom::Point3d.new(o.x, o.y + d - t, o.z), w, t],
        ['Muro izquierda', Geom::Point3d.new(o.x, o.y + t, o.z), t, d - 2 * t],
        ['Muro derecha', Geom::Point3d.new(o.x + w - t, o.y + t, o.z), t, d - 2 * t]
      ]
      wall_refs = []
      wall_entries = []
      walls.each do |wname, wo, ww, wd|
        wall = room.entities.add_group
        wall.name = wname
        arch_solid_box(wall.entities, wo, ww, wd, h)
        arch_classify!(wall, 'wall', 'create_room', args)
        wall_refs << entity_ref(wall)
        # verificación POR MURO: el contenedor agrupa sub-grupos y el
        # extractor de sólidos trabaja sobre caras directas
        v = arch_verify(wall, "'#{wname}' (create_room)")
        wall_entries << { name: wname, faces: v[:faces],
                          manifold: v[:manifold], volume: v[:volume].round(9) }
      end
      floor_ref = nil
      floor_entry = nil
      if ft
        floor = room.entities.add_group
        floor.name = 'Suelo'
        arch_solid_box(floor.entities, o, w, d, ft)
        arch_classify!(floor, 'floor', 'create_room', args)
        floor_ref = entity_ref(floor)
        v = arch_verify(floor, "'Suelo' (create_room)")
        floor_entry = { name: 'Suelo', faces: v[:faces],
                        manifold: v[:manifold], volume: v[:volume].round(9) }
      end
      # Contenedor organizativo: no aporta geometría, se excluye de las
      # mediciones (los muros y el suelo SÍ se miden, cada uno clasificado).
      arch_classify!(room, 'room', 'create_room', args, include: false)
      pieces = wall_entries + [floor_entry].compact
      total_volume = pieces.sum { |p| p[:volume] }
      all_manifold = pieces.all? { |p| p[:manifold] }
      total_faces = pieces.sum { |p| p[:faces] }
      {
        entity: entity_ref(room),
        name: room.name,
        tool: 'create_room',
        classification: 'room',
        walls: wall_refs,
        floor: floor_ref,
        pieces: pieces,
        faces: total_faces,
        manifold: all_manifold,
        volume: total_volume.round(9),
        bounds: { min: [o.x, o.y, o.z], max: [o.x + w, o.y + d, o.z + h] },
        metadata: SketchupMCP::Measurements::Classification.metadata(room),
        warnings: ['los muros laterales se acuan entre frente y fondo para ' \
                   'que el conteo de esquinas no se duplique en mediciones']
      }
    end

    # ------------------------------------------------------------------
    # Retícula de ejes (datum): líneas + etiquetas, fuera de mediciones
    # ------------------------------------------------------------------

    register('create_grid') do |args|
      require_args(args, 'origin', 'cols', 'rows', 'col_spacing', 'row_spacing')
      o = pt(args['origin'])
      cols = args['cols'].to_i
      rows = args['rows'].to_i
      unless cols >= 1 && cols <= MAX_GRID_LINES && rows >= 1 && rows <= MAX_GRID_LINES
        raise ArgumentError,
              "cols y rows deben estar entre 1 y #{MAX_GRID_LINES}"
      end
      cs = arch_dim!(args['col_spacing'], 'col_spacing')
      rs = arch_dim!(args['row_spacing'], 'row_spacing')
      label_height = args['label_height'] ? num(args['label_height']) : 12.0
      label_offset = 24.0 # separación de las etiquetas respecto a la retícula
      group = Sketchup.active_model.entities.add_group
      group.name = (args['name'] && !args['name'].to_s.empty? ? args['name'] : 'Retícula')
      ents = group.entities
      total_length = 0.0
      (0..cols).each do |i|
        x = o.x + i * cs
        ents.add_line(Geom::Point3d.new(x, o.y, o.z),
                      Geom::Point3d.new(x, o.y + rows * rs, o.z))
        total_length += rows * rs
      end
      (0..rows).each do |j|
        y = o.y + j * rs
        ents.add_line(Geom::Point3d.new(o.x, y, o.z),
                      Geom::Point3d.new(o.x + cols * cs, y, o.z))
        total_length += cols * cs
      end
      labels = 0
      row_letters = ('A'..'ZZ').to_a # más allá de Z: AA, AB, ...
      (0..cols).each do |i|
        text = ents.add_text((i + 1).to_s,
                             Geom::Point3d.new(o.x + i * cs, o.y - label_offset, o.z))
        text.height = label_height if text.respond_to?(:height=)
        labels += 1
      end
      (0..rows).each do |j|
        text = ents.add_text(row_letters[j] || j.to_s,
                             Geom::Point3d.new(o.x - label_offset, o.y + j * rs, o.z))
        text.height = label_height if text.respond_to?(:height=)
        labels += 1
      end
      # Datum, no cantidad constructiva: classification 'other' y excluido
      # de las mediciones (sus líneas no deben sumar a los cómputos).
      arch_classify!(group, 'other', 'create_grid', args, include: false)
      {
        entity: entity_ref(group),
        name: group.name,
        tool: 'create_grid',
        classification: 'other',
        cols: cols,
        rows: rows,
        lines: cols + 1 + rows + 1,
        labels: labels,
        total_length: total_length.round(9),
        extent: { x: cols * cs, y: rows * rs },
        metadata: SketchupMCP::Measurements::Classification.metadata(group),
        warnings: []
      }
    end

    # ------------------------------------------------------------------
    # Nivel de edificio: capa + grupo contenedor con metadatos
    # ------------------------------------------------------------------

    register('create_building_level') do |args|
      require_args(args, 'elevation')
      elevation = num(args['elevation'])
      height = arch_opt_dim(args['height'], 'height')
      model = Sketchup.active_model
      name = (args['name'] && !args['name'].to_s.empty? ? args['name'].to_s : nil)
      unless name
        n = model.layers.to_a.count { |l| l.name =~ /\ANivel \d+\z/ } + 1
        name = "Nivel #{n}"
      end
      elevation_m = elevation * 0.0254
      layer_name = format('%s (+%.2f m)', name, elevation_m)
      if model.layers.to_a.any? { |l| l.name == layer_name }
        raise ArgumentError,
              "ya existe la capa '#{layer_name}': usa otro name o elevación"
      end
      layer = model.layers.add(layer_name)
      group = model.entities.add_group
      group.name = name
      # Contenedor organizativo (sin geometría): registra el nivel en sus
      # metadatos; las herramientas create_* aceptan level=<nombre> y así
      # toda la cadena v1.7/v1.8 agrupa por planta sin transformaciones
      # dobles (la elevación es DATO, no desplazamiento).
      arch_classify!(group, 'other', 'create_building_level', args, include: false)
      SketchupMCP::Measurements::Api.set_meta!(group, 'system', 'level')
      {
        entity: entity_ref(group),
        name: name,
        tool: 'create_building_level',
        classification: 'other',
        layer: { name: layer_name },
        elevation_in: elevation,
        elevation_m: elevation_m.round(6),
        height_in: height,
        metadata: SketchupMCP::Measurements::Classification.metadata(group),
        warnings: ['la elevación es metadato del nivel, no un ' \
                   'desplazamiento: pasa level=#{name.inspect} a las ' \
                   'herramientas create_* para etiquetar cada entidad']
      }
    end

    # ------------------------------------------------------------------
    # Patrón de copias (lineal o en retícula) con herencia de metadatos
    # ------------------------------------------------------------------

    register('create_array_pattern') do |args|
      require_args(args, 'entity_id')
      source = find_entity_by_any(args['entity_id'])
      pattern = (args['pattern'] || 'linear').to_s.downcase
      unless %w[linear grid].include?(pattern)
        raise ArgumentError,
              "pattern inválido: '#{pattern}' (usa 'linear' o 'grid')"
      end
      case pattern
      when 'linear'
        require_args(args, 'count', 'col_spacing')
        count = args['count'].to_i
        cs = arch_dim!(args['col_spacing'], 'col_spacing')
        dz = args['dz'] ? num(args['dz']) : 0.0
        total = count
      when 'grid'
        require_args(args, 'cols', 'rows', 'col_spacing', 'row_spacing')
        cols = args['cols'].to_i
        rows = args['rows'].to_i
        unless cols >= 1 && rows >= 1
          raise ArgumentError, 'cols y rows deben ser >= 1'
        end
        cs = arch_dim!(args['col_spacing'], 'col_spacing')
        rs = arch_dim!(args['row_spacing'], 'row_spacing')
        total = cols * rows
      end
      unless total >= 1 && total <= MAX_PATTERN_COPIES
        raise ArgumentError,
              "el patrón produciría #{total} copias; el máximo es " \
              "#{MAX_PATTERN_COPIES}"
      end
      defn = source.respond_to?(:definition) ? source.definition : nil
      raise ArgumentError,
            'No se pudo obtener la definición de la entidad (solo se ' \
            'pueden patronear grupos y componentes)' if defn.nil?
      src_name = entity_name_safe(source)
      group = Sketchup.active_model.entities.add_group
      group.name = (args['name'] && !args['name'].to_s.empty? ? args['name'] :
                                                        "Patrón #{src_name}")
      # herencia de metadatos de clasificación (v1.7) a cada copia
      src_meta = SketchupMCP::Measurements::Classification.metadata(source)
      now = Time.now.utc.strftime('%Y-%m-%dT%H:%M:%SZ')
      copies = []
      positions = []
      if pattern == 'linear'
        positions = (1..total).map { |i| [i * cs, 0.0, dz] }
      else
        (0...cols).each do |i|
          (0...rows).each do |j|
            positions << [i * cs, j * rs, 0.0]
          end
        end
      end
      positions.each do |dx, dy, dzv|
        tr = Geom::Transformation.translation(
          Geom::Vector3d.new(dx, dy, dzv || 0.0))
        copy = group.entities.add_instance(defn, tr * source.transformation)
        if src_meta['classification']
          SketchupMCP::Measurements::Classification.classify!(copy, {
            'classification' => src_meta['classification'],
            'level' => src_meta['level'], 'zone' => src_meta['zone'],
            'source' => 'tool:create_array_pattern',
            'review_state' => 'confirmed'
          }.compact, now)
        end
        copies << entity_ref(copy)
      end
      arch_classify!(group, 'other', 'create_array_pattern', args, include: false)
      SketchupMCP::Measurements::Api.set_meta!(group, 'system', 'pattern')
      {
        entity: entity_ref(group),
        name: group.name,
        tool: 'create_array_pattern',
        pattern: pattern,
        original: entity_ref(source),
        copies: copies,
        count: copies.length,
        classification: src_meta['classification'],
        metadata: SketchupMCP::Measurements::Classification.metadata(group),
        warnings: []
      }
    end

    # ------------------------------------------------------------------
    # Abertura en muro: resta booleana verificada + marcador de hueco
    # ------------------------------------------------------------------

    register('create_opening') do |args|
      require_args(args, 'entity_id', 'opening_type', 'width', 'height')
      wall = find_entity_by_any(args['entity_id'])
      unless wall.is_a?(Sketchup::Group) || wall.is_a?(Sketchup::ComponentInstance)
        raise ArgumentError,
              'create_opening necesita un muro que sea grupo o componente ' \
              '(créalo con create_wall o agrupa la geometría con add_group)'
      end
      opening_type = args['opening_type'].to_s.downcase
      unless %w[door window].include?(opening_type)
        raise ArgumentError,
              "opening_type inválido: '#{args['opening_type']}' (usa 'door' o 'window')"
      end
      width = arch_dim!(args['width'], 'width')
      height = arch_dim!(args['height'], 'height')
      sill = args['sill'] ? num(args['sill']) : 0.0
      if opening_type == 'door' && sill.abs > 1e-9
        raise ArgumentError,
              "una puerta arranca en el suelo: sill debe ser 0 (recibió #{sill})"
      end
      raise ArgumentError, "'sill' debe ser >= 0" if sill < 0.0

      wall_faces = SolidOps.extract_faces(wall, "el muro (create_opening)")
      bmin, bmax = SolidOps.faces_bounds(wall_faces)
      sx = bmax[0] - bmin[0]
      sy = bmax[1] - bmin[1]
      sz = bmax[2] - bmin[2]
      direction = sx >= sy ? 'x' : 'y'
      length = [sx, sy].max
      thickness = [sx, sy].min
      raise ArgumentError, 'el muro no es un prisma horizontal válido' if thickness <= 0

      if args['centered'] == true
        start = (length - width) / 2.0
      elsif args['offset']
        start = num(args['offset'])
      else
        raise ArgumentError,
              "falta la posición de la abertura: pasa 'offset' (desde el " \
              'principio del muro) o centered=true'
      end
      tol = 1e-6
      unless start >= -tol && start + width <= length + tol
        raise ArgumentError,
              "la abertura (#{start.round(6)}..#{(start + width).round(6)}) se " \
              "sale del muro (longitud #{length.round(6)}): reduce width o " \
              'ajusta offset/centered'
      end
      unless sill + height <= sz + tol
        raise ArgumentError,
              "la abertura (alto #{height.round(6)} + antepecho " \
              "#{sill.round(6)}) supera la altura del muro " \
              "(#{sz.round(6)})"
      end

      # caja-herramienta que atraviesa TODO el canto del muro
      model = Sketchup.active_model
      tool_group = model.entities.add_group
      tool_group.name = 'Herramienta de abertura (temporal)'
      along_z0 = bmin[2] + sill
      crossing = thickness * 3.0
      if direction == 'x'
        to = Geom::Point3d.new(bmin[0] + start, bmin[1] - thickness, along_z0)
        arch_solid_box(tool_group.entities, to, width, crossing, height)
      else
        to = Geom::Point3d.new(bmin[0] - thickness, bmin[1] + start, along_z0)
        arch_solid_box(tool_group.entities, to, crossing, width, height)
      end

      # captura los metadatos ANTES de la resta (el muro original se
      # borra al validar el resultado y en SketchUp real una entidad
      # borrada ya no responde a get_attribute)
      wall_meta = SketchupMCP::Measurements::Classification.metadata(wall)
      volume_before = begin
        prepared = SolidOps.prepare_faces(SolidOps.extract_faces(wall, 'muro'))
        SolidOps.shell_volume(prepared)
      end

      wall_name = entity_name_safe(wall)
      sub = boolean_op(:subtract, {
        'entity_a' => wall, 'entity_b' => tool_group,
        'keep_originals' => false, 'strict_validation' => true,
        'merge_faces' => true,
        'result_name' => "#{wall_name} con hueco"
      })
      raise ArgumentError, 'la resta de la abertura no superó la validación' \
        unless sub[:result]

      new_wall = find_entity(sub[:result])
      # v1.9: el muro con hueco HEREDA la clasificación v1.7 del original
      # (la resta borra la entidad clasificada; sin esta herencia el
      # resultado quedaba invisible para las mediciones y las partidas
      # QTO — lo destapó validate_model en el E2E).
      now = Time.now.utc.strftime('%Y-%m-%dT%H:%M:%SZ')
      if wall_meta['classification']
        SketchupMCP::Measurements::Classification.classify!(new_wall, {
          'classification' => wall_meta['classification'],
          'discipline' => wall_meta['discipline'],
          'level' => wall_meta['level'],
          'zone' => wall_meta['zone'],
          'system' => wall_meta['system'],
          'source' => 'tool:create_opening',
          'review_state' => 'confirmed',
          'include' => true
        }, now)
      end
      # marcador plano del hueco (área consultable; classification y
      # nivel heredados; excluido de volúmenes por ser una cara)
      marker = model.entities.add_group
      marker.name = opening_type == 'door' ? 'Puerta' : 'Ventana'
      mid = nil
      if direction == 'x'
        ymid = bmin[1] + sy / 2.0
        pts = [[bmin[0] + start, ymid, along_z0],
               [bmin[0] + start + width, ymid, along_z0],
               [bmin[0] + start + width, ymid, along_z0 + height],
               [bmin[0] + start, ymid, along_z0 + height]]
      else
        xmid = bmin[0] + sx / 2.0
        pts = [[xmid, bmin[1] + start, along_z0],
               [xmid, bmin[1] + start + width, along_z0],
               [xmid, bmin[1] + start + width, along_z0 + height],
               [xmid, bmin[1] + start, along_z0 + height]]
      end
      marker.entities.add_face(pts.map { |p| Geom::Point3d.new(p[0], p[1], p[2]) })
      arch_classify!(marker, opening_type, 'create_opening',
                     { 'level' => wall_meta['level'],
                       'zone' => wall_meta['zone'] }, include: false)
      volume_after = sub[:volume].to_f
      expected_removed = width * height * thickness
      verified = (volume_before - volume_after - expected_removed).abs <=
                 [expected_removed * 1e-4, 1e-9].max
      {
        entity: entity_ref(new_wall),
        name: new_wall.name,
        tool: 'create_opening',
        classification: wall_meta['classification'] || 'wall',
        opening: entity_ref(marker),
        opening_type: opening_type,
        direction: direction,
        width: width,
        height: height,
        sill: sill,
        thickness: thickness,
        volume_before: volume_before.round(9),
        volume_after: volume_after.round(9),
        expected_removed: expected_removed.round(9),
        verified: verified,
        boolean: sub,
        warnings: verified ? [] :
          ['la geometría no cuadra exactamente con la abertura esperada: ' \
           'revisa el resultado (p. ej. abertura que cruza el canto)']
      }
    end
  end
end
