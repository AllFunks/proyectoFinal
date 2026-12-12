from django.conf import settings

from . import envio
from .models import Categoria


def menu(request):
    """Menú, datos de contacto y aviso de envío gratis para todas las páginas."""
    whatsapp = "".join(c for c in settings.TIENDA_WHATSAPP if c.isdigit())
    if len(whatsapp) == 10:  # número mexicano sin lada de país
        whatsapp = "52" + whatsapp
    return {
        "menu_categorias": list(Categoria.objects.filter(visible=True)[:5]),
        "contacto_whatsapp": whatsapp,
        "contacto_email": settings.TIENDA_EMAIL_CONTACTO,
        "contacto_instagram": settings.TIENDA_INSTAGRAM,
        "envio_gratis_global": envio.gratis_desde(),
        "legal_responsable": settings.TIENDA_RESPONSABLE,
        "legal_domicilio": settings.TIENDA_DOMICILIO,
    }
