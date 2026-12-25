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
    attr_reader :socket, :sink, :id, :command, :args, :wants_progress

    def initialize(socket, id, command, args, sink: nil, wants_progress: false)
      @socket = socket
      @sink = sink || socket # cualquier objeto que responda a puts(línea)
      @id = id
      @command = command
      @args = args || {}
      @wants_progress = wants_progress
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
      @timer_id = UI.start_timer(0.05, true) { process_queue }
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
        current_command: Server.current_request && Server.current_request.command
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
        @mutex.synchronize { @sockets << client }
        SketchupMCP.event_log.push(:info, "Cliente TCP conectado (#{client})")
        Thread.new(client) { |sock| read_loop(sock) }
      end
    rescue StandardError
      nil
    end

    def read_loop(sock)
      while @running && !sock.closed?
        line = begin
          sock.gets
        rescue StandardError
          nil
        end
        break if line.nil? || line.strip.empty?
        handle_line(sock, line)
      end
      @mutex.synchronize { @sockets.delete(sock) }
      SketchupMCP.event_log.push(:info, 'Cliente TCP desconectado')
      begin
        sock.close
      rescue StandardError
        nil
      end
    end

    def handle_line(sock, line)
      data = begin
        JsonMin.parse(line)
      rescue JsonMin::ParseError => e
        write_response(sock, { id: nil, ok: false, error: "JSON inválido: #{e.message}" })
        return
      end
      # v1.5: línea de control {"cancel": id} — sin respuesta propia (la
      # produce dispatch al abortar el comando).
      return Server.request_cancel(data['cancel']) if data.is_a?(Hash) && data.key?('cancel')
      unless data.is_a?(Hash) && data.key?('command')
        write_response(sock, { id: data['id'], ok: false, error: "Falta 'command'" })
        return
      end
      req = Request.new(sock, data['id'], data['command'], data['args'],
                        wants_progress: data['progress'] == true)
      Server.queue << req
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
        write_response(req.sink, { id: req.id, ok: true, result: result })
      rescue CancelledError
        Server.current_request = nil
        begin
          Sketchup.active_model.abort_operation
        rescue StandardError
          nil
        end
        SketchupMCP.event_log.push(:cancel, "#{req.command} — cancelado (modelo revertido)")
        write_response(req.sink, {
          id: req.id, ok: false, cancelled: true,
          error: 'Operación cancelada por el cliente; el modelo vuelve a su estado anterior (un Ctrl+Z menos).'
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
  end
end
