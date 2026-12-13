from django.core.management.base import BaseCommand

from pagos.correos import recordar_pagos_pendientes


class Command(BaseCommand):
    help = "Manda el correo «¿Terminamos tu compra?» a pedidos que se quedaron sin pagar."

    def handle(self, *args, **opciones):
        enviados = recordar_pagos_pendientes()
        self.stdout.write(self.style.SUCCESS(f"Recordatorios enviados: {enviados}"))
