import json
import logging
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from tienda.inventario import StockInsuficiente

from . import mercadopago_service as mp
from . import stock
from .forms import DatosClienteForm
from .models import Pedido, PedidoItem

log = logging.getLogger(__name__)


def demo(request):
    """Página SOLO para probar el pago mientras no existe la cesta.

    Crea un pedido con un artículo de ejemplo. Se apaga sola cuando
    MERCADOPAGO_MODO_PRUEBA es False.
    """
    if not settings.MERCADOPAGO_MODO_PRUEBA:
        raise Http404
    form = DatosClienteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        pedido = Pedido.objects.create(**form.cleaned_data)
        PedidoItem.objects.create(
            pedido=pedido,
            titulo="Cartera de piel Citadino (prueba)",
            precio_unitario=Decimal("850.00"),
            cantidad=1,
        )
        return redirect("pagos:resumen", referencia=pedido.referencia)
    return render(request, "pagos/demo.html", {"form": form})


def resumen(request, referencia):
    """Último paso antes de pagar: muestra lo que se va a cobrar."""
    pedido = get_object_or_404(Pedido, referencia=referencia)
    return render(request, "pagos/resumen.html", {"pedido": pedido})


@require_POST
def pagar(request, referencia):
    """Crea la preferencia en Mercado Pago y manda al cliente a pagar."""
    pedido = get_object_or_404(Pedido, referencia=referencia)
    if pedido.estado == Pedido.Estado.PAGADO:
        return redirect("pagos:resultado", referencia=pedido.referencia)
    stock.liberar_vencidas()
    pedido.refresh_from_db()
    tiene_productos = pedido.items.filter(producto__isnull=False).exists()
    if tiene_productos and not pedido.stock_reservado:
        # Se tardó y el apartado venció: intentamos apartar de nuevo.
        try:
            stock.reservar(pedido, minutos=settings.TIENDA_RESERVA_MINUTOS)
        except StockInsuficiente as error:
            messages.error(
                request,
                f"{error} Ajusta tu cesta y vuelve a intentarlo.",
            )
            return redirect("pagos:resumen", referencia=pedido.referencia)
    elif tiene_productos and pedido.reserva_vence:
        # Le damos el tiempo completo desde que da clic en «Pagar».
        stock.extender(pedido, minutos=settings.TIENDA_RESERVA_MINUTOS)
    try:
        url_pago = mp.crear_preferencia(pedido)
    except mp.MercadoPagoError as error:
        log.exception("No se pudo crear la preferencia del pedido %s", pedido.pk)
        messages.error(
            request,
            "No pudimos conectar con Mercado Pago. Intenta de nuevo en unos minutos.",
        )
        if settings.DEBUG:
            messages.info(request, str(error))
        return redirect("pagos:resumen", referencia=pedido.referencia)
    return redirect(url_pago)


def resultado(request, referencia):
    """A dónde regresa Mercado Pago al cliente (aprobado, pendiente o fallido).

    Mercado Pago agrega ?payment_id=... a la URL. No le creemos a la URL:
    consultamos el pago directo a Mercado Pago antes de mostrar el estado.
    """
    pedido = get_object_or_404(Pedido, referencia=referencia)
    payment_id = request.GET.get("payment_id") or request.GET.get("collection_id")
    if payment_id and payment_id != "null":
        try:
            actualizado = mp.sincronizar_pago(payment_id)
        except mp.MercadoPagoError:
            log.exception("No se pudo consultar el pago %s", payment_id)
        else:
            if actualizado is not None and actualizado.pk == pedido.pk:
                pedido = actualizado
    return render(request, "pagos/resultado.html", {"pedido": pedido})


@csrf_exempt
@require_POST
def webhook(request):
    """Aviso automático de Mercado Pago cuando un pago cambia de estado.

    Es la fuente de verdad: llega aunque el cliente cierre la ventana
    (por ejemplo, cuando paga su ficha de OXXO dos días después).
    """
    tipo = request.GET.get("type") or request.GET.get("topic")
    payment_id = request.GET.get("data.id") or request.GET.get("id")
    try:
        cuerpo = json.loads(request.body or b"{}")
    except ValueError:
        cuerpo = {}
    if isinstance(cuerpo, dict):
        tipo = cuerpo.get("type") or cuerpo.get("topic") or tipo
        payment_id = (cuerpo.get("data") or {}).get("id") or payment_id

    if tipo == "payment" and payment_id:
        try:
            mp.sincronizar_pago(str(payment_id))
        except mp.MercadoPagoError:
            log.exception("Webhook: no se pudo consultar el pago %s", payment_id)
            # 500 para que Mercado Pago lo reintente más tarde.
            return HttpResponse(status=500)
    # Respondemos 200 rápido; si no, Mercado Pago reintenta el aviso.
    return HttpResponse(status=200)
