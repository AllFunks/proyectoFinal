from django.db.models import Q
from django.shortcuts import get_object_or_404, render

from cesta.cesta import Cesta
from pagos.stock import liberar_vencidas

from .models import Categoria, Producto


def catalogo(request):
    liberar_vencidas()
    productos = (
        Producto.objects.filter(activo=True)
        .con_stock()
        .select_related("categoria")
        .prefetch_related("variantes")
    )
    consulta = request.GET.get("q", "").strip()
    if consulta:
        productos = productos.filter(
            Q(nombre__icontains=consulta) | Q(descripcion__icontains=consulta) | Q(clave__icontains=consulta)
        )
    categoria = request.GET.get("categoria")
    if categoria:
        productos = productos.filter(categoria__slug=categoria)
    if request.GET.get("disponibles"):
        productos = productos.filter(stock_total__gt=0)
    return render(
        request,
        "tienda/catalogo.html",
        {
            "productos": productos,
            "categorias": Categoria.objects.all(),
            "consulta": consulta,
            "categoria_actual": categoria,
        },
    )


def detalle(request, slug):
    liberar_vencidas()
    producto = get_object_or_404(Producto.objects.con_stock(), slug=slug, activo=True)
    cesta = Cesta(request)
    opciones = []
    for v in producto.variantes.all():
        en_cesta = cesta.cantidad_de(v)
        opciones.append({"variante": v, "en_cesta": en_cesta, "puede_agregar": max(v.stock - en_cesta, 0)})
    elegida = next((o for o in opciones if o["puede_agregar"]), None)
    return render(
        request,
        "tienda/detalle.html",
        {
            "producto": producto,
            "opciones": opciones,
            "elegida": elegida,
            "una_sola": len(opciones) == 1 and opciones[0]["variante"].nombre == "Único",
            "en_cesta": sum(o["en_cesta"] for o in opciones),
        },
    )
