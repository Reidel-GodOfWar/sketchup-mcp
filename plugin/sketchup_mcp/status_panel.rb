# status_panel.rb — Panel de estado del plugin (v1.5).
#
# Ventana HtmlDialog con:
#   • Estado de los servidores TCP (local) y HTTP/HTTPS (LAN): activo, puerto,
#     clientes, cola, tiempo activo.
#   • Comando en curso con botón «Cancelar» (cancelación cooperativa v1.5).
#   • Botones: iniciar/detener TCP, iniciar/detener HTTP, ping, limpiar log.
#   • Log de eventos en vivo (últimas 200 entradas): comandos ejecutados con
#     su duración, errores, cancelaciones, conexiones.
#
# v1.10 — ADMINISTRACIÓN (ROADMAP §10: extender el panel hacia
# conexiones, clientes, permisos, logs y trabajos), de SOLO LECTURA:
#   • Tarjeta «Administración»: modo de autenticación, execute_ruby,
#     clientes registrados (nombre, perfil, revocados — NUNCA secretos),
#     sesiones activas y estado de la cadena de auditoría con su cola.
#
# El panel NO ejecuta nada bloqueante en el hilo principal: el ping corre en
# un hilo aparte y publica el resultado en el log de eventos. Se abre desde
# el menú (Extensiones → SketchUp MCP → Panel de estado) o desde la
# herramienta MCP show_status_panel.
#
# This software is released under the MIT License.

require File.join(File.dirname(__FILE__), 'json_min')

module SketchupMCP
  class StatusPanel
    REFRESH_INTERVAL = 0.5 # s: refresco del panel
    MODEL_STATS_EVERY = 4  # refrescos entre recuentos del modelo (2 s)

    class << self
      def instance
        @instance ||= new
      end

      def show
        instance.show
        true
      end

      def hide
        instance.hide
        true
      end

      def toggle
        instance.visible? ? instance.hide : instance.show
      end

      def active?
        @instance && @instance.visible?
      end
    end

    def initialize
      @dialog = nil
      @timer = nil
      @ticks = 0
      @last_model_stats = nil
    end

    def visible?
      !@dialog.nil?
    end

    def show
      return if visible?
      @dialog = build_dialog
      @dialog.show
      SketchupMCP.event_log.push(:info, 'Panel de estado abierto')
      refresh
      start_refresh_timer
    rescue StandardError => e
      SketchupMCP.event_log.push(:error, "Panel de estado: #{e.class}: #{e.message}")
      @dialog = nil
    end

    def hide
      stop_refresh_timer
      if @dialog
        begin
          @dialog.close
        rescue StandardError
          nil
        end
        @dialog = nil
      end
      true
    end

    private

    # ----------------------------------------------------------------
    # Diálogo
    # ----------------------------------------------------------------

    def build_dialog
      dlg = UI::HtmlDialog.new(
        dialog_title: "#{PLUGIN_NAME} — Estado",
        preferences_key: 'sketchup_mcp.status_panel',
        width: 460,
        height: 620,
        resizable: true,
        style: UI::HtmlDialog::STYLE_DIALOG
      )
      dlg.set_html(HTML)
      dlg.add_action_callback('skmcp') do |_action_context, action|
        handle_action(action.to_s.split('?').first.to_s)
        nil
      end
      dlg.set_on_closed do
        stop_refresh_timer
        @dialog = nil
      end
      dlg
    end

    def start_refresh_timer
      stop_refresh_timer
      @timer = UI.start_timer(REFRESH_INTERVAL, true) { refresh }
    end

    def stop_refresh_timer
      UI.stop_timer(@timer) if @timer
      @timer = nil
    end

    # ----------------------------------------------------------------
    # Acciones de los botones (hilo principal)
    # ----------------------------------------------------------------

    def handle_action(action)
      case action
      when 'start_tcp'
        srv = SketchupMCP.server
        srv.start unless srv.running
      when 'stop_tcp'
        SketchupMCP.server.stop if SketchupMCP.server.running
      when 'start_http'
        SketchupMCP.start_http_server(false)
      when 'stop_http'
        SketchupMCP.stop_http_server(false)
      when 'ping'
        async_ping
      when 'clear_log'
        SketchupMCP.event_log.clear
      when 'cancel_current'
        req = SketchupMCP::Server.current_request
        if req
          SketchupMCP::Server.request_cancel(req.id)
        else
          SketchupMCP.event_log.push(:info, 'No hay ninguna operación en curso')
        end
      end
      refresh
    rescue StandardError => e
      SketchupMCP.event_log.push(:error, "Panel: #{e.class}: #{e.message}")
    end

    # Ping SIN bloquear el hilo principal (el poller de despacho corre en el
    # hilo principal: un gets sincrónico aquí sería un interbloqueo).
    def async_ping
      port = SketchupMCP.server.port
      Thread.new do
        result = nil
        begin
          t0 = Time.now.to_f
          require 'socket'
          sock = TCPSocket.new('127.0.0.1', port)
          sock.puts(JsonMin.generate({ id: -99_001, command: 'ping', args: {} }))
          response = sock.gets
          sock.close
          ms = ((Time.now.to_f - t0) * 1000.0).round(1)
          result = response.to_s.include?('"ok"') || response.to_s.include?('"pong"') ?
                     "Ping: #{ms} ms" : "Ping: respuesta inesperada"
        rescue StandardError => e
          result = "Ping fallido: #{e.message}"
        end
        SketchupMCP.event_log.push(result.start_with?('Ping:') ? :ok : :error, result)
      end
      nil
    end

    # ----------------------------------------------------------------
    # Recogida de estado + refresco
    # ----------------------------------------------------------------

    def gather
      tcp = if SketchupMCP.server
              SketchupMCP.server.status
            else
              { running: false, port: DEFAULT_PORT }
            end
      http = if SketchupMCP.http_server
               SketchupMCP.http_server.status
             else
               { running: false, port: SketchupMCP.load_setting('http_port', DEFAULT_HTTP_PORT),
                 tls: SketchupMCP.load_setting('https', false) == true }
             end
      http[:scheme] = http[:tls] ? 'https' : 'http' unless http.key?(:scheme)

      # El recuento de entidades puede ser costoso en modelos grandes:
      # se actualiza cada MODEL_STATS_EVERY refrescos.
      @ticks += 1
      if @last_model_stats.nil? || (@ticks % MODEL_STATS_EVERY).zero?
        @last_model_stats = begin
          model = Sketchup.active_model
          {
            title: (model.title.to_s.empty? ? '(sin título)' : model.title),
            entities: model.entities.to_a.length,
            selection: model.selection.length,
            layers: model.layers.to_a.length,
            modified: model.modified?
          }
        rescue StandardError
          { title: '(sin modelo)', entities: 0, selection: 0, layers: 0, modified: false }
        end
      end

      {
        version: VERSION,
        tcp: tcp,
        http: http,
        model: @last_model_stats,
        admin: security_admin_summary,
        log: SketchupMCP.event_log.items.last(120)
      }
    end

    # ----------------------------------------------------------------
    # v1.10 — Administración (solo lectura, sin secretos)
    # ----------------------------------------------------------------

    # Resumen administrativo para la tarjeta del panel. Nunca lanza:
    # un fallo de seguridad no debe romper el estado visible; en su
    # lugar se reporta el error para actuar sobre él.
    def security_admin_summary
      return { 'booted' => false,
               'note' => 'seguridad sin arrancar (bootstrap pendiente)' } \
        unless defined?(SketchupMCP::Security) &&
               SketchupMCP::Security.respond_to?(:booted?) &&
               SketchupMCP::Security.booted?
      store = SketchupMCP::Security.store
      clients = store.all_clients.map do |c|
        {
          'id' => c['id'].to_s,
          'name' => c['name'].to_s,
          'profile' => c['profile'].to_s,
          'revoked' => c['revoked'] == true
        }
      end
      audit_ok = SketchupMCP::Security::Audit.ok
      chain_valid = nil
      tail = []
      if audit_ok
        entries, chain_valid, = SketchupMCP::Security::Audit.read_verified(
          limit: 8
        )
        tail = entries.last(8).map do |e|
          { 'ts' => e['ts'].to_s, 'event' => e['event'].to_s,
            'data' => e['data'].is_a?(Hash) ? e['data'].reject { |k, _| %w[secret token mac key password code].include?(k.to_s) } : {} }
        end
      end
      {
        'booted' => true,
        'corrupt' => store.corrupt == true,
        'auth_mode' => SketchupMCP::Security.tcp_auth_mode.to_s,
        'ruby_execute' => SketchupMCP::Security.ruby_execute_enabled? == true,
        'clients' => clients,
        'sessions' => SketchupMCP::Security::Sessions.count,
        'audit_ok' => audit_ok,
        'audit_chain_valid' => chain_valid,
        'audit_tail' => tail
      }
    rescue StandardError => e
      { 'booted' => true, 'error' => "#{e.class}: #{e.message}" }
    end

    def refresh
      return unless visible? && @dialog
      payload = JsonMin.generate(gather)
      # < dentro de valores JSON rompería el <script> embebido: se escapa.
      payload = payload.gsub('<', '\u003c')
      @dialog.execute_script("window.SKMCP && SKMCP.update(#{payload});")
    rescue StandardError
      nil
    end

    # ----------------------------------------------------------------
    # HTML/CSS/JS del panel (autocontenido, tema oscuro)
    # ----------------------------------------------------------------

    HTML = <<~HTML
      <!DOCTYPE html>
      <html lang="es">
      <head>
      <meta charset="utf-8">
      <style>
        :root {
          --bg: #1e1f24; --card: #2a2c33; --card2: #232529; --line: #3a3d46;
          --text: #e6e6ea; --dim: #9a9da8; --accent: #4a9eff;
          --ok: #3ec46d; --error: #e5484d; --cancel: #f5a623;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
          background: var(--bg); color: var(--text);
          font: 13px/1.45 "Segoe UI", Arial, sans-serif; padding: 12px;
        }
        header { display: flex; align-items: baseline; gap: 8px; margin-bottom: 10px; }
        header h1 { font-size: 15px; font-weight: 600; }
        header .ver { color: var(--dim); font-size: 12px; }
        .cards { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
        .card {
          background: var(--card); border: 1px solid var(--line);
          border-radius: 8px; padding: 8px 10px;
        }
        .card.wide { grid-column: 1 / -1; }
        .card h2 {
          font-size: 11px; text-transform: uppercase; letter-spacing: .06em;
          color: var(--dim); margin-bottom: 4px;
        }
        .row { display: flex; justify-content: space-between; gap: 6px; }
        .row .k { color: var(--dim); }
        .badge { font-weight: 600; padding: 0 6px; border-radius: 4px; }
        .badge.on  { color: var(--ok); }
        .badge.off { color: var(--dim); }
        .current {
          display: flex; align-items: center; justify-content: space-between;
          gap: 8px; margin-top: 8px;
        }
        .current .cmd { font-family: Consolas, monospace; color: var(--cancel); }
        .btns { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0; }
        button {
          background: var(--card2); color: var(--text); border: 1px solid var(--line);
          border-radius: 6px; padding: 5px 10px; font: 12px "Segoe UI", Arial;
          cursor: pointer;
        }
        button:hover { border-color: var(--accent); color: var(--accent); }
        button.danger:hover { border-color: var(--error); color: var(--error); }
        button.warn:hover { border-color: var(--cancel); color: var(--cancel); }
        #log {
          background: var(--card2); border: 1px solid var(--line); border-radius: 8px;
          height: 240px; overflow-y: auto; padding: 6px 8px;
          font: 11.5px/1.5 Consolas, "Courier New", monospace;
        }
        .ev { display: flex; gap: 8px; }
        .ev .t { color: var(--dim); flex: none; }
        .ev.ok .m { color: var(--ok); }
        .ev.error .m { color: var(--error); }
        .ev.cancel .m { color: var(--cancel); }
        .ev.info .m { color: var(--text); }
        .tail { margin-top: 6px; font: 11px/1.6 Consolas, "Courier New", monospace; }
        .tail .a { color: var(--dim); }
        .tail .e { color: var(--text); }
        footer { color: var(--dim); font-size: 11px; margin-top: 8px; }
      </style>
      </head>
      <body>
        <header>
          <h1>SketchUp MCP</h1>
          <span class="ver" id="ver"></span>
        </header>

        <div class="cards">
          <div class="card">
            <h2>Servidor TCP (local)</h2>
            <div class="row"><span class="k">Estado</span><span id="tcp-state"></span></div>
            <div class="row"><span class="k">Puerto</span><span id="tcp-port"></span></div>
            <div class="row"><span class="k">Autenticación</span><span id="tcp-auth"></span></div>
            <div class="row"><span class="k">Sesiones / clientes</span><span id="tcp-sessions"></span></div>
            <div class="row"><span class="k">Cola</span><span id="tcp-queue"></span></div>
            <div class="row"><span class="k">Activo</span><span id="tcp-uptime"></span></div>
          </div>
          <div class="card">
            <h2>Servidor LAN</h2>
            <div class="row"><span class="k">Estado</span><span id="http-state"></span></div>
            <div class="row"><span class="k">Esquema</span><span id="http-scheme"></span></div>
            <div class="row"><span class="k">Puerto</span><span id="http-port"></span></div>
            <div class="row"><span class="k">Clientes</span><span id="http-clients"></span></div>
            <div class="row"><span class="k">Activo</span><span id="http-uptime"></span></div>
          </div>
          <div class="card wide">
            <h2>Modelo</h2>
            <div class="row"><span class="k">Archivo</span><span id="m-title"></span></div>
            <div class="row"><span class="k">Entidades / selección</span>
              <span id="m-ents"></span></div>
            <div class="row"><span class="k">Capas / cambios</span><span id="m-layers"></span></div>
          </div>
          <div class="card">
            <h2>Administración — seguridad</h2>
            <div class="row"><span class="k">Autenticación</span>
              <span id="adm-auth"></span></div>
            <div class="row"><span class="k">execute_ruby</span>
              <span id="adm-ruby"></span></div>
            <div class="row"><span class="k">Sesiones activas</span>
              <span id="adm-sessions"></span></div>
            <div class="row"><span class="k">Almacén de clientes</span>
              <span id="adm-store"></span></div>
            <div class="row"><span class="k">Clientes</span>
              <span id="adm-clients"></span></div>
          </div>
          <div class="card">
            <h2>Administración — auditoría</h2>
            <div class="row"><span class="k">Registro</span>
              <span id="adm-audit"></span></div>
            <div class="row"><span class="k">Cadena de hashes</span>
              <span id="adm-chain"></span></div>
            <div id="adm-tail" class="tail"></div>
          </div>
        </div>

        <div class="current">
          <span class="k" id="cur-label">Sin operación en curso</span>
          <span class="cmd" id="cur-cmd"></span>
          <button class="warn" id="btn-cancel"
            onclick="act('cancel_current')">Cancelar</button>
        </div>

        <div class="btns">
          <button onclick="act('start_tcp')">Iniciar TCP</button>
          <button class="danger" onclick="act('stop_tcp')">Detener TCP</button>
          <button onclick="act('start_http')">Iniciar LAN</button>
          <button class="danger" onclick="act('stop_http')">Detener LAN</button>
          <button onclick="act('ping')">Ping</button>
          <button onclick="act('clear_log')">Limpiar log</button>
        </div>

        <div id="log"></div>
        <footer>El botón Cancelar aborta la operación en curso y revierte el
        modelo (cancelación cooperativa). Se comprueba entre pasos de un batch
        y en el motor booleano.</footer>

        <script>
          function act(name) {
            if (window.sketchup) { sketchup.skmcp(name); }
          }
          function fmtUp(s) {
            if (s === null || s === undefined) { return '—'; }
            s = Math.floor(s);
            var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
            var sec = s % 60;
            return (h ? h + 'h ' : '') + (h || m ? m + 'm ' : '') + sec + 's';
          }
          function fmtTime(t) {
            var d = new Date(t * 1000);
            function p(v) { return (v < 10 ? '0' : '') + v; }
            return p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
          }
          function badge(on, txt) {
            return '<span class="badge ' + (on ? 'on' : 'off') + '">' +
              (on ? txt : txt) + '</span>';
          }
          window.SKMCP = {
            update: function (data) {
              document.getElementById('ver').textContent = 'v' + data.version;
              document.getElementById('tcp-state').innerHTML =
                badge(data.tcp.running, data.tcp.running ? 'ACTIVO' : 'DETENIDO');
              document.getElementById('tcp-port').textContent = data.tcp.port;
              // v1.6: el modo de autenticación es VISIBLE (un legado activo
              // tiene que verse en rojo en todo momento).
              var legacy = data.tcp.auth_mode === 'legacy_local';
              document.getElementById('tcp-auth').innerHTML =
                badge(!legacy, legacy ? 'LEGADO (sin autenticar)' : 'HMAC-SHA256 (v2)');
              document.getElementById('tcp-sessions').textContent =
                (data.tcp.sessions === undefined ? '—' : data.tcp.sessions) +
                ' / ' +
                (data.tcp.security_clients === undefined ? '—' : data.tcp.security_clients);
              document.getElementById('tcp-queue').textContent = data.tcp.queue;
              document.getElementById('tcp-uptime').textContent = fmtUp(data.tcp.uptime);
              document.getElementById('http-state').innerHTML =
                badge(data.http.running, data.http.running ? 'ACTIVO' : 'DETENIDO');
              document.getElementById('http-scheme').textContent =
                (data.http.scheme || 'http').toUpperCase();
              document.getElementById('http-port').textContent = data.http.port;
              document.getElementById('http-clients').textContent =
                data.http.clients === undefined ? '—' : data.http.clients;
              document.getElementById('http-uptime').textContent = fmtUp(data.http.uptime);
              document.getElementById('m-title').textContent = data.model.title;
              document.getElementById('m-ents').textContent =
                data.model.entities + ' / ' + data.model.selection;
              document.getElementById('m-layers').textContent =
                data.model.layers + (data.model.modified ? ' · sin guardar' : ' · guardado');
              var adm = data.admin || {};
              var admAuth = document.getElementById('adm-auth');
              var admRuby = document.getElementById('adm-ruby');
              var admSessions = document.getElementById('adm-sessions');
              var admStore = document.getElementById('adm-store');
              var admClients = document.getElementById('adm-clients');
              var admAudit = document.getElementById('adm-audit');
              var admChain = document.getElementById('adm-chain');
              var admTail = document.getElementById('adm-tail');
              if (!adm.booted) {
                admAuth.textContent = '—'; admRuby.textContent = '—';
                admSessions.textContent = '—'; admStore.textContent = '—';
                admClients.textContent = 'sin arrancar';
                admAudit.textContent = '—'; admChain.textContent = '—';
                admTail.innerHTML = '<span class="a">' +
                  String(adm.note || 'seguridad sin arrancar') + '</span>';
              } else if (adm.error) {
                admAuth.textContent = 'error'; admRuby.textContent = '—';
                admSessions.textContent = '—'; admStore.textContent = '—';
                admClients.textContent = '—';
                admAudit.textContent = '—'; admChain.textContent = '—';
                admTail.innerHTML = '<span class="e">' +
                  String(adm.error) + '</span>';
              } else {
                admAuth.textContent = adm.auth_mode;
                admRuby.innerHTML = badge(!adm.ruby_execute,
                  adm.ruby_execute ? 'ACTIVADO (riesgo)' : 'desactivado');
                admSessions.textContent = adm.sessions;
                admStore.innerHTML = badge(!adm.corrupt,
                  adm.corrupt ? 'CORRUPTO' : 'integro');
                var cl = (adm.clients || []).map(function (c) {
                  return (c.name || c.id) + ' (' + c.profile + ')' +
                    (c.revoked ? ' [revocado]' : '');
                });
                admClients.textContent = cl.length ? cl.join(', ') : 'ninguno';
                admAudit.innerHTML = badge(adm.audit_ok,
                  adm.audit_ok ? 'ACTIVO' : 'INACTIVO (dir. no escribible)');
                admChain.innerHTML = adm.audit_chain_valid === null ? '—' :
                  badge(adm.audit_chain_valid === true,
                    adm.audit_chain_valid === true ? 'VÁLIDA' : 'ROTA (intervención)');
                var tailHtml = '';
                (adm.audit_tail || []).forEach(function (e) {
                  var extra = '';
                  var d = e.data || {};
                  var keys = Object.keys(d);
                  if (keys.length) {
                    extra = ' ' + keys.map(function (k) {
                      return k + '=' + d[k];
                    }).join(' ');
                  }
                  tailHtml += '<div><span class="a">' +
                    String(e.ts || '').replace('T', ' ').replace('Z', '') +
                    '</span> <span class="e">' + String(e.event) + extra +
                    '</span></div>';
                });
                admTail.innerHTML = tailHtml ||
                  '<span class="a">(sin eventos de auditoría todavía)</span>';
              }
              var cur = data.tcp.current_command;
              document.getElementById('cur-label').textContent = cur ?
                'Ejecutando:' : 'Sin operación en curso';
              document.getElementById('cur-cmd').textContent = cur || '';
              var log = document.getElementById('log');
              var atEnd = log.scrollTop + log.clientHeight >= log.scrollHeight - 20;
              var html = '';
              (data.log || []).forEach(function (ev) {
                html += '<div class="ev ' + ev.kind + '"><span class="t">' +
                  fmtTime(ev.time) + '</span><span class="m">' +
                  String(ev.message).replace(/&/g, '&amp;')
                    .replace(/</g, '&lt;').replace(/>/g, '&gt;') +
                  '</span></div>';
              });
              log.innerHTML = html || '<div class="ev info"><span class="m">' +
                'Sin eventos todavía.</span></div>';
              if (atEnd) { log.scrollTop = log.scrollHeight; }
            }
          };
        </script>
      </body>
      </html>
    HTML
  end
end

# Comando MCP: abrir/cerrar el panel desde el cliente IA.
module SketchupMCP
  Commands.register('show_status_panel') do |args|
    if args['open'] == false
      SketchupMCP::StatusPanel.hide
      { shown: false }
    else
      SketchupMCP::StatusPanel.show
      {
        shown: true,
        note: 'Panel de estado abierto dentro de SketchUp ' \
              '(también en Extensiones → SketchUp MCP → Panel de estado).'
      }
    end
  end
end
