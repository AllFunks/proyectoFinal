from django.conf import settings
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, render

from cesta.cesta import Cesta
from pagos.stock import liberar_vencidas

from pagos.models import Pedido, PedidoItem

from .models import SEPARADOR_TALLA, TALLAS_CINTURON, largo_cinturon_cm, Categoria, Producto, Sucursal, TarifaEnvio, es_talla, partir_variante


# Frase corta de cada categoría en el inicio (si no está aquí, se usa una general).
LEMAS_CATEGORIA = {
    "carteras": "Lo esencial, en piel de ternera que mejora con el uso.",
    "tarjeteros": "Tus tarjetas en orden, en un perfil delgado.",
    "maletas": "Para la oficina y el viaje, con presencia.",
    "cinturones": "Siete tallas y ajuste a tu medida en sucursal.",
}


def _foto_de_categoria(categoria):
    """Si la categoría no tiene foto propia, usa la del primer producto que tenga una."""
    p = categoria.productos.filter(activo=True).exclude(imagen="").order_by("pk").first()
    return p.imagen.url if p else ""


def inicio(request):
    """Portada: video de fondo y «Lo más buscado» (los más vendidos primero)."""
    liberar_vencidas()
    vendidos = dict(
        PedidoItem.objects.filter(pedido__estado=Pedido.Estado.PAGADO, variante__isnull=False)
        .values_list("variante__producto")
        .annotate(n=Sum("cantidad"))
    )
    productos = list(
        Producto.objects.publicados().con_stock().select_related("categoria").prefetch_related("variantes")
    )
    productos.sort(key=lambda p: (p.agotado, -vendidos.get(p.pk, 0), p.nombre))
    productos = productos[:8]
    # Los 2 más vendidos (con ventas reales) llevan la etiqueta «Más vendido».
    for i, p in enumerate(productos):
        p.mas_vendido = i < 2 and vendidos.get(p.pk, 0) > 0 and not p.agotado
    categorias = list(Categoria.objects.en_tienda())
    for c in categorias[:4]:
        c.portada = c.imagen.url if c.imagen else _foto_de_categoria(c)
        c.lema = LEMAS_CATEGORIA.get(c.slug, "Piel genuina, hecha en México.")
    return render(
        request,
        "tienda/inicio.html",
        {
            "productos": productos,
            "categorias_inicio": categorias[:4],
            "filtros_inicio": [c for c in categorias if any(p.categoria_id == c.pk for p in productos)],
            "video_portada": settings.TIENDA_VIDEO_PORTADA,
        },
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
            "categorias": Categoria.objects.en_tienda(),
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
    variantes = list(producto.variantes.all())
    if any(SEPARADOR_TALLA in v.nombre for v in variantes):
        # Ya tiene tallas por color: los colores sueltos sin piezas ya no se ofrecen.
        variantes = [v for v in variantes if SEPARADOR_TALLA in v.nombre or v.stock > 0]
    for v in variantes:
        en_cesta = cesta.cantidad_de(v)
        opciones.append({"variante": v, "en_cesta": en_cesta, "puede_agregar": max(v.stock - en_cesta, 0)})
    elegida = next((o for o in opciones if o["puede_agregar"]), None)
    etiqueta = _etiqueta_opciones([o["variante"].nombre for o in opciones])
    grupos = []
    if etiqueta == "Color y talla":
        # Un renglón por color con sus tallas: «Negro: 32 34 36…».
        por_color = {}
        for o in opciones:
            color, talla = partir_variante(o["variante"].nombre)
            o["talla"] = talla
            if color not in por_color:
                por_color[color] = {"color": color, "opciones": []}
                grupos.append(por_color[color])
            por_color[color]["opciones"].append(o)
        for g in grupos:
            g["opciones"].sort(key=lambda o: (len(o["talla"]), o["talla"]))
    es_cinturon = bool(producto.categoria and producto.categoria.slug == "cinturones")
    galeria = [{"url": producto.imagen.url, "color": ""}] if producto.imagen else []
    if producto.imagen_2:
        galeria.append({"url": producto.imagen_2.url, "color": ""})
    galeria += [{"url": f.imagen.url, "color": f.color.strip()} for f in producto.fotos.all()]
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
            "etiqueta_opciones": etiqueta,
            "galeria": galeria,
            "grupos": grupos,
            "es_cinturon": es_cinturon,
            "tallas_cinturon": [(t, largo_cinturon_cm(t)) for t in TALLAS_CINTURON],
            "sucursales_ajuste": (
                Sucursal.objects.filter(servicios__icontains="ajuste") if es_cinturon else []
            ),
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


def _etiqueta_opciones(nombres):
    """«Talla» si todas las opciones parecen tallas (30, 32, M…); «Color y talla»
    si son del tipo «Negro · 34»; si no, «Color»."""
    if nombres and all(es_talla(n) for n in nombres):
        return "Talla"
    if nombres and all(SEPARADOR_TALLA in n for n in nombres):
        return "Color y talla"
    return "Color"


def pagina(request, plantilla):
    """Páginas informativas (contacto, aviso de privacidad, políticas, preguntas)."""
    contexto = {"sucursales": Sucursal.objects.all(), "tarifas": TarifaEnvio.objects.all()}
    return render(request, f"tienda/paginas/{plantilla}.html", contexto)


def no_encontrada(request, exception=None):
    return render(request, "404.html", status=404)
