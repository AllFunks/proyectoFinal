"""Todo lo que habla con Mercado Pago vive aquí.

Usamos Checkout Pro con la **API de Orders** (la recomendada por Mercado Pago;
la API de Preferences quedó como "legacy").
https://www.mercadopago.com.mx/developers/es/docs/checkout-pro-orders/overview

Las vistas no llaman al SDK directamente: usan estas funciones. Así, si un día
cambias de pasarela o de tipo de checkout, solo tocas este archivo.
"""
import uuid
from datetime import timedelta

import mercadopago
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from . import correos, stock
from .models import Pedido

# Traducción de los estados de una order de Mercado Pago a los del pedido.
# https://www.mercadopago.com.mx/developers/es/docs/checkout-pro-orders/payment-management/status/order-status
ESTADOS_MP = {
    "created": Pedido.Estado.PENDIENTE,  # aún no paga (o ficha de OXXO sin pagar)
    "action_required": Pedido.Estado.PENDIENTE,
    "processing": Pedido.Estado.EN_PROCESO,  # en revisión
    "processed": Pedido.Estado.PAGADO,
    "failed": Pedido.Estado.RECHAZADO,
    "canceled": Pedido.Estado.CANCELADO,  # cancelada o vencida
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


def _monto(valor):
    """La API de Orders pide los montos como texto con 2 decimales."""
    return f"{valor:.2f}"


def _duracion_iso(delta):
    """Duración en formato ISO 8601 que pide Mercado Pago, ej. "PT30M"."""
    minutos = max(1, int(delta.total_seconds() // 60))
    return f"PT{minutos}M"


def crear_order(pedido):
    """Crea la order de pago en Mercado Pago y devuelve la URL (checkout_url)
    a la que hay que mandar al cliente para que pague."""
    items = [
        {
            "external_code": str(item.pk),
            "title": item.titulo,
            "quantity": item.cantidad,
            "unit_price": _monto(item.precio_unitario),
        }
        for item in pedido.items.all()
    ]
    if not items:
        raise MercadoPagoError("El pedido no tiene artículos.")
    if pedido.costo_envio:
        items.append(
            {
                "external_code": "envio",
                "title": "Envío",
                "quantity": 1,
                "unit_price": _monto(pedido.costo_envio),
            }
        )

    ref = str(pedido.referencia)
    url_resultado = _url_absoluta("pagos:resultado", referencia=ref)
    online = {
        "success_url": url_resultado,
        "pending_url": url_resultado,
        "failure_url": url_resultado,
    }
    # Mercado Pago solo regresa solo al cliente (auto_return) si el sitio está
    # en internet con https. En localhost el cliente regresa con el botón
    # "Volver a la tienda".
    if settings.SITE_URL.startswith("https://"):
        online["auto_return"] = "approved"

    metodo_pago = {"max_installments": settings.MERCADOPAGO_MAX_MENSUALIDADES}
    if settings.MERCADOPAGO_EXCLUIR_TIPOS:
        # Ej. ["ticket"] quita efectivo/OXXO, ["bank_transfer"] quita SPEI.
        metodo_pago["not_allowed_types"] = settings.MERCADOPAGO_EXCLUIR_TIPOS

    datos = {
        "type": "online",
        "processing_mode": "manual",
        "total_amount": _monto(pedido.total),
        # Con esto ligamos la order de Mercado Pago con nuestro pedido.
        "external_reference": ref,
        "description": "Compra en Citadino",
        "payer": {"email": pedido.email, "first_name": pedido.nombre},
        "items": items,
        "config": {
            "statement_descriptor": "CITADINO",
            "online": online,
            "payment_method": metodo_pago,
        },
    }

    # Que no se pueda pagar con un apartado vencido: la order caduca junto
    # con el apartado y la ficha de OXXO/SPEI dura lo que le guardamos las
    # piezas a un pago en efectivo.
    if pedido.reserva_vence:
        datos["expiration_time"] = _duracion_iso(pedido.reserva_vence - timezone.now())
        datos["config"]["default_payment_due_date"] = (
            f"PT{settings.TIENDA_RESERVA_EFECTIVO_HORAS}H"
        )

    respuesta = _sdk().order().create(datos)
    if respuesta.get("status") not in (200, 201):
        raise MercadoPagoError(f"Mercado Pago respondió: {respuesta.get('response')}")

    order = respuesta["response"]
    pedido.mp_order_id = order["id"]
    pedido.save(update_fields=["mp_order_id", "actualizado"])
    return order["checkout_url"]


def _ultimo_pago(order):
    pagos = (order.get("transactions") or {}).get("payments") or []
    return pagos[-1] if pagos else {}


def sincronizar_order(order_id):
    """Pregunta a Mercado Pago por una order y actualiza el pedido.

    Nunca confiamos en lo que llega en la URL o en el aviso: siempre volvemos
    a consultar la order a Mercado Pago con nuestro token. Devuelve el pedido
    actualizado o None si la order no es de esta tienda.
    """
    respuesta = _sdk().order().get(str(order_id))
    if respuesta.get("status") != 200:
        return None
    order = respuesta["response"]

    try:
        referencia = uuid.UUID(str(order.get("external_reference")))
    except ValueError:
        return None
    pedido = Pedido.objects.filter(referencia=referencia).first()
    if pedido is None:
        return None

    order_id = str(order.get("id", order_id))
    # Si el cliente intentó varias veces, un aviso de una order vieja no
    # debe "despagar" el pedido.
    if (
        pedido.estado == Pedido.Estado.PAGADO
        and pedido.mp_order_id
        and pedido.mp_order_id != order_id
    ):
        return pedido

    estado_mp = order.get("status", "")
    pago = _ultimo_pago(order)
    pedido.mp_order_id = order_id
    pedido.mp_payment_id = str(pago.get("id", "") or "")
    pedido.mp_status = estado_mp
    pedido.mp_status_detail = order.get("status_detail", "") or ""
    pedido.mp_metodo = (pago.get("payment_method") or {}).get("type", "") or ""
    pedido.estado = ESTADOS_MP.get(estado_mp, pedido.estado)
    pedido.save()
    pedido = stock.al_cambiar_pago(pedido)
    correos.confirmar_compra(pedido)
    return pedido
