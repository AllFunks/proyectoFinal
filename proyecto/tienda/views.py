from django.db.models import Q
from django.shortcuts import get_object_or_404, render

from cesta.cesta import Cesta
from pagos.stock import liberar_vencidas

from .models import Categoria, Producto


def catalogo(request):
    liberar_vencidas()
    productos = Producto.objects.filter(activo=True).select_related("categoria")
    consulta = request.GET.get("q", "").strip()
    if consulta:
        productos = productos.filter(
            Q(nombre__icontains=consulta) | Q(descripcion__icontains=consulta) | Q(sku__iexact=consulta)
        )
    categoria = request.GET.get("categoria")
    if categoria:
        productos = productos.filter(categoria__slug=categoria)
    if request.GET.get("disponibles"):
        productos = productos.filter(stock__gt=0)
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
    producto = get_object_or_404(Producto, slug=slug, activo=True)
    en_cesta = Cesta(request).cantidad_de(producto)
    return render(
        request,
        "tienda/detalle.html",
        {
            "producto": producto,
            "en_cesta": en_cesta,
            "puede_agregar": max(producto.stock - en_cesta, 0),
        },
    )
