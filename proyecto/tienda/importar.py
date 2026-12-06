"""Carga o actualiza el inventario desde Excel (.xlsx) o un CSV (Google Sheets).

Del archivo de Excel se lee la primera hoja.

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


def _normalizar(titulos):
    return [ALIAS.get(str(c or "").strip().lower(), str(c or "").strip().lower()) for c in titulos]


def _texto(valor):
    """Convierte una celda de Excel a texto (7.0 -> "7")."""
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor)


def _leer_excel(datos):
    from openpyxl import load_workbook

    libro = load_workbook(io.BytesIO(datos), read_only=True, data_only=True)
    filas = libro.worksheets[0].iter_rows(values_only=True)
    titulos = _normalizar(next(filas, []))
    registros = [
        {t: _texto(v) for t, v in zip(titulos, fila) if t}
        for fila in filas
        if any(v not in (None, "") for v in fila)
    ]
    libro.close()
    return titulos, registros


def _leer(archivo):
    """Devuelve (titulos, filas) del archivo, sea Excel o CSV."""
    datos = archivo.read()
    if isinstance(datos, bytes) and datos[:2] == b"PK":
        return _leer_excel(datos)  # los .xlsx son un zip: empiezan con "PK"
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
    lector.fieldnames = _normalizar(lector.fieldnames or [])
    return lector.fieldnames, list(lector)


def _decimal(valor):
    limpio = (valor or "").replace("$", "").replace(",", "").strip()
    return Decimal(limpio)


def importar_csv(archivo, usuario=None):
    resultado = Resultado()
    try:
        titulos, filas = _leer(archivo)
    except Exception:  # archivo dañado o que no es Excel/CSV
        resultado.errores.append("No pudimos leer el archivo. Súbelo como Excel (.xlsx) o CSV.")
        return resultado
    if "sku" not in titulos:
        resultado.errores.append("Falta la columna «sku» (la clave de cada producto).")
        return resultado

    with transaction.atomic():
        for num, fila in enumerate(filas, start=2):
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


COLUMNAS = ["sku", "nombre", "precio", "existencias", "categoria", "descripcion"]


def exportar_excel():
    """Devuelve el inventario actual como archivo de Excel (bytes).

    Sirve también como plantilla: lo cambias y lo vuelves a subir.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Inventario"
    hoja.append(COLUMNAS)
    for celda in hoja[1]:
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor="08122B")
    for p in Producto.objects.select_related("categoria").order_by("sku"):
        hoja.append([
            p.sku, p.nombre, float(p.precio), p.stock + piezas_apartadas(p),
            p.categoria.nombre if p.categoria else "", p.descripcion,
        ])
    for col, ancho in zip("ABCDEF", (14, 34, 12, 13, 18, 50)):
        hoja.column_dimensions[col].width = ancho
    hoja.freeze_panes = "A2"
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
