from django.db import migrations

# Pedido de Alfonso (13 dic 2026): «Billeteras» pasa a llamarse «Carteras» y
# se agrega «Maletas». Orden del menú: Carteras, Tarjeteros, Maletas, Cinturones.
ORDEN = {"Carteras": 0, "Tarjeteros": 1, "Maletas": 2, "Cinturones": 3}


def aplicar(apps, schema_editor):
    Categoria = apps.get_model("tienda", "Categoria")
    if not Categoria.objects.filter(nombre="Carteras").exists():
        Categoria.objects.filter(nombre="Billeteras").update(nombre="Carteras", slug="carteras", visible=True)
    else:
        Categoria.objects.filter(nombre="Carteras").update(visible=True)
    Categoria.objects.get_or_create(nombre="Maletas", defaults={"slug": "maletas", "visible": True})
    for nombre, orden in ORDEN.items():
        Categoria.objects.filter(nombre=nombre).update(orden=orden)
    # Las futuras van después.
    for i, nombre in enumerate(["Bolsos", "Monederos", "Neceser", "Crossbody", "Morrales"], start=10):
        Categoria.objects.filter(nombre=nombre).update(orden=i)


class Migration(migrations.Migration):
    dependencies = [("tienda", "0007_entrega_recordatorio_visitas")]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
