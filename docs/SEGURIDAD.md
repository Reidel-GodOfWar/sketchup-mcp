# Modelo de seguridad de SketchUp MCP (v1.6.0)

> Fase *Security Foundation* del ROADMAP (§6). Las políticas no negociables
> están en `AGENTS.md` §7; este documento describe CÓMO están implementadas
> y qué garantían — y qué no.

## Principio rector

**La seguridad se decide en el plugin Ruby**, inmediatamente antes de
ejecutar cada comando. Ocultar una herramienta en el servidor Python no
sirve: cualquier cliente con acceso al transporte puede escribir el
protocolo a mano. El servidor Python es una capa de comodidad; la frontera
está en Ruby.

## 1. Autenticación (protocolo v2)

Todos los transportes que despachan comandos exigen identidad. El TCP
local — que antes aceptaba a cualquiera — usa un handshake
desafío-respuesta:

```
cliente → servidor:  {"hello": {"version": 2, "client_id": "..."}}
servidor → cliente:  {"auth_challenge": {"nonce": "<128 bits>", ...}}
cliente → servidor: {"auth_response": {"nonce": "<propio>",
                                        "mac": "<HMAC-SHA256(secret,
                                        nonce_srv + nonce_cli)>"}}
servidor → cliente:  {"auth_ok": {"profile": "...", "permissions": [...]}}
```

A partir de ahí, **cada mensaje** viaja firmado con la clave de sesión
derivada (`HMAC(secret, nonces + "skmcp-session-v2")`) y una secuencia
monotónica:

```
{"id": 1, "seq": 7, "command": "add_box",
 "args": "<json crudo — el MAC cubre ESTOS bytes exactos>",
 "mac": "<HMAC-SHA256(clave, "cmd|7|1|add_box|{...}")>"}
```

Propiedades:

- El **secreto nunca viaja** ni aparece en logs, errores ni auditoría.
- **Anti-repetición**: `seq` estrictamente creciente; repetir un mensaje
  da `session_expired`. El handshake usa nonces frescos (repetir el
  handshake entero da un MAC inválido porque cambia el nonce del servidor).
- **Comparación en tiempo constante** (`OpenSSL.secure_compare`).
- **No authenticating = no despaching**: sin handshake, un servidor v1.6
  responde `auth_required` y corta. Límites: 3 fallos de MAC por conexión,
  16 sesiones concurrentes, 8 clientes TCP simultáneos, líneas de ≤10 MB,
  handshake con plazo de 15 s.
- Sesiones caducan tras 15 min de inactividad (12 h absolutas); el bridge
  re-autentica transparentemente.

El HTTP de la LAN mantiene el **token Bearer** (v1.4) + validación `Host`
anti DNS rebinding (v1.5.1) + TLS opcional (v1.5); la identidad la aporta
el **cliente vinculado** (`http_client_id`), que es quien determina los
permisos. Un token válido sin cliente vinculado solo llega a `/health`.

### Modo legado

Opt-in local, visible, registrado y desactivado por defecto
(`tcp_auth=legacy_local`). Acepta líneas v1 sin autenticar **solo en el
TCP local** y audita cada una como `auth.legacy`. Un valor corrupto en la
preferencia cae en `required` (fallo cerrado).

Los comandos v1 recibidos con la autenticación exigida (típicamente un
servidor Python < 1.6.0) se responden desde v1.6.2 con SU `id` y el
formato `{ok:false, error:...}` que un bridge antiguo entiende — el
mensaje de actualización llega al modelo IA en vez de un error críptico —
y se auditan como `auth.v1_rejected` antes de cortar la conexión.

## 2. Identidad: clientes y credenciales

Archivo: `.../sketchup_mcp/security/clients.json` (0600, escritura
atómica). Cada cliente: `id` estable, `name`, `profile`, `permissions`
extra sobre el perfil, `secret` (256 bits, hexadecimal), `revoked`.

- **Primer arranque**: se crea `default` (perfil `admin`) — la
  autenticación funciona de serie y el usuario ve su secreto bajo petición
  local (menú «Ver credenciales...»).
- **Ciclo de vida completo** desde el menú local: crear, cambiar perfil,
  regenerar secreto (rota sesiones), revocar (la identidad se conserva
  para auditoría; las sesiones activas se cortan al instante).
- **Fallo cerrado**: `clients.json` corrupto → nadie autentica hasta el
  restablecimiento local explícito (que respalda el archivo dañado como
  `.corrupt-<ts>`). Nunca se "repara" solo.

> Límite honesto del modelo: el secreto protege frente a **otros procesos
> sin acceso a tus archivos**. Un malware ejecutándose con tu usuario
> puede leer `clients.json` — como cualquier llave API local. La
> mitigación es periférica (permisos 0600, cliente por herramienta,
> revocación barata), no mágica.

**Autodescubrimiento local (v1.6.2, `server/credentials.py`):** sin
credenciales configuradas, el servidor MCP lee `clients.json` del mismo
usuario (mismas rutas que arriba, más `$SKETCHUP_MCP_SECURITY_DIR` para
tests/rutas personalizadas y, desde v1.10.1, el fallback
`~/.sketchup_mcp/security` —donde el plugin escribe cuando
`Sketchup.support_path` no está disponible o está vacío, p. ej.
SketchUp 2024 en Windows, issue #4—) y usa el cliente `default`
activo. No cambia el modelo: el secreto sigue sin viajar (firma el
desafío), lo explícito siempre gana, y leer un 0600 del propio usuario
no otorga nada nuevo.
Cubre el fallo de UX de v1.6.0/1.6.1: instalar y que todo tool-call
falle con «no tiene credenciales» aunque el almacén estuviera ahí.

## 3. Autorización central

Tabla única (`security.rb`, `Authz::PERMISSION_TABLE`) con el **permiso y
el riesgo de cada uno de los 98 comandos**. `Server#dispatch` la evalúa
antes de ejecutar y el `batch` la evalúa **paso a paso** (un observador no
puede colar un `add_box` dentro de un lote).

Permisos (`PERMISSIONS`, 17): `model.read` · `entity.read` ·
`geometry.create` · `geometry.modify` · `geometry.delete` ·
`geometry.boolean` · `scene.manage` · `materials.manage` ·
`measurements.read` · `measurements.manage` · `takeoff.calculate` ·
`files.read` · `files.export` · `files.overwrite` · `model.lifecycle` ·
`ruby.execute` · `security.manage`. Desde v1.7 `measurements.read`
ampara las siete herramientas de lectura de medición y el NUEVO
`measurements.manage` la escritura de clasificación/metadata
(modelador/editor/admin: el observador mide pero no clasifica);
`takeoff.calculate` queda reservado para v1.8.

Perfiles = conjuntos de permisos configurables: `observador`, `modelador`,
`editor`, `admin` (ver `MIGRACION_V160.md` §3). Un comando fuera de tabla
se deniega aunque exista un handler (fail closed: el test
`test_security_v16.rb` exige que la tabla cubra todos los comandos).

Las denegaciones son respuestas `{ok: false, denied: true, error: "Permiso
'geometry.create' requerido para 'add_box' (cliente 'x', perfil
'observador')..."}` — accionables, sin jerga interna.

## 4. `execute_ruby`

Doble puerta: permiso `ruby.execute` **y** activación local explícita
(preferencia estrictamente booleana; corrupta/no-booleana = bloqueado).
Cada llamada audita `code_sha256` + longitud, no el código. Sin sandbox:
advertimos en la UI y no prometemos contener código arbitrario.

## 5. Políticas de archivos

- Raíces de lectura (`file_roots_read`) y exportación
  (`file_roots_export`), separadas; por defecto el directorio del usuario,
  el temporal y la biblioteca de componentes. Preferencias tipo cadena
  con rutas absolutas separadas por `;`.
- Canonicalización + `File.realpath`: el objetivo resuelto debe quedar
  DENTRO de una raíz resuelta → traversal y symlinks que escapan quedan
  fuera.
- Sobrescribir un archivo existente exige `"overwrite": true` **y** el
  permiso `files.overwrite` (editor/admin). `save_model` (archivo propio)
  y `new_model`/`open_model` con descartes ya estaban protegidos desde
  v1.5.1.
- Cada denegación de ruta se audita (`file.denied`).

## 6. Auditoría

`.../security/audit/audit.jsonl`: JSONL versionado, **cadena de hashes**
(cada línea lleva `prev` y `hash = SHA-256(línea sin hash)`), rotación a
512 KB con 3 generaciones. Eventos: `auth.ok/rejected/legacy`,
`cmd.ok/error/cancelled/denied`, `sec.config` (cambios de modo legado,
gate de Ruby, vínculos HTTP), `client.*`, `ruby.executed/denied`,
`file.denied`. Filtro `scrub` elimina `secret/token/mac/key/password/code`
y trunca campos largos — **nunca hay secretos en el registro**.

La cadena es *tamper-evident*, no *tamper-proof*: detecta modificaciones
posteriores; no pretende resistir a un administrador del sistema con
acceso de escritura (la documentación lo dice explícitamente). Lectura
remota: herramientas `get_audit_log` / `export_audit_log` (permiso
`security.manage`), con `chain_valid` verificado en cada lectura.

## 7. Cadena de suministro

- `fastmcp` fijado a **4.1.8** desde v1.6.1 (2.14.3 tenía
  PYSEC-2026-2475/2476; sobre 3.2.0 pesaba GHSA-7xgj-8392-5q4r, cerrado
  con el salto vía Dependabot). La adaptación de structuredContent que
  se planeaba resultó innecesaria: una sonda del formato en el cable
  verificó `content` (JSON idéntico byte a byte) y `structuredContent`
  (misma estructura) entre 3.2.0 y 4.1.8 para las herramientas que
  devuelven dict y str, y la suite completa pasó en ambas versiones.
- `pip-audit` en CI (sin ignorancias vigentes desde v1.6.1); Dependabot
  activo (pip semanal, actions mensual).
- Cada Release publica **SBOM CycloneDX** (`sbom.cdx.json`, con el
  SHA-256 del `.rbz`) y `SHA256SUMS.txt`.

## 8. Superficie que NO protege (honestidad)

- Un **usuario malicioso con sesión en el equipo con SketchUp**: puede
  leer credenciales, manipular el modelo desde la UI, etc. Es su equipo.
- **SketchUp corriendo el comando con los privilegios del usuario**:
  `execute_ruby` activado es ejecución de código arbitraria — por eso es
  doble puerta.
- **Ataques de red al HTTP sin TLS**: documentados desde v1.5 — sin HTTPS
  el token es observable; TLS con `SKETCHUP_MCP_CAFILE` es lo recomendado
  y el plugin lo explica al activarlo.
- **La UI de SketchUp**: la gestión de credenciales es local por diseño;
  no existe (ni existirá) un comando remoto que revele o rote secretos.

## 9. Puntos de verificación rápida

| Qué | Dónde |
| --- | --- |
| Modo del TCP / sesiones / clientes | `get_server_status` → `tcp.auth_mode`, `tcp.sessions` |
| Auditoría activa y su ruta | `get_server_status` → `audit_ok`, `audit_path` |
| Gate de `execute_ruby` | `get_server_status` → `ruby_execute_enabled` |
| Tests unitarios de todo lo anterior | `ruby tests/test_security_v16.rb` (28 tests) |
| E2E de seguridad | `python -m unittest discover -s tests -p "test_e2e_v16.py"` |

---
*v1.6.0 · Ver `AGENTS.md` §7 (política), `MIGRACION_V160.md` (cómo
actualizar clientes) y `CHANGELOG.md` (detalle de cambios).*
