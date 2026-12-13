"""Cómo se mueve el inventario según el estado del pago.

1. El cliente confirma su cesta -> se APARTAN las piezas (salen del stock
   visible) por ``TIENDA_RESERVA_MINUTOS``. Nadie más puede comprarlas.
2. Mercado Pago confirma el pago -> el apartado se vuelve definitivo.
3. Si genera una ficha de OXXO/SPEI (pago pendiente) -> el apartado se
   alarga ``TIENDA_RESERVA_EFECTIVO_HORAS`` para que le dé tiempo de pagar.
4. Si nunca paga, o Mercado Pago cancela -> las piezas regresan solas.
5. Si paga tarde y la pieza ya se vendió -> el pedido se marca
   «pagado sin piezas» en el admin para que lo atiendas a mano.
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from tienda import inventario
from tienda.inventario import StockInsuficiente
from tienda.models import MovimientoInventario

from .models import Pedido

log = logging.getLogger(__name__)


def _vence(minutos=None, horas=None):
    if minutos is None and horas is None:
        return None
    return timezone.now() + timedelta(minutes=minutos or 0, hours=horas or 0)


def reservar(pedido, *, minutos=None, horas=None):
    """Aparta todas las piezas del pedido o ninguna.

    Lanza StockInsuficiente si algún producto ya no alcanza.
    """
    with transaction.atomic():
        # Marcamos primero el pedido con una actualización condicional:
        # si dos procesos lo intentan a la vez, solo uno gana.
        ganado = Pedido.objects.filter(pk=pedido.pk, stock_reservado=False).update(
            stock_reservado=True, reserva_vence=_vence(minutos, horas)
        )
        if ganado:
            for item in pedido.items.select_related("variante__producto"):
                if item.variante_id:
                    inventario.descontar(
                        item.variante,
                        item.cantidad,
                        tipo=MovimientoInventario.Tipo.RESERVA,
                        pedido=pedido.referencia.hex[:8],
                    )
    pedido.refresh_from_db(fields=["stock_reservado", "reserva_vence"])
    return pedido


def extender(pedido, *, minutos=None, horas=None):
    """Alarga un apartado vigente (nunca lo acorta)."""
    nuevo = _vence(minutos, horas)
    Pedido.objects.filter(pk=pedido.pk, stock_reservado=True, reserva_vence__lt=nuevo).update(
        reserva_vence=nuevo
    )
    pedido.refresh_from_db(fields=["stock_reservado", "reserva_vence"])


def liberar(pedido, nota="Pedido no pagado"):
    """Regresa al inventario las piezas apartadas por el pedido."""
    with transaction.atomic():
        ganado = Pedido.objects.filter(pk=pedido.pk, stock_reservado=True).exclude(
            estado=Pedido.Estado.PAGADO
        ).update(stock_reservado=False, reserva_vence=None)
        if ganado:
            for item in pedido.items.select_related("variante__producto"):
                if item.variante_id:
                    inventario.reponer(
                        item.variante,
                        item.cantidad,
                        tipo=MovimientoInventario.Tipo.LIBERACION,
                        nota=nota,
                        pedido=pedido.referencia.hex[:8],
                    )
    pedido.refresh_from_db(fields=["stock_reservado", "reserva_vence"])
    return bool(ganado)


def liberar_vencidas():
    """Regresa las piezas de los apartados que ya vencieron.

    Es una consulta muy barata; se llama al ver la tienda o la cesta, así
    no necesitas una tarea programada (aunque también existe el comando
    ``python manage.py liberar_apartados`` por si quieres programarlo).
    """
    vencidos = Pedido.objects.filter(
        stock_reservado=True, reserva_vence__lt=timezone.now()
    ).exclude(estado__in=[Pedido.Estado.PAGADO, Pedido.Estado.EN_PROCESO])
    liberados = 0
    for pedido in vencidos:
        if liberar(pedido, nota="Venció el apartado sin pago"):
            liberados += 1
    _recordatorios_de_vez_en_cuando()
    return liberados


def _recordatorios_de_vez_en_cuando():
    """Revisa pedidos sin pagar como máximo cada 15 minutos, aprovechando las
    visitas a la tienda (así no hace falta una tarea programada)."""
    from django.core.cache import cache

    from .correos import recordar_pagos_pendientes

    if cache.add("citadino_recordatorios", True, timeout=15 * 60):
        try:
            recordar_pagos_pendientes()
        except Exception:  # noqa: BLE001 - nunca debe tumbar la tienda
            log.exception("Falló la revisión de recordatorios de pago")


def al_cambiar_pago(pedido):
    """Ajusta el inventario después de que Mercado Pago nos dice el estado."""
    estado = pedido.estado
    if estado == Pedido.Estado.PAGADO:
        if pedido.stock_reservado:
            Pedido.objects.filter(pk=pedido.pk).update(reserva_vence=None)
        else:
            # El apartado ya había vencido: intentamos tomar las piezas otra vez.
            try:
                reservar(pedido)
            except StockInsuficiente as error:
                log.warning("Pedido %s pagado sin piezas: %s", pedido.referencia, error)
                Pedido.objects.filter(pk=pedido.pk).update(conflicto_stock=True)
        pedido.refresh_from_db()
    elif estado in (Pedido.Estado.PENDIENTE, Pedido.Estado.EN_PROCESO) and pedido.mp_payment_id:
        # Ficha de OXXO/SPEI generada o pago en revisión: damos más tiempo.
        horas = settings.TIENDA_RESERVA_EFECTIVO_HORAS
        if pedido.stock_reservado:
            extender(pedido, horas=horas)
        else:
            try:
                reservar(pedido, horas=horas)
            except StockInsuficiente:
                pass  # si al final paga, quedará marcado «pagado sin piezas»
    elif estado == Pedido.Estado.CANCELADO:
        liberar(pedido, nota="Mercado Pago canceló el pago")
    # RECHAZADO: el cliente puede reintentar con otra tarjeta, así que el
    # apartado sigue hasta que venza. REEMBOLSADO: si la pieza regresa
    # físicamente, súmala tú desde el admin (no siempre regresa).
    return pedido
