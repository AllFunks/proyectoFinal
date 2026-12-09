from django.core.management.base import BaseCommand

from pagos.stock import liberar_vencidas


class Command(BaseCommand):
    help = "Regresa al inventario las piezas de pedidos cuyo apartado venció sin pago."

    def handle(self, *args, **opciones):
        self.stdout.write(f"Pedidos liberados: {liberar_vencidas()}")
