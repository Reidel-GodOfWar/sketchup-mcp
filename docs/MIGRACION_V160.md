# Migración a v1.6.0 — Seguridad por defecto

La v1.6.0 (Security Foundation) **exige autenticación en todos los
transportes**. Esta guía lleva a tus clientes MCP del protocolo abierto
(v1.5.x) al autenticado (v2) sin perder trabajo.

¿La causa? Hasta v1.5.x, cualquier proceso del equipo podía conectarse al
TCP local (127.0.0.1:9871) y ejecutar los 89 comandos — borrar geometría,
abrir y guardar archivos, incluso ejecutar Ruby arbitrario (`execute_ruby`).
La v1.6 cierra eso: identidad por cliente, permisos por comando y
auditoría persistente. Ver `docs/SEGURIDAD.md` para el modelo completo.

---

## 1. Tras instalar el .rbz v1.6.0

Al primer arranque, el plugin crea **un cliente `default`** (perfil
`admin`) y guarda sus credenciales en:

- **Windows**: `%APPDATA%\SketchUp\SketchUp 202x\SketchUp\sketchup_mcp\security\clients.json`
- **macOS**: `~/Library/Application Support/SketchUp 202x/SketchUp/sketchup_mcp/security/clients.json`

El archivo tiene permisos restringidos (0600). Su secreto **nunca viaja por
la red**: se usa para firmar un desafío HMAC-SHA256.

## 2. Copia las credenciales a tu cliente MCP

**Desde la v1.6.2 esto es opcional en el caso habitual** (servidor MCP y
SketchUp en la misma máquina, mismo usuario): si no configuras nada, el
servidor encuentra solo el `clients.json` del plugin y usa su cliente
`default` — instalar y funcionar. Lo configurado explícitamente
(entorno/argumentos) siempre tiene prioridad.

Solo si tu cliente corre en otra máquina, bajo otro usuario, o quieres un
cliente con otro perfil: en SketchUp, **Extensiones → SketchUp MCP →
Seguridad y clientes → Ver credenciales de un cliente...** e introduce
`default`. Verás el secreto (también puedes leerlo de `clients.json`).

Configura tu cliente MCP (elige la forma que use tu herramienta):

**Variables de entorno** (recomendado):

```bash
SKETCHUP_MCP_CLIENT_ID=default
SKETCHUP_MCP_SECRET=<secreto de 64 caracteres hexadecimales>
```

**Argumentos de línea de comandos** (`sketchup-mcp-server`):

```bash
sketchup-mcp-server --sketchup-client-id default --sketchup-secret <secreto>
```

Ejemplo para Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "sketchup": {
      "command": "sketchup-mcp-server",
      "env": {
        "SKETCHUP_MCP_CLIENT_ID": "default",
        "SKETCHUP_MCP_SECRET": "el-secreto-que-te-mostró-SketchUp"
      }
    }
  }
}
```

Ya está. El handshake (desafío-respuesta, clave de sesión por conexión,
MAC por mensaje) es automático en el bridge: no hay que hacer nada más.

> **El servidor MCP y el plugin deben estar en la misma versión**: un
> servidor Python v1.5.x no sabe hablar el protocolo v2 (fallará con un
> error de handshake), y un plugin v1.5.x no acepta clientes v1.6.0 sin
> el modo legado. Actualiza ambos (el .whl y el .rbz de la misma Release).

## 3. Perfiles:dale a cada cliente lo justo

`default` tiene perfil **admin** (todo, incluido `execute_ruby` cuando lo
actives localmente). Para clientes IA recomendamos perfiles menores:
crea uno por herramienta y da a cada una lo que necesita.

| Perfil | Permisos |
| --- | --- |
| `observador` | Solo lectura: contexto, entidades, mediciones, capturas |
| `modelador` | + Crear/modificar geometría, booleanas, escenas, materiales, importar/exportar archivos nuevos |
| `editor` | + Eliminar geometría, ciclo de vida de documentos, sobrescribir archivos |
| `admin` | + `execute_ruby` (requiere además activación local) y auditoría |

Menú: **Seguridad y clientes → Crear cliente...** (elige id estable, p.
ej. `claude-desktop`), y copia su secreto al cliente correspondiente. El
perfil se puede cambiar en cualquier momento (**Cambiar perfil de un
cliente...**) y se aplica en la siguiente petición.

## 4. ¿Usabas el servidor HTTP de la LAN?

El token Bearer sigue siendo obligatorio, pero ya no basta: los comandos
del HTTP ejecutan con la identidad del **cliente vinculado**
(preferencia `http_client_id`).

- **Activar el HTTP desde el menú** crea y vincula automáticamente un
  cliente `lan` con perfil `editor` (menos privilegios que `admin`: la LAN
  es una superficie mayor que el loopback).
- Si tenías el HTTP activado y arranca solo: verás un aviso en el panel y
  `POST /command` responderá **403** con la explicación hasta que vincules
  (**Vincular cliente HTTP (LAN)...**).
- `GET /health` no necesita nada (diagnóstico) y sigue validando `Host`.

## 5. Modo legado: solo para la transición

Si necesitas que un cliente v1.5.x siga funcionando unos minutos/días
**mientras lo actualizas**:

**Seguridad y clientes → Modo legado TCP: DESACTIVADO — activar (no
recomendado)**

- Es **opt-in explícito, local y registrado**: cada comando anónimo queda
  en la auditoría como `auth.legacy`.
- Solo afecta al TCP local (el HTTP siempre exige token + cliente).
- **Desactívalo en cuanto termines la migración** (misma opción de menú).
- Nunca se reactiva solo: ni tras actualizaciones ni tras corromperse una
  preferencia (fallo cerrado).

## 6. `execute_ruby`

Doble puerta desde v1.6.0:

1. El **cliente** necesita el permiso `ruby.execute` (solo `admin`).
2. El **usuario** debe activarlo localmente con confirmación:
   **Seguridad y clientes → execute_ruby: BLOQUEADO — activar (modo
   desarrollador)**.

Cada ejecución queda auditada con el hash SHA-256 del código (no el código
completo). No hay sandbox real: no lo actives salvo necesidad, y para
casos recurrentes mira las recetas de `docs/RECETAS_RUBY.md`.

## 7. Auditoría y archivos

- **Registro**: `.../sketchup_mcp/security/audit/audit.jsonl` — eventos
  estructurados encadenados con hashes (tamper-evident), rotación por
  tamaño, sin secretos jamás. Consulta con la herramienta `get_audit_log`
  (perfil admin) o expórtalo desde el menú.
- **Archivos**: leer (`open_model`, `import_file`, `load_component`) y
  escribir (`save_model_as`, `export_model`, `save_component`) solo dentro
  de **raíces permitidas** (por defecto tu directorio de usuario y las
  temporales; configurables con las preferencias `file_roots_read` y
  `file_roots_export`, rutas separadas por `;`). Sobrescribir un archivo
  existente exige `"overwrite": true` **y** el permiso `files.overwrite`.

## 8. Chequeo rápido

| Síntoma | Causa | Arreglo |
| --- | --- | --- |
| «...no tiene credenciales» | Falta `SKETCHUP_MCP_CLIENT_ID/SECRET` | §2 |
| «Cliente desconocido o revocado» | Id borrado o mal copiado | Ver menú; crea de nuevo |
| «MAC inválida» | Secreto incorrecto o mezcla de versiones | Regenera secreto o copia bien |
| 403 en `POST /command` con token válido | HTTP sin cliente vinculado | §4 |
| «Permiso 'X' requerido» | El perfil del cliente no incluye X | §3 (cambiar perfil) |
| «execute_ruby está BLOQUEADO» | Gate local desactivado | §6 |
| «Ruta fuera de las raíces» | Política de archivos | §7 |

---

*Versión del documento: v1.6.0 — ver `docs/SEGURIDAD.md` (modelo),
`AGENTS.md` §7 (políticas) y `CHANGELOG.md` (cambios concretos).*
