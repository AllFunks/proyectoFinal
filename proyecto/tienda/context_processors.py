from .models import Categoria


def menu(request):
    """Categorías para el menú y para las búsquedas populares."""
    return {"menu_categorias": list(Categoria.objects.filter(productos__activo=True).distinct()[:4])}
