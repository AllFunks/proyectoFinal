from decimal import Decimal

from django.db import migrations

# Acordado el 6 dic 2026 (origen CDMX 07730). Tentativo: ajústalo en el admin
# después de cotizar en Envia.com.
ZONAS = [
    (1, "Local", ["Ciudad de México", "México"], "99", "40"),
    (2, "Centro", ["Puebla", "Hidalgo", "Morelos", "Tlaxcala", "Querétaro", "Guanajuato",
                   "Aguascalientes", "Jalisco", "Michoacán de Ocampo", "San Luis Potosí", "Zacatecas"], "139", "60"),
    (3, "Norte y resto", ["Nuevo León", "Coahuila de Zaragoza", "Durango", "Tamaulipas", "Chihuahua",
                          "Sonora", "Sinaloa", "Nayarit", "Colima", "Veracruz de Ignacio de la Llave",
                          "Guerrero", "Oaxaca"], "159", "70"),
    (4, "Lejana", ["Baja California", "Baja California Sur", "Chiapas", "Tabasco", "Campeche",
                   "Yucatán", "Quintana Roo"], "189", "80"),
]


def crear(apps, schema_editor):
    TarifaEnvio = apps.get_model("tienda", "TarifaEnvio")
    for zona, nombre, estados, base, extra in ZONAS:
        TarifaEnvio.objects.get_or_create(
            zona=zona,
            defaults={
                "nombre": nombre,
                "estados": "\n".join(estados),
                "base": Decimal(base),
                "extra_por_bolso": Decimal(extra),
                "gratis_desde": Decimal("1499"),
            },
        )


class Migration(migrations.Migration):
    dependencies = [("tienda", "0003_envio_por_zona")]
    operations = [migrations.RunPython(crear, migrations.RunPython.noop)]
