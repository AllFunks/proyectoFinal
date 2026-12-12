from decimal import Decimal

from django.db import migrations
from django.utils.text import slugify

# Pedido de Alfonso (11 dic 2026): todas las categorías quedan creadas, pero
# por ahora solo se ven Cinturones, Billeteras y Tarjeteros.
CATEGORIAS = [
    ("Cinturones", True), ("Billeteras", True), ("Tarjeteros", True),
    ("Bolsos", False), ("Monederos", False), ("Neceser", False), ("Crossbody", False), ("Morrales", False),
]

SUCURSALES = [
    ("Aguascalientes · Plaza San Marcos",
     "Av. de la Convención de 1914 Nte. Loc. E-16, San Cayetano, 20010 Aguascalientes, Ags."),
    ("Cholula", "Av. Morelos 203, Centro, 72760 San Pedro Cholula, Pue."),
]

# Envío desde $100 (antes $99/$139/$159/$189). Solo cambia lo que no se haya editado.
TARIFAS = {1: ("99", "100"), 2: ("139", "140"), 3: ("159", "160"), 4: ("189", "190")}


def aplicar(apps, schema_editor):
    Categoria = apps.get_model("tienda", "Categoria")
    for orden, (nombre, visible) in enumerate(CATEGORIAS):
        cat, creada = Categoria.objects.get_or_create(
            nombre=nombre, defaults={"slug": slugify(nombre), "visible": visible, "orden": orden}
        )
        if not creada:
            cat.visible, cat.orden = visible, orden
            cat.save(update_fields=["visible", "orden"])

    Sucursal = apps.get_model("tienda", "Sucursal")
    for orden, (nombre, direccion) in enumerate(SUCURSALES):
        Sucursal.objects.get_or_create(
            nombre=nombre,
            defaults={"direccion": direccion, "orden": orden, "servicios": "Ajuste de talla de cinturones"},
        )

    TarifaEnvio = apps.get_model("tienda", "TarifaEnvio")
    for zona, (antes, ahora) in TARIFAS.items():
        TarifaEnvio.objects.filter(zona=zona, base=Decimal(antes)).update(base=Decimal(ahora))


class Migration(migrations.Migration):
    dependencies = [("tienda", "0005_tienda_profesional")]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
