from django.core.management.base import BaseCommand, CommandError

from tienda.importar import aplicar


class Command(BaseCommand):
    help = "Carga inicial o inventario físico desde Excel/CSV (clave, nombre, color, precio, existencias, ...)."

    def add_arguments(self, parser):
        parser.add_argument("archivo")

    def handle(self, *args, archivo, **opciones):
        with open(archivo, "rb") as f:
            plan = aplicar(f.read())
        if not plan.ok:
            raise CommandError("No se aplicó nada:\n" + "\n".join(plan.errores))
        self.stdout.write(self.style.SUCCESS(
            f"Listo: {len(plan.cambios)} colores/tallas, {plan.productos_nuevos} modelos nuevos, "
            f"{len(plan.con_diferencia)} con cambios."
        ))
