# security.rb — Fundamentos de seguridad de v1.6.0 (Security Foundation).
#
# Cuatro responsabilidades (ver ROADMAP §6 y AGENTS.md §7):
#
#   Security::Store      Credenciales por cliente: clients.json en el
#                        directorio de datos del usuario, escritura
#                        atómica, permisos restrictivos y FALLO CERRADO
#                        si el archivo está corrupto.
#   Security::Sessions   Protocolo autenticado v2: desafío-respuesta
#                        HMAC-SHA256 con nonces frescos, clave de sesión
#                        derivada, secuencia monotónica anti-repetición y
#                        caducidad. Comparación en tiempo constante.
#   Security::Authz      Tabla de permisos de cada comando y perfiles
#                        predefinidos; authorize! se invoca en Ruby ANTES
#                        de despachar (dispatch y cada paso de un batch).
#   Security::Audit      Registro de auditoría persistente: JSONL con
#                        cadena de hashes, rotación por tamaño, sin
#                        secretos nunca, exportable con filtros.
#   Security::FilePolicy Raíces permitidas de lectura/exportación,
#                        canonicalización, traversal y symlinks,
#                        política de sobrescritura separada.
#
# Primitivas: openssl de la stdlib Ruby (la misma que usa el TLS de v1.5).
# No se inventa criptografía propia. Si openssl no está disponible, TODO
# falla cerrado (no se autentica a nadie y no se despacha ningún comando).
#
# This software is released under the MIT License.

require 'openssl'
require 'securerandom'
require 'fileutils'
require 'time'

module SketchupMCP
  # Error de seguridad: denegación de autenticación/autorización o política
  # de archivos violada. dispatch la traduce a respuestas {ok:false,...}.
  class SecurityError < StandardError; end

  module Security
    PLUGIN_DIR = File.dirname(__FILE__).freeze

    # ----------------------------------------------------------------
    # Permisos y perfiles (AGENTS.md §7.3-7.4)
    # ----------------------------------------------------------------

    PERMISSIONS = %w[
      model.read entity.read geometry.create geometry.modify geometry.delete
      geometry.boolean scene.manage materials.manage measurements.read
      measurements.manage takeoff.calculate files.read files.export
      files.overwrite model.lifecycle ruby.execute security.manage
    ].freeze

    # Perfiles predefinidos: conjuntos de permisos, no roles rígidos. Un
    # cliente puede añadir permisos extra ("permissions" en clients.json)
    # por encima de su perfil.
    PROFILES = {
      'observador' => %w[model.read entity.read measurements.read],
      'modelador' => %w[
        model.read entity.read measurements.read measurements.manage
        geometry.create geometry.modify geometry.boolean scene.manage
        materials.manage files.read files.export
      ],
      'editor' => %w[
        model.read entity.read measurements.read measurements.manage
        geometry.create geometry.modify geometry.delete geometry.boolean
        scene.manage materials.manage files.read files.export
        files.overwrite model.lifecycle
      ],
      'admin' => %w[
        model.read entity.read measurements.read measurements.manage
        geometry.create geometry.modify geometry.delete geometry.boolean
        scene.manage materials.manage files.read files.export
        files.overwrite model.lifecycle ruby.execute security.manage
      ]
    }.freeze

    module_function

    # Directorio de seguridad del usuario. Orden: variable de entorno
    # (tests/herramientas), soporte de SketchUp, fallback de usuario.
    def base_dir
      env = ENV['SKETCHUP_MCP_SECURITY_DIR']
      return File.expand_path(env) unless env.to_s.strip.empty?
      if defined?(Sketchup) && Sketchup.respond_to?(:support_path)
        base = Sketchup.support_path.to_s
        unless base.empty?
          dir = File.join(base, 'sketchup_mcp', 'security')
          FileUtils.mkdir_p(dir)
          return dir
        end
      end
      dir = File.join(Dir.home, '.sketchup_mcp', 'security')
      FileUtils.mkdir_p(dir)
      dir
    end

    def audit_dir
      File.join(base_dir, 'audit')
    end

    # Comparación en tiempo constante (openssl gem >= 2.1; fallback manual).
    def secure_compare(a, b)
      return false unless a.is_a?(String) && b.is_a?(String)
      if defined?(OpenSSL.secure_compare)
        OpenSSL.secure_compare(a, b)
      else
        return false unless a.bytesize == b.bytesize
        res = 0
        a.bytes.zip(b.bytes) { |x, y| res |= x ^ y }
        res.zero?
      end
    end

    # Secreto criptográficamente seguro de 256 bits (hex de 64 caracteres).
    def generate_secret
      OpenSSL::Random.random_bytes(32).unpack1('H*')
    end

    def hmac_hex(key_bytes, message)
      OpenSSL::HMAC.hexdigest('SHA256', key_bytes, message)
    end

    def hmac_digest(key_bytes, message)
      OpenSSL::HMAC.digest('SHA256', key_bytes, message)
    end

    def sha256_hex(text)
      OpenSSL::Digest::SHA256.hexdigest(text.to_s)
    end

    def openssl_available?
      begin
        require 'openssl'
        true
      rescue LoadError
        false
      end
    end

    # Preferencia estrictamente booleana (AGENTS.md §7.9): solo true/false
    # exactos; cualquier otra cosa (corrupta, ausente, string) cierra.
    def strict_bool_setting(key, default)
      val = SketchupMCP.load_setting(key, default)
      return false unless val == true || val == false
      val
    end

    # Modo del TCP local: 'required' (v2 autenticado, por defecto) o
    # 'legacy_local' (sin autenticar, opt-in explícito, registrado).
    # Cualquier valor corrupto/desconocido → 'required' (fallo cerrado).
    def tcp_auth_mode
      val = SketchupMCP.load_setting('tcp_auth', 'required').to_s
      val == 'legacy_local' ? 'legacy_local' : 'required'
    end

    # ¿Está permitido ejecutar código Ruby arbitrario? FALLO CERRADO:
    # preferencia estrictamente booleana, por defecto false.
    def ruby_execute_enabled?
      strict_bool_setting('ruby_execute_enabled', false)
    end

    # ----------------------------------------------------------------
    # Store de credenciales (clients.json)
    # ----------------------------------------------------------------

    class Store
      attr_reader :path, :corrupt, :error

      def initialize(path)
        @path = path
        @mutex = Mutex.new
        @clients = []
        @corrupt = false
        @error = nil
        load
      end

      # Carga el almacén. FALLO CERRADO: JSON corrupto → @corrupt=true y
      # NINGÚN cliente es válido hasta restablecer (menú local). El
      # archivo corrupto se conserva (no se sobreescribe) para diagnóstico.
      def load
        @corrupt = false
        @error = nil
        @clients = []
        return unless File.exist?(@path)
        begin
          raw = File.read(@path)
          data = JsonMin.parse(raw)
          raise ArgumentError, 'raíz no es objeto' unless data.is_a?(Hash)
          list = data['clients']
          raise ArgumentError, "'clients' no es array" unless list.is_a?(Array)
          list.each do |c|
            raise ArgumentError, 'cliente inválido' unless c.is_a?(Hash) &&
              c['id'].is_a?(String) && c['secret'].is_a?(String) &&
              !c['id'].empty? && c['secret'].length == 64
            @clients << {
              'id' => c['id'],
              'name' => c['name'].to_s,
              'profile' => PROFILES.key?(c['profile'].to_s) ? c['profile'].to_s : 'observador',
              'permissions' => (c['permissions'] || []).map(&:to_s) & PERMISSIONS,
              'secret' => c['secret'].downcase,
              'created_at' => c['created_at'].to_s,
              'revoked' => c['revoked'] == true,
              'revoked_at' => c['revoked_at'].to_s
            }
          end
        rescue StandardError => e
          @corrupt = true
          @error = "#{e.class}: #{e.message}"
          @clients = []
        end
        nil
      end

      def save!
        @mutex.synchronize do
          data = {
            'version' => 1,
            'updated_at' => Time.now.utc.iso8601,
            'clients' => @clients
          }
          FileUtils.mkdir_p(File.dirname(@path))
          tmp = "#{@path}.tmp-#{Process.pid}"
          File.open(tmp, 'w') { |f| f.write(JsonMin.generate(data)) }
          begin
            File.chmod(0o600, tmp)
          rescue StandardError
            nil # Windows ignora chmod
          end
          File.rename(tmp, @path) # atómico en el mismo sistema de archivos
        end
        nil
      end

      def clients
        @corrupt ? [] : @clients.reject { |c| c['revoked'] }
      end

      def all_clients
        @corrupt ? [] : @clients.dup
      end

      def find(id)
        return nil if @corrupt || id.nil?
        c = @clients.find { |x| x['id'] == id.to_s }
        return nil if c.nil? || c['revoked']
        c
      end

      # Permisos efectivos del cliente: perfil + extras, menos revocación.
      def permissions_of(client)
        return [] if client.nil?
        (PROFILES[client['profile']] || []) | client['permissions']
      end

      def permits?(client, permission)
        return false if client.nil? || permission.nil?
        permissions_of(client).include?(permission.to_s)
      end

      # Crea un cliente y devuelve su secreto (solo se muestra al crear).
      def create!(id, name, profile)
        raise SecurityError, 'El almacén de credenciales está dañado ' \
          '(revísalo en el menú Seguridad y clientes)' if @corrupt
        id = id.to_s.strip
        raise SecurityError, 'El id de cliente no puede estar vacío' if id.empty?
        raise SecurityError, "El id '#{id}' ya existe" if find(id) ||
          @clients.any? { |c| c['id'] == id }
        raise SecurityError, "Perfil desconocido: #{profile} " \
          "(válido: #{PROFILES.keys.join(', ')})" unless PROFILES.key?(profile.to_s)
        secret = SketchupMCP::Security.generate_secret
        @clients << {
          'id' => id, 'name' => name.to_s, 'profile' => profile.to_s,
          'permissions' => [], 'secret' => secret,
          'created_at' => Time.now.utc.iso8601,
          'revoked' => false, 'revoked_at' => ''
        }
        save!
        Audit.record('client.created', client: id, profile: profile.to_s)
        secret
      end

      # Revoca (no borra): mantiene identidad y auditoría.
      def revoke!(id)
        c = @clients.find { |x| x['id'] == id.to_s }
        raise SecurityError, "Cliente desconocido: #{id}" if c.nil?
        raise SecurityError, 'El cliente ya estaba revocado' if c['revoked']
        c['revoked'] = true
        c['revoked_at'] = Time.now.utc.iso8601
        save!
        Sessions.revoke_client!(id.to_s)
        Audit.record('client.revoked', client: id.to_s)
        true
      end

      # Regenera el secreto de un cliente (rotación individual).
      def regenerate!(id)
        c = @clients.find { |x| x['id'] == id.to_s }
        raise SecurityError, "Cliente desconocido: #{id}" if c.nil?
        secret = SketchupMCP::Security.generate_secret
        c['secret'] = secret
        save!
        Sessions.revoke_client!(id.to_s)
        Audit.record('client.regenerated', client: id.to_s)
        secret
      end

      def set_profile!(id, profile)
        raise SecurityError, "Perfil desconocido: #{profile}" unless PROFILES.key?(profile.to_s)
        c = @clients.find { |x| x['id'] == id.to_s }
        raise SecurityError, "Cliente desconocido: #{id}" if c.nil?
        c['profile'] = profile.to_s
        save!
        Audit.record('client.profile', client: id.to_s, profile: profile.to_s)
        true
      end

      # Restablecimiento total (menú local, doble confirmación): borra el
      # almacén corrupto/vigente y crea un cliente 'default' nuevo. Todas
      # las sesiones activas quedan revocadas.
      def reset_with_default!
        @mutex.synchronize do
          if File.exist?(@path)
            backup = "#{@path}.corrupt-#{Time.now.to_i}"
            begin
              File.rename(@path, backup)
            rescue StandardError
              nil
            end
          end
        end
        load
        secret = create!('default', 'Cliente principal (recreado)', 'admin')
        Audit.record('sec.config', change: 'store_reset', note: 'Almacén restablecido localmente')
        secret
      end
    end

    # ----------------------------------------------------------------
    # Sesiones del protocolo autenticado v2
    # ----------------------------------------------------------------

    # Sesión de una conexión TCP: handshake desafío-respuesta + MAC de
    # cada mensaje con secuencia monotónica (anti-repetición).
    class Session
      attr_reader :id, :client_id, :state
      attr_accessor :last_seen

      SESSION_IDLE_TIMEOUT = 900   # 15 min sin actividad
      SESSION_ABSOLUTE_TIMEOUT = 43_200 # 12 h de vida máxima
      MAX_SEQ_SKEW = 1_000_000

      def initialize(client_id, server_nonce)
        @id = SecureRandom.hex(16)
        @client_id = client_id
        @server_nonce = server_nonce
        @state = :challenged
        @last_seen = Time.now.to_f
        @created_at = Time.now.to_f
        @key = nil
        @last_seq = 0
      end

      def challenge_payload
        { auth_challenge: { session_id: @id, nonce: @server_nonce,
                            version: 2, expires_in: 60 } }
      end

      # Verifica la respuesta HMAC del cliente: mac == HMAC(secret,
      # nonce_servidor + nonce_cliente) en tiempo constante.
      def verify!(secret_hex, client_nonce, mac)
        return false if client_nonce.to_s.empty? || client_nonce.to_s == @server_nonce
        secret_bytes = [secret_hex].pack('H*')
        expected = SketchupMCP::Security.hmac_hex(
          secret_bytes, @server_nonce + client_nonce.to_s
        )
        SketchupMCP::Security.secure_compare(expected, mac.to_s)
      end

      # Deriva la clave de sesión y autentica la sesión.
      def establish!(secret_hex, client_nonce)
        secret_bytes = [secret_hex].pack('H*')
        @key = SketchupMCP::Security.hmac_digest(
          secret_bytes, @server_nonce + client_nonce.to_s + 'skmcp-session-v2'
        )
        @state = :authed
        @last_seen = Time.now.to_f
        true
      end

      def authed?
        @state == :authed
      end

      def expired?
        now = Time.now.to_f
        # Timeout de inactividad aplica a AMBOS estados (handshake pendiente
        # o sesión establecida); una sesión recién creada NUNCA está
        # caducada (bug corregido: antes un :challenged se podaba al instante
        # de la siguiente creación y perdíamos sesiones establecidas del
        # registro, rompiendo revocación y conteo).
        (now - @last_seen) > SESSION_IDLE_TIMEOUT ||
          (now - @created_at) > SESSION_ABSOLUTE_TIMEOUT
      end

      # MAC de un mensaje de comando: cubre seq, id, comando y los args
      # crudos (el cliente los envía como cadena JSON pre-serializada).
      def command_mac(seq, request_id, command, args_json)
        SketchupMCP::Security.hmac_hex(
          @key, "cmd|#{seq.to_i}|#{request_id}|#{command}|#{args_json}"
        )
      end

      def cancel_mac(seq, request_id)
        SketchupMCP::Security.hmac_hex(@key, "cancel|#{seq.to_i}|#{request_id}")
      end

      # Secuencia monotónica estricta: impide repetición. Cada mensaje debe
      # traer un seq MAYOR que el último visto (dentro de un margen).
      def accept_seq!(seq)
        n = seq.to_i
        return false unless n.is_a?(Integer) && n > @last_seq &&
                            n <= @last_seq + MAX_SEQ_SKEW
        @last_seq = n
        true
      end

      def touch
        @last_seen = Time.now.to_f
      end
    end

    # Registro de sesiones: límite de sesiones concurrentes y limpieza de
    # caducadas. Operado desde los hilos lectores del TCP.
    module Sessions
      MAX_SESSIONS = 16
      MAX_AUTH_FAILURES_PER_CONN = 3

      @sessions = {}
      @failures = Hash.new(0)
      @mutex = Mutex.new

      class << self
        def create(client_id)
          @mutex.synchronize do
            prune_locked
            if @sessions.length >= MAX_SESSIONS
              raise SecurityError, 'Demasiadas sesiones concurrentes; ' \
                'espera a que caduquen o reinicia SketchUp'
            end
            s = Session.new(client_id, SecureRandom.hex(16))
            @sessions[s.id] = s
            s
          end
        end

        def find(id)
          @mutex.synchronize { @sessions[id.to_s] }
        end

        def drop(id)
          @mutex.synchronize { @sessions.delete(id.to_s) }
          nil
        end

        def revoke_client!(client_id)
          @mutex.synchronize do
            @sessions.delete_if { |_k, s| s.client_id == client_id.to_s }
          end
          nil
        end

        def count
          @mutex.synchronize { prune_locked; @sessions.length }
        end

        # Contador de fallos de autenticación por conexión (limita fuerza
        # bruta de MACs dentro de una misma conexión).
        def auth_failed!(conn_key)
          @mutex.synchronize do
            @failures[conn_key] += 1
          end
        end

        def failures(conn_key)
          @mutex.synchronize { @failures[conn_key] }
        end

        def clear_failures(conn_key)
          @mutex.synchronize { @failures.delete(conn_key) }
        end

        private

        def prune_locked
          @sessions.delete_if { |_k, s| s.expired? }
        end
      end
    end

    # ----------------------------------------------------------------
    # Autorización central (AGENTS.md §7.3)
    # ----------------------------------------------------------------

    module Authz
      module_function

      # Tabla de permisos por comando: metadata central, un solo punto de
      # auditoría. nil = sin permiso (metadatos de conexión/salud).
      # Riesgos: :low (reversible/lectura), :medium (modifica),
      # :high (destructivo/externo/irreversible).
      PERMISSION_TABLE = {
        # Salud / metadatos — disponible para todo cliente autenticado
        'ping' => nil,
        'get_server_status' => nil,
        'batch' => nil, # contenedor: cada paso se autoriza dentro

        # Lectura del modelo
        'get_context' => ['model.read', :low],
        'get_units' => ['model.read', :low],
        'get_model_stats' => ['model.read', :low],
        'get_versions' => ['model.read', :low],
        'list_models' => ['model.read', :low],
        'list_scenes' => ['model.read', :low],
        'list_styles' => ['model.read', :low],
        'list_component_definitions' => ['model.read', :low],
        'list_materials' => ['model.read', :low],
        'list_layers' => ['model.read', :low],
        'list_component_library' => ['model.read', :low],
        'get_shadow_info' => ['model.read', :low],
        'get_rendering_options' => ['model.read', :low],
        'get_view_screenshot' => ['model.read', :low],
        'get_camera' => ['model.read', :low],

        # Panel de estado (v1.5): ventana de diagnóstico en el equipo con
        # SketchUp; abrirla/cerrarla es metadato de conexión, no modelado.
        'show_status_panel' => nil,

        # Lectura de entidades
        'list_entities' => ['entity.read', :low],
        'get_entity_info' => ['entity.read', :low],
        'get_selection' => ['entity.read', :low],

        # Mediciones (v1.7): lectura trazable con unidades y validación
        'measure_entity' => ['measurements.read', :low],
        'measure_selection' => ['measurements.read', :low],
        'measure_geometry' => ['measurements.read', :low],
        'get_model_measurements' => ['measurements.read', :low],
        'validate_measurements' => ['measurements.read', :low],
        'get_entity_metadata' => ['measurements.read', :low],
        'find_unclassified_entities' => ['measurements.read', :low],

        # Clasificación y metadatos (modifican el modelo)
        'classify_entity' => ['measurements.manage', :medium],
        'set_entity_metadata' => ['measurements.manage', :medium],

        # Creación de geometría
        'draw_edge' => ['geometry.create', :medium],
        'draw_face' => ['geometry.create', :medium],
        'draw_rectangle' => ['geometry.create', :medium],
        'draw_circle' => ['geometry.create', :medium],
        'draw_arc' => ['geometry.create', :medium],
        'draw_polygon' => ['geometry.create', :medium],
        'draw_text' => ['geometry.create', :medium],
        'add_box' => ['geometry.create', :medium],
        'add_cylinder' => ['geometry.create', :medium],
        'add_sphere' => ['geometry.create', :medium],
        'add_cone' => ['geometry.create', :medium],
        'add_group' => ['geometry.create', :medium],
        'add_component' => ['geometry.create', :medium],
        'create_component_definition' => ['geometry.create', :medium],
        'add_dimension' => ['geometry.create', :medium],
        'add_section_plane' => ['geometry.create', :medium],

        # Modificación / organización
        'push_pull' => ['geometry.modify', :medium],
        'extrude_face' => ['geometry.modify', :medium],
        'move_entity' => ['geometry.modify', :medium],
        'rotate_entity' => ['geometry.modify', :medium],
        'scale_entity' => ['geometry.modify', :medium],
        'mirror_entity' => ['geometry.modify', :medium],
        'offset_face' => ['geometry.modify', :medium],
        'follow_me' => ['geometry.modify', :medium],
        'set_entity_name' => ['geometry.modify', :medium],
        'set_entity_layer' => ['geometry.modify', :medium],
        'set_entity_visibility' => ['geometry.modify', :medium],
        'set_camera' => ['scene.manage', :low],
        'zoom_extents' => ['scene.manage', :low],
        'set_style' => ['scene.manage', :low],
        'set_shadows' => ['scene.manage', :low],
        'set_rendering_options' => ['scene.manage', :low],
        'array_copy' => ['geometry.modify', :medium],
        'array_copy_radial' => ['geometry.modify', :medium],
        'select_entities' => ['geometry.modify', :low],
        'clear_selection' => ['geometry.modify', :low],
        'select_by_type' => ['geometry.modify', :low],
        'select_by_layer' => ['geometry.modify', :low],
        'select_by_bounds' => ['geometry.modify', :low],
        'undo' => ['geometry.modify', :medium],
        'redo' => ['geometry.modify', :medium],

        # Eliminación (destructiva)
        'delete_entity' => ['geometry.delete', :high],
        'erase_entities' => ['geometry.delete', :high],

        # Booleanas (destructivas para operandos; validadas en v1.5.1;
        # motor híbrido nativo/CSG con invariantes comunes desde v1.9)
        'boolean_union' => ['geometry.boolean', :high],
        'boolean_subtract' => ['geometry.boolean', :high],
        'boolean_intersect' => ['geometry.boolean', :high],

        # Herramientas arquitectónicas (v1.9.0): sólidos clasificados con
        # metadatos v1.7 (grupos con nombre, unidades ya convertidas).
        'create_wall' => ['geometry.create', :medium],
        'create_floor' => ['geometry.create', :medium],
        'create_slab' => ['geometry.create', :medium],
        'create_roof' => ['geometry.create', :medium],
        'create_beam' => ['geometry.create', :medium],
        'create_column' => ['geometry.create', :medium],
        'create_staircase' => ['geometry.create', :medium],
        'create_room' => ['geometry.create', :medium],
        'create_grid' => ['geometry.create', :medium],
        'create_building_level' => ['geometry.create', :medium],
        'create_array_pattern' => ['geometry.create', :medium],
        # una abertura consume el muro (resta booleana validada)
        'create_opening' => ['geometry.boolean', :high],

        # Auditoría y calidad (v1.9.0): solo lectura, todos los perfiles
        'validate_model' => ['entity.read', :low],
        'validate_solids' => ['entity.read', :low],
        'find_open_edges' => ['entity.read', :low],
        'find_duplicate_geometry' => ['entity.read', :low],
        'find_unused_components' => ['entity.read', :low],
        'find_unassigned_materials' => ['entity.read', :low],
        'inspect_model_structure' => ['entity.read', :low],
        'analyze_model_complexity' => ['entity.read', :low],
        'preview_operation' => ['entity.read', :low],

        # Reparación (v1.9.0): modifica el modelo tras autorización
        # explícita (authorize=true); incluye borrados.
        'repair_model' => ['geometry.delete', :high],

        # Organización de escena
        'add_layer' => ['scene.manage', :medium],
        'set_active_layer' => ['scene.manage', :medium],
        'set_layer_visibility' => ['scene.manage', :medium],
        'delete_layer' => ['scene.manage', :high],
        'add_scene' => ['scene.manage', :medium],
        'update_scene' => ['scene.manage', :medium],

        # Materiales
        'create_material' => ['materials.manage', :medium],
        'set_material' => ['materials.manage', :medium],

        # Ciclo de vida de documentos (destructivo)
        'new_model' => ['model.lifecycle', :high],
        'open_model' => ['model.lifecycle', :high],
        'save_model' => ['model.lifecycle', :high],
        'activate_model' => ['model.lifecycle', :high],
        'close_model' => ['model.lifecycle', :high],

        # Archivos (rutas sujetas además a FilePolicy)
        'save_model_as' => ['files.export', :high],
        'export_model' => ['files.export', :high],
        'save_component' => ['files.export', :high],
        'import_file' => ['files.read', :high],
        'load_component' => ['files.read', :high],

        # Ejecución arbitraria (además requiere activación local global)
        'execute_ruby' => ['ruby.execute', :high],

        # Seguridad (solo admin)
        'get_audit_log' => ['security.manage', :low],
        'export_audit_log' => ['security.manage', :low],
        'write_report_file' => ['files.export', :medium],

        # Estado del motor booleano (v1.9.0): metadato de diagnóstico,
        # disponible para todo cliente autenticado (como get_server_status)
        'get_boolean_engine_status' => nil
      }.freeze

      # Devuelve [permiso, riesgo] o nil si el comando no está en la tabla.
      def permission_for(command)
        entry = PERMISSION_TABLE[command.to_s]
        entry.nil? || entry[0].nil? ? nil : entry
      end

      def risk_for(command)
        entry = PERMISSION_TABLE[command.to_s]
        entry && entry[1] ? entry[1] : :low
      end

      # Autorización ANTES de despachar (dispatch y cada paso de batch).
      # La tabla distingue: clave AUSENTE = comando desconocido (fail
      # closed); entrada nil = sin permiso requerido (ping, batch,
      # get_server_status — siguen necesitando sesión autenticada).
      def authorized?(command, client)
        key = command.to_s
        return [false, 'unknown_command'] unless PERMISSION_TABLE.key?(key)
        perm = PERMISSION_TABLE[key] && PERMISSION_TABLE[key][0]
        return [true, nil] if perm.nil?
        return [false, 'no_client'] if client.nil?
        return [false, perm] unless Store0.permits?(client, perm)
        [true, nil]
      end

      # Autoriza o lanza SecurityError con mensaje accionable.
      def authorize!(command, client)
        ok, reason = authorized?(command, client)
        return true if ok
        if reason == 'unknown_command'
          raise SecurityError, "Comando desconocido: #{command}"
        elsif reason == 'no_client'
          raise SecurityError, "El transporte no tiene cliente vinculado; " \
            'vincula un cliente en Extensiones → SketchUp MCP → ' \
            'Seguridad y clientes'
        else
          profile = client ? client['profile'] : '?'
          cid = client ? client['id'] : '?'
          raise SecurityError, "Permiso '#{reason}' requerido para " \
            "'#{command}' (cliente '#{cid}', perfil '#{profile}'). Pide al " \
            'usuario que amplíe el perfil del cliente o usa otro con permisos ' \
            'suficientes (menú Seguridad y clientes).'
        end
      end
    end

    # Alias para acceder al store activo desde Authz sin acoplamiento
    # circular en la definición (se asigna en bootstrap).
    module Store0
      class << self
        attr_accessor :store

        def permits?(client, permission)
          s = @store
          return false if s.nil?
          s.permits?(client, permission)
        end
      end
    end

    # ----------------------------------------------------------------
    # Registro de auditoría (AGENTS.md §7.8)
    # ----------------------------------------------------------------

    # JSONL persistente con cadena de hashes (tamper-evidence, no
    # inviolabilidad frente al administrador del sistema), rotación por
    # tamaño y JAMÁS secretos. Cada línea:
    #   {"v":1,"ts":...,"event":...,"data":{...},"prev":hash_anterior,
    #    "hash":sha256(JsonMin(línea_sín_hash))}
    module Audit
      MAX_FILE_BYTES = 512 * 1024
      MAX_ROTATIONS = 3 # audit.jsonl.1 .2 .3
      SCHEMA_VERSION = 1

      @mutex = Mutex.new
      @prev_hash = 'GENESIS'
      @ok = false

      class << self
        attr_reader :ok

        # Abre (o continúa) el registro: recupera el último hash de la
        # cadena desde el archivo más reciente. Si el directorio no es
        # escribible, la auditoría queda desactivada PERO el resto sigue
        # funcionando (la auditoría no bloquea el plugin; el estado se
        # expone en get_audit_log).
        def open!
          @mutex.synchronize do
            @ok = false
            begin
              FileUtils.mkdir_p(Security.audit_dir)
              %w[audit.jsonl audit.jsonl.1 audit.jsonl.2 audit.jsonl.3].each do |f|
                path = File.join(Security.audit_dir, f)
                next unless File.exist?(path)
                File.readlines(path, chomp: true).reverse_each do |line|
                  line = line.to_s.strip
                  next if line.empty?
                  begin
                    obj = JsonMin.parse(line)
                    if obj.is_a?(Hash) && obj['hash'].is_a?(String)
                      @prev_hash = obj['hash']
                    end
                  rescue StandardError
                    nil
                  end
                  break # solo la última línea con hash
                end
                break unless @prev_hash == 'GENESIS'
              end
              @ok = true
            rescue StandardError
              @ok = false
            end
          end
          nil
        end

        # Registra un evento. NUNCA incluir secretos/tokens/código completo.
        def record(event, data = {})
          entry = {
            'v' => SCHEMA_VERSION,
            'ts' => Time.now.utc.iso8601,
            'event' => event.to_s,
            'data' => scrub(data)
          }
          @mutex.synchronize do
            if @ok
              append_locked(entry)
            end
          end
          # El panel de estado recibe una versión corta y legible.
          SketchupMCP.event_log.push(:security, "#{event}: #{summarize(entry)}")
          nil
        rescue StandardError
          nil # la auditoría jamás rompe una operación
        end

        # Elimina campos prohibidos por tamaño o contenido sensible.
        def scrub(data)
          clean = {}
          data.each do |k, v|
            key = k.to_s
            next if %w[secret token mac key password code].include?(key)
            clean[key] = v.is_a?(String) && v.length > 300 ? v[0, 300] + '…' : v
          end
          clean
        end

        def summarize(entry)
          entry['data'].map { |k, v| "#{k}=#{v}" }.join(' ')[0, 180]
        end

        def append_locked(entry)
          path = File.join(Security.audit_dir, 'audit.jsonl')
          rotate! if File.exist?(path) && File.size(path) >= MAX_FILE_BYTES
          line_base = entry.merge('prev' => @prev_hash)
          digest = Security.sha256_hex(JsonMin.generate(line_base))
          line = line_base.merge('hash' => digest)
          File.open(path, 'a') do |f|
            f.write(JsonMin.generate(line))
            f.write("\n")
          end
          @prev_hash = digest
        rescue StandardError
          @ok = false
        end

        def rotate!
          dir = Security.audit_dir
          (MAX_ROTATIONS - 1).downto(1) do |i|
            src = File.join(dir, "audit.jsonl.#{i}")
            next unless File.exist?(src)
            if i == MAX_ROTATIONS
              File.delete(src)
            else
              File.rename(src, File.join(dir, "audit.jsonl.#{i + 1}"))
            end
          end
          cur = File.join(dir, 'audit.jsonl')
          File.rename(cur, File.join(dir, 'audit.jsonl.1')) if File.exist?(cur)
        end

        # Archivos del más nuevo al más viejo.
        def files_newest_first
          %w[audit.jsonl audit.jsonl.1 audit.jsonl.2 audit.jsonl.3]
            .map { |f| File.join(Security.audit_dir, f) }
            .select { |p| File.exist?(p) }
        end

        # Lee y VERIFICA la cadena completa (de la más vieja a la más
        # nueva). Devuelve [entries, chain_valid, first_bad_index].
        def read_verified(limit: nil, event: nil, since: nil)
          entries = []
          chain_valid = true
          first_bad = nil
          expected_prev = 'GENESIS'
          files_newest_first.reverse_each do |path|
            File.foreach(path) do |raw|
              line = raw.to_s.strip
              next if line.empty?
              begin
                obj = JsonMin.parse(line)
              rescue StandardError
                chain_valid = false
                first_bad ||= entries.length
                next
              end
              unless obj.is_a?(Hash) && obj['hash'].is_a?(String)
                chain_valid = false
                first_bad ||= entries.length
                next
              end
              base = obj.reject { |k, _v| k == 'hash' }
              digest = Security.sha256_hex(JsonMin.generate(base))
              if digest != obj['hash'] || (expected_prev != 'GENESIS' &&
                                            obj['prev'] != expected_prev)
                chain_valid = false
                first_bad ||= entries.length
              end
              expected_prev = obj['hash']
              entries << obj
            end
          end
          filtered = filter(entries, limit: limit, event: event, since: since)
          [filtered, chain_valid, first_bad]
        end

        def filter(entries, limit: nil, event: nil, since: nil)
          out = entries
          out = out.select { |e| e['event'] == event.to_s } if event
          out = out.select { |e| e['ts'].to_s >= since.to_s } if since && !since.to_s.empty?
          out = out.last(limit.to_i) if limit && limit.to_i > 0
          out
        end

        # Exporta a un path ya validado por FilePolicy (cronológico).
        def export!(path)
          entries, chain_valid, = read_verified
          File.open(path, 'w') do |f|
            f.write(JsonMin.generate(
              'v' => SCHEMA_VERSION, 'exported_at' => Time.now.utc.iso8601,
              'chain_valid' => chain_valid, 'events' => entries
            ))
          end
          { exported: true, path: path, events: entries.length,
            chain_valid: chain_valid }
        end
      end
    end

    # ----------------------------------------------------------------
    # Política de archivos (AGENTS.md §7.7)
    # ----------------------------------------------------------------

    module FilePolicy
      MAX_PATH_BYTES = 4096

      class << self
        # Raíces de lectura por defecto: home, tmp y biblioteca de
        # componentes de SketchUp.
        def default_read_roots
          roots = [Dir.home, Dir.tmpdir]
          begin
            comp = Sketchup.find_support_file('Components')
            roots << comp if comp.is_a?(String) && !comp.empty?
          rescue StandardError
            nil
          end
          begin
            path = Sketchup.active_model.path.to_s
            roots << File.dirname(path) unless path.empty?
          rescue StandardError
            nil
          end
          roots.uniq
        end

        # Raíces de exportación (escritura) por defecto: home, tmp,
        # componentes y carpeta del modelo activo.
        def default_export_roots
          default_read_roots
        end

        # Preferencia con lista de raíces: cadena separada por ';' con
        # rutas absolutas; vacía → valores por defecto.
        def roots_setting(key, defaults)
          raw = SketchupMCP.load_setting(key, '').to_s
          list = raw.split(';').map { |p| p.strip }.reject(&:empty?)
          list = defaults if list.empty?
          list.map { |p| File.expand_path(p) }.uniq
        end

        def read_roots
          roots_setting('file_roots_read', default_read_roots)
        end

        def export_roots
          roots_setting('file_roots_export', default_export_roots)
        end

        # Canonicaliza y resuelve symlinks: realpath del antecesor
        # existente más cercano + resto. El resultado debe quedar DENTRO
        # de una raíz (realpath de la raíz) — traverse y symlinks que
        # escapan quedan rechazados.
        def resolve_within_roots?(path, roots)
          return false if path.nil? || path.to_s.empty? ||
                          path.to_s.bytesize > MAX_PATH_BYTES
          begin
            expanded = File.expand_path(path.to_s)
            # realpath del archivo si existe; si no, de su directorio.
            target = File.exist?(expanded) ? File.realpath(expanded) : nil
            if target.nil?
              dir = File.dirname(expanded)
              raise StandardError, 'dir inexistente' unless File.exist?(dir)
              target = File.join(File.realpath(dir), File.basename(expanded))
            end
          rescue StandardError
            return false
          end
          roots.any? do |root|
            begin
              root_real = File.exist?(root) ? File.realpath(root) : File.expand_path(root)
            rescue StandardError
              root_real = File.expand_path(root)
            end
            target == root_real ||
              target.start_with?(root_real + File::SEPARATOR)
          end
        end

        def check_read!(path)
          return File.expand_path(path.to_s) if resolve_within_roots?(path, read_roots)
          Audit.record('file.denied', policy: 'read', path: path.to_s[0, 200],
                                       reason: 'fuera de raíces permitidas')
          raise SecurityError, "Ruta de lectura fuera de las raíces " \
            "permitidas: #{path}. Configura 'file_roots_read' en el menú de " \
            'seguridad (separado por ;) o usa una ruta dentro de: ' \
            "#{read_roots.join(' ; ')}"
        end

        # Escritura/exportación: raíces de export + política de
        # sobrescritura EXPLÍCITA (permission files.overwrite del cliente
        # + argumento overwrite=true).
        def check_write!(path, overwrite: false, client: nil)
          canonical = File.expand_path(path.to_s)
          unless resolve_within_roots?(canonical, export_roots)
            Audit.record('file.denied', policy: 'export', path: path.to_s[0, 200],
                                        reason: 'fuera de raíces permitidas')
            raise SecurityError, "Ruta de exportación fuera de las raíces " \
              "permitidas: #{path}. Configura 'file_roots_export' o usa una " \
              "ruta dentro de: #{export_roots.join(' ; ')}"
          end
          if File.exist?(canonical)
            unless overwrite == true
              Audit.record('file.denied', policy: 'overwrite', path: canonical[0, 200],
                                           reason: 'existe y no se autorizó overwrite')
              raise SecurityError, "El archivo ya existe: #{canonical}. " \
                "Repite con \"overwrite\": true para autorizar la sobrescritura."
            end
            unless Store0.permits?(client, 'files.overwrite')
              Audit.record('file.denied', policy: 'overwrite', path: canonical[0, 200],
                                           reason: 'sin permiso files.overwrite')
              raise SecurityError, 'Sobrescribir archivos requiere el permiso ' \
                "'files.overwrite' (perfil 'editor' o superior; el cliente actual " \
                'no lo tiene).'
            end
          end
          canonical
        end
      end
    end

    # ----------------------------------------------------------------
    # Bootstrap del subsistema de seguridad
    # ----------------------------------------------------------------

    @store = nil
    @booted = false

    class << self
      attr_reader :store

      # Arranque: carga (o inicializa) el almacén de credenciales y abre
      # el registro de auditoría. Se llama DESDE el hilo principal al
      # cargar el plugin, antes de arrancar servidores.
      def bootstrap!
        return @store if @booted
        @booted = true
        path = File.join(base_dir, 'clients.json')
        @store = Store.new(path)
        Audit.open!
        if @store.corrupt
          SketchupMCP.event_log.push(:error,
            "SEGURIDAD: almacén de credenciales dañado (#{@store.error}). " \
            'Autenticación denegada hasta restablecer (menú Seguridad y clientes).')
          Audit.record('sec.error', detail: 'clients.json corrupto al arrancar')
        elsif @store.clients.empty?
          # Primera ejecución: cliente por defecto con perfil admin. El
          # secreto se guarda en clients.json (0600) y se revela bajo
          # petición local desde el menú.
          secret = @store.create!('default', 'Cliente principal', 'admin')
          SketchupMCP.event_log.push(:security,
            'SEGURIDAD: creado el cliente «default» (perfil admin). Revisa el ' \
            'menú Seguridad y clientes para ver su secreto y configurar tus ' \
            'clientes MCP (v1.6 exige autenticación; ver docs/MIGRACION_V160.md).')
        end
        Store0.store = @store
        @store
      end

      def booted?
        @booted
      end

      # ¿Puede el sistema autenticar en absoluto? (openssl + store sano)
      def auth_capable?
        openssl_available? && !@store.nil? && !@store.corrupt
      end

      # Cliente resuelto para el transporte HTTP (LAN): identidad que
      # determina permisos; el token Bearer sigue siendo la credencial
      # de transporte. Sin vínculo → nil → solo /health responde.
      def http_client
        id = SketchupMCP.load_setting('http_client_id', '').to_s
        return nil if id.empty?
        @store&.find(id)
      end

      def http_client_id
        SketchupMCP.load_setting('http_client_id', '').to_s
      end
    end
  end
end
