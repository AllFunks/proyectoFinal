"""Correos al cliente y a la tienda.

Si el envío falla (sin internet, clave mal puesta), el pedido NO se rompe:
se registra el error y se puede reenviar desde el admin.
"""
import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from .models import Pedido

log = logging.getLogger(__name__)


def _enviar(asunto, plantilla, contexto, para):
    contexto = {**contexto, "sitio": settings.SITE_URL.rstrip("/")}
    texto = render_to_string(f"pagos/correos/{plantilla}.txt", contexto)
    html = render_to_string(f"pagos/correos/{plantilla}.html", contexto)
    correo = EmailMultiAlternatives(asunto, texto, settings.DEFAULT_FROM_EMAIL, para)
    correo.attach_alternative(html, "text/html")
    try:
        correo.send()
        return True
    except Exception:  # noqa: BLE001 - un correo nunca debe tumbar un pago
        log.exception("No se pudo enviar el correo «%s» a %s", asunto, para)
        return False


def _contexto(pedido):
    return {
        "pedido": pedido,
        "items": list(pedido.items.all()),
        "numero": pedido.referencia.hex[:8].upper(),
        "url_pedido": settings.SITE_URL.rstrip("/")
        + reverse("pagos:resultado", kwargs={"referencia": pedido.referencia}),
    }


def confirmar_compra(pedido):
    """Correo «Recibimos tu pago» (una sola vez por pedido) + aviso a la tienda."""
    if pedido.estado != Pedido.Estado.PAGADO:
        return False
    # Lo "apartamos" primero para que el aviso de Mercado Pago y el regreso del
    # cliente, si llegan al mismo tiempo, no manden dos correos.
    ahora = timezone.now()
    if not Pedido.objects.filter(pk=pedido.pk, correo_confirmacion__isnull=True).update(correo_confirmacion=ahora):
        return False
    pedido.correo_confirmacion = ahora
    ctx = _contexto(pedido)
    ok = _enviar(f"Tu pedido Citadino {ctx['numero']} está confirmado", "confirmacion", ctx, [pedido.email])
    if not ok:
        Pedido.objects.filter(pk=pedido.pk).update(correo_confirmacion=None)
        pedido.correo_confirmacion = None
    if settings.TIENDA_EMAIL_AVISOS:
        _enviar(f"Nuevo pedido pagado {ctx['numero']} · ${pedido.total:,.2f}", "aviso_tienda", ctx,
                [settings.TIENDA_EMAIL_AVISOS])
    return ok


def avisar_envio(pedido):
    """Correo «Tu pedido va en camino» con paquetería y guía."""
    ctx = _contexto(pedido)
    return _enviar(f"Tu pedido Citadino {ctx['numero']} va en camino", "envio", ctx, [pedido.email])
