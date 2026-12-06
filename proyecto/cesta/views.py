from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from pagos import stock
from pagos.forms import DatosClienteForm
from pagos.models import Pedido, PedidoItem
from tienda.inventario import StockInsuficiente
from tienda.models import Producto

from .cesta import Cesta


def _cantidad(request, defecto=1):
    try:
        return max(1, int(request.POST.get("cantidad", defecto)))
    except (TypeError, ValueError):
        return defecto


def _regresar(request, defecto="cesta:ver"):
    destino = request.POST.get("siguiente")
    if destino and url_has_allowed_host_and_scheme(destino, {request.get_host()}):
        return redirect(destino)
    return redirect(defecto)


def ver(request):
    stock.liberar_vencidas()
    cesta = Cesta(request)
    lineas, avisos = cesta.revisar()
    for aviso in avisos:
        messages.warning(request, aviso)
    return render(
        request,
        "cesta/cesta.html",
        {"lineas": lineas, "total": Cesta.total(lineas)},
    )


@require_POST
def agregar(request, producto_id):
    producto = get_object_or_404(Producto, pk=producto_id, activo=True)
    cesta = Cesta(request)
    pedidas = _cantidad(request)
    antes = cesta.cantidad_de(producto)
    ahora = cesta.agregar(producto, pedidas)
    if producto.agotado:
        messages.error(request, f"Lo sentimos, «{producto.nombre}» está agotado.")
    elif ahora - antes < pedidas:
        messages.warning(
            request,
            f"Solo hay {producto.stock} piezas de «{producto.nombre}»; "
            f"tienes {ahora} en tu cesta, el máximo disponible.",
        )
    else:
        messages.success(request, f"Agregamos «{producto.nombre}» a tu cesta.")
    return _regresar(request)


@require_POST
def actualizar(request, producto_id):
    """Botones − / + / Eliminar de la cesta. Con − en 1 se quita el producto."""
    producto = get_object_or_404(Producto, pk=producto_id)
    cesta = Cesta(request)
    actual = cesta.cantidad_de(producto)
    accion = request.POST.get("accion")
    if accion == "sumar":
        nueva = cesta.fijar(producto, actual + 1)
        if nueva <= actual:
            messages.warning(request, f"Ya tienes todas las piezas disponibles de «{producto.nombre}».")
    elif accion == "restar":
        if cesta.fijar(producto, actual - 1) == 0:
            messages.info(request, f"Quitamos «{producto.nombre}» de tu cesta.")
    elif accion == "eliminar":
        cesta.quitar(producto)
        messages.info(request, f"Quitamos «{producto.nombre}» de tu cesta.")
    else:
        pedidas = _cantidad(request, actual)
        if cesta.fijar(producto, pedidas) < pedidas:
            messages.warning(request, f"De «{producto.nombre}» solo quedan {producto.stock}.")
    return _regresar(request)


def confirmar(request):
    """Datos del cliente -> se crea el Pedido, se apartan las piezas y se va a pagar."""
    stock.liberar_vencidas()
    cesta = Cesta(request)
    lineas, avisos = cesta.revisar()
    if avisos or not lineas:
        for aviso in avisos:
            messages.warning(request, aviso)
        return redirect("cesta:ver")

    form = DatosClienteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                pedido = Pedido.objects.create(**form.cleaned_data)
                PedidoItem.objects.bulk_create(
                    PedidoItem(
                        pedido=pedido,
                        producto=l.producto,
                        titulo=l.producto.nombre,
                        precio_unitario=l.producto.precio,
                        cantidad=l.cantidad,
                    )
                    for l in lineas
                )
                stock.reservar(pedido, minutos=settings.TIENDA_RESERVA_MINUTOS)
        except StockInsuficiente as error:
            # Alguien compró la última pieza un instante antes: no se crea nada.
            messages.error(request, f"{error} Ajustamos tu cesta, revísala.")
            return redirect("cesta:ver")
        cesta.vaciar()
        return redirect("pagos:resumen", referencia=pedido.referencia)

    return render(
        request,
        "cesta/confirmar.html",
        {
            "form": form,
            "lineas": lineas,
            "total": Cesta.total(lineas),
            "minutos_apartado": settings.TIENDA_RESERVA_MINUTOS,
        },
    )
