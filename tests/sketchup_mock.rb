# sketchup_mock.rb — Mock de la API de SketchUp para ejecutar el plugin
# fuera de SketchUp (tests).
#
# Implementa las clases/módulos que el plugin espera (Sketchup, UI, Geom,
# Model, Entities, Face, Group...) con un modelo en memoria mínimamente
# funcional, y arranca el servidor TCP real del plugin.
#
# Uso: ruby sketchup_mock.rb [puerto]
# Después: python test_e2e_protocol.py

require 'socket'
require 'tmpdir' # Dir.tmpdir lo usa get_view_screenshot (SketchUp real sí lo incluye)

this_dir = File.dirname(__FILE__)
# stubs/ contiene sketchup.rb y extensions.rb vacíos (el punto de entrada
# del plugin los requiere; aquí ya definimos la API antes de cargarlo).
$LOAD_PATH.unshift(File.join(this_dir, 'stubs'))
$LOAD_PATH.unshift(File.join(this_dir, '..', 'plugin'))

MB_OK = 0
MB_YESNO = 4
IDYES = 6
IDNO = 7

# ------------------------------------------------------------------
# Geom
# ------------------------------------------------------------------

module Geom
  class Point3d
    attr_accessor :x, :y, :z
    def initialize(x = 0.0, y = 0.0, z = 0.0)
      @x = x.to_f; @y = y.to_f; @z = z.to_f
    end
    def to_a; [@x, @y, @z]; end
    def ==(other); other.is_a?(Point3d) && to_a == other.to_a; end
    def inspect; "Point3d(#{@x}, #{@y}, #{@z})"; end
    # Transformar por una Transformation (lo usa solid_ops para llevar
    # caras a coordenadas de mundo). Layout del mock: column-major con la
    # traslación en tarray[12..14], consistente con Transformation#*.
    def transform(t)
      m = t.to_a
      Point3d.new(
        m[0] * @x + m[4] * @y + m[8] * @z + m[12],
        m[1] * @x + m[5] * @y + m[9] * @z + m[13],
        m[2] * @x + m[6] * @y + m[10] * @z + m[14]
      )
    end
  end

  class Vector3d
    attr_accessor :x, :y, :z
    def initialize(x = 0.0, y = 0.0, z = 0.0)
      @x = x.to_f; @y = y.to_f; @z = z.to_f
    end
    def to_a; [@x, @y, @z]; end
    def length
      Math.sqrt(@x**2 + @y**2 + @z**2)
    end
    def normalize
      len = length
      len > 0 ? Vector3d.new(@x / len, @y / len, @z / len) : Vector3d.new(0, 0, 0)
    end
    def inspect; "Vector3d(#{@x}, #{@y}, #{@z})"; end
  end

  class Transformation
    attr_reader :tarray
    def initialize
      @tarray = Array.new(16) { |i| i % 5 == 0 ? 1.0 : 0.0 }
    end
    def to_a; @tarray; end
    def self.translation(vec)
      t = new
      t.tarray[12] = vec.x; t.tarray[13] = vec.y; t.tarray[14] = vec.z
      t
    end
    def self.rotation(origin, axis, angle)
      t = new
      a = axis.normalize
      c = Math.cos(angle); s = Math.sin(angle); o = 1 - c
      t.tarray[0] = c + a.x * a.x * o
      t.tarray[1] = a.x * a.y * o - a.z * s
      t.tarray[2] = a.x * a.z * o + a.y * s
      t.tarray[4] = a.y * a.x * o + a.z * s
      t.tarray[5] = c + a.y * a.y * o
      t.tarray[6] = a.y * a.z * o - a.x * s
      t.tarray[8] = a.z * a.x * o - a.y * s
      t.tarray[9] = a.z * a.y * o + a.x * s
      t.tarray[10] = c + a.z * a.z * o
      t.tarray[12] = origin.x; t.tarray[13] = origin.y; t.tarray[14] = origin.z
      t
    end
    def self.scaling(origin, *s)
      sx, sy, sz = s.length == 3 ? s : [s[0], s[0], s[0]]
      t = new
      t.tarray[0] = sx; t.tarray[5] = sy; t.tarray[10] = sz
      t.tarray[12] = origin.x * (1 - sx)
      t.tarray[13] = origin.y * (1 - sy)
      t.tarray[14] = origin.z * (1 - sz)
      t
    end

    # Composición: (a * b) aplica b primero y luego a (como la API real).
    # Layout del mock: elemento (i, j) en tarray[j*4 + i] (column-major).
    # v1.7: `*` con puntos/vectores está abajo; la composición de
    # transformaciones vive en multiply_transformation.

    # Escalas por eje (las usa get_entity_info; en la API real existen).
    def xscale; Math.sqrt(@tarray[0]**2 + @tarray[4]**2 + @tarray[8]**2); end
    def yscale; Math.sqrt(@tarray[1]**2 + @tarray[5]**2 + @tarray[9]**2); end
    def zscale; Math.sqrt(@tarray[2]**2 + @tarray[6]**2 + @tarray[10]**2); end

    # v1.7: multiplicación por punto/vector (API real:
    # Transformation#*(Geom::Point3d / Geom::Vector3d)). El layout del
    # mock es column-major (M·p), igual que aplica la API real sobre
    # puntos: los vectores ignoran la traslación.
    def *(other)
      a = @tarray
      if other.is_a?(Point3d)
        x, y, z = other.x, other.y, other.z
        return Point3d.new(
          a[0] * x + a[4] * y + a[8] * z + a[12],
          a[1] * x + a[5] * y + a[9] * z + a[13],
          a[2] * x + a[6] * y + a[10] * z + a[14]
        )
      end
      if other.is_a?(Vector3d)
        x, y, z = other.x, other.y, other.z
        return Vector3d.new(
          a[0] * x + a[4] * y + a[8] * z,
          a[1] * x + a[5] * y + a[9] * z,
          a[2] * x + a[6] * y + a[10] * z
        )
      end
      multiply_transformation(other)
    end

    def multiply_transformation(other)
      a = @tarray
      b = other.tarray
      r = Transformation.new
      4.times do |i|
        4.times do |j|
          sum = 0.0
          4.times do |k|
            sum += a[k * 4 + i] * b[j * 4 + k]
          end
          r.tarray[j * 4 + i] = sum
        end
      end
      r
    end
  end

  class BoundingBox
    attr_reader :min, :max
    def initialize
      @min = Point3d.new
      @max = Point3d.new
      @empty = true
    end
    def empty?; @empty; end
    def add(pt)
      if @empty
        @min = Point3d.new(pt.x, pt.y, pt.z)
        @max = Point3d.new(pt.x, pt.y, pt.z)
        @empty = false
      else
        @min = Point3d.new([@min.x, pt.x].min, [@min.y, pt.y].min, [@min.z, pt.z].min)
        @max = Point3d.new([@max.x, pt.x].max, [@max.y, pt.y].max, [@max.z, pt.z].max)
      end
      self
    end
  end
end

ORIGIN = Geom::Point3d.new(0, 0, 0)

# ------------------------------------------------------------------
# Entidades mock
# ------------------------------------------------------------------

class MockEntity
  @@next_id = 1000
  attr_reader :entityID
  attr_accessor :material_name

  def initialize(model)
    @entityID = @@next_id; @@next_id += 1
    @model = model
    @layer_name = 'Layer0'
    @material_name = nil
    @visible = true
  end

  def layer; @model.find_layer(@layer_name); end
  def layer=(l); @layer_name = l.respond_to?(:name) ? l.name : l; end
  def visible?; @visible; end
  def visible=(v); @visible = v; end
  def locked?; false; end
  def erase!; @model.remove_entity(self); end
  def parent; @model; end
  def material; @material_name; end
  def material=(m); @material_name = m.respond_to?(:name) ? m.name : m; end
  def bounds; Geom::BoundingBox.new; end

  # ---- v1.7 (Measurement Engine) ----------------------------------
  # persistent_id: en SketchUp real es un String estable entre sesiones
  # (SU 2020.1+); el mock lo emula derivado del entityID.
  def persistent_id; "pid-#{@entityID}"; end

  # Diccionarios de atributos (API real: Entity#set_attribute/get_attribute).
  # Hash por entidad (las instancias de componente NO comparten el de la
  # definición, igual que la API real).
  def set_attribute(dict, key, value)
    @attributes ||= {}
    @attributes[dict.to_s] ||= {}
    @attributes[dict.to_s][key.to_s] = value
    true
  end
  def get_attribute(dict, key, default = nil)
    @attributes ||= {}
    @attributes.fetch(dict.to_s, {}).fetch(key.to_s, default)
  end
end

class MockEdge < MockEntity
  attr_accessor :start_pt, :end_pt
  def initialize(model, s, e)
    super(model)
    @start_pt = s; @end_pt = e
  end
  def start; VertexRef.new(@start_pt); end
  define_method(:end) { VertexRef.new(@end_pt) } # 'end' es keyword: define_method
  def vertices; [start, send(:end)]; end
  def length
    dx = @end_pt.x - @start_pt.x
    dy = @end_pt.y - @start_pt.y
    dz = @end_pt.z - @start_pt.z
    Math.sqrt(dx**2 + dy**2 + dz**2)
  end
  def bounds
    Geom::BoundingBox.new.add(@start_pt).add(@end_pt)
  end

  class VertexRef
    attr_reader :position
    def initialize(pt); @position = pt; end
  end
end

class MockFace < MockEntity
  attr_accessor :vertex_pts, :hole_rings
  def initialize(model, pts)
    super(model)
    @vertex_pts = pts
    @hole_rings = [] # v1.7: anillos de agujeros (arrays de Point3d)
  end
  # v1.7: cara con agujero — recibe un anillo de puntos. El agujero debe
  # venir con viento OPUESTO al contorno (como la API real).
  def add_hole(pts)
    @hole_rings << pts
    self
  end
  def vertices; @vertex_pts.map { |p| MockEdge::VertexRef.new(p) }; end
  # memoizado: extract_faces compara los loops internos con la MISMA
  # referencia de outer_loop (face.loops incluye al outer en la API real)
  def outer_loop
    @outer_loop ||= begin
      verts = vertices
      loop_obj = Object.new
      loop_obj.define_singleton_method(:vertices) { verts }
      loop_obj
    end
  end
  # loops: exterior + agujeros (API real: face.loops incluye ambos).
  def loops
    [outer_loop] + hole_loop_objs
  end
  def hole_loop_objs
    @hole_rings.map do |pts|
      loop_obj = Object.new
      verts = pts.map { |p| MockEdge::VertexRef.new(p) }
      loop_obj.define_singleton_method(:vertices) { verts }
      loop_obj
    end
  end
  # Material trasero (API real: Face#back_material; Face#material es el
  # frontal, ya heredado de MockEntity).
  def back_material; @back_material_name; end
  def back_material=(m); @back_material_name = m.respond_to?(:name) ? m.name : m; end
  def normal
    a = @vertex_pts[0]; b = @vertex_pts[1]; c = @vertex_pts[2]
    return Geom::Vector3d.new(0, 0, 1) if a.nil? || b.nil? || c.nil?
    u = [b.x - a.x, b.y - a.y, b.z - a.z]
    v = [c.x - a.x, c.y - a.y, c.z - a.z]
    Geom::Vector3d.new(
      u[1] * v[2] - u[2] * v[1],
      u[2] * v[0] - u[0] * v[2],
      u[0] * v[1] - u[1] * v[0]
    ).normalize
  end
  def area
    return 0.0 if @vertex_pts.length < 3
    n = normal
    axis = n.z.abs >= 0.5 ? 2 : (n.x.abs >= n.y.abs ? 0 : 1)
    sum = 0.0
    (0...@vertex_pts.length).each do |i|
      p1 = @vertex_pts[i]; p2 = @vertex_pts[(i + 1) % @vertex_pts.length]
      sum += if axis == 2
               p1.x * p2.y - p2.x * p1.y
             elsif axis == 0
               p1.y * p2.z - p2.y * p1.z
             else
               p1.x * p2.z - p2.x * p1.z
             end
    end
    (sum / 2.0).abs
  end
  def pushpull(distance)
    @model.log_event(:pushpull, entityID: @entityID, distance: distance)
    self
  end
  def followme(path)
    @model.log_event(:followme, entityID: @entityID)
    self
  end
  def reverse!; self; end
  def offset(distance)
    @model.log_event(:offset, entityID: @entityID, distance: distance)
    MockFace.new(@model, @vertex_pts.dup)
  end
  def bounds
    b = Geom::BoundingBox.new
    @vertex_pts.each { |p| b.add(p) }
    b
  end
end

class MockEntities
  include Enumerable
  attr_accessor :list

  def initialize(model, owner = nil)
    @model = model
    @owner = owner
    @list = []
  end

  def to_a; @list; end
  def each(&block); @list.each(&block); end
  def length; @list.length; end

  def add_line(s, e)
    edge = MockEdge.new(@model, s, e)
    @list << edge
    edge
  end

  def add_face(pts_or_edges)
    pts = if pts_or_edges.is_a?(Array) && !pts_or_edges.empty? && pts_or_edges.first.is_a?(Geom::Point3d)
            pts_or_edges
          elsif pts_or_edges.is_a?(Array) && !pts_or_edges.empty? && pts_or_edges.first.is_a?(MockEdge)
            # Caras desde aristas: usar sus puntos
            pts_or_edges.flat_map { |e| [e.start_pt, e.end_pt] }.uniq
          else
            []
          end
    face = MockFace.new(@model, pts)
    @list << face
    face
  end

  def add_circle(center, normal, radius, segments)
    # Devolver "aristas" del círculo (mock: una arista representativa).
    [add_line(center, Geom::Point3d.new(center.x + radius, center.y, center.z))]
  end

  def add_arc(center, xaxis, normal, radius, a1, a2, segments)
    [add_line(center, Geom::Point3d.new(center.x + radius * Math.cos(a2), center.y + radius * Math.sin(a2), center.z))]
  end

  def add_polygon(center, normal, radius, sides)
    pts = (0...sides).map do |i|
      ang = 2 * Math::PI * i / sides
      Geom::Point3d.new(center.x + radius * Math.cos(ang), center.y + radius * Math.sin(ang), center.z)
    end
    [add_line(pts[0], pts[1])]
  end

  def add_text(text, point)
    t = MockText.new(@model, text, point)
    @list << t
    t
  end

  def add_group(existing = nil)
    g = MockGroup.new(@model)
    if existing
      existing.each { |e| @list.delete(e); g.entities.list << e }
    end
    @list << g
    g
  end

  def add_instance(definition, transformation)
    inst = MockComponentInstance.new(@model, definition, transformation)
    @list << inst
    inst
  end

  def erase_entities(list)
    list = [list] unless list.is_a?(Array)
    list.each { |e| @list.delete(e) }
  end

  def transform_entities(transformation, *entities)
    @model.log_event(:transform, entities: entities.map(&:entityID))
    true
  end

  def add_dimension_linear(start_pt, end_pt, offset_vector)
    d = MockDimension.new(@model, start_pt, end_pt, offset_vector)
    @list << d
    d
  end

  def add_section_plane(point, vector)
    sp = MockSectionPlane.new(@model, point, vector)
    @list << sp
    sp
  end
end

class MockDimension < MockEntity
  attr_accessor :start_pt, :end_pt, :offset_vec
  def initialize(model, s, e, off)
    super(model)
    @start_pt = s; @end_pt = e; @offset_vec = off
  end
end

class MockSectionPlane < MockEntity
  attr_accessor :point, :normal_vec
  def initialize(model, point, vector)
    super(model)
    @point = point
    @normal_vec = vector
  end
end

class MockText < MockEntity
  attr_accessor :text, :position, :height_value, :color_value, :font_name,
                :bold_flag, :italic_flag
  def initialize(model, text, point)
    super(model)
    @text = text
    @position = point
    @height_value = 24.0
    @bold_flag = false
    @italic_flag = false
  end
  def height=(h); @height_value = h; end
  def height; @height_value; end
  def color; @color_value; end
  def color=(c); @color_value = c; end
  def font; @font_name; end
  def font=(f); @font_name = f; end
  def bold; @bold_flag; end
  def bold=(b); @bold_flag = b; end
  def italic; @italic_flag; end
  def italic=(i); @italic_flag = i; end
end

class MockGroup < MockEntity
  attr_accessor :name, :entities, :transformation
  def initialize(model)
    super(model)
    @name = ''
    @entities = MockEntities.new(model, self)
    @transformation = Geom::Transformation.new
  end
  def typename; 'Group'; end
  # SU 2020.1+: los grupos tienen definición (la usan las matrices de copias).
  def definition
    @definition ||= @model.add_definition("Group #{@entityID}")
  end
  def to_component
    defn = @definition || @model.add_definition(@name.to_s.empty? ? 'Group' : @name)
    @model.log_event(:to_component, name: defn.name)
    defn
  end

  # ------------------------------------------------------------------
  # v1.9 (motor híbrido §9.2): booleanas "nativas" OPT-IN para tests.
  #
  # SketchUp Pro real expone Group#union/subtract/intersect/trim/split/
  # outer_shell desde SU 8.0; el mock NO las define por defecto para que
  # el plugin ejercicio su camino CSG (como una instalación Make/versión
  # sin API nativa). Con --native-booleans se definen y el camino NATIVO
  # del motor híbrido queda cubierto.
  #
  # DIFERENCIAS DOCUMENTADAS frente a SketchUp real:
  #   • el resultado lo calcula el CSG del PROPIO plugin (SolidOps), no
  #     el motor de Trimble: el mock simula un nativo "ideal", lo que se
  #     prueba es la fiabilidad del CAMINO (selección de motor,
  #     invariantes comunes, borrado de operandos, fallback a CSG) y no
  #     la geometría del motor nativo,
  #   • --native-fail nil|raise|degenerate fuerza los modos de fallo
  #     (devolver nil / lanzar / resultado degenerado) para el corpus de
  #     regresión del fallback,
  #   • trim/split/outer_shell existen para que la matriz de
  #     capacidades (get_boolean_engine_status) los reporte, con
  #     implementaciones aproximadas (el plugin no las usa).
  # ------------------------------------------------------------------
  def self.enable_native_booleans!(fail_mode = nil)
    $mock_native_fail_mode = fail_mode
    return if @native_enabled
    %i[union subtract intersect trim split outer_shell].each do |op|
      define_method(op) { |other = nil| MockNativeBoolean.run(self, other, op) }
    end
    @native_enabled = true
  end
end

module MockNativeBoolean
  OP_MAP = { union: :union, subtract: :subtract, intersect: :intersect,
             trim: :subtract, outer_shell: :union }.freeze

  module_function

  # Simula la llamada nativa sobre un grupo. El motor nativo real crea
  # un grupo NUEVO y NO toca los operandos (el plugin los borra tras
  # validar); el mock respeta ese contrato.
  def run(a, other, op)
    mode = (defined?($mock_native_fail_mode) ? $mock_native_fail_mode : nil)
    mode = ENV['SKETCHUP_MOCK_NATIVE_FAIL'] if mode.nil?
    case mode.to_s
    when 'nil'
      return nil
    when 'raise'
      raise ArgumentError, 'fallo simulado del motor nativo (mock)'
    when 'degenerate'
      # grupo no manifold y sin volumen: la validación común lo rechaza
      g = Sketchup.active_model.entities.add_group
      g.entities.add_face([Geom::Point3d.new(0, 0, 0),
                           Geom::Point3d.new(1, 0, 0),
                           Geom::Point3d.new(0, 1, 0)])
      return g
    end
    return nil unless other.is_a?(MockGroup)
    real_op = OP_MAP.fetch(op, :union)
    return [a, other] if op == :split # aproximado (el plugin no lo usa)
    faces_a = SketchupMCP::SolidOps.extract_faces(a, 'mock nativo')
    faces_b = SketchupMCP::SolidOps.extract_faces(other, 'mock nativo')
    res = SketchupMCP::SolidOps.boolean(faces_a, faces_b, real_op, merge: true)
    return nil if res[:empty]
    g = Sketchup.active_model.entities.add_group
    SketchupMCP::SolidOps.rebuild_faces(res[:faces], g.entities)
    g
  end
end

class MockComponentDefinition
  attr_accessor :name, :entityID, :count
  def initialize(model, name)
    @model = model
    @name = name
    @entityID = 5000 + Random.rand(1000)
    @count = 0
  end
  def entities; @entities ||= MockEntities.new(@model); end
  def image?; false; end
  def save_as(path)
    File.write(path.to_s, "component-mock:#{@name}")
    true
  rescue StandardError
    false
  end
end

class MockComponentInstance < MockEntity
  attr_accessor :definition, :transformation, :name
  def initialize(model, definition, transformation)
    super(model)
    @definition = definition
    @transformation = transformation
    @name = ''
    definition.count += 1
  end
  # SIN #entities a propósito (issue #4, v1.10.1): la API real de
  # Sketchup::ComponentInstance NO responde a #entities; sus hijos
  # viven en definition.entities. El mock debe modelar la API real
  # verificada para que los tests detecten código que la incumpla.
end

# ------------------------------------------------------------------
# Capas, materiales, páginas, cámara, selección
# ------------------------------------------------------------------

class MockLayer
  attr_accessor :name, :visible_flag
  def initialize(name)
    @name = name; @visible_flag = true
  end
  def visible?; @visible_flag; end
  def visible=(v); @visible_flag = v; end
  def color; ColorRef.new('#000000'); end
  class ColorRef; def initialize(s); @s = s; end; def to_s; @s; end; end
end

class MockMaterial
  attr_accessor :name, :color_value, :texture_path
  def initialize(name); @name = name; end
  def color=(c); @color_value = c; end
  def color; @color_value; end
  def texture=(path); @texture_path = path; end
  def texture
    return nil if @texture_path.nil?
    Struct.new(:filename).new(@texture_path)
  end
end

class MockMaterials
  def initialize(model); @model = model; @list = []; end
  def to_a; @list; end
  def add(name)
    m = MockMaterial.new(name)
    @list << m
    m
  end
  def find
    @list.each { |m| return m if yield(m) }
    nil
  end
  # v1.9 (repair_model): la API real expone Materials#remove (SU 2019.2+);
  # devuelve el material quitado o nil si no existe. DIFERENCIA frente a
  # SketchUp real: el mock no comprueba si el material está en uso.
  def remove(name_or_material)
    name = name_or_material.respond_to?(:name) ? name_or_material.name : name_or_material.to_s
    m = @list.find { |mm| mm.name == name }
    m ? @list.delete(m) : nil
  end
end

class MockPage
  attr_accessor :name
  def initialize(name); @name = name; end
end

class MockStyle
  attr_accessor :name
  def initialize(name); @name = name; end
end

class MockStyles
  include Enumerable
  def initialize
    @list = [MockStyle.new('Estilo arquitectónico'),
             MockStyle.new('Líneas gruesas'),
             MockStyle.new('Plano azul')]
    @selected = @list.first
  end
  def each(&block); @list.each(&block); end
  def length; @list.length; end
  def selected_style; @selected; end
  def selected_style=(s); @selected = s; end
end

class MockShadowInfo
  def initialize
    @h = {
      'ShadowsOn' => false,
      'DisplayOnAllFaces' => true,
      'DisplayOnGroundPlane' => false,
      'TimeSeconds' => 12.0 * 3600,
      'NorthAngle' => 0.0,
      'SunJanuary1' => Time.local(2026, 1, 1, 12, 0, 0)
    }
  end
  def [](k); @h[k]; end
  def []=(k, v); @h[k] = v; end
  def each_pair(&block); @h.each_pair(&block); end
  def has_key?(k); @h.key?(k); end
end

class MockRenderingOptions
  def initialize
    @h = {
      'RenderMode' => 0,
      'DisplayInstanceAxes' => false,
      'DrawGround' => true,
      'DrawSilhouettes' => true
    }
  end
  def [](k); @h[k]; end
  def []=(k, v); @h[k] = v; end
  def each_pair(&block); @h.each_pair(&block); end
end

class MockPages
  def initialize(model); @model = model; @list = []; @selected = nil; end
  def to_a; @list; end
  def add(name); p = MockPage.new(name); @list << p; p; end
  def find
    @list.each { |p| return p if yield(p) }
    nil
  end
  def selected_page; @selected; end
  def selected_page=(p); @selected = p; end
end

class MockCamera
  attr_accessor :eye_pt, :target_pt, :up_vec, :fov_deg, :perspective_flag
  def initialize(eye = nil, target = nil, up = nil, perspective = true, fov = 35.0)
    @eye_pt = eye || Geom::Point3d.new(10, 10, 10)
    @target_pt = target || Geom::Point3d.new(0, 0, 0)
    @up_vec = up || Geom::Vector3d.new(0, 0, 1)
    @perspective_flag = perspective
    @fov_deg = fov
  end
  def eye; @eye_pt; end
  def target; @target_pt; end
  def up; @up_vec; end
  def fov; @fov_deg; end
  def perspective?; @perspective_flag; end
end

class MockView
  attr_accessor :camera_obj
  def initialize; @camera_obj = MockCamera.new; end
  def camera; @camera_obj; end
  def camera=(c); @camera_obj = c; end
  def zoom_extents; true; end
  def write_image(path, w = 0, h = 0, antialias = false)
    File.write(path.to_s, "PNG-mock")
    true
  end
end

class MockSelection
  attr_accessor :list
  def initialize; @list = []; end
  def length; @list.length; end
  def to_a; @list; end
  def clear; @list.clear; end
  def add(e); @list << e; end
end

# ------------------------------------------------------------------
# Modelo mock
# ------------------------------------------------------------------

class MockModel
  attr_accessor :title, :path_str, :description, :layers_list, :active_layer_name,
                :selection, :pages, :materials, :definitions_list,
                :events, :modified_flag, :root_entities, :view_obj, :options_hash

  def initialize
    @title = 'Modelo sin título'
    @path_str = ''
    @description = ''
    @layers_list = MockModel.layers_array_init([MockLayer.new('Layer0')])
    @active_layer_name = 'Layer0'
    @selection = MockSelection.new
    @pages = MockPages.new(self)
    @materials = MockMaterials.new(self)
    @definitions_list = []
    @events = []
    @modified_flag = false
    @root_entities = MockEntities.new(self)
    @view_obj = MockView.new
    @styles_obj = MockStyles.new
    @shadow_obj = MockShadowInfo.new
    @rendering_obj = MockRenderingOptions.new
    @options_hash = {
      'UnitsOptions' => {
        'LengthUnit' => 1, 'LengthPrecision' => 0.0,
        'LengthUnitConversion' => 1.0, 'LengthFormat' => 0
      }
    }
    _define_definitions_load(self)
  end

  def _define_definitions_load(model)
    @definitions_list.define_singleton_method(:add) do |name|
      d = MockComponentDefinition.new(model, name)
      self << d
      d
    end
    @definitions_list.define_singleton_method(:load_from_file) do |path|
      raise ArgumentError, "El archivo no existe: #{path}" unless File.exist?(path)
      d = MockComponentDefinition.new(model, File.basename(path.to_s, '.skp'))
      self << d
      d
    end
    # v1.9 (repair_model purge_unused_definitions): la API real expone
    # DefinitionList#remove y #purge_unused. DIFERENCIA frente a SketchUp
    # real: el mock purga por contador de instancias del propio mock
    # (count==0), de modo que las definiciones creadas perezosamente por
    # los grupos VIVOS también se purgan (la API real las conserva);
    # los tests de reparación documentan y toleran esa diferencia.
    @definitions_list.define_singleton_method(:remove) do |d|
      d.nil? ? nil : delete(d)
    end
    @definitions_list.define_singleton_method(:purge_unused) do
      keep, purged = partition { |d| d.count > 0 }
      replace(keep)
      purged.length
    end
  end

  def styles; @styles_obj; end
  def shadow_info; @shadow_obj; end
  def rendering_options; @rendering_obj; end

  def entities; @root_entities; end
  def active_view; @view_obj; end
  def path; @path_str; end
  def modified?; @modified_flag; end
  def layers; @layers_list; end
  def options; @options_hash; end

  # layers del mock: es un Array; añadir .add y .remove como en la API real.
  def self.layers_array_init(list)
    list.define_singleton_method(:add) do |name|
      l = MockLayer.new(name)
      self << l
      l
    end
    list.define_singleton_method(:remove) do |layer|
      delete(layer)
    end
    list
  end
  def active_layer; find_layer(@active_layer_name); end
  def active_layer=(l); @active_layer_name = l.respond_to?(:name) ? l.name : l; end
  def find_layer(name); @layers_list.find { |l| l.name == name }; end

  def definitions
    defs = @definitions_list
    defs.define_singleton_method(:find) { |&b| self.each { |d| return d if b.call(d) }; nil } unless defs.respond_to?(:find)
    defs
  end

  def add_definition(name)
    d = MockComponentDefinition.new(self, name || unique_def_name('Definition'))
    @definitions_list << d
    d
  end

  def unique_def_name(base)
    i = 1
    name = base
    while @definitions_list.any? { |d| d.name == name }
      name = "#{base} #{i}"; i += 1
    end
    name
  end

  def log_event(type, data = {})
    @events << { type: type, data: data }
    @modified_flag = true
  end

  def remove_entity(e)
    @root_entities.list.delete(e)
    log_event(:erase, entityID: e.entityID)
  end

  # Operaciones deshacibles (v1.5): snapshot superficial de las entidades
  # raíz al empezar; abort_operation las restaura (igual que el
  # abort_operation real revierte la operación). Suficiente para probar la
  # atomicidad del batch y la cancelación cooperativa.
  def start_operation(name, disable_ui = false)
    @op_snapshot = @root_entities.list.dup
    true
  end
  def commit_operation
    @op_snapshot = nil
    true
  end
  def abort_operation
    if @op_snapshot
      @root_entities.list.replace(@op_snapshot.dup)
      @op_snapshot = nil
    end
    true
  end
  def import(path); File.exist?(path); end
  def export(path, options = nil)
    File.write(path, 'export-mock') if File.writable?(File.dirname(path) || '.')
    true
  end
  def save; @modified_flag = false; true; end
  def save_as(path); @path_str = path; @modified_flag = false; true; end
  def close(_skip_close_modified_dialog = false)
    # Igual que SketchUp real: cerrar el modelo deja activo un modelo
    # nuevo sin título (SketchUp siempre mantiene un modelo abierto).
    $mock_model = MockModel.new
    true
  end
end

# ------------------------------------------------------------------
# Módulos Sketchup / UI
# ------------------------------------------------------------------

module Sketchup
  # Alias de las clases mock a los nombres que usa la API real.
  Group = MockGroup
  Face = MockFace
  Edge = MockEdge
  Entity = MockEntity
  Image = MockText
  Text = MockText
  Dimension = MockDimension
  SectionPlane = MockSectionPlane
  ComponentInstance = MockComponentInstance
  ComponentDefinition = MockComponentDefinition
  Camera = MockCamera

  class Color
    attr_reader :r, :g, :b
    def initialize(*args)
      if args.length == 3
        @r, @g, @b = args.map(&:to_i)
      elsif args.length == 1 && args[0].is_a?(String)
        s = args[0].delete('#')
        if s.length == 6
          @r = s[0, 2].to_i(16); @g = s[2, 2].to_i(16); @b = s[4, 2].to_i(16)
        else
          @r = @g = @b = 0
        end
      else
        @r = @g = @b = 0
      end
    end
    def to_s; format('#%02x%02x%02x', @r, @g, @b); end
  end

  def self.active_model; $mock_model; end
  def self.version; '2026.0'; end
  def self.template=(t); end
  def self.open_file(path); File.exist?(path) ? $mock_model : nil; end
  def self.read_default(section, key); $defaults[[section, key]]; end
  def self.write_default(section, key, value); $defaults[[section, key]] = value; end
  # v1.6: directorio de soporte del usuario (security.rb lo usa si no hay
  # SKETCHUP_MCP_SECURITY_DIR en el entorno; los tests siempre la fijan).
  def self.support_path
    dir = File.join(Dir.tmpdir, 'sketchup_mcp_mock_support')
    Dir.mkdir(dir) unless Dir.exist?(dir)
    dir
  end
  def self.send_action(id); true; end
  def self.find_support_file(name)
    return nil unless name.to_s.downcase == 'components'
    dir = File.join(Dir.tmpdir, 'sketchup_mcp_mock_components')
    Dir.mkdir(dir) unless Dir.exist?(dir)
    dir
  end
  # Multi-modelo (v1.4): en el mock hay un único documento; sirve para
  # probar list_models/activate_model/close_model sin multi-documento real.
  def self.models; [$mock_model]; end
end

module UI
  def self.messagebox(msg, type = 0); $ui_messages << msg; end
  def self.inputbox(prompts, defaults, title); defaults.map(&:to_s); end
  def self.menu(name); MockMenu.new; end
  def self.start_timer(interval, repeat = false, &block)
    # Sin hilo principal de UI: sondear la cola con un hilo propio.
    if repeat
      Thread.new { loop { sleep interval; block.call } }
    else
      Thread.new { sleep interval; block.call }
    end
  end
  def self.stop_timer(id); id.kill if id.respond_to?(:kill); end
  def self.savepanel(title, dir, filename); File.join(dir, filename); end

  # Stub de HtmlDialog (v1.5): registra el HTML y los callbacks para que
  # los tests puedan verificar que el panel de estado se construye sin
  # errores, sin abrir ventana real alguna.
  class HtmlDialog
    STYLE_DIALOG = 0
    class << self
      attr_reader :last
    end
    attr_reader :html, :callbacks
    def initialize(opts = {})
      @opts = opts
      @callbacks = {}
      @closed_cb = nil
      @visible = false
      self.class.instance_variable_set(:@last, self)
    end
    def set_html(html); @html = html.to_s; end
    def add_action_callback(name, &block); @callbacks[name] = block; end
    def set_on_closed(&block); @closed_cb = block; end
    def show; $ui_messages << '[HtmlDialog] show'; @visible = true; end
    def hide; @visible = false; end
    def close; @visible = false; @closed_cb&.call; end
    def visible?; @visible; end
    def bring_to_front; end
    def execute_script(js); nil; end
  end
end

class MockMenu
  def add_submenu(name); self; end
  def add_item(name, &block); block; end
  def add_separator; end
end

class SketchupExtension
  attr_reader :load_path
  def initialize(name, path); @load_path = path; end
  def description=(d); end
  def version=(v); end
  def creator=(c); end
  def copyright=(c); end
end

# Reproduce el comportamiento REAL de SketchUp: register_extension carga
# el punto de entrada de la extensión DE FORMA SÍNCRONA cuando está
# habilitada (extensions.rb:197 → require → main.rb), igual que muestra
# el backtrace del issue #1. Así el mock detecta regresiones en el orden
# de definición del módulo.
def Sketchup.register_extension(ext, enable)
  return true unless enable
  require(ext.load_path)
  true
end

$mock_model = MockModel.new
$defaults = {}
$ui_messages = []

# ------------------------------------------------------------------
# Cargar el plugin real POR SU PUNTO DE ENTRADA (sketchup_mcp.rb), igual
# que hace SketchUp. Así el mock ejercita la cadena completa de carga
# (register_extension → main.rb → bootstrap) y detecta regresiones en el
# orden de definición del módulo (issue #1: NoMethodError `loaded?`).
# ------------------------------------------------------------------

$mock_port = ARGV[0] ? ARGV[0].to_i : 9872
# main.rb arranca el servidor con el puerto guardado; forzamos el nuestro.
$defaults[['sketchup_mcp', 'port']] = $mock_port

# Opcional: ruby sketchup_mock.rb PUERTO [PUERTO_HTTP TOKEN_HTTP]
# — arranca también el servidor HTTP con token (tests E2E del transporte).
# Opcional v1.5: ... PUERTO_HTTP TOKEN_HTTP CERT KEY — además activa TLS
# (HTTPS) en el servidor HTTP con ese certificado/clave (tests E2E de TLS).
# Opcional v1.5.1: ... PUERTO_HTTP TOKEN_HTTP --limits TIMEOUT CLIENTES —
# ajusta los límites del servidor HTTP (hardening) con valores pequeños.
if ARGV[1] && ARGV[2]
  $defaults[['sketchup_mcp', 'http_enabled']] = true
  $defaults[['sketchup_mcp', 'http_port']] = ARGV[1].to_i
  $defaults[['sketchup_mcp', 'http_token']] = ARGV[2]
  $defaults[['sketchup_mcp', 'http_bind']] = '127.0.0.1'
  if ARGV[3].to_s == '--limits' && ARGV[4] && ARGV[5]
    $defaults[['sketchup_mcp', 'http_read_timeout']] = ARGV[4].to_f
    $defaults[['sketchup_mcp', 'http_max_clients']] = ARGV[5].to_i
  elsif ARGV[3] && ARGV[4] && !ARGV[3].to_s.start_with?('--')
    # v1.6: los flags (--http-client, --legacy-tcp...) empiezan por '--';
    # solo son CERT KEY si ninguno es un flag (el elsif antiguo interpretaba
    # '--http-client' 'default' como certificado y rompía el HTTPS).
    $defaults[['sketchup_mcp', 'https']] = true
    $defaults[['sketchup_mcp', 'https_cert']] = ARGV[3]
    $defaults[['sketchup_mcp', 'https_key']] = ARGV[4]
  end
end
# Flags v1.6 (al final del ARGV: no colisionan con CERT KEY de TLS ni con
# --limits). Los tests de seguridad los usan para configurar el mock:
#   --legacy-tcp   → tcp_auth=legacy_local (protocolo v1 sin autenticar)
#   --http-client ID → vincula el cliente de identidad del HTTP
#   --ruby-exec    → activa execute_ruby (gate global con activación)
flags = ARGV.select { |a| a.to_s.start_with?('--') }
if flags.include?('--legacy-tcp')
  $defaults[['sketchup_mcp', 'tcp_auth']] = 'legacy_local'
end
if (idx = ARGV.index('--http-client')) && ARGV[idx + 1]
  $defaults[['sketchup_mcp', 'http_client_id']] = ARGV[idx + 1]
end
if flags.include?('--ruby-exec')
  $defaults[['sketchup_mcp', 'ruby_execute_enabled']] = true
end
# v1.9 (motor híbrido §9.2): --native-booleans define las booleanas de
# Group en el mock (camino nativo del plugin); --native-fail nil|raise|
# degenerate simula los modos de fallo del nativo para el corpus de
# regresión del fallback.
if flags.include?('--native-booleans')
  if (idx = ARGV.index('--native-fail')) && ARGV[idx + 1]
    MockGroup.enable_native_booleans!(ARGV[idx + 1])
  else
    MockGroup.enable_native_booleans!
  end
end

require File.join(this_dir, '..', 'plugin', 'sketchup_mcp.rb')

unless SketchupMCP.loaded?
  abort 'ERROR: el plugin no terminó de cargar (bootstrap no ejecutado).'
end

# Modo librería (tests de Ruby puro: ruby tests/test_measurements.rb):
# SKETCHUP_MOCK_NO_SERVER=1 carga todo el mock + el plugin real pero sin
# quedar a la escucha; el proceso termina cuando terminan los tests.
if ENV['SKETCHUP_MOCK_NO_SERVER'] == '1'
  puts "Mock de SketchUp en modo librería (sin servidor)."
  puts "Comandos disponibles: #{SketchupMCP::Commands.names.length}"
else
  # Idempotencia: re-ejecutar el punto de entrada (p. ej. `load` manual desde
  # la consola Ruby) no debe duplicar el arranque ni romper el estado
  # (guard de EXTENSION_LOADER + flag @loaded).
  begin
    saved = $VERBOSE
    $VERBOSE = nil # silenciar warnings de constantes ya definidas
    load File.join(this_dir, '..', 'plugin', 'sketchup_mcp.rb')
    $VERBOSE = saved
  rescue StandardError => e
    abort "ERROR: la re-carga del punto de entrada falló: #{e.class}: #{e.message}"
  end
  abort 'ERROR: el estado de carga se perdió tras re-cargar.' unless SketchupMCP.loaded?

  server = SketchupMCP.server
  unless server && server.running && server.port == $mock_port
    abort "ERROR: el servidor del plugin no está activo en el puerto #{$mock_port}."
  end
  puts "Mock de SketchUp escuchando en 127.0.0.1:#{server.port}"
  puts "Comandos disponibles: #{SketchupMCP::Commands.names.length}"
  puts "PID: #{Process.pid}"
  STDOUT.flush

  stop = false
  Signal.trap('INT') { stop = true }
  Signal.trap('TERM') { stop = true }
  until stop
    sleep 0.2
  end
  server.stop
  puts 'Servidor mock detenido.'
end
