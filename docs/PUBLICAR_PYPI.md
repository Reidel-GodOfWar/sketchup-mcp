# Publicar `sketchup-mcp-server` en PyPI

El paquete ya está **listo y verificado** (`server/pyproject.toml`, versión
sincronizada con plugin y `.rbz`). Publicarlo en PyPI permite
`pip install sketchup-mcp-server` desde cualquier máquina. Solo puede
subirlo el propietario de la cuenta de PyPI (por seguridad, nunca compartas
tu token de PyPI con nadie; si lo hiciste, revócalo en pypi.org →
Account settings → API tokens).

## 1. Crear la cuenta (una sola vez)

1. Regístrate en <https://pypi.org/account/register/> (usa 2FA: es
   obligatorio para subir paquetes).
2. Verifica el correo.
3. Opcional pero recomendado: reserva el nombre de la organización
   «sketchup-mcp» en <https://pypi.org/manage/organizations/>.

## 2. Crear el API token (una sola vez)

1. En <https://pypi.org/manage/account/token/>, crea un token:
   - **Token name**: `sketchup-mcp-release`
   - **Scope**: `Entire account` (la primera vez; luego puedes limitarlo
     al proyecto).
2. Copia el token (`pypi-...`): **solo se muestra una vez**.

## 3. Compilar y subir

En Windows (PowerShell), desde la carpeta del repositorio:

```powershell
cd server

# 3.1 Herramientas de empaquetado (una sola vez)
python -m pip install --upgrade build twine

# 3.2 Compilar wheel + sdist (se crean en server/dist/)
python -m build

# 3.3 Verificación previa (metadatos y README válidos)
python -m twine check dist/*

# 3.4 Subir a PyPI (pedirá el token: usuario __token__,
#     contraseña = el token pypi-...)
python -m twine upload dist/*
```

En el paso 3.4, cuando pregunte:

- **Username**: `__token__`
- **Password**: pega el token `pypi-...`

También puedes pasar el token sin que te lo pregunte (cuidado con el
historial de la consola):

```powershell
python -m twine upload dist/* -u __token__ -p pypi-AQUI-EL-TOKEN
```

## 4. Verificar la publicación

```powershell
pip install sketchup-mcp-server
sketchup-mcp-server --version      # debe imprimir 1.5.0
```

Y en <https://pypi.org/project/sketchup-mcp-server/> debería verse el
README del paquete con el diagrama de arquitectura.

## 5. Versiones futuras

1. Actualiza `version` en `server/pyproject.toml` (y las sincronizadas:
   `plugin/sketchup_mcp.rb`, `scripts/build_rbz.sh`, `CHANGELOG.md`).
2. Borra `server/dist/` anterior, recompila y sube:
   PyPI **no permite resubir la misma versión** (ni siquiera para
   corregir): cualquier cambio exige subir `1.5.1`, `1.6.0`, etc.
3. Añade la entrada correspondiente en `CHANGELOG.md` y crea el Release de
   GitHub con los mismos números.

## Notas

- **Confianza (trusted publishing)**: alternativa moderna al token — en
  PyPI → *Publishing* puedes conectar el repositorio de GitHub para que
  una GitHub Action publique automáticamente en cada Release (sin tokens
  guardados). Si publicas a menudo, considéralo.
- **El nombre**: si `sketchup-mcp-server` estuviera ocupado (no lo está a
  día de hoy), el upload fallará con 403; habría que elegir otro nombre en
  `pyproject.toml`.
- **Wheel y sdist del repositorio**: cada Release de GitHub ya incluye
  ambos artefactos generados por la CI, por si quieres comparar.
