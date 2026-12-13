import uuid
from decimal import Decimal

from django.db import models


class Pedido(models.Model):
    """Un pedido de la tienda que el cliente paga con Mercado Pago.

    La cesta (cuando exista) solo tiene que crear un Pedido con sus
    PedidoItem y mandar al cliente a la vista ``pagos:pagar``.
    """

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente de pago"
        EN_PROCESO = "en_proceso", "Pago en revisión"
        PAGADO = "pagado", "Pagado"
        RECHAZADO = "rechazado", "Pago rechazado"
        CANCELADO = "cancelado", "Cancelado"
        REEMBOLSADO = "reembolsado", "Reembolsado"

    # Referencia pública (va en las URLs y en Mercado Pago) para que nadie
    # pueda adivinar los pedidos de otros cambiando un número.
    referencia = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nombre = models.CharField(max_length=120)
    email = models.EmailField()
    telefono = models.CharField("teléfono", max_length=20, blank=True)
    # Dirección de envío (vacía en pedidos hechos antes de que existiera).
    calle = models.CharField("calle y número", max_length=200, blank=True)
    interior = models.CharField("interior / depto.", max_length=60, blank=True)
    cp = models.CharField("código postal", max_length=5, blank=True)
    colonia = models.CharField(max_length=120, blank=True)
    ciudad = models.CharField("ciudad / municipio", max_length=120, blank=True)
    estado_envio = models.CharField("estado", max_length=60, blank=True)
    referencias = models.CharField("referencias para el repartidor", max_length=200, blank=True)
    costo_envio = models.DecimalField("envío", max_digits=8, decimal_places=2, default=0)

    class Entrega(models.TextChoices):
        DOMICILIO = "domicilio", "Envío a domicilio"
        SUCURSAL = "sucursal", "Recoger en sucursal"

    entrega = models.CharField(max_length=12, choices=Entrega.choices, default=Entrega.DOMICILIO)
    sucursal = models.ForeignKey(
        "tienda.Sucursal", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="pedidos", help_text="Dónde lo recoge el cliente (si eligió recoger en sucursal).",
    )
    listo_recoger = models.DateTimeField("avisado: listo para recoger", null=True, blank=True)
    # Envío físico (lo capturas en el admin al mandar el paquete).
    paqueteria = models.CharField("paquetería", max_length=60, blank=True)
    guia = models.CharField("número de guía", max_length=80, blank=True)
    enviado = models.DateTimeField("enviado el", null=True, blank=True)
    correo_confirmacion = models.DateTimeField("correo de confirmación enviado", null=True, blank=True)
    correo_recordatorio = models.DateTimeField(
        "recordatorio de pago enviado", null=True, blank=True,
        help_text="Correo al cliente que dejó su pedido sin pagar.",
    )
    estado = models.CharField(
        max_length=20, choices=Estado.choices, default=Estado.PENDIENTE
    )

    # Datos que regresa Mercado Pago
    mp_order_id = models.CharField(max_length=100, blank=True)
    mp_payment_id = models.CharField(max_length=50, blank=True)
    mp_status = models.CharField(max_length=40, blank=True)
    mp_status_detail = models.CharField(max_length=80, blank=True)
    mp_metodo = models.CharField("método de pago", max_length=40, blank=True)

    # Inventario: las piezas del pedido se apartan al crearlo y regresan
    # solas si no se paga a tiempo (ver pagos/stock.py).
    stock_reservado = models.BooleanField("piezas apartadas", default=False)
    reserva_vence = models.DateTimeField("apartado hasta", null=True, blank=True)
    conflicto_stock = models.BooleanField(
        "pagado sin piezas",
        default=False,
        help_text="Se pagó cuando ya no había piezas: revisa el pedido y contacta al cliente.",
    )

    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-creado"]
        indexes = [models.Index(fields=["stock_reservado", "reserva_vence"])]

    def __str__(self):
        return f"Pedido {self.referencia.hex[:8]} · {self.nombre}"

    @property
    def subtotal(self):
        return sum((item.subtotal for item in self.items.all()), Decimal("0"))

    @property
    def total(self):
        return self.subtotal + self.costo_envio

    @property
    def recoge_en_sucursal(self):
        return self.entrega == self.Entrega.SUCURSAL

    @property
    def numero(self):
        return self.referencia.hex[:8].upper()


class PedidoItem(models.Model):
    pedido = models.ForeignKey(Pedido, related_name="items", on_delete=models.CASCADE)
    variante = models.ForeignKey(
        "tienda.Variante",
        verbose_name="color / talla",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="pedido_items",
    )
    titulo = models.CharField(max_length=200)
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    cantidad = models.PositiveIntegerField(default=1)

    def __str__(self):
        return f"{self.cantidad} × {self.titulo}"

    @property
    def subtotal(self):
        return self.precio_unitario * self.cantidad
