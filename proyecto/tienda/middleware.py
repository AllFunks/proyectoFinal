import re

from django.utils import timezone

from .models import VisitaDiaria

_BOTS = re.compile(r"bot|crawl|spider|slurp|preview|monitor|curl|wget|python", re.I)
_EXCLUIR = ("/admin", "/static", "/media", "/pagos/webhook", "/tareas", "/accounts")


def _cuenta(request, respuesta):
    if request.method != "GET" or respuesta.status_code != 200:
        return False
    if not respuesta.get("Content-Type", "").startswith("text/html"):
        return False
    if request.path.startswith(_EXCLUIR):
        return False
    if _BOTS.search(request.META.get("HTTP_USER_AGENT", "")):
        return False
    usuario = getattr(request, "user", None)
    return not (usuario and usuario.is_staff)


def contar_visitas(get_response):
    """Cuenta una visita por navegador por día (para la conversión en los indicadores)."""

    def middleware(request):
        respuesta = get_response(request)
        if _cuenta(request, respuesta):
            hoy = timezone.localdate().isoformat()
            if request.session.get("visita_dia") != hoy:
                request.session["visita_dia"] = hoy
                VisitaDiaria.sumar("visitas")
        return respuesta

    return middleware
