"""Carga el catálogo de códigos postales de SEPOMEX (Correos de México).

Uso:
    python manage.py importar_cp CPdescarga.txt

Descarga el archivo gratis en la página de Correos de México
(«Consulta de códigos postales» > «Descarga»), en formato TXT.
Se puede volver a correr: lo que ya existe no se duplica.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from tienda.models import CodigoPostal

LOTE = 5000


def leer_sepomex(ruta):
    """Regresa (cp, colonia, municipio, ciudad, estado) por cada renglón del TXT."""
    try:
        with open(ruta, encoding="latin-1") as archivo:
            lineas = archivo.read().splitlines()
    except OSError as error:
        raise CommandError(f"No pude abrir {ruta}: {error}") from error
    try:
        inicio = next(i for i, l in enumerate(lineas) if l.startswith("d_codigo|"))
    except StopIteration as error:
        raise CommandError("No parece el archivo de SEPOMEX: falta el encabezado «d_codigo|…».") from error
    columnas = lineas[inicio].split("|")
    pos = {nombre: columnas.index(nombre) for nombre in ("d_codigo", "d_asenta", "D_mnpio", "d_estado", "d_ciudad")}
    for linea in lineas[inicio + 1 :]:
        partes = linea.split("|")
        if len(partes) < len(columnas):
            continue
        cp = partes[pos["d_codigo"]].strip().zfill(5)
        if len(cp) != 5 or not cp.isdigit():
            continue
        yield (
            cp,
            partes[pos["d_asenta"]].strip()[:120],
            partes[pos["D_mnpio"]].strip()[:120],
            partes[pos["d_ciudad"]].strip()[:120],
            partes[pos["d_estado"]].strip()[:60],
        )


class Command(BaseCommand):
    help = "Importa el catálogo de códigos postales de SEPOMEX (archivo TXT separado por «|»)."

    def add_arguments(self, parser):
        parser.add_argument("archivo", help="Ruta al TXT descargado de Correos de México.")
        parser.add_argument("--borrar", action="store_true", help="Borra el catálogo anterior antes de importar.")

    def handle(self, *args, **opciones):
        filas = leer_sepomex(opciones["archivo"])
        total = 0
        with transaction.atomic():
            if opciones["borrar"]:
                CodigoPostal.objects.all().delete()
            lote = []
            for cp, colonia, municipio, ciudad, estado in filas:
                lote.append(CodigoPostal(cp=cp, colonia=colonia, municipio=municipio, ciudad=ciudad, estado=estado))
                if len(lote) >= LOTE:
                    CodigoPostal.objects.bulk_create(lote, ignore_conflicts=True)
                    total += len(lote)
                    lote = []
            if lote:
                CodigoPostal.objects.bulk_create(lote, ignore_conflicts=True)
                total += len(lote)
        self.stdout.write(self.style.SUCCESS(f"Listo: leí {total} colonias. Ya hay {CodigoPostal.objects.count()} en el catálogo."))
