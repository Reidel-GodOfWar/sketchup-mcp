"""test_plugin_load.py — Test de regresión del issue #1.

Reproduce la cadena de carga real del plugin en SketchUp Pro 2024:

    sketchup_mcp.rb (punto de entrada, instalado por el .rbz)
      → Sketchup.register_extension(...)          [extensions.rb:197]
      → require('.../sketchup_mcp/main')           [SÍNCRONO, dentro del
      → main.rb consulta SketchupMCP.loaded?        módulo todavía en
                                                     definición]

El bug original (v1.0.0): `loaded?` se definía DESPUÉS de
register_extension, así que main.rb explotaba con
`NoMethodError (undefined method 'loaded?' for SketchupMCP:Module)`.

Este test verifica:
  1. Que una carga fresca de la cadena completa no lanza NoMethodError.
  2. Que el bootstrap se ejecuta exactamente una vez (idempotencia).
  3. Que la re-evaluación del punto de entrada no duplica el arranque.
  4. Que el servidor queda escuchando en el puerto configurado.

Se ejecuta en un subproceso Ruby aparte para garantizar estado fresco
(nada compartido con el mock de los tests E2E).
"""

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
RUBY = os.environ.get("RUBY_BIN", "ruby")

sys.path.insert(0, TESTS_DIR)
import sec_helper  # noqa: E402  (PLUGIN_VERSION, v1.10.1)
MOCK_PORT = 9879  # puerto propio para no chocar con los demás tests

# Runner mínimo: define los stubs de la API de SketchUp, carga el punto
# de entrada real del plugin y reporta el resultado por JSON en stdout.
RUNNER = r"""
require 'json'
require 'socket'

this_dir = ARGV[0]
plugin_dir = File.expand_path(File.join(this_dir, '..', 'plugin'))
$plugin_dir = plugin_dir
# Los stubs de sketchup.rb / extensions.rb viven en tests/stubs/.
$LOAD_PATH.unshift(File.join(this_dir, 'stubs'))
$LOAD_PATH.unshift(plugin_dir)

# --- Stubs mínimos de la API de SketchUp ------------------------------
module Sketchup
  REGISTERED = []
  def self.register_extension(ext, enable)
    # COMPORTAMIENTO CLAVE: SketchUp carga la extensión de forma SÍNCRONA
    # cuando está habilitada (extensions.rb:197 → require). Es lo que
    # provocó el issue #1 (NoMethodError `loaded?').
    REGISTERED << ext
    return true unless enable
    require(File.join($plugin_dir, 'sketchup_mcp', 'main'))
    true
  end
  def self.active_model; $model_stub; end
  def self.read_default(section, key); $defaults[[section, key]]; end
  def self.write_default(section, key, value); $defaults[[section, key]] = value; end
  def self.version; '2024.0'; end
  def self.send_action(id); true; end
end

module UI
  MESSAGES = []
  def self.messagebox(msg, type = 0); MESSAGES << msg; nil; end
  def self.inputbox(prompts, defaults, title); [defaults[0].to_s]; end
  def self.menu(name); MenuStub.new; end
  def self.start_timer(interval, repeat = false, &block)
    Thread.new { sleep interval; block.call } unless repeat
  end
  def self.stop_timer(id); end
end

class MenuStub
  def add_submenu(name); self; end
  def add_item(name, &block); self; end
  def add_separator; self; end
end

class SketchupExtension
  attr_reader :load_path
  def initialize(name, path); @load_path = path; end
  def description=(d); end
  def version=(v); @version = v; end
  def creator=(c); end
  def copyright=(c); end
  def version; @version; end
end

# Modelo mínimo: bootstrap no dibuja nada, pero start_operation sí corre.
class ModelStub
  def start_operation(name, disable = false); true; end
  def commit_operation; true; end
  def abort_operation; true; end
end
$model_stub = ModelStub.new
$defaults = {}

port = ARGV[1].to_i
$defaults[['sketchup_mcp', 'port']] = port
$defaults[['sketchup_mcp', 'autostart']] = true

report = { ok: false, errors: [] }

begin
  # Carga fresca de la cadena completa (lo que hace SketchUp al arrancar).
  require File.join(plugin_dir, 'sketchup_mcp.rb')

  report[:ok] = SketchupMCP.loaded?
  report[:loaded] = SketchupMCP.loaded?
  report[:server_running] = SketchupMCP.server && SketchupMCP.server.running
  report[:server_port] = SketchupMCP.server && SketchupMCP.server.port
  report[:commands] = SketchupMCP::Commands.names.length
  report[:ext_version] = SketchupMCP::EXTENSION_LOADER.version
  report[:ext_registered] = !Sketchup::REGISTERED.empty?
  # v1.6: el bootstrap de seguridad crea el cliente 'default' la primera vez.
  report[:security_clients] = SketchupMCP::Security.store.clients.length
  report[:security_corrupt] = SketchupMCP::Security.store.corrupt

  # Re-evaluar el punto de entrada (idempotencia, p. ej. load manual).
  server_before = SketchupMCP.server
  $VERBOSE = nil
  load File.join(plugin_dir, 'sketchup_mcp.rb')
  report[:same_server_after_reload] = SketchupMCP.server.equal?(server_before)
  report[:still_loaded_after_reload] = SketchupMCP.loaded?
rescue StandardError, ScriptError => e
  report[:errors] << "#{e.class}: #{e.message}"
  report[:backtrace] = e.backtrace.to_a.first(6)
end

puts JSON.generate(report)
"""


class TestPluginLoadChain(unittest.TestCase):
    """Regresión issue #1: NoMethodError `loaded?` en SketchUp 2024."""

    @classmethod
    def setUpClass(cls):
        cls.runner_path = os.path.join("/tmp", "plugin_load_runner.rb")
        with open(cls.runner_path, "w", encoding="utf-8") as f:
            f.write(RUNNER)
        # Puerto libre para la primera carga
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            cls.port = s.getsockname()[1]

    def _run_runner(self, port):
        # v1.6: directorio de seguridad aislado para esta carga (el plugin
        # crea allí su cliente 'default'; nunca ensucia el HOME real).
        sec_dir = tempfile.mkdtemp(prefix="skmcp-plugin-load-")
        env = dict(os.environ)
        env["SKETCHUP_MCP_SECURITY_DIR"] = sec_dir
        try:
            proc = subprocess.run(
                [RUBY, self.runner_path, TESTS_DIR, str(port)],
                capture_output=True,
                text=True,
                timeout=60,
                env=env,
            )
        finally:
            shutil.rmtree(sec_dir, ignore_errors=True)
        return proc

    def test_fresh_load_no_nomethoderror(self):
        """La carga fresca completa no lanza NoMethodError ni ningún error."""
        proc = self._run_runner(self.port)
        self.assertEqual(
            proc.returncode, 0,
            f"El runner falló:\n{proc.stdout}\n{proc.stderr}",
        )
        # La última línea no vacía de stdout es el reporte JSON.
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertTrue(lines, f"El runner no produjo salida: {proc.stderr}")
        report = json.loads(lines[-1])
        self.assertEqual(
            report.get("errors"), [],
            f"Errores durante la carga: {report.get('errors')} "
            f"backtrace: {report.get('backtrace')}",
        )
        self.assertTrue(report.get("loaded"), "loaded? devolvió false")
        self.assertTrue(report.get("ext_registered"),
                        "register_extension no fue llamado")
        # v1.6: seguridad bootstrapeada con el cliente 'default' y sin corrupción.
        self.assertGreaterEqual(report.get("security_clients"), 1,
                                "el arranque no creó el cliente default")
        self.assertFalse(report.get("security_corrupt"),
                         "el almacén recién creado no puede estar corrupto")
        self.assertEqual(report.get("ext_version"), sec_helper.PLUGIN_VERSION)

    def test_bootstrap_starts_server_on_configured_port(self):
        """El servidor arranca solo en el puerto guardado (autostart)."""
        # Puerto propio para esta ejecución (el runner abre el servidor).
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        proc = self._run_runner(port)
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        report = json.loads(lines[-1])
        self.assertEqual(report.get("errors"), [])
        self.assertTrue(report.get("server_running"),
                        "El servidor no quedó activo tras el bootstrap")
        self.assertEqual(report.get("server_port"), port)

    def test_reload_is_idempotent(self):
        """Re-evaluar el entry point no duplica arranques ni rompe estado."""
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        proc = self._run_runner(port)
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        report = json.loads(lines[-1])
        self.assertEqual(report.get("errors"), [])
        self.assertTrue(report.get("same_server_after_reload"),
                        "La re-carga recreó el servidor (no idempotente)")
        self.assertTrue(report.get("still_loaded_after_reload"),
                        "El estado de carga se perdió tras re-cargar")


if __name__ == "__main__":
    unittest.main(verbosity=2)
