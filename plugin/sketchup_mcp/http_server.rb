# http_server.rb — Servidor HTTP (v1.4) para usar el plugin desde otra
# máquina de la LAN de forma segura.
#
# El transporte TCP local (server.rb) sigue siendo el predeterminado y no
# cambia. Este servidor AÑADE un endpoint HTTP autenticado con token:
#
#   GET  /health    → {"ok": true, ...} (solo comprobación de vida, sin token)
#   POST /command   → body JSON {"id", "command", "args", "progress"}
#                     Cabecera: Authorization: Bearer <token>
#                     (o X-SketchUp-Token: <token>)
#                     Respuesta: application/x-ndjson con Transfer-Encoding
#                     chunked — una línea JSON por chunk: notificaciones de
#                     progreso {"progress": ...} y, al final, la respuesta
#                     {"id": ..., "ok": ..., "result"/"error"}.
#   POST /cancel    → body JSON {"id": <id>} (v1.5): pide cancelar el comando
#                     con ese id (también requiere token).
#
# v1.5: HTTPS/TLS. Con tls: true el servidor envuelve cada conexión aceptada
# en OpenSSL::SSL::SSLSocket con el certificado autofirmado generado por
# HttpServer.generate_certificate! (certs/ junto al plugin, RSA-2048, 10
# años, SAN con hostname + IPs locales). El cliente Python conecta con
# https:// (verificar contra el .crt copiado, o modo LAN de confianza).
#
# Los comandos NO se ejecutan aquí: se encolan en Server.queue y los ejecuta
# el poller del hilo principal de SketchUp (la API Ruby no es thread-safe).
# Sin token configurado el servidor no arranca (no hay acceso remoto sin
# autenticación por diseño).
#
# This software is released under the MIT License.

require 'socket'
require 'digest'

module SketchupMCP
  DEFAULT_HTTP_PORT = 9872
  HTTP_COMMAND_TIMEOUT = 300.0   # s: los batches largos tardan
  HTTP_MAX_BODY = 10 * 1024 * 1024 # 10 MB, igual que el líneal del TCP
  HTTP_MAX_HEADER_LINE = 16 * 1024

  # Adaptador de respuestas: encola líneas JSON que el hilo de la conexión
  # HTTP escribe como chunks. close() marca el fin de la respuesta con un
  # centinela distinguible de "cola vacía".
  class HttpSink
    END_OF_RESPONSE = :__fin_de_respuesta__.freeze

    def initialize
      @chunks = Queue.new
    end

    def puts(line)
      @chunks << (line.to_s + "\n")
    end

    def close
      @chunks << END_OF_RESPONSE
    end

    # Siguiente chunk listo, o nil si la cola está vacía (aún sin respuesta).
    def pop_nonblock
      @chunks.pop(true)
    rescue ThreadError
      nil
    end
  end

  class HttpServer
    attr_reader :port, :bind, :token

    def initialize(port: DEFAULT_HTTP_PORT, token: '', bind: '0.0.0.0',
                   tls: false, cert_path: nil, key_path: nil)
      @port = port
      @token = token.to_s
      @bind = bind
      @tls = tls == true
      @cert_path = cert_path
      @key_path = key_path
      @server = nil
      @ssl_context = nil
      @threads = []
      @mutex = Mutex.new
      @running = false
      @started_at = nil
    end

    def running?
      @running
    end

    def tls?
      @tls
    end

    def scheme
      @tls ? 'https' : 'http'
    end

    def cert_path
      @cert_path
    end

    # ----------------------------------------------------------------
    # Certificado autofirmado (v1.5)
    # ----------------------------------------------------------------

    # Genera (una sola vez) un certificado autofirmado RSA-2048 con validez
    # de 10 años y SAN con localhost + hostname + todas las IPv4 locales. El
    # .crt hace a la vez de CA en el cliente (ssl cafile). Los archivos van a
    # certs/ junto al plugin (carpeta de usuario, escribible).
    # Devuelve [ruta_crt, ruta_key].
    def self.generate_certificate!(force: false)
      require 'openssl'
      require 'fileutils'
      dir = File.join(File.dirname(__FILE__), 'certs')
      FileUtils.mkdir_p(dir)
      cert_path = File.join(dir, 'sketchup_mcp.crt')
      key_path = File.join(dir, 'sketchup_mcp.key')
      return [cert_path, key_path] if !force && File.exist?(cert_path) && File.exist?(key_path)

      key = OpenSSL::PKey::RSA.new(2048)
      hostname = begin
        Socket.gethostname.to_s
      rescue StandardError
        'sketchup'
      end
      hostname = 'sketchup' if hostname.empty?
      name = OpenSSL::X509::Name.parse("/CN=SketchUp MCP #{hostname}")
      cert = OpenSSL::X509::Certificate.new
      cert.subject = name
      cert.issuer = name # autofirmado: actúa como su propia CA
      # Serial único (milisegundos + aleatorio): dos generaciones en el
      # mismo segundo no deben producir el mismo certificado.
      cert.serial = (Time.now.to_f * 1000).to_i + rand(1_000_000)
      cert.version = 2
      cert.not_before = Time.now - 3600
      cert.not_after = Time.now + 10 * 365 * 24 * 3600
      cert.public_key = key.public_key

      ef = OpenSSL::X509::ExtensionFactory.new
      ef.subject_certificate = cert
      ef.issuer_certificate = cert
      cert.add_extension(ef.create_extension('basicConstraints', 'CA:TRUE', true))
      cert.add_extension(ef.create_extension('keyUsage', 'digitalSignature,keyCertSign', true))
      cert.add_extension(ef.create_extension('extendedKeyUsage', 'serverAuth'))
      san = ["DNS:localhost", "DNS:#{hostname}"]
      begin
        Socket.ip_address_list.select { |a| a.ipv4? }.each do |addr|
          san << "IP:#{addr.ip_address}"
        end
      rescue StandardError
        nil
      end
      cert.add_extension(ef.create_extension('subjectAltName', san.join(',')))
      cert.sign(key, OpenSSL::Digest.new('SHA256'))

      File.write(cert_path, cert.to_pem)
      File.write(key_path, key.to_pem)
      begin
        File.chmod(0o600, key_path)
        File.chmod(0o644, cert_path)
      rescue StandardError
        nil # Windows ignora chmod
      end
      [cert_path, key_path]
    end

    def start
      return false if @running
      if @token.empty?
        UI.messagebox(
          'SketchUp MCP HTTP: falta el token de acceso.\n' \
          'Configura un token en Extensiones → SketchUp MCP → ' \
          'Servidor HTTP (LAN) → Configurar token... antes de activarlo. ' \
          'El acceso remoto sin token está deshabilitado por seguridad.',
          MB_OK
        )
        return false
      end
      if @tls
        begin
          require 'openssl'
        rescue LoadError
          UI.messagebox('SketchUp MCP HTTPS: esta instalación de Ruby no incluye ' \
                        'OpenSSL; no se puede activar TLS.', MB_OK)
          return false
        end
        begin
          ctx = OpenSSL::SSL::SSLContext.new
          ctx.cert = OpenSSL::X509::Certificate.new(File.read(@cert_path))
          ctx.key = OpenSSL::PKey::RSA.new(File.read(@key_path))
          if ctx.respond_to?(:min_version=)
            ctx.min_version = OpenSSL::SSL::TLS1_2_VERSION
          end
          @ssl_context = ctx
        rescue StandardError => e
          UI.messagebox("SketchUp MCP HTTPS: no se pudo cargar el certificado " \
                        "(#{e.message}). Genera uno nuevo con «Activar HTTPS...».",
                        MB_OK)
          return false
        end
      end
      begin
        @server = TCPServer.new(@bind, @port)
      rescue Errno::EADDRINUSE
        UI.messagebox("SketchUp MCP HTTP: el puerto #{@port} ya está en uso.",
                      MB_OK)
        return false
      end
      @running = true
      @started_at = Time.now.to_f
      SketchupMCP.event_log.push(:info,
                                 "Servidor HTTP#{'S' if @tls} activo en #{@bind}:#{@port}")
      @accept_thread = Thread.new { accept_loop }
      true
    end

    def stop
      return false unless @running
      @running = false
      SketchupMCP.event_log.push(:info, 'Servidor HTTP detenido')
      begin
        @server.close if @server
      rescue StandardError
        nil
      end
      @mutex.synchronize do
        @threads.each { |t| begin; t.kill; rescue StandardError; end }
        @threads.clear
      end
      @server = nil
      true
    end

    def status
      {
        running: @running,
        port: @port,
        bind: @bind,
        tls: @tls,
        scheme: scheme,
        token_set: !@token.empty?,
        clients: @mutex.synchronize { @threads.length },
        uptime: @started_at ? (Time.now.to_f - @started_at).round(1) : nil
      }
    end

    private

    def accept_loop
      while @running
        begin
          client = @server.accept
        rescue StandardError
          break
        end
        if @ssl_context
          Thread.new(client) do |raw|
            begin
              ssl = OpenSSL::SSL::SSLSocket.new(raw, @ssl_context)
              ssl.sync_close = true
              ssl.accept
              serve_client(ssl)
            rescue StandardError
              begin
                raw.close
              rescue StandardError
                nil
              end
            end
          end
        else
          Thread.new(client) { |sock| serve_client(sock) }
        end
      end
    rescue StandardError
      nil
    end

    # Registra el hilo de una conexión aceptada y la atiende.
    def serve_client(sock)
      t = Thread.current
      @mutex.synchronize { @threads << t }
      begin
        handle_connection(sock)
      ensure
        @mutex.synchronize { @threads.delete(t) }
        begin
          sock.close
        rescue StandardError
          nil
        end
      end
    end

    # ------------------------------------------------------------------
    # Una conexión TCP (con keep-alive): varias peticiones HTTP seguidas
    # ------------------------------------------------------------------

    def handle_connection(sock)
      loop do
        req = read_request(sock)
        return if req.nil?        # EOF: el cliente cerró
        break if req == :error    # petición malformada: cerrar conexión

        method, target, headers, body = req
        keep = route(sock, method, target, headers, body)
        break unless keep
      end
    ensure
      begin
        sock.close
      rescue StandardError
        nil
      end
    end

    def read_request(sock)
      line = begin
        sock.gets("\n")
      rescue StandardError
        nil
      end
      return nil if line.nil?
      line = line.strip
      return nil if line.empty?
      return :error if line.length > HTTP_MAX_HEADER_LINE

      parts = line.split(' ')
      return :error unless parts.length >= 3
      method = parts[0].upcase
      target = parts[1]

      headers = {}
      while (h = begin
        sock.gets("\n")
      rescue StandardError
        nil
      end)
        h = h.strip
        break if h.empty?
        return :error if h.length > HTTP_MAX_HEADER_LINE
        k, v = h.split(':', 2)
        headers[k.to_s.downcase.strip] = v.to_s.strip if v
      end

      body = ''
      if method == 'POST'
        len = headers['content-length'].to_i
        return :error if len.negative? || len > HTTP_MAX_BODY
        if len.positive?
          body = begin
            sock.read(len)
          rescue StandardError
            nil
          end
          return :error if body.nil? || body.length < len
        end
      end
      [method, target, headers, body]
    end

    # ------------------------------------------------------------------
    # Enrutado
    # ------------------------------------------------------------------

    def route(sock, method, target, headers, body)
      path = target.to_s.split('?').first

      if path == '/health'
        respond_json(sock, 200, {
          ok: true,
          plugin: PLUGIN_NAME,
          version: VERSION,
          sketchup: Sketchup.version.to_s,
          tls: @tls
        })
        return keep_alive?(headers)
      end

      if path == '/cancel'
        unless authorized?(headers)
          respond_json(sock, 401, {
            ok: false,
            error: 'Token de acceso inválido o ausente. Envía la cabecera ' \
                   'Authorization: Bearer <token> (o X-SketchUp-Token).'
          })
          return false
        end
        if method != 'POST'
          respond_json(sock, 405, { ok: false, error: 'Usa POST para /cancel' })
          return keep_alive?(headers)
        end
        data = begin
          JsonMin.parse(body)
        rescue JsonMin::ParseError => e
          respond_json(sock, 400, { ok: false, error: "JSON inválido: #{e.message}" })
          return keep_alive?(headers)
        end
        id = data.is_a?(Hash) ? data['id'] : nil
        if id.nil?
          respond_json(sock, 400, {
            ok: false,
            error: "Falta 'id' (el id del comando en curso que se quiere cancelar)"
          })
        else
          Server.request_cancel(id)
          respond_json(sock, 200, { ok: true, cancel_requested: id })
        end
        return keep_alive?(headers)
      end

      if path == '/command' || path == '/'
        unless authorized?(headers)
          respond_json(sock, 401, {
            ok: false,
            error: 'Token de acceso inválido o ausente. Envía la cabecera ' \
                   'Authorization: Bearer <token> (o X-SketchUp-Token).'
          })
          return false
        end
        handle_command(sock, method, headers, body)
        return keep_alive?(headers)
      end

      respond_json(sock, 404, { ok: false, error: "Ruta desconocida: #{path}" })
      keep_alive?(headers)
    end

    def handle_command(sock, method, headers, body)
      if method != 'POST'
        respond_json(sock, 405, { ok: false, error: 'Usa POST para /command' })
        return
      end
      data = begin
        JsonMin.parse(body)
      rescue JsonMin::ParseError => e
        respond_json(sock, 400, { ok: false, error: "JSON inválido: #{e.message}" })
        return
      end
      unless data.is_a?(Hash) && data.key?('command')
        respond_json(sock, 400, { ok: false, error: "Falta 'command' en el cuerpo JSON" })
        return
      end

      sink = HttpSink.new
      req = Request.new(nil, data['id'], data['command'], data['args'],
                        sink: sink, wants_progress: data['progress'] == true)
      Server.queue << req
      SketchupMCP.event_log.push(:info,
                                 "HTTP: #{data['command']} encolado (id #{data['id']})")

      # Cabeceras de la respuesta en streaming (ndjson por chunks).
      begin
        sock.write("HTTP/1.1 200 OK\r\n" \
                   "Content-Type: application/x-ndjson\r\n" \
                   "Transfer-Encoding: chunked\r\n" \
                   "Cache-Control: no-store\r\n\r\n")
      rescue StandardError
        return
      end

      deadline = Time.now + HTTP_COMMAND_TIMEOUT
      loop do
        msg = sink.pop_nonblock
        if msg.nil?
          if Time.now >= deadline
            write_chunk(sock, JsonMin.generate({
              id: data['id'], ok: false,
              error: "Timeout de #{HTTP_COMMAND_TIMEOUT.to_i} s esperando el comando"
            }))
            break
          end
          sleep 0.02
          next
        end
        break if msg == HttpSink::END_OF_RESPONSE
        write_chunk(sock, msg)
      end
      write_chunk_terminator(sock)
    end

    def write_chunk(sock, data)
      return if data.nil? || data.empty?
      # El tamaño de chunk HTTP se expresa en HEXADECIMAL (RFC 9112 §7.1).
      sock.write(format('%x', data.bytesize) << "\r\n" << data << "\r\n")
    rescue StandardError
      nil
    end

    def write_chunk_terminator(sock)
      sock.write("0\r\n\r\n")
    rescue StandardError
      nil
    end

    # ------------------------------------------------------------------
    # Autenticación y utilidades
    # ------------------------------------------------------------------

    # Comparación por digest SHA-256 (evita comparaciones de texto plano y
    # sirve de comparación ~constante en tiempo para el token).
    def authorized?(headers)
      provided = headers['x-sketchup-token'].to_s
      if provided.empty?
        auth = headers['authorization'].to_s
        provided = auth.sub(/\ABearer\s+/i, '').strip
      end
      return false if provided.empty? || @token.empty?
      Digest::SHA256.hexdigest(provided) == Digest::SHA256.hexdigest(@token)
    end

    def respond_json(sock, code, payload)
      body = JsonMin.generate(payload)
      reason = { 200 => 'OK', 400 => 'Bad Request', 401 => 'Unauthorized',
                 404 => 'Not Found', 405 => 'Method Not Allowed' }[code] || 'Error'
      sock.write("HTTP/1.1 #{code} #{reason}\r\n" \
                 "Content-Type: application/json\r\n" \
                 "Content-Length: #{body.bytesize}\r\n" \
                 "Cache-Control: no-store\r\n" \
                 "Connection: close\r\n\r\n#{body}")
    rescue StandardError
      nil
    end

    def keep_alive?(headers)
      conn = headers['connection'].to_s.downcase
      return false if conn == 'close'
      true
    end
  end
end
