"""Reporte mensual con tus mismas columnas: INV.I. / ENT / VENTAS / INV.F.

No hay que capturar nada: sale del historial de movimientos.
"""

import io
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Q, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import MovimientoInventario as M
from .models import Variante

T = M.Tipo


@dataclass
class Renglon:
    variante: Variante
    inicial: int
    entradas: int
    ventas: int
    otros: int  # salidas, ajustes y diferencias de conteo (+ o −)
    final: int

    @property
    def venta_pesos(self):
        return self.ventas * self.variante.producto.precio


def _suma(filtro):
    return Coalesce(Sum("movimientos__cantidad", filter=filtro), Value(0))


def reporte(desde, hasta):
    """Renglones del periodo [desde, hasta] (fechas, ambos días incluidos)."""
    tz = timezone.get_current_timezone()
    inicio = datetime.combine(desde, time.min, tzinfo=tz)
    fin = datetime.combine(hasta + timedelta(days=1), time.min, tzinfo=tz)
    en = Q(movimientos__creado__gte=inicio, movimientos__creado__lt=fin)
    variantes = (
        Variante.objects.select_related("producto")
        .order_by("producto__clave", "orden", "nombre")
        .annotate(
            despues=_suma(Q(movimientos__creado__gte=fin)),
            periodo=_suma(en),
            entradas=_suma(en & Q(movimientos__tipo__in=[T.ENTRADA, T.IMPORTACION])),
            ventas=_suma(en & Q(movimientos__tipo__in=[T.RESERVA, T.LIBERACION])),
        )
    )
    renglones = []
    for v in variantes:
        final = v.stock - v.despues
        inicial = final - v.periodo
        ventas = -v.ventas
        otros = v.periodo - v.entradas - v.ventas
        if not (inicial or final or v.periodo):
            continue
        renglones.append(Renglon(v, inicial, v.entradas, ventas, otros, final))
    return renglones


def totales(renglones):
    return {
        "inicial": sum(r.inicial for r in renglones),
        "entradas": sum(r.entradas for r in renglones),
        "ventas": sum(r.ventas for r in renglones),
        "otros": sum(r.otros for r in renglones),
        "final": sum(r.final for r in renglones),
        "venta_pesos": sum((r.venta_pesos for r in renglones), Decimal("0")),
    }


def reporte_excel(desde, hasta):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    renglones = reporte(desde, hasta)
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Reporte"
    hoja.append([f"Inventario tienda en línea del {desde:%d/%m/%Y} al {hasta:%d/%m/%Y}"])
    hoja.append([])
    titulos = ["CLAVE", "COLOR / TALLA", "P.VTA", "INV.I.", "ENT", "VENTAS", "AJUSTES", "INV.F.", "VENTA $"]
    hoja.append(titulos)
    for celda in hoja[3]:
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor="08122B")
    for r in renglones:
        hoja.append([
            r.variante.producto.clave, r.variante.nombre, float(r.variante.producto.precio),
            r.inicial, r.entradas, r.ventas, r.otros, r.final, float(r.venta_pesos),
        ])
    t = totales(renglones)
    hoja.append(["TOTAL", "", "", t["inicial"], t["entradas"], t["ventas"], t["otros"], t["final"], float(t["venta_pesos"])])
    for celda in hoja[hoja.max_row]:
        celda.font = Font(bold=True)
    for col, ancho in zip("ABCDEFGHI", (14, 14, 10, 9, 9, 9, 10, 9, 12)):
        hoja.column_dimensions[col].width = ancho
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
