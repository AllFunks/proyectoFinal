"""Carga o actualiza el inventario desde un CSV exportado de Excel/Google Sheets.

Columnas (la primera fila son los títulos, en cualquier orden):

    sku, nombre, precio, existencias, categoria, descripcion

- ``sku`` es obligatoria: es lo que liga cada fila con un producto.
- Para productos NUEVOS también hacen falta ``nombre`` y ``precio``.
- Para productos que ya existen puedes mandar solo ``sku`` y ``existencias``.
- ``existencias`` son las piezas que tienes físicamente sin vender. Si hay
  piezas apartadas en pedidos que todavía no se pagan, se descuentan solas
  para no venderlas dos veces.
"""

import csv
import io
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Sum

from . import inventario
from .models import Categoria, MovimientoInventario, Producto

ALIAS = {
    "sku": "sku", "clave": "sku", "codigo": "sku", "código": "sku",
    "nombre": "nombre", "producto": "nombre",
    "precio": "precio",
    "existencias": "existencias", "stock": "existencias", "piezas": "existencias", "cantidad": "existencias",
    "categoria": "categoria", "categoría": "categoria",
    "descripcion": "descripcion", "descripción": "descripcion",
}


@dataclass
class Resultado:
    creados: int = 0
    actualizados: int = 0
    errores: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.errores


def piezas_apartadas(producto):
    """Piezas de este producto apartadas en pedidos aún sin pagar."""
    from pagos.models import Pedido, PedidoItem

    total = PedidoItem.objects.filter(
        producto=producto,
        pedido__stock_reservado=True,
    ).exclude(pedido__estado=Pedido.Estado.PAGADO).aggregate(t=Sum("cantidad"))["t"]
    return total or 0


def _leer(archivo):
    datos = archivo.read()
    if isinstance(datos, bytes):
        # utf-8-sig quita la marca invisible que agrega Excel; si no es UTF-8,
        # probamos con la codificación clásica de Excel en Windows.
        try:
            datos = datos.decode("utf-8-sig")
        except UnicodeDecodeError:
            datos = datos.decode("cp1252")
    muestra = datos[:2048]
    try:
        dialecto = csv.Sniffer().sniff(muestra, delimiters=",;\t")
    except csv.Error:
        dialecto = csv.excel
    lector = csv.DictReader(io.StringIO(datos), dialect=dialecto)
    lector.fieldnames = [ALIAS.get((c or "").strip().lower(), (c or "").strip().lower()) for c in lector.fieldnames or []]
    return lector


def _decimal(valor):
    limpio = (valor or "").replace("$", "").replace(",", "").strip()
    return Decimal(limpio)


def importar_csv(archivo, usuario=None):
    lector = _leer(archivo)
    resultado = Resultado()
    if "sku" not in (lector.fieldnames or []):
        resultado.errores.append("Falta la columna «sku» (la clave de cada producto).")
        return resultado

    with transaction.atomic():
        for num, fila in enumerate(lector, start=2):
            fila = {k: (v or "").strip() for k, v in fila.items() if k}
            sku = fila.get("sku")
            if not sku:
                continue
            try:
                existencias = None
                if fila.get("existencias"):
                    existencias = int(Decimal(fila["existencias"]))
                    if existencias < 0:
                        raise ValueError
                precio = _decimal(fila["precio"]) if fila.get("precio") else None
            except (InvalidOperation, ValueError):
                resultado.errores.append(f"Fila {num} ({sku}): precio o existencias no son números válidos.")
                continue

            producto = Producto.objects.filter(sku=sku).first()
            nuevo = producto is None
            if nuevo:
                if not fila.get("nombre") or precio is None:
                    resultado.errores.append(f"Fila {num} ({sku}): producto nuevo sin nombre o sin precio.")
                    continue
                producto = Producto(sku=sku, stock=0)
            if fila.get("nombre"):
                producto.nombre = fila["nombre"]
            if precio is not None:
                producto.precio = precio
            if fila.get("descripcion"):
                producto.descripcion = fila["descripcion"]
            if fila.get("categoria"):
                producto.categoria, _ = Categoria.objects.get_or_create(nombre=fila["categoria"])
            producto.save()

            if existencias is not None:
                disponibles = max(existencias - piezas_apartadas(producto), 0)
                inventario.fijar(
                    producto,
                    disponibles,
                    tipo=MovimientoInventario.Tipo.IMPORTACION,
                    nota=f"Importación: {existencias} piezas en el archivo",
                    usuario=usuario,
                )
            if nuevo:
                resultado.creados += 1
            else:
                resultado.actualizados += 1

        if resultado.errores:
            # Todo o nada: si una fila está mal no se aplica ninguna, así
            # no te quedas con medio inventario cargado.
            transaction.set_rollback(True)
            resultado.creados = resultado.actualizados = 0
    return resultado


def exportar_csv(salida):
    """Escribe el inventario actual en el mismo formato para abrirlo en Excel."""
    escritor = csv.writer(salida)
    escritor.writerow(["sku", "nombre", "precio", "existencias", "categoria", "descripcion"])
    for p in Producto.objects.select_related("categoria").order_by("sku"):
        escritor.writerow([
            p.sku, p.nombre, p.precio, p.stock + piezas_apartadas(p),
            p.categoria.nombre if p.categoria else "", p.descripcion,
        ])
