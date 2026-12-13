from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import timezone
from django.views.decorators.http import require_POST

from pagos import stock
from pagos.forms import DatosEnvioForm
from pagos.models import Pedido, PedidoItem
from tienda import envio
from tienda.inventario import StockInsuficiente
from tienda.models import CodigoPostal, Sucursal, Variante, VisitaDiaria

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
    total = Cesta.total(lineas)
    gratis = envio.gratis_desde()
    return render(
        request,
        "cesta/cesta.html",
        {
            "lineas": lineas,
            "total": total,
            "envio_gratis_desde": gratis,
            "falta_para_gratis": (gratis - total) if gratis and total < gratis else None,
        },
    )


@require_POST
def agregar(request):
    """Agrega el color/talla elegido (campo «variante») a la cesta."""
    try:
        variante_id = int(request.POST.get("variante", ""))
    except ValueError:
        messages.error(request, "Elige un color o talla.")
        return _regresar(request)
    variante = get_object_or_404(
        Variante.objects.select_related("producto"), pk=variante_id, producto__activo=True
    )
    cesta = Cesta(request)
    pedidas = _cantidad(request)
    antes = cesta.cantidad_de(variante)
    hoy = timezone.localdate().isoformat()
    if request.session.get("cesta_dia") != hoy and not variante.agotado:
        request.session["cesta_dia"] = hoy
        VisitaDiaria.sumar("cestas")
    ahora = cesta.agregar(variante, pedidas)
    if variante.agotado:
        nivel, texto = messages.ERROR, f"Lo sentimos, «{variante}» está agotado."
    elif ahora - antes < pedidas:
        nivel, texto = (
            messages.WARNING,
            f"Solo hay {variante.stock} piezas de «{variante}»; "
            f"tienes {ahora} en tu cesta, el máximo disponible.",
        )
    else:
        nivel, texto = messages.SUCCESS, f"Agregamos «{variante}» a tu cesta."
    if request.headers.get("X-Requested-With") == "fetch":
        return _respuesta_panel(request, cesta, variante, nivel, texto)
    messages.add_message(request, nivel, texto)
    return _regresar(request)


def _respuesta_panel(request, cesta, variante, nivel, texto):
    """Datos para la cesta lateral que se abre al agregar sin cambiar de página."""
    lineas, _ = cesta.revisar()
    producto = variante.producto
    return JsonResponse(
        {
            "ok": nivel == messages.SUCCESS,
            "mensaje": texto,
            "piezas": len(cesta),
            "subtotal": f"${Cesta.total(lineas):,.2f} MXN",
            "articulo": {
                "nombre": producto.nombre,
                "opcion": "" if variante.nombre == "Único" else variante.nombre,
                "precio": f"${producto.precio:,.2f} MXN",
                "cantidad": cesta.cantidad_de(variante),
                "imagen": producto.imagen.url if producto.imagen else "",
            },
        }
    )


@require_POST
def actualizar(request, variante_id):
    """Botones − / + / Eliminar de la cesta. Con − en 1 se quita."""
    variante = get_object_or_404(Variante.objects.select_related("producto"), pk=variante_id)
    cesta = Cesta(request)
    actual = cesta.cantidad_de(variante)
    accion = request.POST.get("accion")
    if accion == "sumar":
        nueva = cesta.fijar(variante, actual + 1)
        if nueva <= actual:
            messages.warning(request, f"Ya tienes todas las piezas disponibles de «{variante}».")
    elif accion == "restar":
        if cesta.fijar(variante, actual - 1) == 0:
            messages.info(request, f"Quitamos «{variante}» de tu cesta.")
    elif accion == "eliminar":
        cesta.quitar(variante)
        messages.info(request, f"Quitamos «{variante}» de tu cesta.")
    else:
        pedidas = _cantidad(request, actual)
        if cesta.fijar(variante, pedidas) < pedidas:
            messages.warning(request, f"De «{variante}» solo quedan {variante.stock}.")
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

    subtotal = Cesta.total(lineas)
    form = DatosEnvioForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data["entrega"] == Pedido.Entrega.SUCURSAL:
            costo_envio = 0
        else:
            costo_envio = envio.calcular(form.cleaned_data["estado_envio"], lineas, subtotal)
        try:
            with transaction.atomic():
                pedido = Pedido.objects.create(**form.cleaned_data, costo_envio=costo_envio)
                PedidoItem.objects.bulk_create(
                    PedidoItem(
                        pedido=pedido,
                        variante=l.variante,
                        titulo=str(l.variante),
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
            "subtotal": subtotal,
            "costos_envio": envio.costos_por_estado(lineas, subtotal),
            "minutos_apartado": settings.TIENDA_RESERVA_MINUTOS,
            "sucursales": Sucursal.objects.all(),
        },
    )


def codigo_postal(request, cp):
    """Colonias, ciudad y estado de un código postal (para llenar el formulario solo)."""
    filas = list(
        CodigoPostal.objects.filter(cp=cp).values_list("colonia", "municipio", "ciudad", "estado")
    )
    if not filas:
        return JsonResponse({"encontrado": False})
    _, municipio, ciudad, estado = filas[0]
    return JsonResponse(
        {
            "encontrado": True,
            "colonias": sorted({f[0] for f in filas}),
            "ciudad": ciudad or municipio,
            "estado": estado,
        }
    )
