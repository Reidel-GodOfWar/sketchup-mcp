# solid_ops.rb — Motor de operaciones booleanas (CSG) en Ruby puro.
#
# La Ruby API de SketchUp no expone las herramientas de sólidos (Solid Tools),
# así que este módulo implementa unión/resta/intersección directamente sobre
# la geometría, con el enfoque clásico de los solid tools open source
# (tipo Eneroth Solid Operations):
#
#   1. EXTRACCIÓN  — se leen las caras de cada grupo/componente (con su
#      transformación al mundo) como polígonos con posibles agujeros.
#   2. CORTE       — por cada par de caras (una de cada sólido) se calcula la
#      línea de intersección de sus planos y se trocean ambas caras por esa
#      línea, hasta que cada fragmento queda íntegramente dentro o fuera del
#      otro sólido. Las caras coplanares se trocean entre sí (overlay 2D).
#   3. CLASIFICACIÓN — cada fragmento se clasifica contra el otro sólido con
#      paridad de rayos (voto por mayoría entre direcciones) usando puntos de
#      prueba desplazados ±epsilon según su normal.
#   4. DECISIÓN     — tabla de decisión clásica de CSG; los fragmentos del
#      sólido "herramienta" que sobreviven en una resta se voltean (paredes
#      de la cavidad). Las caras coincidentes se desduplican.
#   5. RECONSTRUCCIÓN — las caras resultantes se recrean en un grupo nuevo.
#
# El núcleo (todo lo que opera sobre arrays [x,y,z]) es Ruby 100% puro y
# portable: los mismos tests unitarios valen fuera de SketchUp. Solo los
# adaptadores (extracción/reconstrucción) tocan la API de SketchUp.
#
# Limitación conocida: una cuerda de corte que atraviese EXACTAMENTE un
# agujero de una cara puede clasificar mal ese fragmento (caso degenerado;
# el resultado se reporta como no-manifold para que la IA se autocorrija).
#
# v1.4: fase de FUSIÓN COPLANARIA tras la decisión — los fragmentos que
# quedaron en un mismo plano (típicos tras una resta con caras curvas) se
# re-fusionan en caras limpias (p. ej. una tapa con su agujero circular en
# una sola cara); y aceleración por cajas envolventes (bounding boxes) para
# sólidos con caras curvas de alta densidad (círculos de muchos segmentos).
#
# This software is released under the MIT License.

module SketchupMCP
  module SolidOps
    module_function

    # Direcciones de rayo para la paridad (fijas y bien repartidas; el voto
    # por mayoría elimina los rayos que tocan aristas de refilón).
    RAY_DIRS = [
      [0.26726, 0.53452, 0.80178], [0.80178, -0.26726, 0.53452],
      [-0.53452, 0.80178, 0.26726], [0.57735, 0.57735, -0.57735],
      [-0.70711, 0.0, 0.70711], [0.0, -0.70711, 0.70711],
      [-0.42426, -0.42426, -0.84853], [0.68825, 0.68825, 0.22942],
      [0.40825, -0.81650, 0.40825]
    ].freeze

    MAX_FACE_PAIRS = 250_000 # salvaguarda de rendimiento

    # ----------------------------------------------------------------
    # Cancelación cooperativa (v1.5). El motor se prueba también standalone
    # (tests de Ruby puro sin server.rb cargado), por eso el guard con
    # defined?; con Server presente, lanza CancelledError si el cliente pidió
    # abortar el comando en curso (el dispatch revierte el modelo entero).
    # ----------------------------------------------------------------
    def maybe_cancel!
      srv = SketchupMCP::Server if defined?(SketchupMCP::Server)
      srv.check_cancel! if srv && srv.respond_to?(:check_cancel!)
      nil
    end

    # ==================================================================
    # 1. Álgebra de vectores (arrays [x, y, z] / 2D [x, y])
    # ==================================================================

    def vsub(a, b); [a[0] - b[0], a[1] - b[1], a[2] - b[2]]; end
    def vadd(a, b); [a[0] + b[0], a[1] + b[1], a[2] + b[2]]; end
    def vscale(a, s); [a[0] * s, a[1] * s, a[2] * s]; end
    def dot(a, b); a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; end
    def vneg(a); [-a[0], -a[1], -a[2]]; end

    def cross(a, b)
      [a[1] * b[2] - a[2] * b[1],
       a[2] * b[0] - a[0] * b[2],
       a[0] * b[1] - a[1] * b[0]]
    end

    def vlen(a); Math.sqrt(dot(a, a)); end

    def vnorm(a)
      l = vlen(a)
      l > 0.0 ? vscale(a, 1.0 / l) : [0.0, 0.0, 0.0]
    end

    def cross2(u, v); u[0] * v[1] - u[1] * v[0]; end
    def dist2d(a, b); Math.sqrt((a[0] - b[0])**2 + (a[1] - b[1])**2); end

    # Normal de Newell: robusta ante polígonos no perfectamente planos.
    def newell(pts)
      n = [0.0, 0.0, 0.0]
      pts.each_index do |i|
        p1 = pts[i]
        p2 = pts[(i + 1) % pts.length]
        n[0] += (p1[1] - p2[1]) * (p1[2] + p2[2])
        n[1] += (p1[2] - p2[2]) * (p1[0] + p2[0])
        n[2] += (p1[0] - p2[0]) * (p1[1] + p2[1])
      end
      vnorm(n)
    end

    # Plano [nx, ny, nz, d] con n·x + d = 0 y n unitaria.
    def plane_of(pts)
      n = newell(pts)
      c = pts.inject([0.0, 0.0, 0.0]) { |acc, p| vadd(acc, p) }
      c = vscale(c, 1.0 / pts.length)
      [n[0], n[1], n[2], -dot(n, c)]
    end

    # Base ortonormal 2D de un plano: (u, v) perpendiculares a n, con
    # orientación consistente (u, v, n) -> el signo del área 2D coincide con
    # el sentido de la normal.
    def plane_basis(n)
      ax = n[0].abs; ay = n[1].abs; az = n[2].abs
      ref = if ax <= ay && ax <= az then [1.0, 0.0, 0.0]
            elsif ay <= az then [0.0, 1.0, 0.0]
            else [0.0, 0.0, 1.0]
            end
      u = vnorm(cross(n, ref))
      v = cross(n, u)
      [u, v]
    end

    def to2d(p, origin, u, v)
      w = vsub(p, origin)
      [dot(w, u), dot(w, v)]
    end

    def to3d(q, origin, u, v)
      vadd(origin, vadd(vscale(u, q[0]), vscale(v, q[1])))
    end

    # Línea de intersección de dos planos -> [punto, dirección] o nil.
    def plane_plane_line(pa, pb)
      n1 = pa[0, 3]; n2 = pb[0, 3]
      u = cross(n1, n2)
      lu = vlen(u)
      return nil if lu < 1e-10
      denom = dot(u, cross(n1, n2)) # = ±|u|^2
      t1 = vscale(cross(n2, u), -pa[3])
      t2 = vscale(cross(u, n1), -pb[3])
      p0 = vscale(vadd(t1, t2), 1.0 / denom)
      [p0, vscale(u, 1.0 / lu)]
    end

    # ==================================================================
    # 2. Polígonos 2D
    # ==================================================================

    def area2d(poly)
      s = 0.0
      (0...poly.length).each do |i|
        a = poly[i]; b = poly[(i + 1) % poly.length]
        s += a[0] * b[1] - b[0] * a[1]
      end
      s / 2.0
    end

    def centroid2d(poly)
      a = area2d(poly)
      if a.abs < 1e-12
        n = poly.length.to_f
        return [poly.inject(0.0) { |s, p| s + p[0] } / n,
                poly.inject(0.0) { |s, p| s + p[1] } / n]
      end
      cx = 0.0; cy = 0.0
      (0...poly.length).each do |i|
        p1 = poly[i]; p2 = poly[(i + 1) % poly.length]
        f = p1[0] * p2[1] - p2[0] * p1[1]
        cx += (p1[0] + p2[0]) * f
        cy += (p1[1] + p2[1]) * f
      end
      [cx / (6.0 * a), cy / (6.0 * a)]
    end

    def point_on_seg2d(p, a, b, tol)
      ab = [b[0] - a[0], b[1] - a[1]]
      ap = [p[0] - a[0], p[1] - a[1]]
      len = Math.sqrt(ab[0]**2 + ab[1]**2)
      return dist2d(p, a) <= tol if len < 1e-12
      t = (ap[0] * ab[0] + ap[1] * ab[1]) / (len * len)
      return false if t < -1e-9 || t > 1.0 + 1e-9
      (ap[0] * ab[1] - ap[1] * ab[0]).abs / len <= tol
    end

    # Dentro de un polígono: :in / :out / :on (on = sobre el contorno).
    def pip2d(p, poly, tol)
      (0...poly.length).each do |i|
        return :on if point_on_seg2d(p, poly[i], poly[(i + 1) % poly.length], tol)
      end
      inside = false
      (0...poly.length).each do |i|
        a = poly[i]; b = poly[(i + 1) % poly.length]
        next if (a[1] > p[1]) == (b[1] > p[1])
        xint = a[0] + (p[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
        inside = !inside if xint > p[0]
      end
      inside ? :in : :out
    end

    # PIP con agujeros: :in / :out / :on.
    def pip2d_holes(p, poly, holes, tol)
      s = pip2d(p, poly, tol)
      return :on if s == :on
      return :out if s == :out
      holes.each do |h|
        hs = pip2d(p, h, tol)
        return :on if hs == :on
        return :out if hs == :in
      end
      :in
    end

    # Punto representativo: estrictamente dentro de poly y fuera de holes.
    def representative_point(poly, holes, tol)
      candidates = [centroid2d(poly)]
      (0...poly.length).each do |i|
        a = poly[i]; b = poly[(i + 1) % poly.length]; c = poly[(i + 2) % poly.length]
        candidates << [(a[0] + b[0] + c[0]) / 3.0, (a[1] + b[1] + c[1]) / 3.0]
      end
      candidates.each do |cand|
        return cand if pip2d_holes(cand, poly, holes, tol) == :in
      end
      centroid2d(poly)
    end

    # Segmentos [t1, t2] de una LÍNEA 2D (p0 + t·dir) dentro de un polígono.
    def line_clip_poly2d(p0, dir, poly, tol)
      ts = []
      (0...poly.length).each do |i|
        a = poly[i]; b = poly[(i + 1) % poly.length]
        e = [b[0] - a[0], b[1] - a[1]]
        denom = cross2(dir, e)
        next if denom.abs < 1e-12
        w = [a[0] - p0[0], a[1] - p0[1]]
        s = cross2(w, dir) / denom
        elen = Math.sqrt(e[0]**2 + e[1]**2)
        slack = elen > 0 ? tol / elen : 0.0
        ts << cross2(w, e) / denom if s >= -slack && s <= 1.0 + slack
      end
      ts.sort!
      merged = []
      ts.each do |t|
        merged << t if merged.empty? || (t - merged.last).abs > 1e-9
      end
      segs = []
      (0...(merged.length - 1)).each do |i|
        t1 = merged[i]; t2 = merged[i + 1]
        next if t2 - t1 <= 1e-12
        tm = (t1 + t2) / 2.0
        pm = [p0[0] + dir[0] * tm, p0[1] + dir[1] * tm]
        segs << [t1, t2] if pip2d(pm, poly, tol) != :out
      end
      segs
    end

    # Inserta un punto en el ciclo de vértices (sobre el contorno).
    # Devuelve [índice, insertado?] (índice del vértice nuevo o existente),
    # o nil si el punto no está en el contorno.
    def insert_on_cycle(cycle, point, tol)
      cycle.each_index do |i|
        return [i, false] if dist2d(point, cycle[i]) <= tol
      end
      cycle.each_index do |i|
        p1 = cycle[i]; p2 = cycle[(i + 1) % cycle.length]
        next if dist2d(p1, p2) <= 1e-12
        if point_on_seg2d(point, p1, p2, tol) &&
           dist2d(point, p1) > tol && dist2d(point, p2) > tol
          cycle.insert(i + 1, [point[0], point[1]])
          return [i + 1, true]
        end
      end
      nil
    end

    # Divide un polígono por una cuerda cuyos extremos están en su contorno.
    # Devuelve [poly1, poly2] o [poly] si la cuerda no divide nada.
    def split_poly2d(poly, a, b, tol)
      return [poly] if dist2d(a, b) <= tol
      c = poly.map { |p| [p[0], p[1]] }
      # insertar b primero y luego a; si la inserción de a desplaza a b
      # (a entra en un índice <= ib), corregir ib para que siga apuntando
      # al vértice de b y no al recién insertado
      rb = insert_on_cycle(c, b, tol)
      return [poly] if rb.nil?
      ib, _inserted_b = rb
      ra = insert_on_cycle(c, a, tol)
      return [poly] if ra.nil?
      ia, inserted_a = ra
      ib += 1 if inserted_a && ia <= ib
      m = c.length
      # a y b consecutivos -> la cuerda coincide con una arista: no divide
      return [poly] if (ia - ib).abs == 1 || (ia - ib).abs == m - 1
      p1 = []
      i = ia
      loop do
        p1 << c[i]
        break if i == ib
        i = (i + 1) % m
      end
      p2 = []
      i = ib
      loop do
        p2 << c[i]
        break if i == ia
        i = (i + 1) % m
      end
      return [poly] if p1.length < 3 || p2.length < 3
      [p1, p2]
    end

    # Reparte los agujeros entre los fragmentos de un corte.
    def assign_holes(parts, holes, tol)
      assigned = Array.new(parts.length) { [] }
      holes.each do |h|
        hp = representative_point(h, [], tol)
        idx = parts.index { |poly| pip2d(hp, poly, tol) == :in }
        assigned[idx || 0] << h
      end
      assigned
    end

    # Corta UN polígono (con agujeros) por una línea 2D, recursivamente:
    # cada sub-polígono se re-clipa contra la línea para que los extremos
    # de cada cuerda caigan SIEMPRE en el contorno de esa sub-parte.
    def cut_part_by_line(poly, holes, p0, dir, tol)
      segs = line_clip_poly2d(p0, dir, poly, tol)
      return [[poly, holes]] if segs.empty?
      t1, t2 = segs.first
      a = [p0[0] + dir[0] * t1, p0[1] + dir[1] * t1]
      b = [p0[0] + dir[0] * t2, p0[1] + dir[1] * t2]
      split = split_poly2d(poly, a, b, tol)
      return [[poly, holes]] if split.length != 2
      asg = assign_holes(split, holes, tol)
      split.each_with_index.flat_map do |sp, k|
        cut_part_by_line(sp, asg[k], p0, dir, tol)
      end
    end

    # Aplica líneas de corte 2D a los fragmentos de una cara.
    # frags: [{poly:, holes:}]; lines: [[p0, dir, t_lo, t_hi], ...]
    # Los cortes son por la LÍNEA completa, pero solo se aplica a los
    # fragmentos cuya caja 2D toca el SEGMENTO de solape real entre las
    # dos caras (t_lo..t_hi): los fragmentos lejanos no pueden contener
    # puntos de cruce del otro sólido y se evita el estallido de slivers
    # con caras curvas densas (cilindros de muchos segmentos).
    def apply_cut_lines(frags, lines, tol, min_area)
      lines.each do |p0, dir, t_lo, t_hi|
        lo = t_lo.nil? ? -Float::INFINITY : t_lo
        hi = t_hi.nil? ? Float::INFINITY : t_hi
        if hi > lo
          e1 = [p0[0] + dir[0] * lo, p0[1] + dir[1] * lo]
          e2 = [p0[0] + dir[0] * hi, p0[1] + dir[1] * hi]
          smin = [[e1[0], e2[0]].min - tol, [e1[1], e2[1]].min - tol]
          smax = [[e1[0], e2[0]].max + tol, [e1[1], e2[1]].max + tol]
        else
          smin = [-Float::INFINITY, -Float::INFINITY]
          smax = [Float::INFINITY, Float::INFINITY]
        end
        frags = frags.flat_map do |fr|
          bmin, bmax = frag_bbox2d(fr)
          if hi > lo && (bmax[0] < smin[0] || bmin[0] > smax[0] ||
                         bmax[1] < smin[1] || bmin[1] > smax[1])
            [fr] # fuera del segmento de solape: nada que cortar aquí
          else
            cut_part_by_line(fr[:poly], fr[:holes], p0, dir, tol)
              .map { |poly, holes| { poly: poly, holes: holes } }
          end
        end
      end
      frags.reject { |fr| area2d(fr[:poly]).abs < min_area }
    end

    # Caja 2D (con caché) de un fragmento {poly:, holes:}.
    def frag_bbox2d(fr)
      cached = fr[:bbox2d]
      return cached if cached
      minx = Float::INFINITY; miny = Float::INFINITY
      maxx = -Float::INFINITY; maxy = -Float::INFINITY
      ([fr[:poly]] + (fr[:holes] || [])).each do |pts|
        pts.each do |q|
          minx = q[0] if q[0] < minx
          maxx = q[0] if q[0] > maxx
          miny = q[1] if q[1] < miny
          maxy = q[1] if q[1] > maxy
        end
      end
      fr[:bbox2d] = [[minx, miny], [maxx, maxy]]
      fr[:bbox2d]
    end

    # ==================================================================
    # 3. Shells (caras 3D con agujeros)
    # ==================================================================

    # Cara: { outer: [[x,y,z],...], holes: [[[x,y,z],...],...],
    #         normal: [x,y,z], plane: [n,d], basis: [origin,u,v],
    #         outer2d: [[x,y],...], holes2d: [...] }

    def faces_bounds(faces)
      bmin = nil; bmax = nil
      faces.each do |f|
        (f[:outer] + (f[:holes] || []).flatten(1)).each do |p|
          if bmin.nil?
            bmin = p.dup; bmax = p.dup
            next
          end
          3.times do |i|
            bmin[i] = p[i] if p[i] < bmin[i]
            bmax[i] = p[i] if p[i] > bmax[i]
          end
        end
      end
      [bmin || [0.0, 0.0, 0.0], bmax || [0.0, 0.0, 0.0]]
    end

    def faces_diagonal(faces)
      bmin, bmax = faces_bounds(faces)
      vlen(vsub(bmax, bmin))
    end

    # Volumen con signo (teorema de la divergencia). Convención del motor:
    # los agujeros están orientados AL REVÉS que el contorno exterior (lo
    # garantiza prepare_faces), de modo que el volumen de una cara es la
    # SUMA algebraica de los abanicos: fan(outer) + Σ fan(hole) — el abanico
    # de un agujero invertido ya resta. (v1.4: en v1.3.0 se restaba el
    # fan del agujero, doble contable con esta convención; era latente
    # porque ninguna herramienta generaba caras con agujero.)
    def shell_volume(faces)
      vol = 0.0
      faces.each do |f|
        vol += fan_volume(f[:outer])
        (f[:holes] || []).each { |h| vol += fan_volume(h) }
      end
      vol
    end

    def fan_volume(poly)
      v = 0.0
      (1...(poly.length - 1)).each do |i|
        v += dot(poly[0], cross(poly[i], poly[i + 1])) / 6.0
      end
      v
    end

    def snap_key(p, tol)
      p.map { |c| (c / tol).round }.join(',')
    end

    # ¿Shell cerrado (manifold)? Cada arista dirigida debe usarse una única
    # vez y existir siempre su inversa (incluidas las de los agujeros).
    def shell_closed?(faces, tol)
      edges = Hash.new(0)
      add = lambda do |pts|
        pts.each_index do |i|
          p1 = pts[i]; p2 = pts[(i + 1) % pts.length]
          k1 = snap_key(p1, tol); k2 = snap_key(p2, tol)
          next if k1 == k2
          edges["#{k1}|#{k2}"] += 1
        end
      end
      faces.each do |f|
        add.call(f[:outer])
        (f[:holes] || []).each { |h| add.call(h) }
      end
      return false if edges.empty?
      edges.each do |k, count|
        return false if count != 1
        rev = k.split('|').reverse.join('|')
        return false if edges[rev] != 1
      end
      true
    end

    # Normaliza la orientación de un shell (normales hacia fuera). Debe
    # llamarse DESPUÉS de prepare_faces (necesita la convención de agujeros
    # ya aplicada); al voltear recalcular los datos derivados.
    def normalize_orientation!(faces)
      return faces if shell_volume(faces) >= 0.0
      faces.each do |f|
        f[:outer].reverse!
        f[:holes].each(&:reverse!)
      end
      prepare_faces(faces)
      faces
    end

    # v1.9 (auditoría §9.3): aristas de FRONTERA de un conjunto de caras —
    # las dirigidas sin su inversa (o con uso distinto de 1). Cada arista
    # dirigida de una cáscara cerrada aparece exactamente una vez y su
    # inversa también; lo que no cumpla eso es una fuga del shell.
    # Devuelve [{start:, end_pt:, forward:, backward:}] con los segmentos
    # en coords 3D (un segmento por arista dirigida problemática).
    def open_edges(faces, tol)
      edges = Hash.new(0)
      points = {}
      add = lambda do |pts|
        pts.each_index do |i|
          p1 = pts[i]; p2 = pts[(i + 1) % pts.length]
          k1 = snap_key(p1, tol); k2 = snap_key(p2, tol)
          next if k1 == k2
          points[k1] ||= p1
          points[k2] ||= p2
          edges["#{k1}|#{k2}"] += 1
        end
      end
      faces.each do |f|
        add.call(f[:outer])
        (f[:holes] || []).each { |h| add.call(h) }
      end
      out = []
      edges.each do |k, count|
        k1, k2 = k.split('|')
        rev = edges["#{k2}|#{k1}"].to_i
        next if count == 1 && rev == 1
        out << { start: points[k1], end_pt: points[k2],
                 forward: count, backward: rev }
      end
      out
    end

    # v1.9 (motor híbrido §9.2): ¿esta instalación de SketchUp expone las
    # booleanas nativas de Group? (SketchUp 8.0+ Pro: union/subtract/
    # intersect/trim/split/outer_shell). Sondeo en TIEMPO DE EJECUCIÓN
    # sobre la clase cargada — nunca se asume por número de versión.
    def native_booleans_available?
      klass = defined?(Sketchup::Group) ? Sketchup::Group : nil
      !klass.nil? && klass.method_defined?(:union) &&
        klass.method_defined?(:subtract) && klass.method_defined?(:intersect)
    end

    # Caja envolvente [bmin, bmax] de los bucles 3D de una cara.
    def face_bounds3d(outer, holes)
      bmin = nil; bmax = nil
      ([outer] + (holes || [])).each do |pts|
        pts.each do |p|
          if bmin.nil?
            bmin = p.dup; bmax = p.dup
            next
          end
          3.times do |i|
            bmin[i] = p[i] if p[i] < bmin[i]
            bmax[i] = p[i] if p[i] > bmax[i]
          end
        end
      end
      [bmin || [0.0, 0.0, 0.0], bmax || [0.0, 0.0, 0.0]]
    end

    # ¿Se cruza el semirrayo point + t·dir (t > 0) con la caja (con margen)?
    # Test de los "slabs"; descarta rápido las caras que el rayo no toca
    # (aceleración clave con caras curvas densas: cilindros de 48-96 lados).
    def bbox_hit_ray?(bbox, point, dir, tol)
      bmin, bmax = bbox
      tmin = 1e-9
      tmax = Float::INFINITY
      3.times do |i|
        d = dir[i]
        if d.abs < 1e-12
          return false if point[i] < bmin[i] - tol || point[i] > bmax[i] + tol
        else
          t1 = (bmin[i] - tol - point[i]) / d
          t2 = (bmax[i] + tol - point[i]) / d
          t1, t2 = t2, t1 if t1 > t2
          tmin = t1 if t1 > tmin
          tmax = t2 if t2 < tmax
          return false if tmin > tmax
        end
      end
      tmax > 1e-9
    end

    # ¿Se solapan dos cajas envolventes (con margen tol)?
    def bboxes_overlap?(ba, bb, tol)
      3.times do |i|
        return false if ba[0][i] > bb[1][i] + tol || bb[0][i] > ba[1][i] + tol
      end
      true
    end

    def prepare_faces(faces)
      faces.each do |f|
        f[:normal] = newell(f[:outer])
        f[:plane] = plane_of(f[:outer])
        origin = f[:outer][0]
        u, v = plane_basis(f[:normal])
        f[:basis] = [origin, u, v]
        f[:outer2d] = to2d_loop(f[:outer], origin, u, v)
        f[:holes2d] = f[:holes].map { |h| to2d_loop(h, origin, u, v) }
        f[:bbox] = face_bounds3d(f[:outer], f[:holes])
      end
      # agujeros con orientación OPUESTA al contorno exterior
      faces.each do |f|
        osign = area2d(f[:outer2d]) <=> 0.0
        next if osign == 0
        f[:holes2d].each_with_index do |h2, hi|
          hs = area2d(h2) <=> 0.0
          next unless hs == osign
          f[:holes][hi].reverse!
          f[:holes2d][hi] = h2.reverse
        end
      end
      faces
    end

    def to2d_loop(pts, origin, u, v)
      pts.map { |p| to2d(p, origin, u, v) }
    end

    # ==================================================================
    # 4. Fase de cortes
    # ==================================================================

    # Líneas de corte (base 2D de cada cara) entre dos shells + parejas
    # coplanares. Solo si los intervalos de las dos caras se solapan a lo
    # largo de la línea de intersección de sus planos. Cada línea lleva el
    # CASCO del intervalo de solape [t_lo, t_hi] para acotar los cortes al
    # área donde las dos caras realmente se cruzan.
    def compute_cut_lines(a_faces, b_faces, tol)
      lines_a = Array.new(a_faces.length) { [] }
      lines_b = Array.new(b_faces.length) { [] }
      coplanar = []
      a_faces.each_with_index do |fa, ia|
        b_faces.each_with_index do |fb, ib|
          # Descarte rápido: caras con cajas envolventes disjuntas no pueden
          # interactuar (sus intervalos sobre la línea de corte no se solapan
          # si no comparten ningún punto). Clave con caras curvas densas.
          next unless bboxes_overlap?(fa[:bbox], fb[:bbox], tol)
          maybe_cancel! # v1.5: la fase O(n²) es la más larga
          na = fa[:normal]; nb = fb[:normal]
          if vlen(cross(na, nb)) < 1e-9
            same = dot(na, nb) > 0.0
            d = same ? (fa[:plane][3] - fb[:plane][3]).abs
                     : (fa[:plane][3] + fb[:plane][3]).abs
            coplanar << [ia, ib] if d < tol
            next
          end
          line = plane_plane_line(fa[:plane], fb[:plane])
          next if line.nil?
          p0, u = line
          oa, ua, va = fa[:basis]
          p0a = to2d(p0, oa, ua, va)
          da = [dot(u, ua), dot(u, va)]
          segs_a = line_clip_poly2d(p0a, da, fa[:outer2d], tol)
          next if segs_a.empty?
          ob, ub, vb = fb[:basis]
          p0b = to2d(p0, ob, ub, vb)
          db = [dot(u, ub), dot(u, vb)]
          segs_b = line_clip_poly2d(p0b, db, fb[:outer2d], tol)
          next if segs_b.empty?
          t_lo = nil; t_hi = nil
          segs_a.each do |sa|
            segs_b.each do |sb|
              next unless sa[0] < sb[1] - 1e-9 && sb[0] < sa[1] - 1e-9
              lo = [sa[0], sb[0]].max
              hi = [sa[1], sb[1]].min
              t_lo = lo if t_lo.nil? || lo < t_lo
              t_hi = hi if t_hi.nil? || hi > t_hi
            end
          end
          next if t_lo.nil?
          lines_a[ia] << [p0a, da, t_lo, t_hi]
          lines_b[ib] << [p0b, db, t_lo, t_hi]
        end
      end
      [lines_a, lines_b, coplanar]
    end

    # Overlay 2D de caras coplanares: los bordes de cada cara cortan la otra.
    # Cada línea queda acotada a la extensión de la arista que la aporta.
    def compute_coplanar_lines(a_faces, b_faces, coplanar)
      lines_a = Array.new(a_faces.length) { [] }
      lines_b = Array.new(b_faces.length) { [] }
      coplanar.each do |ia, ib|
        fa = a_faces[ia]; fb = b_faces[ib]
        oa, ua, va = fa[:basis]
        fb[:outer].each_index do |k|
          p3 = fb[:outer][k]; q3 = fb[:outer][(k + 1) % fb[:outer].length]
          p2 = to2d(p3, oa, ua, va); q2 = to2d(q3, oa, ua, va)
          d = [q2[0] - p2[0], q2[1] - p2[1]]
          l = Math.sqrt(d[0]**2 + d[1]**2)
          next if l < 1e-12
          lines_a[ia] << [p2, [d[0] / l, d[1] / l], 0.0, l]
        end
        ob, ub, vb = fb[:basis]
        fa[:outer].each_index do |k|
          p3 = fa[:outer][k]; q3 = fa[:outer][(k + 1) % fa[:outer].length]
          p2 = to2d(p3, ob, ub, vb); q2 = to2d(q3, ob, ub, vb)
          d = [q2[0] - p2[0], q2[1] - p2[1]]
          l = Math.sqrt(d[0]**2 + d[1]**2)
          next if l < 1e-12
          lines_b[ib] << [p2, [d[0] / l, d[1] / l], 0.0, l]
        end
      end
      [lines_a, lines_b]
    end

    # Uniformiza las subdivisiones de aristas entre todas las caras: inserta
    # en cada arista (y cada agujero) de cada fragmento los vértices globales
    # que caen en su interior. Así, una arista 3D compartida por caras
    # distintas queda partida exactamente igual en ambas y el resultado
    # cierra (manifold), aunque las cuerdas que la generaron vinieran de
    # caras distintas.
    def uniform_fragments!(frags_a, faces_a, frags_b, faces_b, tol)
      # 1) colección global de vértices 3D únicos de AMBOS sólidos (snap por tol)
      verts = []
      seen = {}
      collect = lambda do |frags_by_face, base_faces|
        frags_by_face.each_with_index do |face_frags, fi|
          origin, u, v = base_faces[fi][:basis]
          face_frags.each do |fr|
            fr[:poly].each do |q|
              p3 = to3d(q, origin, u, v)
              key = snap_key(p3, tol)
              next if seen.key?(key)
              seen[key] = true
              verts << p3
            end
          end
        end
      end
      collect.call(frags_a, faces_a)
      collect.call(frags_b, faces_b)
      # 2) insertar en cada arista los vértices globales interiores.
      #    Índice por X (búsqueda binaria): cada arista solo prueba los
      #    vértices cuya X cae en su rango — crítico con caras curvas
      #    densas, donde hay miles de vértices por plano.
      bisect_left = lambda do |xs, x|
        lo = 0; hi = xs.length
        while lo < hi
          mid = (lo + hi) / 2
          if xs[mid] < x then lo = mid + 1 else hi = mid end
        end
        lo
      end
      insert_on_poly = lambda do |poly, sorted, xs|
        i = 0
        while i < poly.length
          a = poly[i]; b = poly[(i + 1) % poly.length]
          abx = b[0] - a[0]; aby = b[1] - a[1]
          len2 = abx * abx + aby * aby
          hits = []
          x_lo = (a[0] < b[0] ? a[0] : b[0]) - tol
          x_hi = (a[0] > b[0] ? a[0] : b[0]) + tol
          from = bisect_left.call(xs, x_lo)
          idx = bisect_left.call(xs, x_hi)
          while from < idx
            w = sorted[from]
            from += 1
            next if dist2d(w, a) <= tol || dist2d(w, b) <= tol
            next unless point_on_seg2d(w, a, b, tol)
            t = len2 > 0 ? ((w[0] - a[0]) * abx + (w[1] - a[1]) * aby) / len2 : 0.0
            hits << [t, w]
          end
          hits.sort_by! { |h| h[0] }
          prev_t = nil
          hits.each do |t, w|
            next if !prev_t.nil? && (t - prev_t) * Math.sqrt(len2) < tol
            poly.insert(i + 1, [w[0], w[1]])
            prev_t = t
            i += 1
          end
          i += 1
        end
      end
      apply_uniform = lambda do |frags_by_face, base_faces|
        frags_by_face.each_with_index do |face_frags, fi|
          base = base_faces[fi]
          origin, u, v = base[:basis]
          # solo vértices que están EN el plano de esta cara: si no, su
          # proyección 2D "aterrizaría" sobre aristas de otras caras
          # paralelas y las partiría erróneamente
          plane = base[:plane]
          in_plane = verts.select do |p|
            (dot(p, [plane[0], plane[1], plane[2]]) + plane[3]).abs < tol
          end
          v2d = in_plane.map { |p| to2d(p, origin, u, v) }
          sorted = v2d.sort_by { |w| w[0] }
          xs = sorted.map { |w| w[0] }
          face_frags.each do |fr|
            fr.delete(:bbox2d) # la caché queda obsoleta tras insertar
            insert_on_poly.call(fr[:poly], sorted, xs)
            fr[:holes].each { |h| insert_on_poly.call(h, sorted, xs) }
          end
        end
      end
      apply_uniform.call(frags_a, faces_a)
      apply_uniform.call(frags_b, faces_b)
    end

    # Caja envolvente global de un conjunto de caras.
    def faces_global_bbox(faces)
      bmin = nil; bmax = nil
      faces.each do |f|
        fbmin, fbmax = f[:bbox]
        if bmin.nil?
          bmin = fbmin.dup; bmax = fbmax.dup
        else
          3.times do |i|
            bmin[i] = fbmin[i] if fbmin[i] < bmin[i]
            bmax[i] = fbmax[i] if fbmax[i] > bmax[i]
          end
        end
      end
      [bmin || [0.0, 0.0, 0.0], bmax || [0.0, 0.0, 0.0]]
    end

    # Voto "dentro" con descarte previo por caja global: un punto fuera de
    # la caja del sólido opuesto está fuera con total seguridad y no hace
    # falta disparar los 9 rayos (clave cuando hay miles de fragmentos
    # lejanos, p. ej. la tapa de una resta con cilindro denso).
    def inside_vote_fast?(point, faces, global_bbox, tol, eps)
      if global_bbox
        bmin, bmax = global_bbox
        return false if point[0] < bmin[0] - eps || point[0] > bmax[0] + eps ||
                        point[1] < bmin[1] - eps || point[1] > bmax[1] + eps ||
                        point[2] < bmin[2] - eps || point[2] > bmax[2] + eps
      end
      inside_vote(point, faces, tol)
    end

    # ==================================================================
    # 5. Clasificación (paridad de rayos)
    # ==================================================================

    def ray_parity(point, dir, faces, tol)
      crossings = 0
      faces.each do |f|
        # Descarte rápido por caja envolvente (t > 0 y margen tol).
        next unless bbox_hit_ray?(f[:bbox], point, dir, tol)
        n = f[:normal]
        denom = dot(n, dir)
        next if denom.abs < 1e-12
        t = -(dot(n, point) + f[:plane][3]) / denom
        next if t <= 1e-9
        h = vadd(point, vscale(dir, t))
        origin, u, v = f[:basis]
        q = to2d(h, origin, u, v)
        case pip2d_holes(q, f[:outer2d], f[:holes2d], tol)
        when :on then return nil # rayo degenerado: toca una arista
        when :in then crossings += 1
        end
      end
      crossings.odd?
    end

    # ¿Punto dentro del shell? Voto por mayoría; nil si es indecidible.
    def inside_solid?(point, faces, tol)
      inside = 0
      outside = 0
      RAY_DIRS.each do |d|
        r = ray_parity(point, d, faces, tol)
        next if r.nil?
        r ? inside += 1 : outside += 1
      end
      return nil if inside + outside == 0
      return nil if inside == outside
      inside > outside
    end

    def inside_vote(point, faces, tol)
      r = inside_solid?(point, faces, tol)
      raise ArgumentError,
            'Geometría degenerada: no se pudo clasificar un fragmento ' \
            '(prueba con sólidos más simples o sin caras casi coincidentes)' if r.nil?
      r
    end

    # ==================================================================
    # 6. Operación booleana (núcleo puro)
    # ==================================================================

    # faces_a / faces_b: caras en coords mundo ({outer:, holes:}).
    # op: :union, :subtract (A menos B), :intersect.
    # merge (v1.4): fusionar tras la decisión las caras coplanarias que
    # comparten aristas (menos caras en el resultado; p. ej. la tapa de una
    # resta con herramienta circular queda en UNA cara con agujero).
    def boolean(faces_a, faces_b, op, merge: true)
      unless %i[union subtract intersect].include?(op)
        raise ArgumentError, "Operación booleana inválida: #{op.inspect}"
      end
      if faces_a.length * faces_b.length > MAX_FACE_PAIRS
        raise ArgumentError,
              "Demasiadas caras para el motor booleano (#{faces_a.length} x " \
              "#{faces_b.length}); simplifica la geometría (menos segmentos " \
              'en círculos/polígonos) o descompón la operación'
      end

      tol = [(faces_diagonal(faces_a) + faces_diagonal(faces_b)) * 1e-6, 1e-5].max
      tol = 1e-2 if tol > 1e-2
      min_area = tol * tol
      eps = tol * 10.0

      maybe_cancel! # v1.5: comprobación por fase del motor booleano

      faces_a = prepare_faces(faces_a)
      faces_b = prepare_faces(faces_b)
      faces_a = normalize_orientation!(faces_a)
      faces_b = normalize_orientation!(faces_b)
      validate_shell!(faces_a, 'el primer sólido', tol)
      validate_shell!(faces_b, 'el segundo sólido', tol)

      maybe_cancel!

      # --- fase de cortes ---
      lines_a, lines_b, coplanar = compute_cut_lines(faces_a, faces_b, tol)
      col_a, col_b = compute_coplanar_lines(faces_a, faces_b, coplanar)
      lines_a = lines_a.each_with_index.map { |ls, i| ls + col_a[i] }
      lines_b = lines_b.each_with_index.map { |ls, i| ls + col_b[i] }

      maybe_cancel!

      frags_a = faces_a.each_with_index.map do |f, i|
        [{ poly: f[:outer2d].map { |p| [p[0], p[1]] },
           holes: f[:holes2d].map { |h| h.map { |p| [p[0], p[1]] } } }]
      end
      frags_b = faces_b.each_with_index.map do |f, i|
        [{ poly: f[:outer2d].map { |p| [p[0], p[1]] },
           holes: f[:holes2d].map { |h| h.map { |p| [p[0], p[1]] } } }]
      end
      frags_a = frags_a.each_with_index.map { |fr, i| apply_cut_lines(fr, lines_a[i], tol, min_area) }
      frags_b = frags_b.each_with_index.map { |fr, i| apply_cut_lines(fr, lines_b[i], tol, min_area) }

      maybe_cancel!

      # uniformizar subdivisiones de aristas (cierre manifold del resultado)
      uniform_fragments!(frags_a, faces_a, frags_b, faces_b, tol)

      maybe_cancel!

      # caras 3D completas de los fragmentos (para clasificar contra ellas)
      split_a = frags_to_cfaces(frags_a, faces_a)
      split_b = frags_to_cfaces(frags_b, faces_b)
      bbox_a = faces_global_bbox(split_a)
      bbox_b = faces_global_bbox(split_b)

      # cobertura coplanar de los fragmentos de B por caras de A
      attach_coverage!(frags_b, faces_b, frags_a, faces_a, coplanar, tol)

      # --- clasificación y decisión ---
      kept = []
      kept_a = 0; kept_b = 0
      frags_a.each_with_index do |face_frags, fi|
        maybe_cancel! # v1.5: la clasificación dispara 9 rayos por fragmento
        base = faces_a[fi]
        face_frags.each do |fr|
          cface = frag_to_cface(fr, base)
          next unless keep_fragment?(cface, split_b, op, eps, tol, :a, nil, bbox_b)
          kept << cface
          kept_a += 1
        end
      end
      frags_b.each_with_index do |face_frags, fi|
        maybe_cancel!
        base = faces_b[fi]
        face_frags.each do |fr|
          cface = frag_to_cface(fr, base)
          next unless keep_fragment?(cface, split_a, op, eps, tol, :b, fr[:cover], bbox_a)
          cface[:flip] = true if op == :subtract
          kept << cface
          kept_b += 1
        end
      end

      if kept.empty?
        return { faces: [], manifold: false, volume: 0.0, warnings: [],
                 empty: true, kept_from_a: 0, kept_from_b: 0 }
      end

      # voltear los fragmentos del sólido herramienta (resta: cavidades)
      kept.each do |f|
        next unless f[:flip]
        f[:outer].reverse!
        f[:holes].each(&:reverse!)
        f[:normal] = vneg(f[:normal])
      end

      manifold_before = nil
      volume = shell_volume(kept)
      merged_away = 0
      merge_reverted = false
      if merge && kept.length > 1
        maybe_cancel!
        manifold_before = shell_closed?(kept, tol)
        original = kept
        begin
          kept, merged_away = merge_coplanar_faces(kept, tol)
          prepare_faces(kept)
          volume_after = shell_volume(kept)
          manifold_after = shell_closed?(kept, tol)
          drift = (volume_after - volume).abs
          # Red de seguridad: si la fusión cambia el volumen o rompe el
          # cierre del sólido, se revierte a las caras sin fusionar.
          if drift > [tol**3, volume.abs * 1e-4].max ||
             (manifold_before && !manifold_after)
            kept = original
            merged_away = 0
            merge_reverted = true
            volume = shell_volume(kept)
          else
            volume = volume_after
          end
        rescue StandardError
          kept = original
          merged_away = 0
          merge_reverted = true
          volume = shell_volume(kept)
        end
      end

      manifold = shell_closed?(kept, tol)
      warnings = []
      warnings << 'la fusión de caras coplanarias no produjo un resultado ' \
                  'válido y se revirtió (el resultado queda con más caras)' if merge_reverted
      unless manifold
        warnings << 'el resultado no es un sólido cerrado (manifold): revisa ' \
                    'la geometría o deshaz (Ctrl+Z) y prueba con sólidos más simples'
      end
      if volume.abs <= tol**3 && op != :intersect
        warnings << 'volumen del resultado nulo o casi nulo (geometría degenerada)'
      end

      { faces: kept, manifold: manifold, volume: volume, warnings: warnings,
        empty: false, kept_from_a: kept_a, kept_from_b: kept_b,
        faces_merged: merged_away, merge_reverted: merge_reverted }
    end

    # ==================================================================
    # 6b. Fusión de caras coplanarias (v1.4)
    # ==================================================================

    # Fusiona, entre las caras del resultado, las que están en un mismo
    # plano y comparten aristas: las líneas de corte de la fase 2 trocean
    # las caras aunque luego sobrevivan completas (típico tras restas con
    # herramientas curvas). Devuelve [caras, fusionadas] — las caras sin
    # cambios posibles se devuelven tal cual; nunca rompe la geometría:
    # quien llama (boolean) valida volumen/manifold y revierte si hace
    # falta.
    def merge_coplanar_faces(faces, tol)
      return [faces, 0] if faces.length < 2
      groups = {}
      faces.each do |f|
        key = canonical_plane_key(f, tol)
        (groups[key] ||= []) << f
      end
      merged = []
      eliminated = 0
      groups.each_value do |group|
        out, removed = merge_coplanar_group(group, tol)
        merged.concat(out)
        eliminated += removed
      end
      [merged, eliminated]
    end

    # Clave de plano independiente de la orientación: dos caras del mismo
    # plano geométrico (aunque una esté volteada) comparten clave.
    def canonical_plane_key(f, tol)
      n = f[:plane][0, 3]
      d = f[:plane][3]
      if n[0] < 0.0 || (n[0] == 0.0 && (n[1] < 0.0 || (n[1] == 0.0 && n[2] < 0.0)))
        n = [-n[0], -n[1], -n[2]]
        d = -d
      end
      (n.map { |c| (c * 1e6).round } + [(d / tol).round]).join('|')
    end

    def merge_coplanar_group(group, tol)
      return [group, 0] if group.length < 2

      # Aristas dirigidas por cara (claves de vértice por snap, igual que
      # shell_closed?, para que los emparejamientos sean consistentes).
      face_edges = group.map do |f|
        edges = []
        ([f[:outer]] + (f[:holes] || [])).each do |pts|
          pts.each_index do |i|
            p1 = pts[i]
            p2 = pts[(i + 1) % pts.length]
            k1 = snap_key(p1, tol)
            k2 = snap_key(p2, tol)
            edges << [k1, k2] if k1 != k2
          end
        end
        edges
      end

      counts = Hash.new(0)
      face_edges.each { |edges| edges.each { |k1, k2| counts[[k1, k2]] += 1 } }

      # Union-find de caras conectadas por aristas CANCELADAS: una arista
      # compartida por dos caras con direcciones opuestas (interior de la
      # unión) desaparece al fusionar. Las compartidas con la MISMA
      # dirección (pliegue entre caras de orientación opuesta) no unen.
      parent = (0...group.length).to_a
      find = lambda do |i|
        while parent[i] != i
          parent[i] = parent[parent[i]]
          i = parent[i]
        end
        i
      end
      undirected = Hash.new { |h, k| h[k] = [] }
      face_edges.each_with_index do |edges, fi|
        edges.each do |k1, k2|
          undirected[[k1, k2].sort] << [fi, k1, k2]
        end
      end
      undirected.each_value do |uses|
        next unless uses.length == 2
        (fi1, a1, b1), (fi2, a2, b2) = uses
        next unless a1 == b2 && b1 == a2 # direcciones opuestas: cancelable
        n1 = group[fi1][:normal]
        n2 = group[fi2][:normal]
        next if dot(n1, n2) < 0.999_999 # pliegue: no se fusiona
        r1 = find.call(fi1)
        r2 = find.call(fi2)
        parent[r1] = r2 if r1 != r2
      end

      clusters = Hash.new { |h, k| h[k] = [] }
      group.each_with_index { |_f, fi| clusters[find.call(fi)] << fi }

      out = []
      removed = 0
      clusters.each_value do |fis|
        if fis.length == 1
          out << group[fis.first]
          next
        end
        merged_faces = merge_cluster(fis.map { |i| group[i] }, counts, tol)
        if merged_faces.nil?
          out.concat(fis.map { |i| group[i] }) # no se pudo: sin cambios
        else
          out.concat(merged_faces)
          removed += fis.length - merged_faces.length
        end
      end
      [out, removed]
    end

    # Fusiona un clúster de caras coplanarias conectadas. Devuelve el array
    # de caras fusionadas ({outer:, holes:}) o nil si la geometría no cierra
    # (en ese caso el llamador conserva las originales).
    def merge_cluster(cluster, counts, tol)
      # 1) Aristas de frontera: todas menos las canceladas (1 ida + 1 vuelta).
      boundary = []
      points = {}
      cluster.each do |f|
        ([f[:outer]] + (f[:holes] || [])).each do |pts|
          pts.each_index do |i|
            p1 = pts[i]
            p2 = pts[(i + 1) % pts.length]
            k1 = snap_key(p1, tol)
            k2 = snap_key(p2, tol)
            next if k1 == k2
            points[k1] ||= p1
            boundary << [k1, k2] unless counts[[k1, k2]] == 1 && counts[[k2, k1]] == 1
          end
        end
      end

      # 2) Encadenar las aristas de frontera en bucles cerrados.
      list = boundary
      key_loops = []
      until list.empty?
        a0, b0 = list.shift
        loop_keys = [a0, b0]
        closed = false
        guard = 0
        until closed
          guard += 1
          return nil if guard > 200_000
          cur = loop_keys.last
          idx = list.index { |x, _y| x == cur }
          return nil if idx.nil?
          _a, b = list.delete_at(idx)
          if b == loop_keys.first
            closed = true
          else
            loop_keys << b
          end
        end
        key_loops << loop_keys
      end
      return nil if key_loops.empty?

      # 3) Clasificar bucles por área con signo en la base 2D del clúster
      #    (positiva = contorno exterior; negativa = agujero).
      normal = cluster.first[:normal]
      origin = points[key_loops.first.first]
      u, v = plane_basis(normal)
      loops2d = key_loops.map do |keys|
        keys.map { |k| to2d(points[k], origin, u, v) }
      end
      min_area = tol * tol
      outers = []
      holes = []
      loops2d.each_with_index do |l2, i|
        a = area2d(l2)
        next if a.abs < min_area # bucle degenerado: se descarta
        if a > 0.0
          outers << [i, l2]
        else
          holes << [i, l2]
        end
      end
      return nil if outers.empty?

      # 4) Repartir agujeros entre contenedores (el más pequeño que lo
      #    contenga) y emitir una cara por contorno exterior.
      merged = []
      outers.each do |oi, outer2d|
        my_holes = []
        holes.each do |hi, hole2d|
          rep = representative_point(hole2d, [], tol)
          inside = pip2d(rep, outer2d, tol) == :in
          # Un agujero pertenece al contenedor más pequeño; si un contorno
          # mayor también lo contiene, gana el menor (se comprueba abajo).
          my_holes << [hi, hole2d] if inside
        end
        # Descartar agujeros contenidos dentro de OTRO agujero propio
        # (anidamiento imposible aquí: se conservan por simplicidad, la
        # validación de volumen/manifold de boolean() actúa de red).
        keys_o = key_loops[oi]
        face = {
          outer: keys_o.map { |k| points[k].dup },
          holes: my_holes.map { |hi, _h| key_loops[hi].map { |k| points[k].dup } }
        }
        merged << face
      end

      # 5) Todo agujero debe quedar asignado a exactamente un contenedor.
      assigned = merged.sum { |f| f[:holes].length }
      return nil if assigned != holes.length

      # 6) Conservar el volumen del abanico: la suma algebraica (los
      #    agujeros están invertidos: su abanico ya resta) de las caras
      #    fusionadas debe igualar la de las originales.
      vol_before = cluster.inject(0.0) do |s, f|
        s + fan_volume(f[:outer]) + f[:holes].inject(0.0) { |acc, h| acc + fan_volume(h) }
      end
      vol_after = merged.inject(0.0) do |s, f|
        s + fan_volume(f[:outer]) + f[:holes].inject(0.0) { |acc, h| acc + fan_volume(h) }
      end
      return nil if (vol_after - vol_before).abs > [tol**3, vol_before.abs * 1e-6].max

      merged
    end

    def validate_shell!(faces, label, tol)
      if faces.empty?
        raise ArgumentError,
              "#{label} no tiene caras: agrupa la geometría en un grupo o " \
              'componente cerrado antes de la operación booleana'
      end
      unless shell_closed?(faces, tol)
        raise ArgumentError,
              "#{label} no es un sólido cerrado (manifold): tiene aristas sin " \
              'pareja o compartidas por más de dos caras. Verifica que ' \
              'SketchUp lo marque como "Sólido" en Entity Info'
      end
      return if shell_volume(faces).abs > 1e-9
      raise ArgumentError, "#{label} tiene volumen nulo (¿es una superficie?)"
    end

    def frags_to_cfaces(frags_by_face, base_faces)
      out = []
      frags_by_face.each_with_index do |face_frags, fi|
        face_frags.each { |fr| out << frag_to_cface(fr, base_faces[fi]) }
      end
      out
    end

    # Fragmento 2D -> cara completa (3D + 2D + base de su cara madre).
    def frag_to_cface(fr, base)
      origin, u, v = base[:basis]
      cface = {
        outer: fr[:poly].map { |q| to3d(q, origin, u, v) },
        holes: fr[:holes].map { |h| h.map { |q| to3d(q, origin, u, v) } },
        outer2d: fr[:poly], holes2d: fr[:holes],
        basis: base[:basis], normal: base[:normal], plane: base[:plane],
        rep2d: representative_point(fr[:poly], fr[:holes], 1e-9)
      }
      cface[:bbox] = face_bounds3d(cface[:outer], cface[:holes])
      cface
    end

    # Tabla de decisión CSG. p± = rep ± eps·normal (lado exterior/interior
    # del sólido al que pertenece el fragmento):
    #   unión        A: p+ ∉ B          B: p+ ∉ A
    #   resta        A: p- ∉ B          B: p+ ∈ A (se voltea: cavidad)
    #   intersección A: p- ∈ B          B: p- ∈ A
    # Desduplicación de caras coincidentes (solo fragmentos de B):
    #   unión/intersección: coplanar MISMA normal y cubierto por A -> fuera
    #   resta:              coplanar NORMAL OPUESTA y cubierto por A -> fuera
    def keep_fragment?(cface, other_split, op, eps, tol, side, cover, other_bbox = nil)
      origin, u, v = cface[:basis]
      rep3 = to3d(cface[:rep2d], origin, u, v)
      n = cface[:normal]
      p_plus = vadd(rep3, vscale(n, eps))
      p_minus = vsub(rep3, vscale(n, eps))

      keep = case op
             when :union
               !inside_vote_fast?(p_plus, other_split, other_bbox, tol, eps)
             when :intersect
               inside_vote_fast?(p_minus, other_split, other_bbox, tol, eps)
             when :subtract
               if side == :a
                 !inside_vote_fast?(p_minus, other_split, other_bbox, tol, eps)
               else
                 inside_vote_fast?(p_plus, other_split, other_bbox, tol, eps)
               end
             end
      return false unless keep

      if side == :b && cover
        return false if op != :subtract && cover[:same]
        return false if op == :subtract && cover[:opposite]
      end
      true
    end

    # Marca en cada fragmento de B su cobertura coplanar por A:
    # fr[:cover] = { same: bool, opposite: bool }
    def attach_coverage!(frags_b, faces_b, frags_a, faces_a, coplanar, tol)
      coplanar.each do |ia, ib|
        fb = faces_b[ib]
        fa = faces_a[ia]
        same_dir = dot(fb[:normal], fa[:normal]) > 0.0
        frags_b[ib].each do |fr|
          rp_b = representative_point(fr[:poly], fr[:holes], 1e-9)
          rp3 = to3d(rp_b, *fb[:basis])
          oa, ua, va = fa[:basis]
          rp_a = to2d(rp3, oa, ua, va)
          covered = frags_a[ia].any? do |fr2|
            pip2d_holes(rp_a, fr2[:poly], fr2[:holes], tol) != :out
          end
          next unless covered
          h = (fr[:cover] ||= { same: false, opposite: false })
          same_dir ? h[:same] = true : h[:opposite] = true
        end
      end
    end

    # ==================================================================
    # 7. Adaptadores de la API de SketchUp
    # ==================================================================

    # Cadena de transformaciones de una entidad hasta coords de mundo.
    def world_transform(entity)
      t = entity.respond_to?(:transformation) ? entity.transformation : nil
      current = entity
      32.times do
        parent = current.respond_to?(:parent) ? current.parent : nil
        break if parent.nil? || !parent.respond_to?(:transformation)
        t = t.nil? ? parent.transformation : parent.transformation * t
        current = parent
      end
      t
    end

    # Extrae las caras (coords mundo) de un grupo o instancia de componente.
    def extract_faces(entity, label)
      faces = []
      t = world_transform(entity)
      # v1.10.1 (issue #4): Sketchup::ComponentInstance no responde a
      # #entities; sus hijos viven en definition.entities (los grupos
      # sí responden a #entities). El módulo se mantiene autocontenido,
      # así que aquí va la misma lógica que Measurements::Api.
      ents = if entity.respond_to?(:entities)
               entity.entities
             elsif entity.respond_to?(:definition) &&
                   entity.definition.respond_to?(:entities)
               entity.definition.entities
             else
               []
             end
      ents.to_a.each do |e|
        next unless e.is_a?(Sketchup::Face)
        outer_loop = e.outer_loop
        outer = dedupe_points(outer_loop.vertices.map { |v| vertex_pos(v, t) })
        next if outer.length < 3
        holes = []
        if e.respond_to?(:loops)
          e.loops.to_a.each do |loop|
            next if loop.equal?(outer_loop)
            hpts = dedupe_points(loop.vertices.map { |v| vertex_pos(v, t) })
            holes << hpts if hpts.length >= 3
          end
        end
        faces << { outer: outer, holes: holes }
      end
      raise ArgumentError, "#{label} no contiene caras (¿está vacío?)" if faces.empty?
      faces
    end

    def vertex_pos(vertex, t)
      p = vertex.position
      if t.nil?
        [p.x, p.y, p.z]
      else
        pt = p.transform(t)
        [pt.x, pt.y, pt.z]
      end
    end

    def dedupe_points(pts)
      out = []
      pts.each do |p|
        out << p if out.empty? || vlen(vsub(p, out.last)) > 1e-7
      end
      out.pop if out.length > 1 && vlen(vsub(out.first, out.last)) <= 1e-7
      out
    end

    # Reconstruye las caras en un contenedor de entities.
    # Devuelve [caras_creadas, avisos].
    def rebuild_faces(faces, ents)
      created = []
      warnings = []
      faces.each do |f|
        pts = f[:outer].map { |p| Geom::Point3d.new(p[0], p[1], p[2]) }
        face = begin
          ents.add_face(pts)
        rescue StandardError
          nil
        end
        if face.nil?
          warnings << 'una cara degenerada no se pudo recrear (se omite)'
          next
        end
        created << face
        f[:holes].each { |hole| punch_hole(ents, hole) }
      end
      [created, warnings.uniq]
    end

    # Perfora un agujero: dibuja su contorno dentro de la cara y borra
    # la tapa que crea SketchUp. Si la división por aristas no aplica
    # (p. ej. el mock de los tests, que no divide caras), intenta la
    # vía alternativa de anillos de agujero directos (add_hole, expuesto
    # por el mock v1.7 pero NO por la API real de SketchUp): en
    # instalaciones reales la primera vía es la buena y esta no se
    # ejecuta nunca. Sin agujero, la cara exterior queda íntegra y las
    # booleanas encadenadas detectan el resultado como no manifold.
    def punch_hole(ents, hole_pts)
      pts = hole_pts.map { |p| Geom::Point3d.new(p[0], p[1], p[2]) }
      drew = true
      pts.each_index do |i|
        begin
          ents.add_line(pts[i], pts[(i + 1) % pts.length])
        rescue StandardError
          drew = false
          break
        end
      end
      erased = false
      if drew
        begin
          ents.to_a.each do |e|
            next unless e.is_a?(Sketchup::Face) && loop_matches?(e, pts)
            e.erase!
            erased = true
            break
          end
        rescue StandardError
          nil
        end
      end
      return if erased
      begin
        ents.to_a.each do |e|
          next unless e.is_a?(Sketchup::Face) && e.respond_to?(:add_hole)
          next unless ring_coplanar_with_face?(e, pts)
          e.add_hole(pts)
          break
        end
      rescue StandardError
        nil
      end
    end

    # ¿Está el anillo del agujero en el PLANO del contorno de la cara?
    # Evita perforar a ciegas: solo la cara cuya envolvente contiene el
    # anillo (misma orientación de Newell) recibe el agujero.
    def ring_coplanar_with_face?(face, pts)
      fpts = face.outer_loop.vertices.map(&:position)
      return false if fpts.nil? || fpts.empty? || fpts.length < 3
      nx = ny = nz = 0.0
      fpts.each_index do |i|
        a = fpts[i]
        b = fpts[(i + 1) % fpts.length]
        nx += (a.y - b.y) * (a.z + b.z)
        ny += (a.z - b.z) * (a.x + b.x)
        nz += (a.x - b.x) * (a.y + b.y)
      end
      len = Math.sqrt(nx * nx + ny * ny + nz * nz)
      return false if len < 1e-12
      nx /= len
      ny /= len
      nz /= len
      cx = fpts.sum(&:x) / fpts.length
      cy = fpts.sum(&:y) / fpts.length
      cz = fpts.sum(&:z) / fpts.length
      # además de coplanarios, dentro de la envolvente de la cara
      bmin = [fpts.map(&:x).min, fpts.map(&:y).min, fpts.map(&:z).min]
      bmax = [fpts.map(&:x).max, fpts.map(&:y).max, fpts.map(&:z).max]
      tol = 1e-6
      pts.all? do |p|
        d = (p.x - cx) * nx + (p.y - cy) * ny + (p.z - cz) * nz
        inside = p.x >= bmin[0] - tol && p.x <= bmax[0] + tol &&
                 p.y >= bmin[1] - tol && p.y <= bmax[1] + tol &&
                 p.z >= bmin[2] - tol && p.z <= bmax[2] + tol
        d.abs < 1e-6 && inside
      end
    end

    def loop_matches?(face, pts)
      loop = face.outer_loop
      return false if loop.nil?
      fpts = loop.vertices.map(&:position)
      return false if fpts.length != pts.length
      tol = 1e-5
      0.upto(pts.length) do |shift|
        return true if pts.each_index.all? do |i|
          a = pts[i]; b = fpts[(i + shift) % fpts.length]
          (a[0] - b.x).abs < tol && (a[1] - b.y).abs < tol && (a[2] - b.z).abs < tol
        end
      end
      false
    end
  end
end
