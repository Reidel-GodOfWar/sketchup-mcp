# Publicar en Extension Warehouse y firmar el `.rbz`

> **Importante — por seguridad.** La firma de un `.rbz` **solo la puede
> emitir Trimble** desde tu propia cuenta de desarrollador: no existe una
> herramienta de firma local, y nadie más debería entrar en tu cuenta
> (nunca compartas su contraseña; si ya lo hiciste, cámbiala ahora mismo).
> Esta guía te lleva de la mano para hacerlo tú en ~15 minutos.

Por qué firmar: un `.rbz` distribuido fuera del Extension Warehouse aparece
en SketchUp como *unsigned / sin firmar*. Con la política de carga por
defecto (*Unrestricted*) funciona igual y el aviso es puramente
informativo, pero firmando consigues que:

- no aparezca el aviso al instalar,
- cargue sin confirmación con la política *Approve Unidentified Extensions*,
- sea el único que carga con la política más restrictiva (*Identified
  Extensions Only*),
- y, si además lo publicas, cualquier usuario de SketchUp pueda encontrarlo
  e instalarlo desde el Extension Manager.

## 0. Requisitos previos

- El `.rbz` de la última versión: descárgalo de
  [Releases](https://github.com/Reidel-GodOfWar/sketchup-mcp/releases)
  (p. ej. `sketchup_mcp_plugin-1.6.0.rbz`) o genera uno fresco con
  `bash scripts/build_rbz.sh dist`.
- Una cuenta en Trimble (la misma que usas para SketchUp) y acceso a tu
  correo (llegan correos de verificación).
- Navegador de escritorio (el portal de desarrollador funciona mejor así).

## 1. Crear la cuenta de desarrollador

1. Entra en <https://extensions.sketchup.com> y pulsa **Sign in**
   (arriba a la derecha) con tu cuenta de Trimble.
2. Ve a <https://extensions.sketchup.com/application> y rellena la
   **solicitud de desarrollador**:
   - **Developer name**: `Reidel Alcantara Castellano`
   - **Email**: el de tu cuenta de Trimble
   - Acepta los términos del Extension Warehouse.
3. Trimble revisa la solicitud **manualmente** (suele tardar de horas a
   1–2 días laborables). Recibirás un correo cuando la aprueben.
   Hasta entonces el portal de subida no se desbloquea.

## 2. (Solo firma) Firmar el `.rbz` sin publicarlo

Si lo único que quieres es eliminar el aviso de «sin firma»:

1. Entra (con la cuenta ya aprobada) en
   <https://extensions.sketchup.com/extension/sign>.
2. Sube el `.rbz` de la Release (p. ej. `sketchup_mcp_plugin-1.6.0.rbz`).
3. Deja **sin marcar** la opción de cifrado (`.rbe`): nuestro `.rb` raíz
   nunca se cifra y el código usa `require` estándar; cifrar exigiría
   migrar a `Sketchup.require` sin beneficio para un proyecto MIT abierto.
4. Trimble analiza el paquete, le **inyecta un archivo de firma** y te
   devuelve el `.rbz` firmado para descargar.
5. Instala ese `.rbz` firmado: el aviso desaparece.

⚠️ La firma cubre el contenido **exacto** del paquete: cualquier cambio de
código (incluso de un carácter) exige reempaquetar y volver a firmar. Por
eso, en la práctica, lo habitual es firmar solo las versiones publicadas.

## 3. (Recomendado) Publicar la extensión en el Extension Warehouse

Publicar además la hace instalable/searchable desde dentro de SketchUp:

1. Entra en <https://extensions.sketchup.com/developer/extensions> y pulsa
   **Upload an Extension**.
2. Sube el `.rbz`. El portal valida estructura y compatibilidad.
3. Rellena la ficha (textos listos para copiar más abajo):
   - **Name**: `SketchUp MCP — IA para modelar`
   - **Description**: (ver plantilla)
   - **Tags**: `mcp`, `ai`, `automation`, `modeling`, `ruby`
   - **Categories**: *Automation / Tools* y *3D Modeling*
   - **Supported versions**: SketchUp 2024 y 2026 (el plugin usa solo API
     estable; 2017+ funcionaría, pero declaramos lo probado).
   - **Price**: Free.
4. Sube **imágenes** (capturas del plugin funcionando: el menú, el panel de
   estado, una conversación con la IA modelando). Mínimo 1 imagen; 3–5
   rinden mejor.
5. Enlaza el repositorio (<https://github.com/Reidel-GodOfWar/sketchup-mcp>)
   como soporte/homepage.
6. Envía a revisión. Trimble comprueba que la extensión carga sin errores,
   que no rompe sus políticas y que los metadatos son correctos (típicamente
   días). Si piden cambios, te llegan por correo; corrige y reenvía.
7. Al aprobarse, la extensión queda **publicada y firmada**: los usuarios la
   instalan desde *Extension Manager → Discover Extensions* buscando
   «SketchUp MCP», y el aviso de firma desaparece.

## Plantilla de descripción (copiar/pegar)

> **SketchUp MCP — Controla SketchUp con lenguaje natural**
>
> Conecta SketchUp Pro con cualquier cliente de IA compatible con MCP
> (Model Context Protocol): Claude Desktop, opencode, Zed, Cursor...
> Dile «construye una casa de dos plantas con porche» y la IA crea la
> geometría en tu modelo real, con todo deshacible (Ctrl+Z).
>
> - 90 herramientas de modelado: primitivas, extrusiones, mover/rotar/
>   escalar, grupos, componentes, capas y materiales.
> - Operaciones booleanas (unión/resta/intersección) con motor propio en
>   Ruby puro: huecos de puertas y ventanas en un paso.
> - Plantillas paramétricas (casa, edificio, mesa, silla, escalera...),
>   matrices de copias, cotas, secciones, estilos y sombras.
> - Panel de estado en vivo con log y botón de cancelación de operaciones
>   largas.
> - Control local (127.0.0.1) o desde la LAN con token y HTTPS.
>
> Requiere: SketchUp Pro 2024+ (Windows/macOS) y Python 3.10+ para el
> servidor MCP (open source, MIT): github.com/Reidel-GodOfWar/sketchup-mcp

## Preguntas rápidas

- **¿Cuesta dinero?** No: publicar y firmar es gratis.
- **¿Puedo mantener también el .rbz en GitHub?** Sí; muchas extensiones
  distribuyen por ambos canales. La versión de GitHub simplemente seguirá
  mostrando el aviso de «sin firma».
- **¿Mi código deja de ser MIT?** No: tú decides la licencia al publicar;
  el nuestro sigue siendo MIT y el código sigue público en GitHub.
- **¿Y el aviso de «extensión sin firma» mientras tanto?** Es seguro
  aceptarlo: el código es abierto y auditable en el repositorio.

## Nota sobre `execute_ruby` (v1.6)

El plugin incluye `execute_ruby` (herramienta que usa `eval`) para flujos
avanzados. Desde la v1.6 está **deshabilitado por defecto** y tras dos
puertas (permiso del cliente `ruby.execute` + activación local del usuario
con advertencia de que no existe sandbox real). Antes de publicar un RBZ
en el Extension Warehouse conviene revisar la política vigente de Trimble
sobre extensiones con `eval`; la herramienta puede eliminarse del paquete
de producción sin afectar al resto (el resto del plugin no usa `eval`).
