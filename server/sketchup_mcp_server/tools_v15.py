"""tools_v15.py — Herramientas de la v1.5: cancelación y panel de estado.

cancel_operation pide al plugin que aborte la operación larga en curso
(batch o booleana): el modelo se revierte con abort_operation y la llamada
original responde con un error de cancelación.

show_status_panel abre (o cierra) la ventana de estado dentro de SketchUp:
servidores, comando en curso con botón de cancelar, botones de control y
log de eventos en vivo.
"""

from __future__ import annotations

from typing import Any

from .bridge import bridge
from .core import mcp


@mcp.tool
def cancel_operation() -> dict[str, Any]:
    """Cancela la operación larga que el plugin está ejecutando ahora mismo.

    La cancelación es COOPERATIVA: el plugin la comprueba entre pasos de un
    run_batch y en los bucles del motor booleano (fases de cortes,
    clasificación y fusión). Al aplicarla revierte TODO el modelo al estado
    anterior (abort_operation, como un Ctrl+Z) y la herramienta original
    (p. ej. run_batch) termina con un error "Operación cancelada por el
    cliente" en lugar de su resultado.

    Úsala cuando el usuario pida parar, cancele una generación larga o
    cuando un batch vaya por un camino equivocado y quieras descartarlo
    entero en lugar de deshacer después. Si no hay ninguna operación en
    curso, no hace nada (lo informa en la respuesta).
    """
    return bridge.cancel_inflight()


@mcp.tool
def show_status_panel(open: bool = True) -> dict[str, Any]:
    """Abre (o cierra) el panel de estado del plugin dentro de SketchUp.

    El panel muestra en vivo: estado del servidor TCP local y del servidor
    LAN (HTTP/HTTPS), comando en curso con botón «Cancelar», botones para
    iniciar/detener servidores, ping y un log de los últimos eventos
    (comandos con su duración, errores, cancelaciones, conexiones).

    Args:
        open: True para abrir el panel, False para cerrarlo.
    """
    return bridge.call("show_status_panel", {"open": open})
