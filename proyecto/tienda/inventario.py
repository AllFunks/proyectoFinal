"""Todas las entradas y salidas de piezas pasan por aquí.

La idea clave para no sobrevender: en vez de leer el stock, restarle en
Python y guardarlo (dos clientes podrían leer "1" al mismo tiempo y los dos
comprar), le pedimos a la base de datos en UNA sola instrucción:

    "resta 2 piezas al producto 7, pero SOLO si tiene 2 o más"

Si la base responde que no actualizó nada, es que ya no alcanzaba.
"""

from django.db import transaction
from django.db.models import F

from .models import MovimientoInventario, Producto


class StockInsuficiente(Exception):
    def __init__(self, producto, pedidas, disponibles):
        self.producto = producto
        self.pedidas = pedidas
        self.disponibles = disponibles
        super().__init__(
            f"Solo quedan {disponibles} de «{producto.nombre}» (se pedían {pedidas})."
        )


def _registrar(producto_id, tipo, cantidad, nota="", pedido="", usuario=None):
    stock = Producto.objects.values_list("stock", flat=True).get(pk=producto_id)
    return MovimientoInventario.objects.create(
        producto_id=producto_id,
        tipo=tipo,
        cantidad=cantidad,
        stock_resultante=stock,
        nota=nota[:200],
        pedido=str(pedido)[:40],
        usuario=usuario,
    )


@transaction.atomic
def descontar(producto, cantidad, *, tipo=MovimientoInventario.Tipo.RESERVA, nota="", pedido="", usuario=None):
    """Quita piezas solo si alcanzan. Si no, lanza StockInsuficiente."""
    if cantidad <= 0:
        raise ValueError("La cantidad debe ser mayor que cero.")
    actualizados = Producto.objects.filter(pk=producto.pk, stock__gte=cantidad).update(
        stock=F("stock") - cantidad
    )
    if not actualizados:
        disponibles = Producto.objects.values_list("stock", flat=True).get(pk=producto.pk)
        raise StockInsuficiente(producto, cantidad, disponibles)
    return _registrar(producto.pk, tipo, -cantidad, nota, pedido, usuario)


@transaction.atomic
def reponer(producto, cantidad, *, tipo=MovimientoInventario.Tipo.ENTRADA, nota="", pedido="", usuario=None):
    """Suma piezas (llegó mercancía o un pedido no se pagó)."""
    if cantidad <= 0:
        raise ValueError("La cantidad debe ser mayor que cero.")
    Producto.objects.filter(pk=producto.pk).update(stock=F("stock") + cantidad)
    return _registrar(producto.pk, tipo, cantidad, nota, pedido, usuario)


@transaction.atomic
def ajustar(producto, diferencia, *, tipo=MovimientoInventario.Tipo.AJUSTE, nota="", usuario=None):
    """Aplica una diferencia (+ o −) que viene del panel o de un conteo físico.

    Si mientras editabas alguien compró y la diferencia dejaría el stock
    en negativo, se queda en 0.
    """
    if diferencia == 0:
        return None
    if diferencia > 0:
        return reponer(producto, diferencia, tipo=tipo, nota=nota, usuario=usuario)
    actual = Producto.objects.select_for_update().values_list("stock", flat=True).get(pk=producto.pk)
    quitar = min(-diferencia, actual)
    if quitar == 0:
        return None
    return descontar(producto, quitar, tipo=tipo, nota=nota, usuario=usuario)


def fijar(producto, nuevo_stock, *, tipo=MovimientoInventario.Tipo.AJUSTE, nota="", usuario=None):
    """Deja el stock exactamente en ``nuevo_stock`` (útil al importar el Excel)."""
    with transaction.atomic():
        actual = Producto.objects.select_for_update().values_list("stock", flat=True).get(pk=producto.pk)
        return ajustar(producto, nuevo_stock - actual, tipo=tipo, nota=nota, usuario=usuario)
