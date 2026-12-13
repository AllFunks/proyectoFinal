"""Indicadores (KPIs) de la tienda para el admin: ventas, ticket promedio,
conversión y abandono. Todo sale de la base de datos de la tienda; las
visitas se cuentan de forma anónima (ver tienda/middleware.py)."""

from collections import Counter
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from tienda.models import VisitaDiaria

from .models import Pedido


def _pct(parte, total):
    return round(parte * 100 / total, 1) if total else None


def _periodo(desde, hasta):
    pedidos = list(
        Pedido.objects.filter(creado__gte=desde, creado__lt=hasta).prefetch_related("items")
    )
    pagados = [p for p in pedidos if p.estado == Pedido.Estado.PAGADO]
    ventas = sum((p.total for p in pagados), Decimal("0"))
    visitas = VisitaDiaria.objects.filter(fecha__gte=desde.date(), fecha__lt=hasta.date()).aggregate(
        v=Sum("visitas"), c=Sum("cestas")
    )
    n_visitas, n_cestas = visitas["v"] or 0, visitas["c"] or 0
    recuperados = [p for p in pagados if p.correo_recordatorio and p.correo_recordatorio <= p.actualizado]
    piezas = Counter()
    for p in pagados:
        for i in p.items.all():
            piezas[i.titulo] += i.cantidad
    return {
        "ventas": ventas,
        "pagados": len(pagados),
        "pedidos": len(pedidos),
        "ticket": (ventas / len(pagados)).quantize(Decimal("0.01")) if pagados else None,
        "piezas": sum(piezas.values()),
        "visitas": n_visitas,
        "cestas": n_cestas,
        "conversion": _pct(len(pagados), n_visitas),
        "abandono_cesta": (round(100 - _pct(len(pedidos), n_cestas), 1) if n_cestas and len(pedidos) <= n_cestas else None),
        "abandono_pago": (round(100 - _pct(len(pagados), len(pedidos)), 1) if pedidos else None),
        "recuperados": len(recuperados),
        "ventas_recuperadas": sum((p.total for p in recuperados), Decimal("0")),
        "sin_pagar": sum(1 for p in pedidos if p.estado != Pedido.Estado.PAGADO),
        "recordatorios": sum(1 for p in pedidos if p.correo_recordatorio),
        "en_sucursal": sum(1 for p in pagados if p.recoge_en_sucursal),
        "a_domicilio": sum(1 for p in pagados if not p.recoge_en_sucursal),
        "metodos": Counter(p.mp_metodo or "sin dato" for p in pagados).most_common(),
        "top": piezas.most_common(5),
        "por_enviar": sum(
            1 for p in pagados
            if (p.recoge_en_sucursal and not p.listo_recoger) or (not p.recoge_en_sucursal and not p.enviado)
        ),
    }


def _cambio(actual, anterior):
    if actual is None or not anterior:
        return None
    return round((float(actual) - float(anterior)) * 100 / float(anterior), 1)


def calcular(dias=30, ahora=None):
    """Indicadores de los últimos ``dias`` contra el periodo anterior del mismo largo."""
    ahora = ahora or timezone.now()
    fin = timezone.localtime(ahora).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    inicio = fin - timedelta(days=dias)
    actual = _periodo(inicio, fin)
    anterior = _periodo(inicio - timedelta(days=dias), inicio)
    for clave in ("ventas", "pagados", "ticket", "conversion"):
        actual[f"cambio_{clave}"] = _cambio(actual[clave], anterior[clave])
    actual["dias"] = dias
    actual["desde"] = inicio.date()
    actual["hasta"] = (fin - timedelta(days=1)).date()
    return actual
