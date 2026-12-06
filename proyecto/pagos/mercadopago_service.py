"""Todo lo que habla con Mercado Pago vive aquí.

Las vistas no llaman al SDK directamente: usan estas funciones. Así, si un día
cambias de pasarela o de tipo de checkout, solo tocas este archivo.
"""
import uuid
from datetime import timedelta

import mercadopago
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from . import stock
from .models import Pedido

# Traducción de los estados de Mercado Pago a los estados del pedido.
# https://www.mercadopago.com.mx/developers/es/docs/checkout-pro/payment-notifications
ESTADOS_MP = {
    "approved": Pedido.Estado.PAGADO,
    "authorized": Pedido.Estado.EN_PROCESO,
    "pending": Pedido.Estado.PENDIENTE,  # p. ej. ficha de OXXO aún sin pagar
    "in_process": Pedido.Estado.EN_PROCESO,  # pago en revisión
    "in_mediation": Pedido.Estado.EN_PROCESO,
    "rejected": Pedido.Estado.RECHAZADO,
    "cancelled": Pedido.Estado.CANCELADO,
    "refunded": Pedido.Estado.REEMBOLSADO,
    "charged_back": Pedido.Estado.REEMBOLSADO,
}


class MercadoPagoError(Exception):
    pass


def _sdk():
    if not settings.MERCADOPAGO_ACCESS_TOKEN:
        raise MercadoPagoError(
            "Falta MERCADOPAGO_ACCESS_TOKEN. Revisa docs/pagos-mercadopago.md, paso 3."
        )
    return mercadopago.SDK(settings.MERCADOPAGO_ACCESS_TOKEN)


def _url_absoluta(nombre_url, **kwargs):
    return settings.SITE_URL.rstrip("/") + reverse(nombre_url, kwargs=kwargs)


def _fecha_mp(fecha):
    """Formato de fecha que pide Mercado Pago: 2026-12-06T18:30:00.000-06:00"""
    return timezone.localtime(fecha).isoformat(timespec="milliseconds")


def crear_preferencia(pedido):
    """Crea la "preferencia" de pago (el ticket que Mercado Pago le muestra al
    cliente) y devuelve la URL a la que hay que mandarlo."""
    items = [
        {
            "id": str(item.pk),
            "title": item.titulo,
            "quantity": item.cantidad,
            "unit_price": float(item.precio_unitario),
            "currency_id": "MXN",
        }
        for item in pedido.items.all()
    ]
    if not items:
        raise MercadoPagoError("El pedido no tiene artículos.")

    ref = str(pedido.referencia)
    datos = {
        "items": items,
        "payer": {"name": pedido.nombre, "email": pedido.email},
        # Con esto ligamos el pago de Mercado Pago con nuestro pedido.
        "external_reference": ref,
        "statement_descriptor": "CITADINO",
        "back_urls": {
            "success": _url_absoluta("pagos:resultado", referencia=ref),
            "pending": _url_absoluta("pagos:resultado", referencia=ref),
            "failure": _url_absoluta("pagos:resultado", referencia=ref),
        },
        "payment_methods": {
            # Meses sin intereses: hasta cuántas mensualidades ofrecer.
            "installments": settings.MERCADOPAGO_MAX_MENSUALIDADES,
            # Ej. ["ticket"] para quitar efectivo/OXXO, ["bank_transfer"] para SPEI.
            "excluded_payment_types": [
                {"id": t} for t in settings.MERCADOPAGO_EXCLUIR_TIPOS
            ],
        },
    }

    # Que no se pueda pagar con un apartado vencido: el link de pago caduca
    # junto con el apartado y la ficha de OXXO/SPEI dura lo mismo que le
    # guardamos las piezas.
    if pedido.reserva_vence:
        datos["expires"] = True
        datos["expiration_date_to"] = _fecha_mp(pedido.reserva_vence)
        datos["date_of_expiration"] = _fecha_mp(
            timezone.now() + timedelta(hours=settings.TIENDA_RESERVA_EFECTIVO_HORAS)
        )

    # Mercado Pago solo regresa solo al cliente (auto_return) y solo puede
    # avisarnos (notification_url) si el sitio está en internet con https.
    # En localhost el cliente regresa con el botón "Volver a la tienda".
    if settings.SITE_URL.startswith("https://"):
        datos["auto_return"] = "approved"
        datos["notification_url"] = _url_absoluta("pagos:webhook")

    respuesta = _sdk().preference().create(datos)
    if respuesta.get("status") not in (200, 201):
        raise MercadoPagoError(f"Mercado Pago respondió: {respuesta.get('response')}")

    preferencia = respuesta["response"]
    pedido.mp_preference_id = preferencia["id"]
    pedido.save(update_fields=["mp_preference_id", "actualizado"])

    # En modo prueba usamos sandbox_init_point si viene; si no, init_point.
    if settings.MERCADOPAGO_MODO_PRUEBA and preferencia.get("sandbox_init_point"):
        return preferencia["sandbox_init_point"]
    return preferencia["init_point"]


def sincronizar_pago(payment_id):
    """Pregunta a Mercado Pago por un pago y actualiza el pedido.

    Nunca confiamos en lo que llega en la URL o en el aviso: siempre volvemos
    a consultar el pago a Mercado Pago con nuestro token. Devuelve el pedido
    actualizado o None si el pago no es de esta tienda.
    """
    respuesta = _sdk().payment().get(payment_id)
    if respuesta.get("status") != 200:
        return None
    pago = respuesta["response"]

    try:
        referencia = uuid.UUID(str(pago.get("external_reference")))
    except ValueError:
        return None
    pedido = Pedido.objects.filter(referencia=referencia).first()
    if pedido is None:
        return None

    estado_mp = pago.get("status", "")
    nuevo_estado = ESTADOS_MP.get(estado_mp, pedido.estado)
    # Si el cliente intentó varias veces (p. ej. una tarjeta rechazada y luego
    # otra aprobada), un aviso viejo no debe "despagar" el pedido.
    if pedido.estado == Pedido.Estado.PAGADO and nuevo_estado != Pedido.Estado.REEMBOLSADO:
        if pedido.mp_payment_id and pedido.mp_payment_id != str(pago.get("id")):
            return pedido
    pedido.mp_payment_id = str(pago.get("id", payment_id))
    pedido.mp_status = estado_mp
    pedido.mp_status_detail = pago.get("status_detail", "") or ""
    pedido.mp_metodo = pago.get("payment_type_id", "") or ""
    pedido.estado = nuevo_estado
    pedido.save()
    return stock.al_cambiar_pago(pedido)
