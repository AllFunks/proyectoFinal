from .cesta import CLAVE


def cesta(request):
    """Número de piezas en la cesta para el ícono del menú (sin consultar la base)."""
    datos = request.session.get(CLAVE) if hasattr(request, "session") else None
    total = sum(v for v in datos.values() if isinstance(v, int)) if isinstance(datos, dict) else 0
    return {"cesta_piezas": total}
