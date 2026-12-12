from django.conf import settings
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, render

from cesta.cesta import Cesta
from pagos.stock import liberar_vencidas

from pagos.models import Pedido, PedidoItem

from .models import Categoria, Producto, Sucursal, TarifaEnvio


def inicio(request):
    """Portada: video de fondo y «Lo más buscado» (los más vendidos primero)."""
    liberar_vencidas()
    vendidos = dict(
        PedidoItem.objects.filter(pedido__estado=Pedido.Estado.PAGADO, variante__isnull=False)
        .values_list("variante__producto")
        .annotate(n=Sum("cantidad"))
    )
    productos = list(Producto.objects.publicados().con_stock().select_related("categoria"))
    productos.sort(key=lambda p: (p.agotado, -vendidos.get(p.pk, 0), p.nombre))
    return render(
        request,
        "tienda/inicio.html",
        {"productos": productos[:8], "video_portada": settings.TIENDA_VIDEO_PORTADA},
    )


def catalogo(request):
    liberar_vencidas()
    productos = (
        Producto.objects.publicados()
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
            "categorias": Categoria.objects.filter(visible=True),
            "categoria_obj": Categoria.objects.filter(slug=categoria, visible=True).first() if categoria else None,
            "consulta": consulta,
            "categoria_actual": categoria,
            "solo_disponibles": bool(request.GET.get("disponibles")),
        },
    )


def detalle(request, slug):
    liberar_vencidas()
    producto = get_object_or_404(Producto.objects.publicados().con_stock(), slug=slug)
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
            "relacionados": _relacionados(producto),
            "etiqueta_opciones": _etiqueta_opciones([o["variante"].nombre for o in opciones]),
        },
    )


def _relacionados(producto, cuantos=4):
    """Otros productos de la misma categoría (con piezas primero)."""
    otros = Producto.objects.publicados().exclude(pk=producto.pk).con_stock()
    if producto.categoria_id:
        otros = otros.filter(categoria_id=producto.categoria_id)
    otros = list(otros)
    otros.sort(key=lambda p: (p.agotado, p.nombre))
    return otros[:cuantos]


TALLAS = {"XS", "S", "M", "L", "XL", "XXL", "CH", "G", "EG", "UNITALLA"}


def _etiqueta_opciones(nombres):
    """«Talla» si todas las opciones parecen tallas (30, 32, M…); si no, «Color»."""
    if nombres and all(n.strip().isdigit() or n.strip().upper() in TALLAS for n in nombres):
        return "Talla"
    return "Color"


def pagina(request, plantilla):
    """Páginas informativas (contacto, aviso de privacidad, políticas, preguntas)."""
    contexto = {"sucursales": Sucursal.objects.all(), "tarifas": TarifaEnvio.objects.all()}
    return render(request, f"tienda/paginas/{plantilla}.html", contexto)


def no_encontrada(request, exception=None):
    return render(request, "404.html", status=404)
