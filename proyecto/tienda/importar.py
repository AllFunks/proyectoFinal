"""Carga inicial e inventario físico mensual desde Excel (.xlsx) o CSV.

Un solo formato, una fila por cada color o talla (se lee la primera hoja):

    clave | nombre | color | precio | existencias | categoria | descripcion

- ``clave`` (el modelo, ej. «BI-103 AL») es obligatoria.
- ``color`` puede ser color o talla. Vacío = «Único».
- Para modelos NUEVOS hace falta ``precio`` (si no hay ``nombre`` se usa la clave).
- ``existencias`` = las piezas que contaste físicamente. Las piezas apartadas
  en pedidos que todavía no se pagan siguen en tu anaquel, así que se
  descuentan solas para no venderlas dos veces.

Primero se ANALIZA el archivo (sin tocar nada) para mostrarte las
diferencias; solo cuando confirmas se APLICA.
"""

import csv
import io
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Sum

from . import inventario
from .models import Categoria, MovimientoInventario, Producto, Variante

COLUMNAS = ["clave", "nombre", "color", "precio", "existencias", "categoria", "descripcion"]

ALIAS = {
    "clave": "clave", "modelo": "clave", "sku": "clave", "codigo": "clave", "código": "clave",
    "nombre": "nombre", "producto": "nombre",
    "color": "color", "talla": "color", "color / talla": "color", "variante": "color",
    "precio": "precio", "p.vta": "precio", "precio de venta": "precio",
    "existencias": "existencias", "existencia": "existencias", "stock": "existencias",
    "piezas": "existencias", "cantidad": "existencias", "contado": "existencias",
    "categoria": "categoria", "categoría": "categoria",
    "descripcion": "descripcion", "descripción": "descripcion",
}


class ArchivoInvalido(Exception):
    pass


@dataclass
class Cambio:
    fila: int
    clave: str
    color: str
    producto_nuevo: bool = False
    variante_nueva: bool = False
    antes: int = 0  # piezas disponibles hoy en la tienda
    contadas: int | None = None  # lo que dice el archivo
    apartadas: int = 0
    precio_antes: Decimal | None = None
    precio_nuevo: Decimal | None = None

    @property
    def despues(self):
        if self.contadas is None:
            return self.antes
        return max(self.contadas - self.apartadas, 0)

    @property
    def diferencia(self):
        return self.despues - self.antes


@dataclass
class Plan:
    cambios: list = field(default_factory=list)
    errores: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.errores

    @property
    def productos_nuevos(self):
        return len({c.clave for c in self.cambios if c.producto_nuevo})

    @property
    def con_diferencia(self):
        return [c for c in self.cambios if c.diferencia or c.variante_nueva or c.precio_nuevo is not None]


def piezas_apartadas(variante):
    """Piezas de esta variante apartadas en pedidos aún sin pagar."""
    from pagos.models import Pedido, PedidoItem

    if variante is None or variante.pk is None:
        return 0
    total = (
        PedidoItem.objects.filter(variante=variante, pedido__stock_reservado=True)
        .exclude(pedido__estado=Pedido.Estado.PAGADO)
        .aggregate(t=Sum("cantidad"))["t"]
    )
    return total or 0


# ---------------------------------------------------------------- lectura

def _normalizar(titulos):
    return [ALIAS.get(str(c or "").strip().lower(), str(c or "").strip().lower()) for c in titulos]


def _texto(valor):
    """Convierte una celda de Excel a texto (7.0 -> "7")."""
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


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


def leer(datos):
    """Devuelve (titulos, filas) de un archivo Excel o CSV (bytes)."""
    try:
        if datos[:2] == b"PK":  # los .xlsx son un zip: empiezan con "PK"
            return _leer_excel(datos)
        try:
            texto = datos.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = datos.decode("cp1252")
        try:
            dialecto = csv.Sniffer().sniff(texto[:2048], delimiters=",;\t")
        except csv.Error:
            dialecto = csv.excel
        lector = csv.DictReader(io.StringIO(texto), dialect=dialecto)
        lector.fieldnames = _normalizar(lector.fieldnames or [])
        return lector.fieldnames, [{k: (v or "").strip() for k, v in f.items() if k} for f in lector]
    except Exception as error:  # archivo dañado o que no es Excel/CSV
        raise ArchivoInvalido("No pudimos leer el archivo. Súbelo como Excel (.xlsx) o CSV.") from error


def _numero(valor):
    return Decimal((valor or "").replace("$", "").replace(",", "").strip())


def _color(valor):
    return (valor or "").strip().capitalize() or "Único"


# --------------------------------------------------------------- análisis

def analizar(datos):
    """Revisa el archivo y calcula qué cambiaría, SIN guardar nada."""
    plan = Plan()
    try:
        titulos, filas = leer(datos)
    except ArchivoInvalido as error:
        plan.errores.append(str(error))
        return plan, []
    if "clave" not in titulos:
        plan.errores.append("Falta la columna «clave» (el modelo de cada producto).")
        return plan, []

    vistos = set()
    con_precio = {f["clave"] for f in filas if f.get("clave") and f.get("precio")}
    for num, fila in enumerate(filas, start=2):
        clave = fila.get("clave", "")
        if not clave:
            continue
        color = _color(fila.get("color"))
        if (clave, color.lower()) in vistos:
            plan.errores.append(f"Fila {num}: «{clave} · {color}» viene repetido.")
            continue
        vistos.add((clave, color.lower()))
        try:
            contadas = int(_numero(fila["existencias"])) if fila.get("existencias") else None
            if contadas is not None and contadas < 0:
                raise ValueError
            precio = _numero(fila["precio"]) if fila.get("precio") else None
        except (InvalidOperation, ValueError):
            plan.errores.append(f"Fila {num} ({clave}): precio o existencias no son números válidos.")
            continue

        producto = Producto.objects.filter(clave=clave).first()
        variante = producto.variantes.filter(nombre__iexact=color).first() if producto else None
        if producto is None and clave not in con_precio:
            plan.errores.append(f"Fila {num} ({clave}): modelo nuevo sin precio.")
            continue

        cambio = Cambio(
            fila=num, clave=clave, color=color,
            producto_nuevo=producto is None,
            variante_nueva=variante is None,
            antes=variante.stock if variante else 0,
            contadas=contadas,
            apartadas=piezas_apartadas(variante),
        )
        if producto and precio is not None and precio != producto.precio:
            cambio.precio_antes, cambio.precio_nuevo = producto.precio, precio
        plan.cambios.append(cambio)
    return plan, filas


@transaction.atomic
def aplicar(datos, usuario=None):
    """Aplica el archivo. Todo o nada: si hay un error no se guarda ninguna fila."""
    plan, filas = analizar(datos)
    if not plan.ok:
        return plan

    por_clave = {}
    for fila in filas:
        if fila.get("clave"):
            por_clave.setdefault(fila["clave"], []).append(fila)

    def primero(grupo, columna):
        return next((f[columna] for f in grupo if f.get(columna)), None)

    for clave, grupo in por_clave.items():
        producto = Producto.objects.filter(clave=clave).first() or Producto(clave=clave)
        producto.nombre = primero(grupo, "nombre") or producto.nombre or clave
        if primero(grupo, "precio"):
            producto.precio = _numero(primero(grupo, "precio"))
        if primero(grupo, "descripcion"):
            producto.descripcion = primero(grupo, "descripcion")
        if primero(grupo, "categoria"):
            producto.categoria, _ = Categoria.objects.get_or_create(nombre=primero(grupo, "categoria"))
        producto.save()

    for cambio in plan.cambios:
        producto = Producto.objects.get(clave=cambio.clave)
        variante = producto.variantes.filter(nombre__iexact=cambio.color).first()
        creada = variante is None
        if creada:
            variante = Variante.objects.create(producto=producto, nombre=cambio.color, stock=0)
        if cambio.contadas is None:
            continue
        disponibles = max(cambio.contadas - piezas_apartadas(variante), 0)
        tipo = MovimientoInventario.Tipo.IMPORTACION if creada else MovimientoInventario.Tipo.CONTEO
        inventario.fijar(
            variante, disponibles, tipo=tipo,
            nota=f"Inventario físico: {cambio.contadas} piezas", usuario=usuario,
        )
    return plan


# ------------------------------------------------------------- exportar

def exportar_excel():
    """El inventario actual en el mismo formato. Sirve de plantilla para el
    conteo mensual: cambias «existencias» por lo que contaste y lo subes."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Inventario"
    hoja.append(COLUMNAS)
    for celda in hoja[1]:
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor="08122B")
    variantes = Variante.objects.select_related("producto__categoria").order_by(
        "producto__clave", "orden", "nombre"
    )
    for v in variantes:
        p = v.producto
        hoja.append([
            p.clave, p.nombre, v.nombre, float(p.precio), v.stock + piezas_apartadas(v),
            p.categoria.nombre if p.categoria else "", p.descripcion,
        ])
    for col, ancho in zip("ABCDEFG", (14, 30, 12, 11, 13, 16, 50)):
        hoja.column_dimensions[col].width = ancho
    hoja.freeze_panes = "A2"
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
