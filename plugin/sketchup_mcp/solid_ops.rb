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
    # frags: [{poly:, holes:}]; lines: [[p0, dir], ...]
    def apply_cut_lines(frags, lines, tol, min_area)
      lines.each do |p0, dir|
        frags = frags.flat_map do |fr|
          cut_part_by_line(fr[:poly], fr[:holes], p0, dir, tol)
                           .map { |poly, holes| { poly: poly, holes: holes } }
        end
      end
      frags.reject { |fr| area2d(fr[:poly]).abs < min_area }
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

    # Volumen con signo (teorema de la divergencia; los agujeros restan).
    # Requiere orientación consistente (normales hacia fuera).
    def shell_volume(faces)
      vol = 0.0
      faces.each do |f|
        vol += fan_volume(f[:outer])
        (f[:holes] || []).each { |h| vol -= fan_volume(h) }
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

    # Normaliza la orientación de un shell (normales hacia fuera).
    def normalize_orientation!(faces)
      return faces if shell_volume(faces) >= 0.0
      faces.each do |f|
        f[:outer].reverse!
        f[:holes].each(&:reverse!)
      end
      faces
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
    # largo de la línea de intersección de sus planos.
    def compute_cut_lines(a_faces, b_faces, tol)
      lines_a = Array.new(a_faces.length) { [] }
      lines_b = Array.new(b_faces.length) { [] }
      coplanar = []
      a_faces.each_with_index do |fa, ia|
        b_faces.each_with_index do |fb, ib|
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
          overlap = segs_a.any? do |sa|
            segs_b.any? { |sb| sa[0] < sb[1] - 1e-9 && sb[0] < sa[1] - 1e-9 }
          end
          next unless overlap
          lines_a[ia] << [p0a, da]
          lines_b[ib] << [p0b, db]
        end
      end
      [lines_a, lines_b, coplanar]
    end

    # Overlay 2D de caras coplanares: los bordes de cada cara cortan la otra.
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
          lines_a[ia] << [p2, [d[0] / l, d[1] / l]]
        end
        ob, ub, vb = fb[:basis]
        fa[:outer].each_index do |k|
          p3 = fa[:outer][k]; q3 = fa[:outer][(k + 1) % fa[:outer].length]
          p2 = to2d(p3, ob, ub, vb); q2 = to2d(q3, ob, ub, vb)
          d = [q2[0] - p2[0], q2[1] - p2[1]]
          l = Math.sqrt(d[0]**2 + d[1]**2)
          next if l < 1e-12
          lines_b[ib] << [p2, [d[0] / l, d[1] / l]]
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
      # 2) insertar en cada arista los vértices globales interiores
      insert_on_poly = lambda do |poly, v2d|
        i = 0
        while i < poly.length
          a = poly[i]; b = poly[(i + 1) % poly.length]
          abx = b[0] - a[0]; aby = b[1] - a[1]
          len2 = abx * abx + aby * aby
          hits = []
          v2d.each do |w|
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
          face_frags.each do |fr|
            insert_on_poly.call(fr[:poly], v2d)
            fr[:holes].each { |h| insert_on_poly.call(h, v2d) }
          end
        end
      end
      apply_uniform.call(frags_a, faces_a)
      apply_uniform.call(frags_b, faces_b)
    end

    # ==================================================================
    # 5. Clasificación (paridad de rayos)
    # ==================================================================

    def ray_parity(point, dir, faces, tol)
      crossings = 0
      faces.each do |f|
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
    def boolean(faces_a, faces_b, op)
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

      faces_a = normalize_orientation!(faces_a)
      faces_b = normalize_orientation!(faces_b)
      prepare_faces(faces_a)
      prepare_faces(faces_b)
      validate_shell!(faces_a, 'el primer sólido', tol)
      validate_shell!(faces_b, 'el segundo sólido', tol)

      # --- fase de cortes ---
      lines_a, lines_b, coplanar = compute_cut_lines(faces_a, faces_b, tol)
      col_a, col_b = compute_coplanar_lines(faces_a, faces_b, coplanar)
      lines_a = lines_a.each_with_index.map { |ls, i| ls + col_a[i] }
      lines_b = lines_b.each_with_index.map { |ls, i| ls + col_b[i] }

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

      # uniformizar subdivisiones de aristas (cierre manifold del resultado)
      uniform_fragments!(frags_a, faces_a, frags_b, faces_b, tol)

      # caras 3D completas de los fragmentos (para clasificar contra ellas)
      split_a = frags_to_cfaces(frags_a, faces_a)
      split_b = frags_to_cfaces(frags_b, faces_b)

      # cobertura coplanar de los fragmentos de B por caras de A
      attach_coverage!(frags_b, faces_b, frags_a, faces_a, coplanar, tol)

      # --- clasificación y decisión ---
      kept = []
      kept_a = 0; kept_b = 0
      frags_a.each_with_index do |face_frags, fi|
        base = faces_a[fi]
        face_frags.each do |fr|
          cface = frag_to_cface(fr, base)
          next unless keep_fragment?(cface, split_b, op, eps, tol, :a, nil)
          kept << cface
          kept_a += 1
        end
      end
      frags_b.each_with_index do |face_frags, fi|
        base = faces_b[fi]
        face_frags.each do |fr|
          cface = frag_to_cface(fr, base)
          next unless keep_fragment?(cface, split_a, op, eps, tol, :b, fr[:cover])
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

      volume = shell_volume(kept)
      manifold = shell_closed?(kept, tol)
      warnings = []
      unless manifold
        warnings << 'el resultado no es un sólido cerrado (manifold): revisa ' \
                    'la geometría o deshaz (Ctrl+Z) y prueba con sólidos más simples'
      end
      if volume.abs <= tol**3 && op != :intersect
        warnings << 'volumen del resultado nulo o casi nulo (geometría degenerada)'
      end

      { faces: kept, manifold: manifold, volume: volume, warnings: warnings,
        empty: false, kept_from_a: kept_a, kept_from_b: kept_b }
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
      {
        outer: fr[:poly].map { |q| to3d(q, origin, u, v) },
        holes: fr[:holes].map { |h| h.map { |q| to3d(q, origin, u, v) } },
        outer2d: fr[:poly], holes2d: fr[:holes],
        basis: base[:basis], normal: base[:normal], plane: base[:plane],
        rep2d: representative_point(fr[:poly], fr[:holes], 1e-9)
      }
    end

    # Tabla de decisión CSG. p± = rep ± eps·normal (lado exterior/interior
    # del sólido al que pertenece el fragmento):
    #   unión        A: p+ ∉ B          B: p+ ∉ A
    #   resta        A: p- ∉ B          B: p+ ∈ A (se voltea: cavidad)
    #   intersección A: p- ∈ B          B: p- ∈ A
    # Desduplicación de caras coincidentes (solo fragmentos de B):
    #   unión/intersección: coplanar MISMA normal y cubierto por A -> fuera
    #   resta:              coplanar NORMAL OPUESTA y cubierto por A -> fuera
    def keep_fragment?(cface, other_split, op, eps, tol, side, cover)
      origin, u, v = cface[:basis]
      rep3 = to3d(cface[:rep2d], origin, u, v)
      n = cface[:normal]
      p_plus = vadd(rep3, vscale(n, eps))
      p_minus = vsub(rep3, vscale(n, eps))

      keep = case op
             when :union
               !inside_vote(p_plus, other_split, tol)
             when :intersect
               inside_vote(p_minus, other_split, tol)
             when :subtract
               if side == :a
                 !inside_vote(p_minus, other_split, tol)
               else
                 inside_vote(p_plus, other_split, tol)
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
      entity.entities.to_a.each do |e|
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

    # Perfora un agujero: dibuja su contorno dentro de la cara y borra la
    # tapa que crea SketchUp. Si no aplica (p. ej. el mock), se ignora: la
    # cara exterior ya quedó creada.
    def punch_hole(ents, hole_pts)
      pts = hole_pts.map { |p| Geom::Point3d.new(p[0], p[1], p[2]) }
      pts.each_index do |i|
        begin
          ents.add_line(pts[i], pts[(i + 1) % pts.length])
        rescue StandardError
          return
        end
      end
      begin
        ents.to_a.each do |e|
          next unless e.is_a?(Sketchup::Face) && loop_matches?(e, pts)
          e.erase!
          break
        end
      rescue StandardError
        nil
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
