"""test_credentials.py — Unit tests del descubrimiento local de
credenciales (v1.6.2; v1.10.1: fallback ~/.sketchup_mcp/security).

Cubre: preferencia del cliente 'default', salto de revocados, validación
del secreto (64 hex), robustez ante JSON roto/ausente, orden de búsqueda
(SKETCHUP_MCP_SECURITY_DIR primero) y el fallback del plugin en
~/.sketchup_mcp/security (issue #4: es donde escribe security.rb cuando
Sketchup.support_path no está disponible). El escenario E2E completo
(servidor MCP real sin credenciales configuradas → autodescubrimiento
contra el mock) está en test_e2e_v162.py.

Hermético: Path.home() se parchea a un directorio temporal para que el
almacén real del desarrollador (~/.sketchup_mcp/security) nunca afecte
al resultado de los tests.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.join(os.path.dirname(TESTS_DIR), "server")
sys.path.insert(0, SERVER_DIR)

from sketchup_mcp_server.credentials import (  # noqa: E402
    CLIENTS_FILE,
    _candidate_dirs,
    _valid_secret,
    discover_local_credentials,
)


def _secret() -> str:
    return secrets.token_hex(32)


def _write_store(directory: str, clients: list[dict]) -> None:
    """Escribe un clients.json como el del plugin en `directory`."""
    Path(directory, CLIENTS_FILE).write_text(
        json.dumps({"clients": clients}), encoding="utf-8")


class TestDiscovery(unittest.TestCase):
    def setUp(self):
        self._old_env = os.environ.get("SKETCHUP_MCP_SECURITY_DIR")
        self.dir = tempfile.mkdtemp(prefix="skmcp-creds-test-")
        os.environ["SKETCHUP_MCP_SECURITY_DIR"] = self.dir
        # v1.10.1: aislamiento del almacén home del desarrollador; el
        # fallback ~/.sketchup_mcp/security no debe colarse en los tests
        # que asumen "nada más encontrable" (issue #4).
        self.home = tempfile.mkdtemp(prefix="skmcp-creds-home-")
        patcher = mock.patch.object(Path, "home",
                                    return_value=Path(self.home))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.home, True)

    def tearDown(self):
        if self._old_env is None:
            os.environ.pop("SKETCHUP_MCP_SECURITY_DIR", None)
        else:
            os.environ["SKETCHUP_MCP_SECURITY_DIR"] = self._old_env

    # ------------------------------------------------------------------

    def test_finds_default_client(self):
        _write_store(self.dir, [
            {"id": "otro", "secret": _secret(), "profile": "observador"},
            {"id": "default", "secret": _secret(), "profile": "admin"},
        ])
        cid, secret = discover_local_credentials()
        self.assertEqual(cid, "default")
        self.assertTrue(_valid_secret(secret))

    def test_falls_back_to_first_active_without_default(self):
        sec = _secret()
        _write_store(self.dir, [
            {"id": "revoked-one", "secret": _secret(), "revoked": True},
            {"id": "opencode", "secret": sec, "profile": "modelador"},
        ])
        cid, secret = discover_local_credentials()
        self.assertEqual((cid, secret), ("opencode", sec))

    def test_all_revoked_returns_none(self):
        _write_store(self.dir, [
            {"id": "default", "secret": _secret(), "revoked": True},
        ])
        self.assertIsNone(discover_local_credentials())

    def test_invalid_secret_returns_none(self):
        _write_store(self.dir, [
            {"id": "default", "secret": "no-es-hexadecimal-64!"},
        ])
        self.assertIsNone(discover_local_credentials())

    def test_missing_store_returns_none(self):
        # Directorio válido sin clients.json (p. ej. recién creado).
        self.assertIsNone(discover_local_credentials())

    def test_broken_json_returns_none(self):
        Path(self.dir, CLIENTS_FILE).write_text(
            "{esto no es json", encoding="utf-8")
        self.assertIsNone(discover_local_credentials())

    def test_wrong_shape_returns_none(self):
        Path(self.dir, CLIENTS_FILE).write_text(
            json.dumps({"clients": "no-una-lista"}), encoding="utf-8")
        self.assertIsNone(discover_local_credentials())

    def test_env_dir_has_priority(self):
        other = tempfile.mkdtemp(prefix="skmcp-creds-other-")
        self.addCleanup(shutil.rmtree, other, True)
        first = _secret()
        _write_store(self.dir, [{"id": "default", "secret": first}])
        _write_store(other, [{"id": "otro", "secret": _secret()}])
        cid, secret = discover_local_credentials()
        self.assertEqual((cid, secret), ("default", first))

    def test_secret_validation(self):
        self.assertTrue(_valid_secret(secrets.token_hex(32)))
        self.assertFalse(_valid_secret("ab" * 31))   # 62 chars
        self.assertFalse(_valid_secret("zz" * 32))   # 64 no-hex
        self.assertFalse(_valid_secret(None))
        self.assertFalse(_valid_secret(42))

    def test_candidate_dirs_start_with_env(self):
        dirs = _candidate_dirs()
        self.assertTrue(dirs)
        self.assertEqual(dirs[0], Path(self.dir))

    # ------------------------------------------------------------------
    # v1.10.1 (issue #4): fallback ~/.sketchup_mcp/security del plugin
    # ------------------------------------------------------------------

    def _home_store(self) -> Path:
        """Crea ~/.sketchup_mcp/security (en el home parcheado) y devuelve
        la ruta del directorio de seguridad."""
        sec = Path(self.home, ".sketchup_mcp", "security")
        sec.mkdir(parents=True, exist_ok=True)
        return sec

    def test_home_fallback_in_candidate_dirs(self):
        # Sin APPDATA ni macOS, el único candidato tras el env es el
        # fallback del plugin cuando existe.
        sec = self._home_store()
        dirs = _candidate_dirs()
        self.assertIn(sec, dirs)
        self.assertEqual(dirs[0], Path(self.dir))

    def test_home_fallback_not_listed_when_absent(self):
        # El fallback solo entra si existe: sin él, los candidatos no
        # incluyen rutas fantasma.
        dirs = _candidate_dirs()
        self.assertNotIn(Path(self.home, ".sketchup_mcp", "security"), dirs)

    def test_discovers_store_in_home_fallback(self):
        # Issue #4: el env dir existe pero SIN almacén; el plugin (p. ej.
        # SketchUp 2024 con support_path vacío) escribió clients.json en
        # ~/.sketchup_mcp/security → el servidor debe descubrirlo.
        sec = self._home_store()
        _write_store(str(sec), [{"id": "default", "secret": _secret()}])
        cid, secret = discover_local_credentials()
        self.assertEqual(cid, "default")
        self.assertTrue(_valid_secret(secret))

    def test_env_dir_wins_over_home_fallback(self):
        # Prioridad: el almacén del env dir gana al fallback home.
        first = _secret()
        _write_store(self.dir, [{"id": "default", "secret": first}])
        _write_store(str(self._home_store()), [{"id": "otro", "secret": _secret()}])
        cid, secret = discover_local_credentials()
        self.assertEqual((cid, secret), ("default", first))

    def test_home_fallback_rejects_invalid_store(self):
        # La misma validación aplica al fallback: JSON roto → None.
        sec = self._home_store()
        Path(sec, CLIENTS_FILE).write_text("{no es json", encoding="utf-8")
        self.assertIsNone(discover_local_credentials())


if __name__ == "__main__":
    unittest.main()
