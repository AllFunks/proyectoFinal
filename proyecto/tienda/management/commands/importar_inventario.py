from django.core.management.base import BaseCommand, CommandError

from tienda.importar import importar_csv


class Command(BaseCommand):
    help = "Carga o actualiza productos y existencias desde un CSV (sku, nombre, precio, existencias, ...)."

    def add_arguments(self, parser):
        parser.add_argument("archivo")

    def handle(self, *args, archivo, **opciones):
        with open(archivo, "rb") as f:
            resultado = importar_csv(f)
        if not resultado.ok:
            raise CommandError("No se aplicó nada:\n" + "\n".join(resultado.errores))
        self.stdout.write(self.style.SUCCESS(
            f"Listo: {resultado.creados} nuevos, {resultado.actualizados} actualizados."
        ))
