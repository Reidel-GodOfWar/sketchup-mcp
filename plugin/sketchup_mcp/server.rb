# server.rb — Servidor TCP local del plugin SketchUp MCP.
#
# La API Ruby de SketchUp NO es thread-safe: toda operación sobre el modelo
# debe ejecutarse en el hilo principal. Por eso la arquitectura es:
#
#   [Hilo lector]  TCPServer.accept -> lee líneas JSON -> encola Request
#   [Hilo main]    UI.start_timer (poller) -> desencola -> ejecuta comando
#                  -> escribe respuesta JSON en el socket
#
# El servidor escucha SOLO en 127.0.0.1 (localhost) por seguridad. Para
# acceso remoto (LAN) existe desde v1.4 el servidor HTTP con token
# (http_server.rb), que comparte esta misma cola de comandos.
#
# v1.4: los Request llevan un "sink" (destino de respuestas). El sink TCP es
# el propio socket (líneas JSON); el HTTP es un adaptador que encola chunks.
# Durante un comando, el handler puede emitir NOTIFICACIONES DE PROGRESO
# (líneas {"progress": {...}} sin id) a través de Server.emit_progress.
#
# v1.5: CANCELACIÓN COOPERATIVA. El cliente puede enviar en cualquier momento
# una línea {"cancel": <id>} (TCP) o un POST /cancel {"id": <id>} (HTTP) para
# pedir la cancelación del comando con ese id. Los comandos largos (batch,
# motor booleano) llaman a Server.check_cancel! en sus bucles y lanzan
# CancelledError; dispatch la captura, revierte la operación con
# abort_operation y responde {ok: false, cancelled: true}.
#
# v1.5: EVENTOS. dispatch y los ciclos de vida registran eventos en
# SketchupMCP.event_log (ring buffer) que consume el panel de estado.
#
# v1.6: PROTOCOLO AUTENTICADO (Security Foundation). El TCP local ya no
# acepta comandos anónimos: cada conexión debe completar un handshake
# desafío-respuesta HMAC-SHA256 (security.rb) y cada mensaje viaja con
# secuencia monotónica + MAC de sesión. Existe un modo legado OPT-IN,
# temporal, registrado y desactivado por defecto, para migrar clientes
# antiguos (menú Seguridad y clientes → Modo legado TCP).
#
# This software is released under the MIT License.

require 'socket'
require 'thread'

module SketchupMCP
  # Error interno: el cliente pidió cancelar la operación en curso.
  # NO rescates este error sin relanzarlo: es la señal de aborto limpio.
  class CancelledError < StandardError; end

  # Ring buffer de eventos para el panel de estado (v1.5). Escrituras desde
  # cualquier hilo (lectores TCP/HTTP), lecturas desde el refresco del panel.
  class EventLog
    MAX_ENTRIES = 200

    def initialize
      @items = []
      @mutex = Mutex.new
    end

    def push(kind, message)
      @mutex.synchronize do
        @items << { time: Time.now.to_f, kind: kind.to_s, message: message.to_s }
        @items.shift while @items.length > MAX_ENTRIES
      end
      nil
    end

    def items
      @mutex.synchronize { @items.dup }
    end

    def clear
      @mutex.synchronize { @items.clear }
      nil
    end
  end

  @event_log = EventLog.new

  class << self
    # Registro de eventos compartido (lo lee el panel de estado).
    def event_log
      @event_log
    end
  end

  class Request
    attr_reader :socket, :sink, :id, :command, :args, :wants_progress,
                :client, :auth_bypass, :session

    # client: identidad (hash del store) que autoriza el comando; nil con
    # auth_bypass=true (modo legado, solo si el usuario lo activó).
    def initialize(socket, id, command, args, sink: nil, wants_progress: false,
                   client: nil, auth_bypass: false, session: nil)
      @socket = socket
      @sink = sink || socket # cualquier objeto que responda a puts(línea)
      @id = id
      @command = command
      @args = args || {}
      @wants_progress = wants_progress
      @client = client
      @auth_bypass = auth_bypass
      @session = session
    end
  end

  class Server
    attr_reader :port, :running

    # Cola compartida de peticiones: la llenan los hilos lectores (TCP y
    # HTTP) y la vacía el poller del hilo principal.
    @queue = Queue.new
    @current_request = nil
    @cancel_requested = {}
    @cancel_mutex = Mutex.new

    class << self
      attr_reader :queue

      # Request en ejecución (solo el hilo principal lo toca). Lo usa el
      # comando batch para emitir progreso hacia el sink del cliente.
      attr_accessor :current_request

      # ----------------------------------------------------------------
      # Cancelación cooperativa (v1.5)
      # ----------------------------------------------------------------

      # El cliente pide cancelar el comando con este id (TCP: línea
      # {"cancel": id}; HTTP: POST /cancel). Fire-and-forget: no hay
      # respuesta propia, la produce dispatch al abortar el comando.
      def request_cancel(id)
        return false if id.nil?
        @cancel_mutex.synchronize { @cancel_requested[id] = true }
        req = @current_request
        SketchupMCP.event_log.push(:cancel, "Cancelación solicitada (id #{id}" +
          (req && req.id == id ? ", en curso: #{req.command}" : '') + ')')
        true
      end

      # ¿Hay petición de cancelación pendiente para este id?
      def cancel_requested?(id)
        return false if id.nil?
        @cancel_mutex.synchronize { @cancel_requested.key?(id) }
      end

      # Consume/limpia la petición de cancelación (al terminar el comando).
      def clear_cancel(id)
        @cancel_mutex.synchronize { @cancel_requested.delete(id) }
        nil
      end

      # Lanza CancelledError si el cliente pidió cancelar el comando EN
      # CURSO. La llaman los comandos largos (batch, motor booleano) en sus
      # bucles; dispatch convierte la excepción en un aborto limpio con
      # abort_operation.
      def check_cancel!
        req = @current_request
        raise CancelledError, 'cancelado por el cliente' if req && cancel_requested?(req.id)
        nil
      end

      # Emite una notificación de progreso al cliente del comando en curso.
      # Devuelve true si se envió; nil si el comando no pidió progreso.
      def emit_progress(info)
        req = @current_request
        return nil unless req && req.wants_progress && req.sink
        req.sink.puts(JsonMin.generate({ progress: info }))
        true
      rescue StandardError
        nil
      end
    end

    def initialize(port = DEFAULT_PORT)
      @port = port
      @server = nil
      @accept_thread = nil
      @timer_id = nil
      @running = false
      @started_at = nil
      @mutex = Mutex.new
      @sockets = []
    end

    # ------------------------------------------------------------------
    # Ciclo de vida
    # ------------------------------------------------------------------

    def start
      return false if @running
      begin
        @server = TCPServer.new('127.0.0.1', @port)
      rescue Errno::EADDRINUSE
        UI.messagebox("SketchUp MCP: el puerto #{@port} ya está en uso.\n" \
                      'Cambia el puerto en el menú Extensions → SketchUp MCP.',
                      MB_OK)
        return false
      end

      @running = true
      @started_at = Time.now.to_f
      SketchupMCP.event_log.push(:info, "Servidor TCP activo en 127.0.0.1:#{@port}")
      @accept_thread = Thread.new { accept_loop }
      # Poller en el hilo principal: procesa la cola de peticiones cada 50 ms.
      # El sleep de 1 ms es deliberado (issue #4, v1.10.1): en SketchUp el
      # hilo principal retiene el GVL mientras está ocioso y el callback del
      # poller es Ruby puro que no libera el GVL, así que los hilos lectores
      # TCP (handshake y lectura de líneas) se quedan sin turno durante
      # segundos (handshake/ping de 3-35 s). Dormir 1 ms cada 50 ms cede el
      # GVL: ping ~0.2-0.3 s, coste despreciable. Sin SketchUp real (mock),
      # el sleep es inocuo.
      @timer_id = UI.start_timer(0.05, true) { sleep 0.001; process_queue }
      true
    end

    def stop
      return false unless @running
      @running = false
      SketchupMCP.event_log.push(:info, 'Servidor TCP detenido')
      UI.stop_timer(@timer_id) if @timer_id
      @timer_id = nil
      @mutex.synchronize do
        @sockets.each { |s| begin; s.close; rescue StandardError; end }
        @sockets.clear
      end
      begin
        @server.close if @server
      rescue StandardError
        nil
      end
      @server = nil
      @accept_thread = nil
      true
    end

    def status
      {
        running: @running,
        port: @port,
        clients: @mutex.synchronize { @sockets.size },
        queue: Server.queue.length,
        uptime: @started_at ? (Time.now.to_f - @started_at).round(1) : nil,
        current_command: Server.current_request && Server.current_request.command,
        # v1.6: estado de seguridad (lo muestra el panel de estado).
        auth_mode: Security.tcp_auth_mode,
        auth_capable: Security.auth_capable?,
        sessions: Security::Sessions.count,
        security_clients: Security.store ? Security.store.clients.length : 0
      }
    end

    # ------------------------------------------------------------------
    # Hilo de aceptación / lectura (background)
    # ------------------------------------------------------------------

    def accept_loop
      while @running
        begin
          client = @server.accept
        rescue StandardError
          break
        end
        # v1.6: techo de clientes TCP simultáneos (loopback; anti abuso).
        if @mutex.synchronize { @sockets.size } >= MAX_TCP_CLIENTS
          SketchupMCP.event_log.push(:warn,
            "TCP: conexión rechazada (límite de #{MAX_TCP_CLIENTS} clientes)")
          begin
            client.close
          rescue StandardError
            nil
          end
          next
        end
        @mutex.synchronize { @sockets << client }
        SketchupMCP.event_log.push(:info, "Cliente TCP conectado (#{client})")
        Thread.new(client) { |sock| read_loop(sock) }
      end
    rescue StandardError
      nil
    end

    def read_loop(sock)
      # v1.6: estado por conexión para el handshake autenticado.
      conn = { session: nil, failures: 0 }
      # Plazo para completar el handshake (anti conexión zombi).
      sock.timeout = HANDSHAKE_TIMEOUT if sock.respond_to?(:timeout=)
      while @running && !sock.closed?
        line = begin
          sock.gets("\n", MAX_LINE_BYTES)
        rescue StandardError
          nil
        end
        break if line.nil? || line.strip.empty?
        # Línea partida por el tope de tamaño: se descarta la conexión.
        break if line !~ /\n\z/
        break if handle_line(sock, line, conn) == :close
      end
      Security::Sessions.drop(conn[:session].id) if conn[:session]
      @mutex.synchronize { @sockets.delete(sock) }
      SketchupMCP.event_log.push(:info, 'Cliente TCP desconectado')
      begin
        sock.close
      rescue StandardError
        nil
      end
    end

    # Procesa una línea JSON según el estado del handshake de la conexión.
    # Devuelve :close si la conexión debe cortarse (JSON roto, bruta de
    # autenticación, versión desconocida).
    def handle_line(sock, line, conn)
      data = begin
        JsonMin.parse(line)
      rescue JsonMin::ParseError => e
        write_response(sock, { id: nil, ok: false, error: "JSON inválido: #{e.message}" })
        return :close
      end
      return :close unless data.is_a?(Hash)

      # --------------------------------------------------------------
      # Handshake v1.6 (antes de cualquier comando)
      # --------------------------------------------------------------
      if conn[:session].nil? && data.key?('hello')
        return handle_hello(sock, data['hello'], conn)
      end
      if conn[:session] && conn[:session].state == :challenged &&
         data.key?('auth_response')
        return handle_auth_response(sock, data['auth_response'], conn)
      end

      session = conn[:session]
      if session && session.authed?
        return handle_authed_line(sock, data, session)
      end

      # --------------------------------------------------------------
      # Modo legado (opt-in explícito del usuario, registrado): líneas
      # v1 sin autenticar. Cualquier otro caso → se exige handshake.
      # --------------------------------------------------------------
      if Security.tcp_auth_mode == 'legacy_local' && data.key?('command')
        Security::Audit.record('auth.legacy', command: data['command'].to_s)
        return legacy_enqueue(sock, data)
      end
      if data.key?('command')
        # Cliente del protocolo v1 (típicamente un servidor MCP Python
        # anterior a 1.6.0 sin handshake). Se le responde con SU propio
        # id y el formato {ok:false, error:...} que entiende: así el
        # mensaje accionable llega al modelo IA en vez del críptico
        # «Respuesta desincronizada (llegó id=None)» del bridge antiguo.
        Security::Audit.record(
          'auth.v1_rejected', command: data['command'].to_s[0, 64])
        write_response(sock, {
          id: data['id'],
          ok: false,
          error: 'Este plugin exige autenticación (protocolo v2 desde la ' \
                 'v1.6.0). Si tu servidor sketchup-mcp-server es anterior ' \
                 'a 1.6.0, actualízalo con el .whl de la última Release ' \
                 '(github.com/Reidel-GodOfWar/sketchup-mcp/releases); si ' \
                 'debes mantener un cliente antiguo unos días, activa el ' \
                 'modo legado en Extensiones → SketchUp MCP → Seguridad y ' \
                 'clientes. Guía: docs/MIGRACION_V160.md'
        })
        return :close
      end
      write_auth_error(sock, 'auth_required',
        'Este servidor exige autenticación (v1.6). Envía ' \
        '{"hello":{"version":2,"client_id":"..."}} para empezar el ' \
        'handshake; consulta docs/MIGRACION_V160.md. El modo legado sin ' \
        'autenticar está desactivado y debe habilitarse localmente.')
      # Conexiones que no saben hablar v2 se cortan: no tiene sentido
      # seguir leyendo líneas de un cliente que no puede autenticarse.
      :close
    end

    MAX_TCP_CLIENTS = 8
    HANDSHAKE_TIMEOUT = 15
    MAX_LINE_BYTES = 10 * 1024 * 1024

    # Paso 1 del handshake: hello → challenge.
    def handle_hello(sock, hello, conn)
      unless hello.is_a?(Hash)
        write_auth_error(sock, 'bad_hello', 'hello debe ser un objeto')
        return :close
      end
      version = hello['version']
      unless version == 2
        Security::Audit.record('auth.rejected', reason: 'bad_version',
                                                version: version.to_s)
        write_auth_error(sock, 'bad_version',
          "Versión de protocolo no soportada: #{version}. Este servidor " \
          'habla la versión 2 (autenticada, v1.6).')
        return :close
      end
      client_id = hello['client_id'].to_s
      store = Security.store
      if !Security.auth_capable?
        reason = store && store.corrupt ? 'corrupt_store' : 'openssl_missing'
        Security::Audit.record('auth.rejected', reason: reason)
        write_auth_error(sock, reason,
          'El almacén de credenciales está dañado o falta OpenSSL; la ' \
          'autenticación está bloqueada (fallo cerrado). Restablece las ' \
          'credenciales desde el menú local Seguridad y clientes.')
        return :close
      end
      client = store.find(client_id)
      if client.nil?
        Security::Audit.record('auth.rejected', reason: 'unknown_client',
                                                client: client_id[0, 64])
        write_auth_error(sock, 'unknown_client',
          "Cliente desconocido o revocado: '#{client_id}'. Crea el cliente " \
          'desde Extensiones → SketchUp MCP → Seguridad y clientes y copia ' \
          'su secreto a tu cliente MCP (docs/MIGRACION_V160.md).')
        return :close
      end
      begin
        session = Security::Sessions.create(client_id)
      rescue StandardError => e
        write_auth_error(sock, 'rate_limited', e.message)
        return :close
      end
      conn[:session] = session
      write_response(sock, session.challenge_payload)
      nil
    end

    # Paso 2 del handshake: respuesta HMAC del cliente.
    def handle_auth_response(sock, resp, conn)
      session = conn[:session]
      client = Security.store&.find(session.client_id)
      verified = client && session.verify!(
        client['secret'], resp['nonce'], resp['mac']
      )
      if verified
        session.establish!(client['secret'], resp['nonce'])
        conn[:failures] = 0
        Security::Sessions.clear_failures(session.id)
        Security::Audit.record('auth.ok', client: session.client_id,
                                          session: session.id,
                                          transport: 'tcp')
        write_response(sock, {
          auth_ok: {
            session_id: session.id, client_id: session.client_id,
            profile: client['profile'],
            permissions: Security.store.permissions_of(client)
          }
        })
      else
        conn[:failures] += 1
        Security::Sessions.auth_failed!(session.id)
        Security::Audit.record('auth.rejected', reason: 'bad_mac',
                                                client: session.client_id)
        if conn[:failures] >= Security::Sessions::MAX_AUTH_FAILURES_PER_CONN
          write_auth_error(sock, 'rate_limited',
            'Demasiados intentos de autenticación fallidos; conexión cerrada.')
          return :close
        end
        write_auth_error(sock, 'bad_mac',
          'MAC inválida: la respuesta no coincide con el desafío. Comprueba ' \
          'que el secreto del cliente es correcto (menú Seguridad y clientes).')
      end
      nil
    end

    # Mensajes ya autenticados: comandos y cancelaciones con seq+MAC.
    def handle_authed_line(sock, data, session)
      # v1.6: cancelación con MAC (la línea {"cancel":id} anónima ya no
      # vale — un atacante local podría abortar operaciones ajenas).
      if data.key?('cancel')
        seq = data['seq']
        mac = data['mac'].to_s
        unless session.accept_seq!(seq) &&
               Security.secure_compare(
                 session.cancel_mac(seq, data['cancel']), mac)
          Security::Audit.record('auth.rejected', reason: 'bad_seq_or_mac',
                                                  client: session.client_id)
          write_response(sock, { id: data['cancel'], ok: false,
                                 session_expired: true,
                                 error: 'Secuencia o MAC inválida; repite el ' \
                                        'handshake.' })
          return nil
        end
        session.touch
        Server.request_cancel(data['cancel'])
        return nil
      end
      unless data.key?('command')
        write_response(sock, { id: data['id'], ok: false, error: "Falta 'command'" })
        return nil
      end
      seq = data['seq']
      mac = data['mac'].to_s
      # En v2 los args viajan como cadena JSON cruda (el MAC cubre los
      # bytes exactos; así no hay ambigüedad de serialización).
      args_json = data['args'].is_a?(String) ? data['args'] : nil
      if args_json.nil?
        write_response(sock, { id: data['id'], ok: false,
          error: "Protocolo v2: 'args' debe ser una cadena JSON (ver docs/MIGRACION_V160.md)" })
        return nil
      end
      unless session.accept_seq!(seq) &&
             Security.secure_compare(
               session.command_mac(seq, data['id'], data['command'], args_json),
               mac)
        Security::Audit.record('auth.rejected', reason: 'bad_seq_or_mac',
                                                client: session.client_id)
        write_response(sock, { id: data['id'], ok: false,
                               session_expired: true,
                               error: 'Secuencia o MAC inválida; repite el ' \
                                      'handshake.' })
        return nil
      end
      begin
        args = JsonMin.parse(args_json)
      rescue JsonMin::ParseError => e
        write_response(sock, { id: data['id'], ok: false,
                               error: "JSON inválido en args: #{e.message}" })
        return nil
      end
      args = {} unless args.is_a?(Hash)
      client = Security.store&.find(session.client_id)
      if client.nil? # revocado justo después del handshake
        Security::Audit.record('auth.rejected', reason: 'revoked_mid_session',
                                                client: session.client_id)
        write_auth_error(sock, 'unknown_client',
          'El cliente fue revocado durante la sesión; desconectado.')
        return :close
      end
      session.touch
      req = Request.new(sock, data['id'], data['command'], args,
                        wants_progress: data['progress'] == true,
                        client: client, session: session)
      Server.queue << req
      nil
    end

    # Línea v1 sin autenticar (SOLO con modo legado activado por el
    # usuario). Las peticiones HTTP autenticadas por token construyen su
    # propio Request desde http_server.rb con el cliente vinculado.
    def legacy_enqueue(sock, data)
      req = Request.new(sock, data['id'], data['command'], data['args'],
                        wants_progress: data['progress'] == true,
                        auth_bypass: true)
      Server.queue << req
      nil
    end

    # ------------------------------------------------------------------
    # Hilo principal: ejecución de comandos
    # ------------------------------------------------------------------

    def process_queue
      until Server.queue.empty?
        req = Server.queue.pop(true)
        dispatch(req)
      end
    rescue StandardError
      nil
    end

    def dispatch(req)
      # Cancelación llegada antes de empezar (el comando seguía en cola).
      if Server.cancel_requested?(req.id)
        Server.clear_cancel(req.id)
        write_response(req.sink, {
          id: req.id, ok: false, cancelled: true,
          error: 'Operación cancelada por el cliente antes de ejecutarse.'
        })
        close_sink(req)
        return
      end
      handler = Commands.handler(req.command)
      if handler.nil?
        write_response(req.sink, {
          id: req.id, ok: false,
          error: "Comando desconocido: #{req.command}"
        })
        close_sink(req)
        return
      end
      # ------------------------------------------------------------
      # v1.6: AUTORIZACIÓN CENTRAL EN RUBY (AGENTS.md §7.3). Se evalúa
      # ANTES de despachar, con la identidad del cliente. El modo legado
      # (opt-in local, registrado) es la única excepción.
      # ------------------------------------------------------------
      unless req.auth_bypass
        begin
          Security::Authz.authorize!(req.command, req.client)
        rescue SecurityError => e
          Security::Audit.record('cmd.denied',
            client: req.client ? req.client['id'] : nil,
            command: req.command,
            permission: Security::Authz.permission_for(req.command)&.first)
          write_response(req.sink, {
            id: req.id, ok: false, denied: true, error: e.message
          })
          close_sink(req)
          return
        end
      end
      model = Sketchup.active_model
      model.start_operation("MCP: #{req.command}", true)
      Server.current_request = req
      t0 = Time.now.to_f
      begin
        result = handler.call(req.args)
        Server.current_request = nil
        model.commit_operation
        elapsed_ms = ((Time.now.to_f - t0) * 1000.0).round(1)
        SketchupMCP.event_log.push(:ok, "#{req.command} — #{elapsed_ms} ms")
        Security::Audit.record('cmd.ok',
          client: req.client ? req.client['id'] : nil,
          command: req.command, duration_ms: elapsed_ms,
          transport: req.auth_bypass ? 'legacy' : nil)
        write_response(req.sink, { id: req.id, ok: true, result: result })
      rescue CancelledError
        Server.current_request = nil
        begin
          Sketchup.active_model.abort_operation
        rescue StandardError
          nil
        end
        SketchupMCP.event_log.push(:cancel, "#{req.command} — cancelado (modelo revertido)")
        Security::Audit.record('cmd.cancelled',
          client: req.client ? req.client['id'] : nil,
          command: req.command)
        write_response(req.sink, {
          id: req.id, ok: false, cancelled: true,
          error: 'Operación cancelada por el cliente; el modelo vuelve a su estado anterior (un Ctrl+Z menos).'
        })
      rescue SecurityError => e
        # Denegaciones desde DENTRO del comando (política de archivos,
        # execute_ruby, pasos de un batch): revertidas y reportadas como
        # denegadas, no como errores internos.
        Server.current_request = nil
        begin
          Sketchup.active_model.abort_operation
        rescue StandardError
          nil
        end
        SketchupMCP.event_log.push(:warn, "#{req.command} — denegado: #{e.message}")
        write_response(req.sink, {
          id: req.id, ok: false, denied: true, error: e.message
        })
      rescue StandardError => e
        Server.current_request = nil
        begin
          Sketchup.active_model.abort_operation
        rescue StandardError
          nil
        end
        backtrace = (e.backtrace || []).first(6)
        SketchupMCP.event_log.push(:error, "#{req.command} — #{e.class}: #{e.message}")
        Security::Audit.record('cmd.error',
          client: req.client ? req.client['id'] : nil,
          command: req.command,
          error: "#{e.class}: #{e.message}"[0, 200])
        write_response(req.sink, {
          id: req.id, ok: false,
          error: "#{e.class}: #{e.message}",
          backtrace: backtrace
        })
      end
      Server.clear_cancel(req.id)
      close_sink(req)
    end

    # Cierra el sink si es de un solo uso (HTTP). El socket TCP persistente
    # nunca se cierra aquí (sink == socket).
    def close_sink(req)
      req.sink.close if req.sink.respond_to?(:close) && !req.sink.equal?(req.socket)
    end

    def write_response(sock, payload)
      sock.puts(JsonMin.generate(payload))
    rescue StandardError
      nil
    end

    # Respuesta de error de autenticación del handshake (v1.6).
    def write_auth_error(sock, code, message)
      write_response(sock, { auth_error: { code: code.to_s, error: message } })
    end
  end
end
